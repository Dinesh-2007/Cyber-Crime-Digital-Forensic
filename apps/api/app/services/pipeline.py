from __future__ import annotations

import hashlib
import logging
import os
import re
import stat
import time
import uuid
from datetime import timezone
from pathlib import Path

from sqlalchemy.orm import Session

from app.config import MAX_FILE_BYTES, MAX_FILES_PER_REQUEST, MAX_REQUEST_BYTES, STORAGE_ROOT
from app.db import SessionLocal
from app.models import (
    AuditEvent,
    CanonicalEntity,
    Case,
    EntityOccurrence,
    Event,
    Evidence,
    EvidenceChunk,
    Finding,
    FindingSupport,
    ProcessingJob,
    Relationship,
    RelationshipSupport,
    ReportFinding,
    utcnow,
)
from app.services.analysis import rebuild_case_analysis
from app.services.extraction import extract_entities
from app.services.parsing import ParsedChunk, extract_timestamps, parse_evidence

ALLOWED_EXTENSIONS = {".txt", ".log", ".csv", ".json", ".xlsx", ".pdf", ".eml"}
MIME_BY_EXTENSION = {
    ".txt": "text/plain",
    ".log": "text/plain",
    ".csv": "text/csv",
    ".json": "application/json",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pdf": "application/pdf",
    ".eml": "message/rfc822",
}
logger = logging.getLogger("cybertrace.processing")


class UploadRejected(Exception):
    def __init__(self, status_code: int, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or {}


def safe_display_filename(filename: str) -> str:
    cleaned = filename.replace("\\", "/").split("/")[-1]
    cleaned = "".join(char for char in cleaned if char >= " " and char != "\x7f").strip()
    return cleaned[:255] or "evidence"


def validate_upload(filename: str, data: bytes) -> tuple[str, str]:
    display_name = safe_display_filename(filename)
    extension = Path(display_name).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise UploadRejected(
            415,
            "EVIDENCE_UNSUPPORTED_TYPE",
            "This file type is not supported.",
            {"filename": display_name, "supported_extensions": sorted(ALLOWED_EXTENSIONS)},
        )
    if not data:
        raise UploadRejected(400, "EVIDENCE_EMPTY", "The uploaded file is empty.", {"filename": display_name})
    if len(data) > MAX_FILE_BYTES:
        raise UploadRejected(
            413,
            "EVIDENCE_TOO_LARGE",
            "The file exceeds the configured per-file size limit.",
            {"filename": display_name, "max_file_bytes": MAX_FILE_BYTES},
        )
    if extension == ".pdf" and not data.lstrip().startswith(b"%PDF-"):
        raise UploadRejected(
            415, "EVIDENCE_SIGNATURE_MISMATCH", "The file content does not match its .pdf extension.", {"filename": display_name}
        )
    if extension == ".xlsx" and (not data.startswith(b"PK") or b"xl/" not in data[: min(len(data), 2_000_000)]):
        raise UploadRejected(
            415, "EVIDENCE_SIGNATURE_MISMATCH", "The file content does not match its .xlsx extension.", {"filename": display_name}
        )
    if extension not in {".pdf", ".xlsx"} and b"\x00" in data[: min(len(data), 8192)]:
        raise UploadRejected(
            415, "EVIDENCE_BINARY_NOT_ALLOWED", "Binary content is not accepted for this file type.", {"filename": display_name}
        )
    return display_name, extension


def create_evidence(
    db: Session, case_id: str, filename: str, data: bytes, uploaded_by: str
) -> tuple[Evidence, ProcessingJob, bool]:
    display_name, extension = validate_upload(filename, data)
    digest = hashlib.sha256(data).hexdigest()
    duplicate = db.query(Evidence).filter(Evidence.case_id == case_id, Evidence.sha256 == digest).first() is not None
    evidence_id = str(uuid.uuid4())
    relative_path = Path(case_id) / f"{evidence_id}{extension}"
    absolute_path = STORAGE_ROOT / relative_path
    absolute_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(absolute_path.parent, 0o700)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    descriptor = os.open(absolute_path, flags, stat.S_IRUSR | stat.S_IWUSR)
    with os.fdopen(descriptor, "wb") as target:
        target.write(data)

    evidence = Evidence(
        id=evidence_id,
        case_id=case_id,
        original_filename=display_name,
        storage_key=str(relative_path),
        file_extension=extension,
        detected_mime_type=MIME_BY_EXTENSION[extension],
        byte_size=len(data),
        sha256=digest,
        status="QUEUED",
        uploaded_by=uploaded_by,
    )
    db.add(evidence)
    db.flush()
    job = ProcessingJob(case_id=case_id, evidence_id=evidence.id, status="QUEUED", attempts=0)
    db.add(job)
    db.add(
        AuditEvent(
            case_id=case_id,
            evidence_id=evidence.id,
            actor_id=uploaded_by,
            action="EVIDENCE_UPLOADED",
            details={"filename": display_name, "sha256": digest, "duplicate_hash": duplicate},
        )
    )
    db.commit()
    db.refresh(evidence)
    db.refresh(job)
    return evidence, job, duplicate


def source_reference(chunk: EvidenceChunk) -> str:
    if chunk.page_number:
        return f"page {chunk.page_number}"
    if chunk.row_number:
        return f"row {chunk.row_number}"
    if chunk.line_start:
        if chunk.line_end and chunk.line_end != chunk.line_start:
            return f"lines {chunk.line_start}–{chunk.line_end}"
        return f"line {chunk.line_start}"
    if chunk.message_id:
        return f"message {chunk.message_id}"
    if chunk.metadata_json.get("json_path"):
        return f"field {chunk.metadata_json['json_path']}"
    return f"chunk {chunk.sequence_number}"


def _clear_case_analysis(db: Session, case_id: str) -> None:
    finding_ids = [row[0] for row in db.query(Finding.id).filter(Finding.case_id == case_id).all()]
    if finding_ids:
        db.query(ReportFinding).filter(ReportFinding.finding_id.in_(finding_ids)).update(
            {ReportFinding.finding_id: None}, synchronize_session=False
        )
        db.query(FindingSupport).filter(FindingSupport.finding_id.in_(finding_ids)).delete(synchronize_session=False)
        db.query(Finding).filter(Finding.id.in_(finding_ids)).delete(synchronize_session=False)
    relationship_ids = [row[0] for row in db.query(Relationship.id).filter(Relationship.case_id == case_id).all()]
    if relationship_ids:
        db.query(RelationshipSupport).filter(RelationshipSupport.relationship_id.in_(relationship_ids)).delete(
            synchronize_session=False
        )
        db.query(Relationship).filter(Relationship.id.in_(relationship_ids)).delete(synchronize_session=False)
    db.flush()


def _add_events(db: Session, case_id: str, evidence: Evidence, chunk: EvidenceChunk, parsed: ParsedChunk) -> None:
    timestamps = extract_timestamps(parsed.text)
    if not timestamps and parsed.observed_at:
        timestamps = [
            (parsed.observed_at, parsed.timestamp_raw or parsed.observed_at.isoformat(), parsed.timestamp_precision or "EXACT")
        ]
    for event_time, raw_time, precision in timestamps:
        if event_time.tzinfo is None:
            event_time = event_time.replace(tzinfo=timezone.utc)
        snippet = re.sub(r"\s+", " ", parsed.text).strip()[:700]
        db.add(
            Event(
                case_id=case_id,
                evidence_id=evidence.id,
                chunk_id=chunk.id,
                event_type="SOURCE_TIMESTAMP",
                title=f"Timestamp recorded in {evidence.original_filename}",
                description=snippet,
                event_time=event_time.astimezone(timezone.utc),
                timestamp_source=raw_time,
                timestamp_precision=precision,
                confidence=None,
                source_reference=source_reference(chunk),
            )
        )


def process_evidence_job(job_id: str) -> None:
    with SessionLocal() as db:
        job = db.get(ProcessingJob, job_id)
        if not job:
            return
        evidence = db.get(Evidence, job.evidence_id)
        if not evidence:
            job.status = "FAILED"
            job.error_code = "EVIDENCE_MISSING"
            job.error_message = "Evidence record is unavailable."
            db.commit()
            return
        job.status = "PROCESSING"
        job.attempts += 1
        job.started_at = utcnow()
        job.completed_at = None
        job.error_code = None
        job.error_message = None
        evidence.status = "PROCESSING"
        evidence.processing_started_at = utcnow()
        evidence.failure_code = None
        evidence.failure_message = None
        case_id = evidence.case_id
        storage_path = (STORAGE_ROOT / evidence.storage_key).resolve()
        if STORAGE_ROOT not in storage_path.parents:
            job.status = evidence.status = "FAILED"
            job.error_code = evidence.failure_code = "INVALID_STORAGE_PATH"
            job.error_message = evidence.failure_message = "Evidence could not be read from secure storage."
            job.completed_at = evidence.processing_completed_at = utcnow()
            db.commit()
            return
        db.add(
            AuditEvent(
                case_id=case_id, evidence_id=evidence.id, action="EVIDENCE_PROCESSING_STARTED", details={"attempt": job.attempts}
            )
        )
        db.commit()

    started = time.perf_counter()
    try:
        content = storage_path.read_bytes()
        parsed = parse_evidence(evidence.original_filename, content)
        with SessionLocal() as db:
            evidence = db.get(Evidence, evidence.id)
            job = db.get(ProcessingJob, job_id)
            if not evidence or not job:
                return
            _clear_case_analysis(db, evidence.case_id)
            # Reprocessing replaces all derived records for this evidence before creating a new version.
            db.query(EvidenceChunk).filter(EvidenceChunk.evidence_id == evidence.id).delete(synchronize_session=False)
            db.flush()
            occurrence_total = 0
            for sequence, parsed_chunk in enumerate(parsed.chunks, start=1):
                chunk = EvidenceChunk(
                    evidence_id=evidence.id,
                    chunk_type=parsed_chunk.chunk_type,
                    sequence_number=sequence,
                    page_number=parsed_chunk.page_number,
                    row_number=parsed_chunk.row_number,
                    line_start=parsed_chunk.line_start,
                    line_end=parsed_chunk.line_end,
                    message_id=parsed_chunk.message_id,
                    field_name=parsed_chunk.field_name,
                    text=parsed_chunk.text,
                    metadata_json=parsed_chunk.metadata,
                    observed_at=parsed_chunk.observed_at,
                    timestamp_raw=parsed_chunk.timestamp_raw,
                    timestamp_precision=parsed_chunk.timestamp_precision,
                )
                db.add(chunk)
                db.flush()
                seen_in_chunk: set[tuple[str, str, int, int]] = set()
                for extracted in extract_entities(parsed_chunk.text):
                    key = (extracted.entity_type, extracted.canonical_value, extracted.start, extracted.end)
                    if key in seen_in_chunk:
                        continue
                    seen_in_chunk.add(key)
                    entity = (
                        db.query(CanonicalEntity)
                        .filter_by(
                            case_id=evidence.case_id,
                            entity_type=extracted.entity_type,
                            canonical_value=extracted.canonical_value,
                        )
                        .first()
                    )
                    if not entity:
                        entity = CanonicalEntity(
                            case_id=evidence.case_id,
                            entity_type=extracted.entity_type,
                            canonical_value=extracted.canonical_value,
                            display_value=extracted.canonical_value,
                            normalization_version="cybertrace-normalization-v1",
                        )
                        db.add(entity)
                        db.flush()
                    occurrence = EntityOccurrence(
                        case_id=evidence.case_id,
                        evidence_id=evidence.id,
                        chunk_id=chunk.id,
                        entity_id=entity.id,
                        raw_value=extracted.raw_value,
                        normalized_value=extracted.canonical_value,
                        extraction_method="REGEX",
                        extraction_rule=f"{extracted.entity_type.lower()}-regex-v1",
                        confidence=None,
                        char_start=extracted.start,
                        char_end=extracted.end,
                        observed_at=parsed_chunk.observed_at,
                    )
                    db.add(occurrence)
                    entity.occurrence_count += 1
                    occurrence_total += 1
                _add_events(db, evidence.case_id, evidence, chunk, parsed_chunk)

            # Remove orphaned canonical entities and refresh counts after a reprocess.
            for entity in db.query(CanonicalEntity).filter(CanonicalEntity.case_id == evidence.case_id).all():
                entity_occurrences = db.query(EntityOccurrence).filter(EntityOccurrence.entity_id == entity.id).all()
                entity.occurrence_count = len(entity_occurrences)
                if entity.occurrence_count == 0:
                    db.delete(entity)
                else:
                    observed_values = [item.observed_at for item in entity_occurrences if item.observed_at]
                    entity.first_seen_at = min(observed_values) if observed_values else None
                    entity.last_seen_at = max(observed_values) if observed_values else None
            db.flush()
            evidence.parser_warning = parsed.warning
            evidence.processing_ms = int((time.perf_counter() - started) * 1000)
            evidence.processing_completed_at = utcnow()
            evidence.status = "PARTIAL" if parsed.warning or not parsed.chunks else "PROCESSED"
            job.parser_name = parsed.parser_name
            job.status = evidence.status
            job.completed_at = utcnow()
            rebuild_case_analysis(db, evidence.case_id)
            db.add(
                AuditEvent(
                    case_id=evidence.case_id,
                    evidence_id=evidence.id,
                    action="EVIDENCE_PROCESSING_COMPLETED",
                    details={"status": evidence.status, "occurrences": occurrence_total, "processing_ms": evidence.processing_ms},
                )
            )
            remaining = (
                db.query(ProcessingJob)
                .filter(
                    ProcessingJob.case_id == evidence.case_id,
                    ProcessingJob.status.in_(["QUEUED", "PROCESSING"]),
                    ProcessingJob.id != job.id,
                )
                .count()
            )
            case = db.get(Case, evidence.case_id)
            if case:
                case.status = "PROCESSING" if remaining else "REVIEW"
                case.updated_at = utcnow()
            db.commit()
    except Exception:
        logger.exception("Evidence processing failed job_id=%s", job_id)
        duration = int((time.perf_counter() - started) * 1000)
        # Never include source text or internal stack details in the persisted error message.
        with SessionLocal() as db:
            job = db.get(ProcessingJob, job_id)
            if job:
                evidence = db.get(Evidence, job.evidence_id)
                job.status = "FAILED"
                job.error_code = "PARSER_FAILURE"
                job.error_message = "The file could not be parsed. Review the file format and retry."
                job.completed_at = utcnow()
                if evidence:
                    evidence.status = "FAILED"
                    evidence.failure_code = "PARSER_FAILURE"
                    evidence.failure_message = job.error_message
                    evidence.processing_ms = duration
                    evidence.processing_completed_at = utcnow()
                    db.add(
                        AuditEvent(
                            case_id=evidence.case_id,
                            evidence_id=evidence.id,
                            action="EVIDENCE_PROCESSING_FAILED",
                            details={"code": "PARSER_FAILURE"},
                        )
                    )
                    queued = (
                        db.query(ProcessingJob)
                        .filter(
                            ProcessingJob.case_id == evidence.case_id,
                            ProcessingJob.status.in_(["QUEUED", "PROCESSING"]),
                            ProcessingJob.id != job.id,
                        )
                        .count()
                    )
                    case = db.get(Case, evidence.case_id)
                    if case and not queued:
                        case.status = "REVIEW"
                db.commit()


def upload_limits() -> dict:
    return {
        "max_file_bytes": MAX_FILE_BYTES,
        "max_files_per_request": MAX_FILES_PER_REQUEST,
        "max_request_bytes": MAX_REQUEST_BYTES,
        "supported_extensions": sorted(ALLOWED_EXTENSIONS),
    }

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import stat
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.config import (
    DEFAULT_PHONE_REGION,
    MAX_FILE_BYTES,
    MAX_FILES_PER_REQUEST,
    MAX_REQUEST_BYTES,
    OCR_ENGINE,
    STORAGE_ROOT,
)
from app.db import SessionLocal
from app.models import (
    AuditEvent,
    CanonicalEntity,
    Case,
    EntityAttribute,
    EntityOccurrence,
    Event,
    EventParticipant,
    Evidence,
    EvidenceChunk,
    EvidenceSchema,
    FieldDefinition,
    FieldMapping,
    Finding,
    FindingSupport,
    InvestigationEvent,
    MappingTemplate,
    ProcessingJob,
    utcnow,
)
from app.services.analysis import rebuild_case_analysis
from app.services.entity_registry import (
    detect_duplicate_values,
    ensure_entity_types_seeded,
    list_entity_types,
    record_entity_occurrence,
    upsert_canonical_entity,
    upsert_entity_attribute,
)
from app.services.extraction import (
    MappedEntityCandidate,
    extract_entities,
    extract_from_mapped_record,
)
from app.services.field_mapping import (
    DEFAULT_REGISTRY,
    FieldMappingSuggestion,
    apply_mapping_template,
    suggest_schema_mappings,
)
from app.services.image_ai import (
    ALLOWED_IMAGE_EXTENSIONS,
    ImageAIExtractionError,
    ImageValidationError,
    build_extracted_json_document,
    extract_image_text_with_ai,
    prepare_image_for_ai,
    validate_image_bytes,
)
from app.services.parsing import (
    MIME_BY_EXTENSION,
    SUPPORTED_OCR_IMAGE_EXTENSIONS,
    SUPPORTED_PARSING_EXTENSIONS,
    EvidenceParseError,
    FileSignatureError,
    OcrUnavailableError,
    ParsedEvidence,
    extract_timestamps,
    is_paddleocr_available,
    parse_evidence,
    parse_image_ocr,
    validate_file_signature,
)
from app.services.risk_scoring import recalculate_case_risk
from app.services.schema_discovery import DiscoveredSchema, discover_schema
from app.services.unified_events import (
    build_investigation_event_from_chunk,
    build_investigation_event_from_record,
    persist_investigation_event,
)
from app.services.virustotal import check_file_hash

ALLOWED_EXTENSIONS = set(SUPPORTED_PARSING_EXTENSIONS)
STRUCTURED_AUTO_MAP_EXTENSIONS = {".csv", ".json", ".xlsx", ".xml"}
CONFIRMED_MAPPING_STATUSES = {"APPROVED", "CONFIRMED", "OVERRIDDEN"}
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


def _validate_size_and_name(filename: str, data: bytes) -> tuple[str, str]:
    display_name = safe_display_filename(filename)
    extension = Path(display_name).suffix.lower()
    if not data:
        raise UploadRejected(400, "EVIDENCE_EMPTY", "The uploaded file is empty.", {"filename": display_name})
    if len(data) > MAX_FILE_BYTES:
        raise UploadRejected(
            413,
            "EVIDENCE_TOO_LARGE",
            "The file exceeds the configured per-file size limit.",
            {"filename": display_name, "max_file_bytes": MAX_FILE_BYTES},
        )
    return display_name, extension


def validate_upload(filename: str, data: bytes) -> tuple[str, str]:
    display_name, extension = _validate_size_and_name(filename, data)
    validation = validate_file_signature(display_name, data)
    if not validation["valid"]:
        code = str(validation.get("code") or "EVIDENCE_INVALID")
        status_code = 400 if code == "EVIDENCE_EMPTY" else 415
        details: dict[str, Any] = {"filename": display_name}
        if code == "EVIDENCE_UNSUPPORTED_TYPE":
            details["supported_extensions"] = sorted(ALLOWED_EXTENSIONS)
        raise UploadRejected(status_code, code, str(validation.get("message") or "Invalid evidence file."), details)
    return display_name, extension


def validate_image_upload(filename: str, data: bytes) -> tuple[str, str, str]:
    display_name, _ = _validate_size_and_name(filename, data)
    try:
        extension, detected_mime, _ = validate_image_bytes(display_name, data)
    except ImageValidationError as exc:
        raise UploadRejected(exc.status_code, exc.code, exc.message, exc.details) from exc
    return display_name, extension, detected_mime


def extracted_json_path(case_id: str, evidence_id: str) -> Path:
    return (STORAGE_ROOT / case_id / f"{evidence_id}.extracted.json").resolve()


def _write_private_file(path: Path, content: bytes, *, exclusive: bool = True) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(path.parent, 0o700)
    flags = os.O_WRONLY | os.O_CREAT | (os.O_EXCL if exclusive else os.O_TRUNC)
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    descriptor = os.open(path, flags, stat.S_IRUSR | stat.S_IWUSR)
    with os.fdopen(descriptor, "wb") as target:
        target.write(content)


def _store_evidence(
    db: Session,
    *,
    case_id: str,
    display_name: str,
    extension: str,
    detected_mime: str,
    data: bytes,
    uploaded_by: str,
    source_type: str,
    metadata: dict[str, Any] | None = None,
) -> tuple[Evidence, ProcessingJob, bool]:
    digest = hashlib.sha256(data).hexdigest()
    duplicate = db.query(Evidence).filter(Evidence.case_id == case_id, Evidence.sha256 == digest).first() is not None
    evidence_id = str(uuid.uuid4())
    relative_path = Path(case_id) / f"{evidence_id}{extension}"
    absolute_path = STORAGE_ROOT / relative_path
    _write_private_file(absolute_path, data, exclusive=True)

    evidence = Evidence(
        id=evidence_id,
        case_id=case_id,
        original_filename=display_name,
        storage_key=str(relative_path),
        file_extension=extension,
        detected_mime_type=detected_mime,
        byte_size=len(data),
        sha256=digest,
        source_type=source_type,
        status="QUEUED",
        uploaded_by=uploaded_by,
        metadata_json=metadata or {},
    )
    db.add(evidence)
    db.flush()
    job = ProcessingJob(
        case_id=case_id,
        evidence_id=evidence.id,
        status="QUEUED",
        attempts=0,
        parser_name="image-ai-json" if source_type == "IMAGE_AI" else None,
    )
    db.add(job)
    db.add(
        AuditEvent(
            case_id=case_id,
            evidence_id=evidence.id,
            actor_id=uploaded_by,
            action="EVIDENCE_UPLOADED",
            details={"filename": display_name, "sha256": digest, "duplicate_hash": duplicate, "source_type": source_type},
        )
    )
    db.commit()
    db.refresh(evidence)
    db.refresh(job)
    return evidence, job, duplicate


def create_evidence(
    db: Session,
    case_id: str,
    filename: str,
    data: bytes,
    uploaded_by: str,
    *,
    template_id: str | None = None,
) -> tuple[Evidence, ProcessingJob, bool]:
    display_name, extension = validate_upload(filename, data)
    source_type = "IMAGE_OCR" if extension in SUPPORTED_OCR_IMAGE_EXTENSIONS else "FILE"
    meta: dict[str, Any] = {}
    if template_id:
        meta["requested_template_id"] = template_id
    return _store_evidence(
        db,
        case_id=case_id,
        display_name=display_name,
        extension=extension,
        detected_mime=MIME_BY_EXTENSION.get(extension, "application/octet-stream"),
        data=data,
        uploaded_by=uploaded_by,
        source_type=source_type,
        metadata=meta,
    )


def create_image_evidence(
    db: Session, case_id: str, filename: str, data: bytes, uploaded_by: str
) -> tuple[Evidence, ProcessingJob, bool]:
    display_name, extension, detected_mime = validate_image_upload(filename, data)
    return _store_evidence(
        db,
        case_id=case_id,
        display_name=display_name,
        extension=extension,
        detected_mime=detected_mime,
        data=data,
        uploaded_by=uploaded_by,
        source_type="IMAGE_AI",
    )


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


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _add_events(
    db: Session,
    case_id: str,
    evidence: Evidence,
    chunk: EvidenceChunk,
    fallback_timestamp: tuple[datetime, str, str] | None = None,
) -> list[Event]:
    timestamps = extract_timestamps(chunk.text)
    if not timestamps and chunk.observed_at:
        timestamps = [
            (chunk.observed_at, chunk.timestamp_raw or chunk.observed_at.isoformat(), chunk.timestamp_precision or "EXACT")
        ]
    if not timestamps and fallback_timestamp is not None:
        timestamps = [fallback_timestamp]
    created: list[Event] = []
    snippet = re.sub(r"\s+", " ", chunk.text).strip()[:700]
    ref = source_reference(chunk)
    for event_time, raw_time, precision in timestamps:
        if event_time.tzinfo is None:
            event_time = event_time.replace(tzinfo=timezone.utc)
        row = Event(
            case_id=case_id,
            evidence_id=evidence.id,
            chunk_id=chunk.id,
            event_type="SOURCE_TIMESTAMP",
            title=f"Timestamp recorded in {evidence.original_filename}",
            description=snippet,
            event_time=event_time.astimezone(timezone.utc),
            timestamp_source=raw_time[:120],
            timestamp_precision=precision[:24],
            confidence=None,
            source_reference=ref[:255],
        )
        db.add(row)
        created.append(row)
    return created


def refresh_schema_counts(db: Session, schema: EvidenceSchema, evidence: Evidence | None = None) -> None:
    mappings = db.query(FieldMapping).filter(FieldMapping.schema_id == schema.id).all()
    mapped_count = sum(
        1
        for item in mappings
        if item.canonical_field and not item.is_ambiguous and item.status in (CONFIRMED_MAPPING_STATUSES | {"SUGGESTED"})
    )
    ambiguous_count = sum(1 for item in mappings if item.is_ambiguous and item.status == "PENDING_REVIEW")
    unmapped_count = sum(1 for item in mappings if item.status in {"UNMAPPED", "REJECTED"} or not item.canonical_field)
    confirmed_or_resolved = sum(1 for item in mappings if item.status in (CONFIRMED_MAPPING_STATUSES | {"REJECTED"}))

    schema.mapped_field_count = mapped_count
    schema.ambiguous_field_count = ambiguous_count
    schema.unmapped_field_count = max(0, unmapped_count - ambiguous_count)
    if schema.field_count == 0:
        schema.status = "NONE"
    elif ambiguous_count > 0:
        schema.status = "NEEDS_REVIEW"
    elif confirmed_or_resolved == len(mappings) and mappings:
        schema.status = "CONFIRMED"
    else:
        schema.status = "DISCOVERED"
    schema.updated_at = utcnow()
    if evidence is not None:
        evidence.schema_status = schema.status
    db.flush()


def _suggestion_to_mapping_values(
    suggestion: FieldMappingSuggestion,
    *,
    template_id: str | None = None,
) -> dict[str, Any]:
    spec = DEFAULT_REGISTRY.get(suggestion.canonical_field) if suggestion.canonical_field else None
    entity_type_code = suggestion.entity_type_code or (spec.entity_type if spec else None)
    return {
        "suggested_canonical_field": suggestion.suggested_canonical_field,
        "canonical_field": suggestion.canonical_field,
        "entity_type_code": entity_type_code,
        "status": suggestion.status,
        "confidence": float(suggestion.confidence),
        "match_method": suggestion.match_method,
        "is_ambiguous": suggestion.ambiguous,
        "ambiguity_reason": suggestion.ambiguity_reason,
        "candidate_mappings": [c.to_dict() for c in suggestion.candidates],
        "template_id": template_id if suggestion.template_applied else None,
        "metadata_json": {
            "match_reasons": list(suggestion.match_reasons),
            "requires_confirmation": suggestion.requires_confirmation,
            "is_unknown": suggestion.is_unknown,
            "preserve_as_raw_attribute": suggestion.preserve_as_raw_attribute,
            "template_applied": suggestion.template_applied,
        },
    }


def _sync_schema_and_mappings(
    db: Session,
    evidence: Evidence,
    discovered: DiscoveredSchema,
    *,
    preserve_confirmed: bool = True,
    template_id: str | None = None,
) -> EvidenceSchema:
    schema = db.query(EvidenceSchema).filter(EvidenceSchema.evidence_id == evidence.id).first()
    if schema is None:
        schema = EvidenceSchema(
            case_id=evidence.case_id,
            evidence_id=evidence.id,
            schema_fingerprint=discovered.schema_fingerprint,
            evidence_category=discovered.evidence_category,
            source_format=discovered.source_format,
            detected_encoding=discovered.encoding,
            record_count=discovered.record_count,
            field_count=discovered.field_count,
            sample_records=discovered.sample_records,
            timestamp_formats=discovered.detected_timestamp_formats,
            schema_summary=discovered.discovery_summary,
        )
        db.add(schema)
        db.flush()
    else:
        schema.schema_fingerprint = discovered.schema_fingerprint
        schema.evidence_category = discovered.evidence_category
        schema.source_format = discovered.source_format
        schema.detected_encoding = discovered.encoding
        schema.record_count = discovered.record_count
        schema.field_count = discovered.field_count
        schema.sample_records = discovered.sample_records
        schema.timestamp_formats = discovered.detected_timestamp_formats
        schema.schema_summary = discovered.discovery_summary
        schema.updated_at = utcnow()
        db.flush()

    existing_defs = {
        row.field_path: row for row in db.query(FieldDefinition).filter(FieldDefinition.schema_id == schema.id).all()
    }
    discovered_paths = {f.field_path for f in discovered.fields}
    for old_path, old_def in list(existing_defs.items()):
        if old_path not in discovered_paths:
            db.delete(old_def)
            existing_defs.pop(old_path, None)
    db.flush()

    defs_by_path: dict[str, FieldDefinition] = {}
    for fdef in discovered.fields:
        payload = fdef.to_dict()
        existing_def = existing_defs.get(fdef.field_path)
        if existing_def is None:
            row = FieldDefinition(
                case_id=evidence.case_id,
                evidence_id=evidence.id,
                schema_id=schema.id,
                field_name=payload["field_name"][:255],
                field_path=payload["field_path"][:512],
                normalized_field_name=payload["normalized_field_name"][:255],
                position=payload["position"],
                source_kind=payload["source_kind"][:32],
                inferred_type=payload["inferred_type"][:32],
                sample_values=payload["sample_values"],
                missing_count=payload["missing_count"],
                non_null_count=payload["non_null_count"],
                unique_count=payload["unique_count"],
                detected_timestamp_format=payload["detected_timestamp_format"],
                is_potential_identifier=payload["is_potential_identifier"],
                is_timestamp_candidate=payload["is_timestamp_candidate"],
                is_unknown_parameter=payload["is_unknown_parameter"],
                stats_json=payload["stats_json"],
            )
            db.add(row)
            db.flush()
            defs_by_path[fdef.field_path] = row
        else:
            existing_def.field_name = payload["field_name"][:255]
            existing_def.normalized_field_name = payload["normalized_field_name"][:255]
            existing_def.position = payload["position"]
            existing_def.source_kind = payload["source_kind"][:32]
            existing_def.inferred_type = payload["inferred_type"][:32]
            existing_def.sample_values = payload["sample_values"]
            existing_def.missing_count = payload["missing_count"]
            existing_def.non_null_count = payload["non_null_count"]
            existing_def.unique_count = payload["unique_count"]
            existing_def.detected_timestamp_format = payload["detected_timestamp_format"]
            existing_def.is_potential_identifier = payload["is_potential_identifier"]
            existing_def.is_timestamp_candidate = payload["is_timestamp_candidate"]
            existing_def.is_unknown_parameter = payload["is_unknown_parameter"]
            existing_def.stats_json = payload["stats_json"]
            defs_by_path[fdef.field_path] = existing_def
    db.flush()

    template_obj: MappingTemplate | None = None
    if template_id:
        template_obj = db.get(MappingTemplate, template_id)
        if template_obj and template_obj.case_id not in {None, evidence.case_id}:
            template_obj = None

    if template_obj is not None:
        suggestions = apply_mapping_template(discovered, template_obj.mappings_json or {})
        template_obj.usage_count = (template_obj.usage_count or 0) + 1
    else:
        suggestions = suggest_schema_mappings(discovered)

    existing_mappings = {
        row.source_field_path: row for row in db.query(FieldMapping).filter(FieldMapping.evidence_id == evidence.id).all()
    }
    for old_path, old_map in list(existing_mappings.items()):
        if old_path not in discovered_paths:
            db.delete(old_map)
            existing_mappings.pop(old_path, None)
    db.flush()

    for suggestion in suggestions:
        fdef_row = defs_by_path.get(suggestion.source_path)
        if fdef_row is None:
            continue
        vals = _suggestion_to_mapping_values(
            suggestion,
            template_id=template_obj.id if template_obj else None,
        )
        existing_map = existing_mappings.get(suggestion.source_path)
        if existing_map is None:
            db.add(
                FieldMapping(
                    case_id=evidence.case_id,
                    evidence_id=evidence.id,
                    schema_id=schema.id,
                    field_definition_id=fdef_row.id,
                    source_field_name=suggestion.source_field[:255],
                    source_field_path=suggestion.source_path[:512],
                    **vals,
                )
            )
        else:
            existing_map.schema_id = schema.id
            existing_map.field_definition_id = fdef_row.id
            existing_map.source_field_name = suggestion.source_field[:255]
            is_confirmed = existing_map.is_locked or existing_map.status in (CONFIRMED_MAPPING_STATUSES | {"REJECTED"})
            if preserve_confirmed and is_confirmed:
                existing_map.suggested_canonical_field = vals["suggested_canonical_field"]
                existing_map.candidate_mappings = vals["candidate_mappings"]
            else:
                for key, value in vals.items():
                    setattr(existing_map, key, value)
                existing_map.is_locked = False
            existing_map.updated_at = utcnow()
    db.flush()
    refresh_schema_counts(db, schema, evidence)
    return schema


def apply_template_to_evidence(
    db: Session,
    evidence: Evidence,
    template: MappingTemplate,
    *,
    overwrite_locked: bool = False,
    actor_id: str | None = None,
) -> tuple[EvidenceSchema, int]:
    schema = db.query(EvidenceSchema).filter(EvidenceSchema.evidence_id == evidence.id).first()
    if schema is None:
        raise ValueError("No discovered schema exists for this evidence file.")
    field_defs = (
        db.query(FieldDefinition)
        .filter(FieldDefinition.schema_id == schema.id)
        .order_by(FieldDefinition.position.asc())
        .all()
    )
    mappings_by_path = {
        row.source_field_path: row for row in db.query(FieldMapping).filter(FieldMapping.evidence_id == evidence.id).all()
    }
    rules_raw = template.mappings_json or {}
    normalized_rules: dict[str, dict[str, Any]] = {}
    for raw_key, raw_val in rules_raw.items():
        if isinstance(raw_val, dict):
            canon = raw_val.get("canonical_field") or raw_val.get("target_canonical_field")
            etype = raw_val.get("entity_type_code") or raw_val.get("entity_type")
        else:
            canon = raw_val
            etype = None
        if canon:
            canon_upper = str(canon).strip().upper()
            norm_key = re.sub(r"[^a-z0-9]+", "_", str(raw_key).split(".")[-1].lstrip("@").lower()).strip("_")
            entry = {"canonical_field": canon_upper, "entity_type_code": etype}
            normalized_rules[str(raw_key)] = entry
            if norm_key:
                normalized_rules[norm_key] = entry

    applied_count = 0
    for fdef in field_defs:
        rule = normalized_rules.get(fdef.field_path) or normalized_rules.get(fdef.field_name) or normalized_rules.get(
            fdef.normalized_field_name
        )
        if not rule:
            continue
        mapping = mappings_by_path.get(fdef.field_path)
        if mapping is None:
            continue
        if mapping.is_locked and not overwrite_locked:
            continue
        canon_field = rule["canonical_field"]
        spec = DEFAULT_REGISTRY.get(canon_field)
        mapping.suggested_canonical_field = canon_field
        mapping.canonical_field = canon_field
        mapping.entity_type_code = rule.get("entity_type_code") or (spec.entity_type if spec else mapping.entity_type_code)
        mapping.status = "APPROVED"
        mapping.confidence = 1.0
        mapping.match_method = "TEMPLATE"
        mapping.is_ambiguous = False
        mapping.ambiguity_reason = None
        mapping.is_locked = True
        mapping.template_id = template.id
        mapping.reviewed_by = actor_id
        mapping.reviewed_at = utcnow()
        meta = dict(mapping.metadata_json or {})
        meta.update({"template_applied": True, "requires_confirmation": False, "is_unknown": False})
        mapping.metadata_json = meta
        applied_count += 1

    template.usage_count = (template.usage_count or 0) + 1
    template.updated_at = utcnow()
    db.flush()
    refresh_schema_counts(db, schema, evidence)
    return schema, applied_count


def _align_records_to_chunks(parsed: ParsedEvidence, evidence: Evidence) -> list[dict[str, Any] | None]:
    chunks = parsed.chunks
    records = parsed.structured_records
    aligned: list[dict[str, Any] | None] = [None] * len(chunks)
    if not chunks or not records:
        return aligned

    ext = evidence.file_extension.lower()
    if ext in {".csv", ".xlsx"}:
        if len(chunks) == len(records):
            return [dict(rec) for rec in records]
        row_offset = 2 if ext == ".csv" else 2
        for idx, chunk in enumerate(chunks):
            rec_idx = (chunk.row_number - row_offset) if chunk.row_number is not None else idx
            if 0 <= rec_idx < len(records):
                aligned[idx] = dict(records[rec_idx])
        return aligned

    if ext == ".xml":
        for idx, chunk in enumerate(chunks):
            rec_idx = (chunk.row_number - 1) if chunk.row_number is not None else idx
            if 0 <= rec_idx < len(records):
                aligned[idx] = dict(records[rec_idx])
        return aligned

    if ext == ".eml":
        aligned[0] = dict(records[0])
        return aligned

    if ext == ".json" or evidence.source_type == "IMAGE_AI":
        if len(records) == 1:
            primary_idx = next((i for i, c in enumerate(chunks) if c.metadata.get("json_path") == "$"), 0)
            aligned[primary_idx] = dict(records[0])
            return aligned
        for rec_idx, rec in enumerate(records):
            suffix = f"[{rec_idx}]"
            candidates = [
                (len(str(c.metadata.get("json_path") or "")), i)
                for i, c in enumerate(chunks)
                if str(c.metadata.get("json_path") or "").endswith(suffix)
            ]
            if not candidates:
                candidates = [
                    (len(str(c.metadata.get("json_path") or "")), i)
                    for i, c in enumerate(chunks)
                    if c.row_number == rec_idx + 1 and not str(c.metadata.get("json_path") or "").startswith("$.schema_meta")
                ]
            if candidates:
                candidates.sort()
                aligned[candidates[0][1]] = dict(rec)
        return aligned

    return aligned


def _clear_derived_evidence_records(db: Session, evidence_id: str, *, keep_chunks: bool = False) -> None:
    event_ids = [row[0] for row in db.query(InvestigationEvent.id).filter(InvestigationEvent.evidence_id == evidence_id).all()]
    if event_ids:
        db.query(EventParticipant).filter(EventParticipant.event_id.in_(event_ids)).delete(synchronize_session=False)
    db.query(InvestigationEvent).filter(InvestigationEvent.evidence_id == evidence_id).delete(synchronize_session=False)
    db.query(Event).filter(Event.evidence_id == evidence_id).delete(synchronize_session=False)
    db.query(EntityAttribute).filter(EntityAttribute.evidence_id == evidence_id).delete(synchronize_session=False)
    db.query(EntityOccurrence).filter(EntityOccurrence.evidence_id == evidence_id).delete(synchronize_session=False)
    if not keep_chunks:
        db.query(EvidenceChunk).filter(EvidenceChunk.evidence_id == evidence_id).delete(synchronize_session=False)
    db.flush()


def _upsert_virustotal_finding_for_evidence(db: Session, evidence: Evidence) -> None:
    fingerprint = f"VT:{evidence.id}"
    mal = int(evidence.vt_malicious_count or 0)
    susp = int(evidence.vt_suspicious_count or 0)
    existing = (
        db.query(Finding)
        .filter(Finding.case_id == evidence.case_id, Finding.fingerprint == fingerprint)
        .first()
    )
    if mal <= 0 and susp <= 0:
        if existing is not None:
            db.query(FindingSupport).filter(FindingSupport.finding_id == existing.id).delete(synchronize_session=False)
            db.delete(existing)
            db.flush()
        return

    if mal >= 3:
        severity = "CRITICAL"
    elif mal > 0:
        severity = "HIGH"
    else:
        severity = "MEDIUM"

    title = (
        f"VirusTotal detected malware indicators in {evidence.original_filename}"
        if mal > 0
        else f"VirusTotal flagged suspicious indicators in {evidence.original_filename}"
    )[:240]
    vt_link = (evidence.vt_report or {}).get("vt_link") or f"https://www.virustotal.com/gui/file/{evidence.sha256}"
    explanation = (
        f"VirusTotal hash lookup for {evidence.original_filename} (SHA-256 {evidence.sha256[:16]}...) "
        f"reported {mal} malicious and {susp} suspicious engine detections ({vt_link}). "
        "Treat this as a high-priority investigative lead requiring verification."
    )
    score = min(100.0, float(mal * 12 + susp * 6))
    if existing is None:
        finding = Finding(
            case_id=evidence.case_id,
            finding_type="VT_MALICIOUS_FILE",
            rule_id="VT_MALICIOUS_FILE",
            fingerprint=fingerprint,
            title=title,
            explanation=explanation,
            severity=severity,
            status="NEW",
            score=score,
        )
        db.add(finding)
        db.flush()
    else:
        finding = existing
        finding.title = title
        finding.explanation = explanation
        finding.severity = severity
        finding.score = score
        db.query(FindingSupport).filter(FindingSupport.finding_id == finding.id).delete(synchronize_session=False)
        db.flush()

    first_chunk = (
        db.query(EvidenceChunk)
        .filter(EvidenceChunk.evidence_id == evidence.id)
        .order_by(EvidenceChunk.sequence_number.asc())
        .first()
    )
    db.add(
        FindingSupport(
            finding_id=finding.id,
            evidence_id=evidence.id,
            chunk_id=first_chunk.id if first_chunk else None,
            reason=f"VirusTotal reported {mal} malicious and {susp} suspicious detections for SHA-256 {evidence.sha256}.",
        )
    )
    db.flush()


def sync_virustotal_findings_for_case(db: Session, case_id: str) -> None:
    evidences = (
        db.query(Evidence)
        .filter(Evidence.case_id == case_id)
        .all()
    )
    for ev in evidences:
        if (ev.vt_malicious_count or 0) > 0 or (ev.vt_suspicious_count or 0) > 0:
            _upsert_virustotal_finding_for_evidence(db, ev)


def apply_virustotal_result(db: Session, evidence: Evidence, vt_res: dict[str, Any]) -> None:
    evidence.vt_status = str(vt_res.get("vt_status") or "ERROR")[:32]
    evidence.vt_malicious_count = int(vt_res.get("vt_malicious_count") or 0)
    evidence.vt_suspicious_count = int(vt_res.get("vt_suspicious_count") or 0)
    evidence.vt_harmless_count = int(vt_res.get("vt_harmless_count") or 0)
    evidence.vt_undetected_count = int(vt_res.get("vt_undetected_count") or 0)
    report = vt_res.get("vt_report")
    evidence.vt_report = dict(report) if isinstance(report, dict) else {}
    checked_at = vt_res.get("checked_at")
    if isinstance(checked_at, datetime):
        evidence.vt_checked_at = _utc(checked_at)
    else:
        evidence.vt_checked_at = utcnow()
    db.flush()
    _upsert_virustotal_finding_for_evidence(db, evidence)


def _prune_and_refresh_case_entities(db: Session, case_id: str) -> None:
    db.flush()
    for entity in db.query(CanonicalEntity).filter(CanonicalEntity.case_id == case_id).all():
        entity_occurrences = db.query(EntityOccurrence).filter(EntityOccurrence.entity_id == entity.id).all()
        entity.occurrence_count = len(entity_occurrences)
        if entity.occurrence_count == 0:
            db.delete(entity)
        else:
            observed_values = [_utc(item.observed_at) for item in entity_occurrences if item.observed_at]
            entity.first_seen_at = min(observed_values) if observed_values else None
            entity.last_seen_at = max(observed_values) if observed_values else None
    db.flush()


def _build_effective_mappings(evidence: Evidence, mapping_rows: list[FieldMapping]) -> list[dict[str, Any]]:
    is_structured = evidence.file_extension.lower() in STRUCTURED_AUTO_MAP_EXTENSIONS and evidence.source_type != "IMAGE_AI"
    allowed_statuses = CONFIRMED_MAPPING_STATUSES | ({"SUGGESTED"} if is_structured else set())
    result: list[dict[str, Any]] = []
    for row in mapping_rows:
        if row.status in allowed_statuses and not row.is_ambiguous and row.canonical_field:
            result.append(
                {
                    "source_field": row.source_field_name,
                    "source_path": row.source_field_path,
                    "canonical_field": row.canonical_field,
                    "status": row.status,
                    "ambiguous": row.is_ambiguous,
                    "confidence": row.confidence,
                    "entity_type": row.entity_type_code,
                }
            )
        elif row.is_ambiguous or row.status == "PENDING_REVIEW":
            result.append(
                {
                    "source_field": row.source_field_name,
                    "source_path": row.source_field_path,
                    "canonical_field": row.suggested_canonical_field,
                    "status": "PENDING_REVIEW",
                    "ambiguous": True,
                    "confidence": row.confidence,
                    "entity_type": row.entity_type_code,
                }
            )
    return result


def _extract_and_persist_from_chunks(
    db: Session,
    evidence: Evidence,
    chunks_with_records: list[tuple[EvidenceChunk, dict[str, Any] | None]],
) -> int:
    case_id = evidence.case_id
    ensure_entity_types_seeded(db)
    custom_type_codes = {row.code for row in list_entity_types(db, case_id=case_id) if not row.is_builtin}
    mapping_rows = db.query(FieldMapping).filter(FieldMapping.evidence_id == evidence.id).all()
    effective_mappings = _build_effective_mappings(evidence, mapping_rows)

    entity_cache: dict[tuple[str, str], CanonicalEntity] = {
        (row.entity_type, row.canonical_value): row
        for row in db.query(CanonicalEntity).filter(CanonicalEntity.case_id == case_id).all()
    }
    entity_id_lookup: dict[tuple[str, str], str] = {key: row.id for key, row in entity_cache.items()}
    occurrence_total = 0

    def _get_or_create_entity(
        *,
        entity_type: str,
        canonical_value: str,
        confidence: float | None = None,
        observed_at: datetime | None = None,
    ) -> CanonicalEntity:
        key = (entity_type, canonical_value)
        cached = entity_cache.get(key)
        if cached is not None:
            if confidence is not None and (cached.confidence is None or confidence > cached.confidence):
                cached.confidence = confidence
            if observed_at is not None:
                obs_utc = _utc(observed_at)
                if cached.first_seen_at is None or obs_utc < _utc(cached.first_seen_at):
                    cached.first_seen_at = obs_utc
                if cached.last_seen_at is None or obs_utc > _utc(cached.last_seen_at):
                    cached.last_seen_at = obs_utc
            return cached
        created = upsert_canonical_entity(
            db,
            case_id=case_id,
            entity_type=entity_type,
            canonical_value=canonical_value,
            display_value=canonical_value,
            normalization_version="cybertrace-normalization-v1",
            confidence=confidence,
            observed_at=observed_at,
        )
        entity_cache[key] = created
        entity_id_lookup[key] = created.id
        return created

    for chunk, raw_record in chunks_with_records:
        if raw_record is not None:
            mapped_res = extract_from_mapped_record(
                raw_record,
                effective_mappings,
                chunk_text=chunk.text,
                namespace=None,
                default_region=DEFAULT_PHONE_REGION,
                custom_types=custom_type_codes,
                include_text_extraction=True,
                default_timezone="UTC",
            )
            seen_mapped: set[tuple[str, str, int | None, int | None]] = set()
            chunk_candidates: list[MappedEntityCandidate] = []
            for cand in mapped_res.entities:
                dedupe_key = (cand.entity_type, cand.canonical_value, cand.char_start, cand.char_end)
                if dedupe_key in seen_mapped:
                    continue
                seen_mapped.add(dedupe_key)
                entity = _get_or_create_entity(
                    entity_type=cand.entity_type,
                    canonical_value=cand.canonical_value,
                    confidence=cand.confidence,
                    observed_at=chunk.observed_at,
                )
                record_entity_occurrence(
                    db,
                    case_id=case_id,
                    evidence_id=evidence.id,
                    chunk_id=chunk.id,
                    entity=entity,
                    raw_value=cand.raw_value,
                    normalized_value=cand.canonical_value,
                    extraction_method=cand.extraction_method,
                    extraction_rule=cand.extraction_rule,
                    field_name=cand.field_name,
                    canonical_field=cand.attributes.get("canonical_field") if cand.attributes else None,
                    source_record_id=str(chunk.row_number or chunk.sequence_number),
                    confidence=cand.confidence,
                    char_start=cand.char_start,
                    char_end=cand.char_end,
                    observed_at=chunk.observed_at,
                    metadata=cand.attributes,
                )
                occurrence_total += 1
                chunk_candidates.append(cand)

            for attr in mapped_res.entity_attributes:
                target_entity = entity_cache.get((attr.entity_type, attr.canonical_value))
                if target_entity is not None:
                    upsert_entity_attribute(
                        db,
                        case_id=case_id,
                        entity_id=target_entity.id,
                        attribute_name=attr.attribute_key,
                        attribute_value=attr.attribute_value,
                        evidence_id=evidence.id,
                        chunk_id=chunk.id,
                        source_field_path=attr.source_field,
                        is_unknown_field=True,
                        confidence=attr.confidence,
                        observed_at=chunk.observed_at,
                    )

            fallback_ts: tuple[datetime, str, str] | None = None
            raw_prop_ts = (
                mapped_res.event_properties.get("start_timestamp")
                or mapped_res.event_properties.get("timestamp")
                or mapped_res.event_properties.get("event_time")
            )
            if isinstance(raw_prop_ts, datetime):
                fallback_ts = (
                    _utc(raw_prop_ts),
                    str(mapped_res.event_properties.get("timestamp_raw") or raw_prop_ts.isoformat()),
                    str(mapped_res.event_properties.get("timestamp_precision") or "EXACT"),
                )
            legacy_events = _add_events(db, case_id, evidence, chunk, fallback_timestamp=fallback_ts)
            db.flush()
            first_legacy_id = legacy_events[0].id if legacy_events else None

            spec = build_investigation_event_from_record(
                raw_record,
                effective_mappings,
                evidence_id=evidence.id,
                evidence_filename=evidence.original_filename,
                chunk_id=chunk.id,
                source_reference=source_reference(chunk),
                chunk_text=chunk.text,
                observed_at=chunk.observed_at,
                timestamp_raw=chunk.timestamp_raw,
                timestamp_precision=chunk.timestamp_precision,
                evidence_category=evidence.evidence_category,
                extraction_result=mapped_res,
                entity_id_lookup=entity_id_lookup,
                default_region=DEFAULT_PHONE_REGION,
            )
            persist_investigation_event(
                db,
                case_id=case_id,
                evidence_id=evidence.id,
                chunk_id=chunk.id,
                spec=spec,
                legacy_event_id=first_legacy_id,
                sequence_index=chunk.sequence_number,
                entity_id_lookup=entity_id_lookup,
            )
        else:
            seen_in_chunk: set[tuple[str, str, int, int]] = set()
            chunk_candidates = []
            for extracted in extract_entities(chunk.text, default_region=DEFAULT_PHONE_REGION):
                key = (extracted.entity_type, extracted.canonical_value, extracted.start, extracted.end)
                if key in seen_in_chunk:
                    continue
                seen_in_chunk.add(key)
                entity = _get_or_create_entity(
                    entity_type=extracted.entity_type,
                    canonical_value=extracted.canonical_value,
                    observed_at=chunk.observed_at,
                )
                record_entity_occurrence(
                    db,
                    case_id=case_id,
                    evidence_id=evidence.id,
                    chunk_id=chunk.id,
                    entity=entity,
                    raw_value=extracted.raw_value,
                    normalized_value=extracted.canonical_value,
                    extraction_method="REGEX",
                    extraction_rule=f"{extracted.entity_type.lower()}-regex-v1",
                    char_start=extracted.start,
                    char_end=extracted.end,
                    observed_at=chunk.observed_at,
                )
                occurrence_total += 1
                chunk_candidates.append(
                    MappedEntityCandidate(
                        entity_type=extracted.entity_type,
                        raw_value=extracted.raw_value,
                        canonical_value=extracted.canonical_value,
                        role="OBSERVED_ENTITY",
                        char_start=extracted.start,
                        char_end=extracted.end,
                        extraction_method="REGEX",
                        extraction_rule=f"{extracted.entity_type.lower()}-regex-v1",
                    )
                )

            legacy_events = _add_events(db, case_id, evidence, chunk)
            db.flush()
            first_legacy_id = legacy_events[0].id if legacy_events else None
            if chunk.observed_at is not None or chunk_candidates or first_legacy_id is not None:
                spec = build_investigation_event_from_chunk(
                    evidence_id=evidence.id,
                    evidence_filename=evidence.original_filename,
                    chunk_id=chunk.id,
                    chunk_text=chunk.text,
                    source_reference=source_reference(chunk),
                    observed_at=chunk.observed_at,
                    timestamp_raw=chunk.timestamp_raw,
                    timestamp_precision=chunk.timestamp_precision,
                    entities=chunk_candidates,
                    entity_id_lookup=entity_id_lookup,
                    communication_channel="EMAIL" if evidence.file_extension.lower() == ".eml" else None,
                )
                persist_investigation_event(
                    db,
                    case_id=case_id,
                    evidence_id=evidence.id,
                    chunk_id=chunk.id,
                    spec=spec,
                    legacy_event_id=first_legacy_id,
                    sequence_index=chunk.sequence_number,
                    entity_id_lookup=entity_id_lookup,
                )

    _prune_and_refresh_case_entities(db, case_id)
    rebuild_case_analysis(db, case_id)
    sync_virustotal_findings_for_case(db, case_id)
    return occurrence_total


def remap_evidence(
    db: Session,
    evidence: Evidence,
    *,
    template_id: str | None = None,
    actor_id: str | None = None,
) -> dict[str, Any]:
    if template_id:
        template = db.get(MappingTemplate, template_id)
        if not template or template.case_id not in {None, evidence.case_id}:
            raise ValueError("Mapping template not found for this case.")
        apply_template_to_evidence(db, evidence, template, actor_id=actor_id)

    chunks = (
        db.query(EvidenceChunk)
        .filter(EvidenceChunk.evidence_id == evidence.id)
        .order_by(EvidenceChunk.sequence_number.asc())
        .all()
    )
    _clear_derived_evidence_records(db, evidence.id, keep_chunks=True)
    chunks_with_records = [(chunk, dict(chunk.raw_record) if isinstance(chunk.raw_record, dict) else None) for chunk in chunks]
    occurrence_total = _extract_and_persist_from_chunks(db, evidence, chunks_with_records)
    schema = db.query(EvidenceSchema).filter(EvidenceSchema.evidence_id == evidence.id).first()
    if schema is not None:
        refresh_schema_counts(db, schema, evidence)
    db.add(
        AuditEvent(
            case_id=evidence.case_id,
            evidence_id=evidence.id,
            actor_id=actor_id,
            action="EVIDENCE_REMAPPED",
            details={"occurrences": occurrence_total, "template_id": template_id},
        )
    )
    recalculate_case_risk(db, evidence.case_id, use_gemini=False)
    db.commit()
    return {"occurrences": occurrence_total, "schema": schema}


def process_evidence_job(job_id: str, *, preserve_confirmed_mappings: bool = True, template_id: str | None = None) -> None:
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
        requested_template_id = template_id or (evidence.metadata_json or {}).get("requested_template_id")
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
        is_image_ai = evidence.source_type == "IMAGE_AI" or (
            evidence.source_type != "IMAGE_OCR" and evidence.file_extension.lower() in (ALLOWED_IMAGE_EXTENSIONS - SUPPORTED_OCR_IMAGE_EXTENSIONS)
        )
        ocr_status: str | None = None
        if is_image_ai:
            png_bytes, image_meta = prepare_image_for_ai(evidence.original_filename, content)
            ai_result = extract_image_text_with_ai(png_bytes)
            full_document, chunk_payload = build_extracted_json_document(
                original_filename=evidence.original_filename,
                file_extension=evidence.file_extension,
                detected_mime_type=evidence.detected_mime_type,
                byte_size=evidence.byte_size,
                sha256=evidence.sha256,
                image_meta=image_meta,
                ai_result=ai_result,
            )
            json_out_path = extracted_json_path(case_id, evidence.id)
            if STORAGE_ROOT not in json_out_path.parents:
                raise ImageAIExtractionError("INVALID_STORAGE_PATH", "Extracted JSON could not be saved safely.")
            _write_private_file(
                json_out_path,
                json.dumps(full_document, indent=2, ensure_ascii=False).encode("utf-8"),
                exclusive=False,
            )
            discover_bytes = json.dumps(chunk_payload, ensure_ascii=False).encode("utf-8")
            discover_filename = f"{Path(evidence.original_filename).stem}.json"
            parsed_json = parse_evidence(discover_filename, discover_bytes)
            parsed = ParsedEvidence(
                chunks=parsed_json.chunks,
                parser_name=f"ai-vision:{ai_result.provider}",
                warning=(
                    f"AI-extracted JSON from image using {ai_result.provider} ({ai_result.model}); "
                    "verify extracted text and identifiers against the original image."
                ),
                encoding="utf-8",
                encoding_confidence=1.0,
                evidence_category="IMAGE_AI",
                structured_records=parsed_json.structured_records,
            )
            ocr_status = "AI_EXTRACTED"
        elif evidence.file_extension.lower() in SUPPORTED_OCR_IMAGE_EXTENSIONS:
            parsed = parse_image_ocr(evidence.original_filename, content, strict=False)
            discover_filename = evidence.original_filename
            discover_bytes = content
            if parsed.parser_name == "paddleocr-unavailable":
                ocr_status = "UNAVAILABLE"
            elif parsed.chunks:
                ocr_status = "COMPLETED"
            else:
                ocr_status = "NO_TEXT"
        else:
            parsed = parse_evidence(evidence.original_filename, content)
            discover_filename = evidence.original_filename
            discover_bytes = content

        discovered: DiscoveredSchema | None = None
        if parsed.structured_records or parsed.chunks:
            discovered = discover_schema(discover_filename, discover_bytes, parsed=parsed)

        try:
            vt_res = check_file_hash(evidence.sha256, evidence.original_filename)
        except Exception as vt_exc:
            logger.warning("VirusTotal lookup failed for evidence_id=%s: %s", evidence.id, vt_exc)
            vt_res = {
                "vt_status": "ERROR",
                "vt_malicious_count": 0,
                "vt_suspicious_count": 0,
                "vt_harmless_count": 0,
                "vt_undetected_count": 0,
                "vt_report": {"sha256": evidence.sha256, "error": "VirusTotal lookup error."},
                "checked_at": utcnow(),
            }

        with SessionLocal() as db:
            evidence = db.get(Evidence, evidence.id)
            job = db.get(ProcessingJob, job_id)
            if not evidence or not job:
                return

            evidence.evidence_category = parsed.evidence_category
            evidence.detected_encoding = parsed.encoding
            evidence.ocr_status = ocr_status
            duplicate_groups = (
                detect_duplicate_values(parsed.structured_records) if parsed.structured_records else []
            )
            ev_meta = dict(evidence.metadata_json or {})
            ev_meta["encoding_confidence"] = parsed.encoding_confidence
            ev_meta["duplicate_record_groups"] = len(duplicate_groups)
            evidence.metadata_json = ev_meta

            if discovered is not None:
                _sync_schema_and_mappings(
                    db,
                    evidence,
                    discovered,
                    preserve_confirmed=preserve_confirmed_mappings,
                    template_id=requested_template_id,
                )
            else:
                evidence.schema_status = "NONE"

            _clear_derived_evidence_records(db, evidence.id, keep_chunks=False)
            aligned_records = _align_records_to_chunks(parsed, evidence)
            chunks_with_records: list[tuple[EvidenceChunk, dict[str, Any] | None]] = []
            for sequence, parsed_chunk in enumerate(parsed.chunks, start=1):
                raw_rec = aligned_records[sequence - 1]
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
                    raw_record=raw_rec,
                    observed_at=parsed_chunk.observed_at,
                    timestamp_raw=parsed_chunk.timestamp_raw,
                    timestamp_precision=parsed_chunk.timestamp_precision,
                )
                db.add(chunk)
                chunks_with_records.append((chunk, raw_rec))
            db.flush()

            occurrence_total = _extract_and_persist_from_chunks(db, evidence, chunks_with_records)
            apply_virustotal_result(db, evidence, vt_res)

            evidence.parser_warning = parsed.warning
            evidence.processing_ms = int((time.perf_counter() - started) * 1000)
            evidence.processing_completed_at = utcnow()
            evidence.status = "PARTIAL" if parsed.warning or not parsed.chunks else "PROCESSED"
            job.parser_name = parsed.parser_name
            job.status = evidence.status
            job.completed_at = utcnow()
            recalculate_case_risk(db, evidence.case_id, use_gemini=False)
            db.add(
                AuditEvent(
                    case_id=evidence.case_id,
                    evidence_id=evidence.id,
                    action="EVIDENCE_PROCESSING_COMPLETED",
                    details={
                        "status": evidence.status,
                        "occurrences": occurrence_total,
                        "processing_ms": evidence.processing_ms,
                        "evidence_category": evidence.evidence_category,
                        "schema_status": evidence.schema_status,
                    },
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
    except Exception as exc:
        logger.exception("Evidence processing failed job_id=%s", job_id)
        duration = int((time.perf_counter() - started) * 1000)
        if isinstance(exc, (ImageAIExtractionError, FileSignatureError, EvidenceParseError, OcrUnavailableError)):
            error_code = exc.code
            error_message = exc.message
        else:
            error_code = "PARSER_FAILURE"
            error_message = "The file could not be parsed. Review the file format and retry."
        # Never include source text or internal stack details in the persisted error message.
        with SessionLocal() as db:
            job = db.get(ProcessingJob, job_id)
            if job:
                evidence = db.get(Evidence, job.evidence_id)
                job.status = "FAILED"
                job.error_code = error_code
                job.error_message = error_message
                job.completed_at = utcnow()
                if evidence:
                    evidence.status = "FAILED"
                    evidence.failure_code = error_code
                    evidence.failure_message = error_message
                    evidence.processing_ms = duration
                    evidence.processing_completed_at = utcnow()
                    db.add(
                        AuditEvent(
                            case_id=evidence.case_id,
                            evidence_id=evidence.id,
                            action="EVIDENCE_PROCESSING_FAILED",
                            details={"code": error_code},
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
        "supported_ocr_image_extensions": sorted(SUPPORTED_OCR_IMAGE_EXTENSIONS),
        "supported_image_ai_extensions": sorted(ALLOWED_IMAGE_EXTENSIONS),
        "ocr_engine": OCR_ENGINE,
        "ocr_available": is_paddleocr_available(),
    }


def image_upload_limits() -> dict:
    return {
        "max_file_bytes": MAX_FILE_BYTES,
        "max_files_per_request": MAX_FILES_PER_REQUEST,
        "max_request_bytes": MAX_REQUEST_BYTES,
        "supported_image_extensions": sorted(ALLOWED_IMAGE_EXTENSIONS),
    }

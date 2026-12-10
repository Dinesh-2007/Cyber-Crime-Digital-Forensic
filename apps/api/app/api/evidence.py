import csv
import io
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Body, Depends, File, HTTPException, Query, Response, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.api.cases import get_case_or_404
from app.config import MAX_FILE_BYTES, MAX_FILES_PER_REQUEST, MAX_REQUEST_BYTES, STORAGE_ROOT
from app.db import get_db
from app.models import (
    AuditEvent,
    EntityOccurrence,
    Event,
    Evidence,
    EvidenceChunk,
    EvidenceSchema,
    InvestigationEvent,
    ProcessingJob,
    utcnow,
)
from app.schemas import RemapRequest, ReprocessRequest, VirusTotalCheckRequest
from app.security import require_investigator, require_user
from app.services.image_ai import ALLOWED_IMAGE_EXTENSIONS
from app.services.parsing import decode_text
from app.services.pipeline import (
    UploadRejected,
    apply_virustotal_result,
    create_evidence,
    create_image_evidence,
    image_upload_limits,
    process_evidence_job,
    remap_evidence,
    upload_limits,
)
from app.services.risk_scoring import recalculate_case_risk
from app.services.virustotal import check_file_hash, submit_file_for_scan

router = APIRouter(prefix="/cases/{case_id}", tags=["evidence"], dependencies=[Depends(require_user)])


def _extracted_json_file(evidence: Evidence) -> Path:
    return (STORAGE_ROOT / evidence.case_id / f"{evidence.id}.extracted.json").resolve()


def _extracted_json_download_name(evidence: Evidence) -> str:
    stem = Path(evidence.original_filename).stem or "evidence"
    return f"{stem}.extracted.json"


def _serialize_evidence(db: Session, evidence: Evidence, duplicate: bool = False) -> dict:
    extracted_file = _extracted_json_file(evidence)
    has_extracted_json = STORAGE_ROOT in extracted_file.parents and extracted_file.is_file()
    schema = db.query(EvidenceSchema).filter(EvidenceSchema.evidence_id == evidence.id).first()
    return {
        "id": evidence.id,
        "case_id": evidence.case_id,
        "original_filename": evidence.original_filename,
        "file_extension": evidence.file_extension,
        "detected_mime_type": evidence.detected_mime_type,
        "byte_size": evidence.byte_size,
        "sha256": evidence.sha256,
        "source_type": evidence.source_type,
        "status": evidence.status,
        "evidence_category": evidence.evidence_category,
        "detected_encoding": evidence.detected_encoding,
        "schema_status": evidence.schema_status,
        "ocr_status": evidence.ocr_status,
        "metadata": evidence.metadata_json or {},
        "schema_id": schema.id if schema else None,
        "field_count": schema.field_count if schema else 0,
        "ambiguous_field_count": schema.ambiguous_field_count if schema else 0,
        "unmapped_field_count": schema.unmapped_field_count if schema else 0,
        "uploaded_by": evidence.uploaded_by,
        "uploaded_at": evidence.uploaded_at,
        "processing_started_at": evidence.processing_started_at,
        "processing_completed_at": evidence.processing_completed_at,
        "processing_ms": evidence.processing_ms,
        "failure_code": evidence.failure_code,
        "failure_message": evidence.failure_message,
        "parser_warning": evidence.parser_warning,
        "has_extracted_json": has_extracted_json,
        "extracted_json_filename": _extracted_json_download_name(evidence) if has_extracted_json else None,
        "entity_count": db.query(EntityOccurrence.entity_id)
        .filter(EntityOccurrence.evidence_id == evidence.id)
        .distinct()
        .count(),
        "event_count": db.query(Event).filter(Event.evidence_id == evidence.id).count(),
        "investigation_event_count": db.query(InvestigationEvent).filter(InvestigationEvent.evidence_id == evidence.id).count(),
        "duplicate_hash_warning": duplicate,
        "risk_score": int(evidence.risk_score or 0),
        "risk_level": evidence.risk_level or "LOW",
        "risk_factors": evidence.risk_factors or [],
        "vt_status": evidence.vt_status or "NOT_CHECKED",
        "vt_malicious_count": int(evidence.vt_malicious_count or 0),
        "vt_suspicious_count": int(evidence.vt_suspicious_count or 0),
        "vt_harmless_count": int(evidence.vt_harmless_count or 0),
        "vt_undetected_count": int(evidence.vt_undetected_count or 0),
        "vt_report": evidence.vt_report or {},
        "vt_checked_at": evidence.vt_checked_at,
    }


@router.get("/evidence/upload-limits")
def get_upload_limits(user: dict = Depends(require_user)):
    return {"data": upload_limits()}


@router.get("/evidence/image-upload-limits")
def get_image_upload_limits(user: dict = Depends(require_user)):
    return {"data": image_upload_limits()}


async def _handle_multipart_upload(
    *,
    case_id: str,
    background_tasks: BackgroundTasks,
    files: list[UploadFile],
    db: Session,
    user: dict,
    creator_fn: Callable[[Session, str, str, bytes, str], tuple[Evidence, ProcessingJob, bool]],
) -> dict:
    case = get_case_or_404(db, case_id)
    if not files:
        raise HTTPException(
            status_code=400, detail={"code": "EVIDENCE_REQUIRED", "message": "Choose at least one evidence file."}
        )
    if len(files) > MAX_FILES_PER_REQUEST:
        raise HTTPException(
            status_code=413,
            detail={
                "code": "TOO_MANY_FILES",
                "message": "The upload contains too many files.",
                "details": {"max_files_per_request": MAX_FILES_PER_REQUEST},
            },
        )
    buffers: list[tuple[str, bytes]] = []
    total_bytes = 0
    for upload in files:
        content = await upload.read(MAX_FILE_BYTES + 1)
        total_bytes += len(content)
        buffers.append((upload.filename or "evidence", content))
        if total_bytes > MAX_REQUEST_BYTES:
            raise HTTPException(
                status_code=413,
                detail={
                    "code": "REQUEST_TOO_LARGE",
                    "message": "The combined files exceed the request size limit.",
                    "details": {"max_request_bytes": MAX_REQUEST_BYTES},
                },
            )

    accepted: list[dict] = []
    rejected: list[dict] = []
    for filename, content in buffers:
        try:
            evidence, job, duplicate = creator_fn(db, case_id, filename, content, user.get("sub", "investigator"))
            case.status = "PROCESSING"
            case.updated_at = utcnow()
            db.commit()
            background_tasks.add_task(process_evidence_job, job.id)
            accepted.append(
                {"evidence": _serialize_evidence(db, evidence, duplicate), "job_id": job.id, "duplicate_hash_warning": duplicate}
            )
        except UploadRejected as exc:
            rejected.append(
                {
                    "filename": filename,
                    "status": exc.status_code,
                    "code": exc.code,
                    "message": exc.message,
                    "details": exc.details,
                }
            )
        except Exception:
            db.rollback()
            rejected.append(
                {
                    "filename": filename,
                    "status": 500,
                    "code": "UPLOAD_FAILED",
                    "message": "This file could not be stored.",
                    "details": {},
                }
            )
    if not accepted and rejected:
        first = rejected[0]
        raise HTTPException(
            status_code=first["status"], detail={"code": first["code"], "message": first["message"], "details": first["details"]}
        )
    return {
        "data": {"accepted": accepted, "rejected": rejected, "counts": {"accepted": len(accepted), "rejected": len(rejected)}},
        "meta": {"partial": bool(accepted and rejected)},
    }


@router.post("/evidence", status_code=202, dependencies=[Depends(require_investigator)])
async def upload_evidence(
    case_id: str,
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(...),
    template_id: str | None = Query(None),
    db: Session = Depends(get_db),
    user: dict = Depends(require_investigator),
):
    def _creator(session: Session, cid: str, name: str, data: bytes, actor: str):
        return create_evidence(session, cid, name, data, actor, template_id=template_id)

    return await _handle_multipart_upload(
        case_id=case_id,
        background_tasks=background_tasks,
        files=files,
        db=db,
        user=user,
        creator_fn=_creator,
    )


@router.post("/evidence/images", status_code=202, dependencies=[Depends(require_investigator)])
async def upload_image_evidence(
    case_id: str,
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
    user: dict = Depends(require_investigator),
):
    return await _handle_multipart_upload(
        case_id=case_id,
        background_tasks=background_tasks,
        files=files,
        db=db,
        user=user,
        creator_fn=create_image_evidence,
    )


@router.get("/evidence")
def list_evidence(
    case_id: str,
    db: Session = Depends(get_db),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    search: str | None = None,
    status: str | None = None,
    evidence_category: str | None = None,
):
    get_case_or_404(db, case_id)
    query = db.query(Evidence).filter(Evidence.case_id == case_id)
    if search:
        needle = f"%{search.strip()}%"
        query = query.filter(or_(Evidence.original_filename.ilike(needle), Evidence.sha256.ilike(needle)))
    if status:
        query = query.filter(Evidence.status == status.upper())
    if evidence_category:
        query = query.filter(Evidence.evidence_category == evidence_category.upper())
    total = query.count()
    rows = query.order_by(Evidence.uploaded_at.desc(), Evidence.id.asc()).offset((page - 1) * page_size).limit(page_size).all()
    return {
        "data": [_serialize_evidence(db, row) for row in rows],
        "meta": {"page": page, "page_size": page_size, "total": total},
    }


@router.get("/evidence/{evidence_id}")
def get_evidence(case_id: str, evidence_id: str, db: Session = Depends(get_db)):
    get_case_or_404(db, case_id)
    evidence = db.query(Evidence).filter(Evidence.id == evidence_id, Evidence.case_id == case_id).first()
    if not evidence:
        raise HTTPException(
            status_code=404, detail={"code": "EVIDENCE_NOT_FOUND", "message": "This evidence file was not found."}
        )
    return {"data": _serialize_evidence(db, evidence)}


@router.get("/evidence/{evidence_id}/content")
def evidence_content(case_id: str, evidence_id: str, db: Session = Depends(get_db)):
    get_case_or_404(db, case_id)
    evidence = db.query(Evidence).filter(Evidence.id == evidence_id, Evidence.case_id == case_id).first()
    if not evidence:
        raise HTTPException(
            status_code=404, detail={"code": "EVIDENCE_NOT_FOUND", "message": "This evidence file was not found."}
        )
    chunks = (
        db.query(EvidenceChunk).filter(EvidenceChunk.evidence_id == evidence.id).order_by(EvidenceChunk.sequence_number).all()
    )
    return {
        "data": {
            "evidence": _serialize_evidence(db, evidence),
            "chunks": [
                {
                    "id": item.id,
                    "sequence_number": item.sequence_number,
                    "chunk_type": item.chunk_type,
                    "text": item.text,
                    "page_number": item.page_number,
                    "row_number": item.row_number,
                    "line_start": item.line_start,
                    "line_end": item.line_end,
                    "message_id": item.message_id,
                    "field_name": item.field_name,
                    "source_reference": _source_pointer(item),
                    "metadata": item.metadata_json,
                    "raw_record": item.raw_record,
                }
                for item in chunks
            ],
        }
    }


@router.get("/evidence/{evidence_id}/preview")
def preview_evidence(
    case_id: str,
    evidence_id: str,
    max_rows: int = Query(50, ge=1, le=200),
    max_bytes: int = Query(65536, ge=1024, le=262144),
    db: Session = Depends(get_db),
):
    get_case_or_404(db, case_id)
    evidence = db.query(Evidence).filter(Evidence.id == evidence_id, Evidence.case_id == case_id).first()
    if not evidence:
        raise HTTPException(
            status_code=404, detail={"code": "EVIDENCE_NOT_FOUND", "message": "This evidence file was not found."}
        )
    path = (STORAGE_ROOT / evidence.storage_key).resolve()
    if STORAGE_ROOT not in path.parents or not path.is_file():
        raise HTTPException(
            status_code=404, detail={"code": "EVIDENCE_CONTENT_MISSING", "message": "The stored evidence content is unavailable."}
        )
    raw = path.read_bytes()
    ext = evidence.file_extension.lower()

    if ext in ALLOWED_IMAGE_EXTENSIONS:
        width: int | None = None
        height: int | None = None
        if ext != ".svg":
            try:
                from PIL import Image

                with Image.open(io.BytesIO(raw)) as img:
                    width, height = img.size
            except Exception:
                pass
        return {
            "data": {
                "evidence_id": evidence.id,
                "original_filename": evidence.original_filename,
                "file_extension": ext,
                "mime_type": evidence.detected_mime_type,
                "byte_size": len(raw),
                "preview_type": "image",
                "width": width,
                "height": height,
                "raw_url": f"/api/v1/cases/{case_id}/evidence/{evidence.id}/raw?inline=1",
                "truncated": False,
            }
        }

    if ext == ".xlsx":
        from openpyxl import load_workbook

        workbook = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        try:
            sheets = [sheet.title for sheet in workbook.worksheets]
            headers: list[str] = []
            rows_out: list[list[Any]] = []
            truncated = False
            if workbook.worksheets:
                sheet = workbook.worksheets[0]
                row_iter = sheet.iter_rows(values_only=True)
                first_row = next(row_iter, ())
                headers = [str(v) if v is not None else f"column_{idx + 1}" for idx, v in enumerate(first_row)]
                for idx, row in enumerate(row_iter):
                    if idx >= max_rows:
                        truncated = True
                        break
                    rows_out.append([None if cell is None else str(cell) for cell in row])
        finally:
            workbook.close()
        return {
            "data": {
                "evidence_id": evidence.id,
                "original_filename": evidence.original_filename,
                "file_extension": ext,
                "mime_type": evidence.detected_mime_type,
                "byte_size": len(raw),
                "preview_type": "table",
                "sheets": sheets,
                "headers": headers,
                "rows": rows_out,
                "truncated": truncated,
            }
        }

    if ext == ".pdf":
        import pymupdf

        document = pymupdf.open(stream=raw, filetype="pdf")
        try:
            page_count = len(document)
            pages = [
                {"page_number": idx + 1, "text": document[idx].get_text("text")}
                for idx in range(min(page_count, 5))
            ]
        finally:
            document.close()
        combined = "\n\n".join(f"--- Page {p['page_number']} ---\n{p['text']}" for p in pages)[:max_bytes]
        return {
            "data": {
                "evidence_id": evidence.id,
                "original_filename": evidence.original_filename,
                "file_extension": ext,
                "mime_type": evidence.detected_mime_type,
                "byte_size": len(raw),
                "preview_type": "pdf",
                "page_count": page_count,
                "pages": pages,
                "text_preview": combined,
                "truncated": page_count > 5,
            }
        }

    truncated = len(raw) > max_bytes
    text, encoding, _ = decode_text(raw[:max_bytes])
    preview_payload: dict[str, Any] = {
        "evidence_id": evidence.id,
        "original_filename": evidence.original_filename,
        "file_extension": ext,
        "mime_type": evidence.detected_mime_type,
        "byte_size": len(raw),
        "encoding": encoding,
        "preview_type": "text",
        "text_preview": text,
        "truncated": truncated,
    }
    if ext == ".csv":
        full_text, _, _ = decode_text(raw[: min(len(raw), max_bytes * 2)])
        reader = csv.reader(io.StringIO(full_text))
        headers = next(reader, [])
        sample_rows: list[list[str]] = []
        for idx, row in enumerate(reader):
            if idx >= max_rows:
                preview_payload["truncated"] = True
                break
            sample_rows.append(row)
        preview_payload["preview_type"] = "table"
        preview_payload["headers"] = headers
        preview_payload["rows"] = sample_rows
    return {"data": preview_payload}


def _source_pointer(chunk: EvidenceChunk) -> str:
    if chunk.page_number:
        return f"page {chunk.page_number}"
    if chunk.row_number:
        return f"row {chunk.row_number}"
    if chunk.line_start:
        return f"line {chunk.line_start}"
    if chunk.message_id:
        return f"message {chunk.message_id}"
    if chunk.metadata_json.get("json_path"):
        return f"field {chunk.metadata_json['json_path']}"
    return f"chunk {chunk.sequence_number}"


@router.get("/evidence/{evidence_id}/raw")
def download_evidence(case_id: str, evidence_id: str, inline: bool = False, db: Session = Depends(get_db)):
    get_case_or_404(db, case_id)
    evidence = db.query(Evidence).filter(Evidence.id == evidence_id, Evidence.case_id == case_id).first()
    if not evidence:
        raise HTTPException(
            status_code=404, detail={"code": "EVIDENCE_NOT_FOUND", "message": "This evidence file was not found."}
        )
    path = (STORAGE_ROOT / evidence.storage_key).resolve()
    if STORAGE_ROOT not in path.parents or not path.is_file():
        raise HTTPException(
            status_code=404, detail={"code": "EVIDENCE_CONTENT_MISSING", "message": "The stored evidence content is unavailable."}
        )
    if inline:
        return FileResponse(path, media_type=evidence.detected_mime_type or "application/octet-stream")
    return FileResponse(path, filename=evidence.original_filename, media_type="application/octet-stream")


@router.get("/evidence/{evidence_id}/extracted-json")
def get_extracted_json(case_id: str, evidence_id: str, download: bool = False, db: Session = Depends(get_db)):
    get_case_or_404(db, case_id)
    evidence = db.query(Evidence).filter(Evidence.id == evidence_id, Evidence.case_id == case_id).first()
    if not evidence:
        raise HTTPException(
            status_code=404, detail={"code": "EVIDENCE_NOT_FOUND", "message": "This evidence file was not found."}
        )
    path = _extracted_json_file(evidence)
    if STORAGE_ROOT not in path.parents or not path.is_file():
        raise HTTPException(
            status_code=404,
            detail={
                "code": "EXTRACTED_JSON_NOT_AVAILABLE",
                "message": "Extracted JSON is not available for this evidence file.",
            },
        )
    raw_bytes = path.read_bytes()
    download_name = _extracted_json_download_name(evidence)
    if download:
        return Response(
            content=raw_bytes,
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{download_name}"'},
        )
    return {"data": {"evidence_id": evidence.id, "filename": download_name, "content": json.loads(raw_bytes.decode("utf-8"))}}


@router.post("/evidence/{evidence_id}/retry", status_code=202, dependencies=[Depends(require_investigator)])
def retry_processing(
    case_id: str,
    evidence_id: str,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    user: dict = Depends(require_investigator),
):
    case = get_case_or_404(db, case_id)
    evidence = db.query(Evidence).filter(Evidence.id == evidence_id, Evidence.case_id == case_id).first()
    if not evidence:
        raise HTTPException(
            status_code=404, detail={"code": "EVIDENCE_NOT_FOUND", "message": "This evidence file was not found."}
        )
    if evidence.status != "FAILED":
        raise HTTPException(
            status_code=409, detail={"code": "RETRY_NOT_AVAILABLE", "message": "Only failed evidence can be retried."}
        )
    previous_status = evidence.status
    job = ProcessingJob(
        case_id=case_id,
        evidence_id=evidence.id,
        status="QUEUED",
        attempts=0,
        parser_name="image-ai-json" if evidence.source_type == "IMAGE_AI" else None,
    )
    evidence.status = "QUEUED"
    evidence.failure_code = None
    evidence.failure_message = None
    case.status = "PROCESSING"
    db.add(job)
    db.add(
        AuditEvent(
            case_id=case_id,
            evidence_id=evidence.id,
            actor_id=user.get("sub"),
            action="EVIDENCE_RETRY_QUEUED",
            details={"previous_status": previous_status},
        )
    )
    db.commit()
    db.refresh(job)
    background_tasks.add_task(process_evidence_job, job.id)
    return {"data": {"job_id": job.id, "evidence_id": evidence.id, "status": "QUEUED"}}


@router.post("/evidence/{evidence_id}/reprocess", status_code=202, dependencies=[Depends(require_investigator)])
def reprocess_evidence(
    case_id: str,
    evidence_id: str,
    background_tasks: BackgroundTasks,
    body: ReprocessRequest | None = Body(default=None),
    db: Session = Depends(get_db),
    user: dict = Depends(require_investigator),
):
    case = get_case_or_404(db, case_id)
    evidence = db.query(Evidence).filter(Evidence.id == evidence_id, Evidence.case_id == case_id).first()
    if not evidence:
        raise HTTPException(
            status_code=404, detail={"code": "EVIDENCE_NOT_FOUND", "message": "This evidence file was not found."}
        )
    if evidence.status == "PROCESSING":
        raise HTTPException(
            status_code=409, detail={"code": "REPROCESS_CONFLICT", "message": "Evidence is currently processing."}
        )
    req = body or ReprocessRequest()
    previous_status = evidence.status
    job = ProcessingJob(
        case_id=case_id,
        evidence_id=evidence.id,
        status="QUEUED",
        attempts=0,
        parser_name="image-ai-json" if evidence.source_type == "IMAGE_AI" else None,
    )
    evidence.status = "QUEUED"
    evidence.failure_code = None
    evidence.failure_message = None
    case.status = "PROCESSING"
    db.add(job)
    db.add(
        AuditEvent(
            case_id=case_id,
            evidence_id=evidence.id,
            actor_id=user.get("sub"),
            action="EVIDENCE_REPROCESS_QUEUED",
            details={
                "previous_status": previous_status,
                "preserve_confirmed_mappings": req.preserve_confirmed_mappings,
                "template_id": req.template_id,
            },
        )
    )
    db.commit()
    db.refresh(job)
    background_tasks.add_task(
        process_evidence_job,
        job.id,
        preserve_confirmed_mappings=req.preserve_confirmed_mappings,
        template_id=req.template_id,
    )
    return {"data": {"job_id": job.id, "evidence_id": evidence.id, "status": "QUEUED"}}


@router.post("/evidence/{evidence_id}/remap", dependencies=[Depends(require_investigator)])
def trigger_remap_evidence(
    case_id: str,
    evidence_id: str,
    body: RemapRequest | None = Body(default=None),
    db: Session = Depends(get_db),
    user: dict = Depends(require_investigator),
):
    get_case_or_404(db, case_id)
    evidence = db.query(Evidence).filter(Evidence.id == evidence_id, Evidence.case_id == case_id).first()
    if not evidence:
        raise HTTPException(
            status_code=404, detail={"code": "EVIDENCE_NOT_FOUND", "message": "This evidence file was not found."}
        )
    req = body or RemapRequest()
    try:
        result = remap_evidence(db, evidence, template_id=req.template_id, actor_id=user.get("sub"))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail={"code": "TEMPLATE_NOT_FOUND", "message": str(exc)}) from exc
    db.refresh(evidence)
    schema = result["schema"]
    return {
        "data": {
            "evidence": _serialize_evidence(db, evidence),
            "schema_id": schema.id if schema else None,
            "schema_status": schema.status if schema else evidence.schema_status,
            "occurrences": result["occurrences"],
            "entity_count": db.query(EntityOccurrence.entity_id)
            .filter(EntityOccurrence.evidence_id == evidence.id)
            .distinct()
            .count(),
            "event_count": db.query(Event).filter(Event.evidence_id == evidence.id).count(),
            "investigation_event_count": db.query(InvestigationEvent)
            .filter(InvestigationEvent.evidence_id == evidence.id)
            .count(),
        }
    }


@router.post("/evidence/{evidence_id}/virustotal", dependencies=[Depends(require_investigator)])
def check_evidence_virustotal(
    case_id: str,
    evidence_id: str,
    body: VirusTotalCheckRequest | None = Body(default=None),
    db: Session = Depends(get_db),
    user: dict = Depends(require_investigator),
):
    get_case_or_404(db, case_id)
    evidence = db.query(Evidence).filter(Evidence.id == evidence_id, Evidence.case_id == case_id).first()
    if not evidence:
        raise HTTPException(
            status_code=404, detail={"code": "EVIDENCE_NOT_FOUND", "message": "This evidence file was not found."}
        )
    req = body or VirusTotalCheckRequest()
    vt_res = check_file_hash(evidence.sha256, evidence.original_filename)
    if req.submit_if_missing and vt_res.get("vt_status") == "NOT_FOUND_IN_VT":
        path = (STORAGE_ROOT / evidence.storage_key).resolve()
        if STORAGE_ROOT not in path.parents or not path.is_file():
            raise HTTPException(
                status_code=404,
                detail={"code": "EVIDENCE_CONTENT_MISSING", "message": "The stored evidence content is unavailable."},
            )
        vt_res = submit_file_for_scan(path.read_bytes(), evidence.original_filename, evidence.sha256)

    apply_virustotal_result(db, evidence, vt_res)
    recalculate_case_risk(db, case_id, use_gemini=False)
    db.add(
        AuditEvent(
            case_id=case_id,
            evidence_id=evidence.id,
            actor_id=user.get("sub"),
            action="EVIDENCE_VIRUSTOTAL_CHECKED",
            details={
                "vt_status": evidence.vt_status,
                "vt_malicious_count": evidence.vt_malicious_count,
                "vt_suspicious_count": evidence.vt_suspicious_count,
                "submit_if_missing": req.submit_if_missing,
            },
        )
    )
    db.commit()
    db.refresh(evidence)
    return {"data": _serialize_evidence(db, evidence)}


@router.get("/jobs")
def list_jobs(case_id: str, db: Session = Depends(get_db), page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=100)):
    get_case_or_404(db, case_id)
    query = db.query(ProcessingJob).filter(ProcessingJob.case_id == case_id)
    total = query.count()
    rows = (
        query.order_by(ProcessingJob.started_at.desc().nullslast(), ProcessingJob.id.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    evidence_by_id = {item.id: item for item in db.query(Evidence).filter(Evidence.case_id == case_id).all()}
    return {
        "data": [
            {
                "id": item.id,
                "case_id": item.case_id,
                "evidence_id": item.evidence_id,
                "filename": evidence_by_id[item.evidence_id].original_filename if item.evidence_id in evidence_by_id else "",
                "status": item.status,
                "attempts": item.attempts,
                "started_at": item.started_at,
                "completed_at": item.completed_at,
                "error_code": item.error_code,
                "error_message": item.error_message,
                "parser_name": item.parser_name,
                "parser_version": item.parser_version,
                "evidence_category": evidence_by_id[item.evidence_id].evidence_category
                if item.evidence_id in evidence_by_id
                else None,
                "schema_status": evidence_by_id[item.evidence_id].schema_status if item.evidence_id in evidence_by_id else None,
                "ocr_status": evidence_by_id[item.evidence_id].ocr_status if item.evidence_id in evidence_by_id else None,
            }
            for item in rows
        ],
        "meta": {"page": page, "page_size": page_size, "total": total},
    }

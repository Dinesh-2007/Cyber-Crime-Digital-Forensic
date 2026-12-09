from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.api.cases import get_case_or_404
from app.config import MAX_FILE_BYTES, MAX_FILES_PER_REQUEST, MAX_REQUEST_BYTES, STORAGE_ROOT
from app.db import get_db
from app.models import AuditEvent, EntityOccurrence, Event, Evidence, EvidenceChunk, ProcessingJob, utcnow
from app.security import require_investigator, require_user
from app.services.pipeline import UploadRejected, create_evidence, process_evidence_job, upload_limits

router = APIRouter(prefix="/cases/{case_id}", tags=["evidence"], dependencies=[Depends(require_user)])


def _serialize_evidence(db: Session, evidence: Evidence, duplicate: bool = False) -> dict:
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
        "uploaded_by": evidence.uploaded_by,
        "uploaded_at": evidence.uploaded_at,
        "processing_started_at": evidence.processing_started_at,
        "processing_completed_at": evidence.processing_completed_at,
        "processing_ms": evidence.processing_ms,
        "failure_code": evidence.failure_code,
        "failure_message": evidence.failure_message,
        "parser_warning": evidence.parser_warning,
        "entity_count": db.query(EntityOccurrence.entity_id)
        .filter(EntityOccurrence.evidence_id == evidence.id)
        .distinct()
        .count(),
        "event_count": db.query(Event).filter(Event.evidence_id == evidence.id).count(),
        "duplicate_hash_warning": duplicate,
    }


@router.get("/evidence/upload-limits")
def get_upload_limits(user: dict = Depends(require_user)):
    return {"data": upload_limits()}


@router.post("/evidence", status_code=202, dependencies=[Depends(require_investigator)])
async def upload_evidence(
    case_id: str,
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
    user: dict = Depends(require_investigator),
):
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
            evidence, job, duplicate = create_evidence(db, case_id, filename, content, user.get("sub", "investigator"))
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


@router.get("/evidence")
def list_evidence(
    case_id: str,
    db: Session = Depends(get_db),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    search: str | None = None,
    status: str | None = None,
):
    get_case_or_404(db, case_id)
    query = db.query(Evidence).filter(Evidence.case_id == case_id)
    if search:
        needle = f"%{search.strip()}%"
        query = query.filter(or_(Evidence.original_filename.ilike(needle), Evidence.sha256.ilike(needle)))
    if status:
        query = query.filter(Evidence.status == status.upper())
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
                }
                for item in chunks
            ],
        }
    }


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
def download_evidence(case_id: str, evidence_id: str, db: Session = Depends(get_db)):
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
    return FileResponse(path, filename=evidence.original_filename, media_type="application/octet-stream")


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
    job = ProcessingJob(case_id=case_id, evidence_id=evidence.id, status="QUEUED", attempts=0)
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
            }
            for item in rows
        ],
        "meta": {"page": page, "page_size": page_size, "total": total},
    }

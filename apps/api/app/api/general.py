from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import CanonicalEntity, Case, Event, Evidence, Finding, ProcessingJob, Relationship
from app.security import require_user

router = APIRouter(tags=["dashboard"])


@router.get("/health/live", tags=["health"], summary="Liveness probe")
def live():
    return {"data": {"status": "live"}}


@router.get("/health/ready", tags=["health"], summary="Readiness probe with database connectivity check")
def ready(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "DATABASE_UNAVAILABLE",
                "message": "Database connectivity check failed.",
                "details": {"components": {"api": "ready", "database": "unavailable"}},
            },
        ) from exc
    return {"data": {"status": "ready", "components": {"api": "ready", "database": "ready"}}}


@router.get("/dashboard", dependencies=[Depends(require_user)])
def dashboard(db: Session = Depends(get_db)):
    active = db.query(Case).filter(Case.status != "CLOSED").count()
    evidence_count = db.query(Evidence).count()
    processed = db.query(Evidence).filter(Evidence.status.in_(["PROCESSED", "PARTIAL"])).count()
    entities = db.query(CanonicalEntity).count()
    open_high_findings = (
        db.query(Finding).filter(Finding.severity.in_(["HIGH", "CRITICAL"]), Finding.status != "DISMISSED").count()
    )
    cases = db.query(Case).order_by(Case.updated_at.desc(), Case.id.asc()).limit(6).all()
    recent_cases = []
    for case in cases:
        recent_cases.append(
            {
                "id": case.id,
                "case_number": case.case_number,
                "title": case.title,
                "incident_type": case.incident_type,
                "status": case.status,
                "priority": case.priority,
                "updated_at": case.updated_at,
                "evidence_count": db.query(Evidence).filter(Evidence.case_id == case.id).count(),
                "entity_count": db.query(CanonicalEntity).filter(CanonicalEntity.case_id == case.id).count(),
                "finding_count": db.query(Finding).filter(Finding.case_id == case.id, Finding.status != "DISMISSED").count(),
            }
        )
    jobs = (
        db.query(ProcessingJob, Evidence)
        .join(Evidence, ProcessingJob.evidence_id == Evidence.id)
        .order_by(ProcessingJob.completed_at.desc().nullslast(), ProcessingJob.id.asc())
        .limit(8)
        .all()
    )
    recent_activity = [
        {
            "job_id": job.id,
            "evidence_id": evidence.id,
            "filename": evidence.original_filename,
            "case_id": job.case_id,
            "status": job.status,
            "completed_at": job.completed_at,
            "started_at": job.started_at,
            "error_message": job.error_message,
        }
        for job, evidence in jobs
    ]
    return {
        "data": {
            "active_cases": active,
            "total_evidence": evidence_count,
            "processed_evidence": processed,
            "entities_extracted": entities,
            "open_high_severity_findings": open_high_findings,
            "total_relationships": db.query(Relationship).count(),
            "timeline_events": db.query(Event).count(),
            "recent_cases": recent_cases,
            "recent_activity": recent_activity,
        }
    }

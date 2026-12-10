from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import CanonicalEntity, Case, Event, Evidence, EvidenceSchema, Finding, InvestigationEvent, Relationship
from app.schemas import CaseCreate, CaseUpdate
from app.security import require_investigator, require_user

router = APIRouter(prefix="/cases", tags=["cases"], dependencies=[Depends(require_user)])


def _counts(db: Session, case_id: str) -> dict:
    return {
        "evidence_count": db.query(Evidence).filter(Evidence.case_id == case_id).count(),
        "processed_evidence_count": db.query(Evidence)
        .filter(Evidence.case_id == case_id, Evidence.status.in_(["PROCESSED", "PARTIAL"]))
        .count(),
        "entity_count": db.query(CanonicalEntity).filter(CanonicalEntity.case_id == case_id).count(),
        "relationship_count": db.query(Relationship).filter(Relationship.case_id == case_id).count(),
        "event_count": db.query(Event).filter(Event.case_id == case_id).count(),
        "investigation_event_count": db.query(InvestigationEvent).filter(InvestigationEvent.case_id == case_id).count(),
        "schema_count": db.query(EvidenceSchema).filter(EvidenceSchema.case_id == case_id).count(),
        "finding_count": db.query(Finding).filter(Finding.case_id == case_id, Finding.status != "DISMISSED").count(),
    }


def _serialize_case(db: Session, item: Case) -> dict:
    value = {column.name: getattr(item, column.name) for column in Case.__table__.columns}
    value.update(_counts(db, item.id))
    return value


def get_case_or_404(db: Session, case_id: str) -> Case:
    item = db.get(Case, case_id)
    if not item:
        raise HTTPException(status_code=404, detail={"code": "CASE_NOT_FOUND", "message": "This investigation was not found."})
    return item


@router.get("")
def list_cases(
    db: Session = Depends(get_db),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    search: str | None = None,
    status: str | None = None,
    priority: str | None = None,
):
    query = db.query(Case)
    if search:
        needle = f"%{search.strip()}%"
        query = query.filter(or_(Case.title.ilike(needle), Case.case_number.ilike(needle), Case.incident_type.ilike(needle)))
    if status:
        query = query.filter(Case.status == status.upper())
    if priority:
        query = query.filter(Case.priority == priority.upper())
    total = query.count()
    rows = query.order_by(Case.updated_at.desc(), Case.id.asc()).offset((page - 1) * page_size).limit(page_size).all()
    return {"data": [_serialize_case(db, item) for item in rows], "meta": {"page": page, "page_size": page_size, "total": total}}


@router.post("", status_code=201, dependencies=[Depends(require_investigator)])
def create_case(body: CaseCreate, db: Session = Depends(get_db), user: dict = Depends(require_investigator)):
    year = datetime.now(timezone.utc).year
    latest = db.query(Case.case_number).filter(Case.case_number.like(f"CT-{year}-%")).order_by(Case.case_number.desc()).first()
    sequence = int(latest[0].rsplit("-", 1)[-1]) + 1 if latest else 1
    item = Case(
        case_number=f"CT-{year}-{sequence:04d}",
        title=body.title.strip(),
        description=body.description.strip(),
        incident_type=body.incident_type.strip(),
        priority=body.priority,
        occurred_at=body.occurred_at,
        investigator=user.get("sub", body.investigator),
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return {"data": _serialize_case(db, item)}


@router.get("/{case_id}")
def get_case(case_id: str, db: Session = Depends(get_db)):
    item = get_case_or_404(db, case_id)
    return {"data": _serialize_case(db, item)}


@router.patch("/{case_id}", dependencies=[Depends(require_investigator)])
def update_case(case_id: str, body: CaseUpdate, db: Session = Depends(get_db)):
    item = get_case_or_404(db, case_id)
    for key, value in body.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(item, key, value.strip() if isinstance(value, str) else value)
    item.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(item)
    return {"data": _serialize_case(db, item)}


@router.get("/{case_id}/summary")
def case_summary(case_id: str, db: Session = Depends(get_db)):
    item = get_case_or_404(db, case_id)
    counts = _counts(db, case_id)
    evidence = db.query(Evidence).filter(Evidence.case_id == case_id).order_by(Evidence.uploaded_at.desc()).limit(5).all()
    findings = (
        db.query(Finding)
        .filter(Finding.case_id == case_id, Finding.status != "DISMISSED")
        .order_by(Finding.created_at.desc())
        .limit(5)
        .all()
    )
    events = db.query(Event).filter(Event.case_id == case_id).order_by(Event.event_time.desc()).limit(8).all()
    return {
        "data": {
            "case": _serialize_case(db, item),
            "counts": counts,
            "recent_evidence": [
                {"id": e.id, "original_filename": e.original_filename, "status": e.status, "uploaded_at": e.uploaded_at}
                for e in evidence
            ],
            "recent_findings": [
                {"id": f.id, "title": f.title, "severity": f.severity, "status": f.status, "rule_id": f.rule_id} for f in findings
            ],
            "recent_events": [
                {"id": e.id, "title": e.title, "event_time": e.event_time, "source_reference": e.source_reference}
                for e in sorted(events, key=lambda row: row.event_time)
            ],
        }
    }


@router.get("/{case_id}/dashboard")
def dashboard(case_id: str, db: Session = Depends(get_db)):
    case = get_case_or_404(db, case_id)
    return {"data": {"case": _serialize_case(db, case), "counts": _counts(db, case_id)}}

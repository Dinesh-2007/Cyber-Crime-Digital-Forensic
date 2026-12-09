from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.cases import get_case_or_404
from app.api.entities import _pointer
from app.db import get_db
from app.models import AuditEvent, CanonicalEntity, Evidence, EvidenceChunk, Finding, FindingSupport
from app.schemas import FindingReview
from app.security import require_investigator, require_user

router = APIRouter(prefix="/cases/{case_id}", tags=["findings"], dependencies=[Depends(require_user)])


def serialize_finding(db: Session, finding: Finding) -> dict:
    supports = db.query(FindingSupport).filter(FindingSupport.finding_id == finding.id).all()
    evidence_map = (
        {
            item.id: item
            for item in db.query(Evidence).filter(Evidence.id.in_({support.evidence_id for support in supports})).all()
        }
        if supports
        else {}
    )
    chunks = (
        {
            item.id: item
            for item in db.query(EvidenceChunk)
            .filter(EvidenceChunk.id.in_({support.chunk_id for support in supports if support.chunk_id}))
            .all()
        }
        if supports
        else {}
    )
    entities: dict[str, dict] = {}
    for support in supports:
        if support.entity_id:
            entity = db.get(CanonicalEntity, support.entity_id)
            if entity:
                entities[entity.id] = {
                    "id": entity.id,
                    "entity_type": entity.entity_type,
                    "canonical_value": entity.canonical_value,
                }
    return {
        "id": finding.id,
        "case_id": finding.case_id,
        "finding_type": finding.finding_type,
        "severity": finding.severity,
        "title": finding.title,
        "explanation": finding.explanation,
        "status": finding.status,
        "rule_id": finding.rule_id,
        "score": finding.score,
        "created_at": finding.created_at,
        "entities": list(entities.values()),
        "supports": [
            {
                "id": support.id,
                "evidence_id": support.evidence_id,
                "filename": evidence_map[support.evidence_id].original_filename if support.evidence_id in evidence_map else "",
                "chunk_id": support.chunk_id,
                "source_reference": _pointer(chunks[support.chunk_id]) if support.chunk_id in chunks else "source unavailable",
                "entity_id": support.entity_id,
                "reason": support.reason,
            }
            for support in supports
        ],
    }


@router.get("/findings")
def list_findings(
    case_id: str,
    db: Session = Depends(get_db),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    severity: str | None = None,
    status: str | None = None,
):
    get_case_or_404(db, case_id)
    query = db.query(Finding).filter(Finding.case_id == case_id)
    if severity:
        query = query.filter(Finding.severity == severity.upper())
    if status:
        query = query.filter(Finding.status == status.upper())
    total = query.count()
    rows = query.order_by(Finding.created_at.desc(), Finding.id.asc()).offset((page - 1) * page_size).limit(page_size).all()
    return {
        "data": [serialize_finding(db, item) for item in rows],
        "meta": {"page": page, "page_size": page_size, "total": total},
    }


@router.get("/findings/{finding_id}")
def get_finding(case_id: str, finding_id: str, db: Session = Depends(get_db)):
    get_case_or_404(db, case_id)
    item = db.query(Finding).filter(Finding.case_id == case_id, Finding.id == finding_id).first()
    if not item:
        raise HTTPException(status_code=404, detail={"code": "FINDING_NOT_FOUND", "message": "This finding was not found."})
    return {"data": serialize_finding(db, item)}


@router.patch("/findings/{finding_id}", dependencies=[Depends(require_investigator)])
def review_finding(
    case_id: str, finding_id: str, body: FindingReview, db: Session = Depends(get_db), user: dict = Depends(require_investigator)
):
    get_case_or_404(db, case_id)
    item = db.query(Finding).filter(Finding.case_id == case_id, Finding.id == finding_id).first()
    if not item:
        raise HTTPException(status_code=404, detail={"code": "FINDING_NOT_FOUND", "message": "This finding was not found."})
    previous = item.status
    item.status = body.status
    db.add(
        AuditEvent(
            case_id=case_id,
            actor_id=user.get("sub"),
            action="FINDING_REVIEWED",
            details={"finding_id": item.id, "previous_status": previous, "status": item.status},
        )
    )
    db.commit()
    db.refresh(item)
    return {"data": serialize_finding(db, item)}

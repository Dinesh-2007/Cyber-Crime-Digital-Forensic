from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.cases import get_case_or_404
from app.api.entities import _pointer
from app.db import get_db
from app.models import CanonicalEntity, EntityOccurrence, Event, Evidence, EvidenceChunk
from app.security import require_user

router = APIRouter(prefix="/cases/{case_id}", tags=["timeline"], dependencies=[Depends(require_user)])


def _to_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


@router.get("/events")
def list_events(
    case_id: str,
    db: Session = Depends(get_db),
    page: int = Query(1, ge=1),
    page_size: int = Query(100, ge=1, le=250),
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    evidence_id: str | None = None,
    search: str | None = None,
    event_type: str | None = None,
):
    get_case_or_404(db, case_id)
    query = db.query(Event).filter(Event.case_id == case_id)
    if date_from:
        query = query.filter(Event.event_time >= _to_utc(date_from))
    if date_to:
        query = query.filter(Event.event_time <= _to_utc(date_to))
    if evidence_id:
        query = query.filter(Event.evidence_id == evidence_id)
    if event_type:
        query = query.filter(Event.event_type == event_type)
    if search:
        query = query.filter(Event.description.ilike(f"%{search.strip()}%"))
    total = query.count()
    rows = query.order_by(Event.event_time.asc(), Event.id.asc()).offset((page - 1) * page_size).limit(page_size).all()
    evidence_by_id = {item.id: item for item in db.query(Evidence).filter(Evidence.case_id == case_id).all()}
    chunk_ids = {item.chunk_id for item in rows if item.chunk_id}
    chunks = (
        {item.id: item for item in db.query(EvidenceChunk).filter(EvidenceChunk.id.in_(chunk_ids)).all()} if chunk_ids else {}
    )
    data: list[dict] = []
    for event in rows:
        chunk = chunks.get(event.chunk_id)
        occurrences = (
            db.query(EntityOccurrence).filter(EntityOccurrence.chunk_id == event.chunk_id).all() if event.chunk_id else []
        )
        entities = []
        for occurrence in occurrences:
            entity = db.get(CanonicalEntity, occurrence.entity_id)
            if entity:
                entities.append({"id": entity.id, "entity_type": entity.entity_type, "canonical_value": entity.canonical_value})
        evidence = evidence_by_id.get(event.evidence_id)
        data.append(
            {
                "id": event.id,
                "event_type": event.event_type,
                "title": event.title,
                "description": event.description,
                "event_time": event.event_time,
                "timestamp_source": event.timestamp_source,
                "timestamp_precision": event.timestamp_precision,
                "confidence": event.confidence,
                "evidence_id": event.evidence_id,
                "evidence_filename": evidence.original_filename if evidence else "",
                "chunk_id": event.chunk_id,
                "source_reference": _pointer(chunk) if chunk else event.source_reference,
                "entities": entities,
            }
        )
    return {"data": data, "meta": {"page": page, "page_size": page_size, "total": total}}

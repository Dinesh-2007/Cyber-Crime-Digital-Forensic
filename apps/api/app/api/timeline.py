from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import Text, cast, or_
from sqlalchemy.orm import Session

from app.api.cases import get_case_or_404
from app.api.entities import _pointer
from app.db import get_db
from app.models import (
    CanonicalEntity,
    EntityOccurrence,
    Event,
    EventParticipant,
    Evidence,
    EvidenceChunk,
    InvestigationEvent,
)
from app.security import require_user

router = APIRouter(prefix="/cases/{case_id}", tags=["timeline"], dependencies=[Depends(require_user)])


def _to_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _serialize_participant(row: EventParticipant) -> dict[str, Any]:
    return {
        "id": row.id,
        "entity_id": row.entity_id,
        "role": row.role,
        "participant_label": row.participant_label,
        "entity_type": row.entity_type,
        "source_field": row.source_field,
        "confidence": row.confidence,
        "attributes": row.attributes or {},
    }


def _serialize_investigation_event(
    event: InvestigationEvent,
    *,
    evidence: Evidence | None,
    chunk: EvidenceChunk | None,
    participants: list[EventParticipant],
) -> dict[str, Any]:
    serialized_participants = [_serialize_participant(p) for p in participants]
    source_ref = _pointer(chunk) if chunk else event.source_reference
    return {
        "id": event.id,
        "case_id": event.case_id,
        "evidence_id": event.evidence_id,
        "evidence_filename": evidence.original_filename if evidence else "",
        "chunk_id": event.chunk_id,
        "legacy_event_id": event.legacy_event_id,
        "event_fingerprint": event.event_fingerprint,
        "event_type": event.event_type,
        "event_category": event.event_category,
        "title": event.title,
        "description": event.description,
        "status": event.status,
        "amount": event.amount,
        "currency": event.currency,
        "message_content": event.message_content,
        "actor_entity_id": event.actor_entity_id,
        "actor_label": event.actor_label,
        "target_entity_id": event.target_entity_id,
        "target_label": event.target_label,
        "start_timestamp": event.start_timestamp,
        "end_timestamp": event.end_timestamp,
        "duration_seconds": event.duration_seconds,
        "original_timezone": event.original_timezone,
        "timestamp_raw": event.timestamp_raw,
        "timestamp_precision": event.timestamp_precision,
        "location_entity_id": event.location_entity_id,
        "location_label": event.location_label,
        "latitude": event.latitude,
        "longitude": event.longitude,
        "communication_channel": event.communication_channel,
        "protocol": event.protocol,
        "classification": event.classification,
        "verification_status": event.verification_status,
        "confidence": event.confidence,
        "source_reference": source_ref,
        "evidence_references": event.evidence_references or [],
        "attributes": event.attributes or {},
        "unknown_fields": event.unknown_fields or {},
        "participants": serialized_participants,
        "who": {
            "actor_entity_id": event.actor_entity_id,
            "actor_label": event.actor_label,
            "target_entity_id": event.target_entity_id,
            "target_label": event.target_label,
            "participants": serialized_participants,
        },
        "when": {
            "start_timestamp": event.start_timestamp,
            "end_timestamp": event.end_timestamp,
            "duration_seconds": event.duration_seconds,
            "original_timezone": event.original_timezone,
            "timestamp_raw": event.timestamp_raw,
            "timestamp_precision": event.timestamp_precision,
        },
        "where": {
            "location_entity_id": event.location_entity_id,
            "location_label": event.location_label,
            "latitude": event.latitude,
            "longitude": event.longitude,
        },
        "what": {
            "event_type": event.event_type,
            "event_category": event.event_category,
            "title": event.title,
            "description": event.description,
            "status": event.status,
            "amount": event.amount,
            "currency": event.currency,
            "message_content": event.message_content,
            "attributes": event.attributes or {},
            "unknown_fields": event.unknown_fields or {},
        },
        "how": {
            "communication_channel": event.communication_channel,
            "protocol": event.protocol,
        },
        "created_at": event.created_at,
        "updated_at": event.updated_at,
    }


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


@router.get("/investigation-events")
def list_investigation_events(
    case_id: str,
    db: Session = Depends(get_db),
    page: int = Query(1, ge=1),
    page_size: int = Query(100, ge=1, le=250),
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    evidence_id: str | None = None,
    event_type: str | None = None,
    event_category: str | None = None,
    classification: str | None = None,
    verification_status: str | None = None,
    entity_id: str | None = None,
    include_unknown_timestamps: bool = True,
    search: str | None = None,
):
    get_case_or_404(db, case_id)
    query = db.query(InvestigationEvent).filter(InvestigationEvent.case_id == case_id)
    if date_from:
        query = query.filter(InvestigationEvent.start_timestamp >= _to_utc(date_from))
    if date_to:
        query = query.filter(InvestigationEvent.start_timestamp <= _to_utc(date_to))
    if not include_unknown_timestamps:
        query = query.filter(InvestigationEvent.start_timestamp.isnot(None))
    if evidence_id:
        query = query.filter(InvestigationEvent.evidence_id == evidence_id)
    if event_type:
        query = query.filter(InvestigationEvent.event_type == event_type.strip().upper())
    if event_category:
        query = query.filter(InvestigationEvent.event_category == event_category.strip().upper())
    if classification and classification.upper() != "ALL":
        query = query.filter(InvestigationEvent.classification == classification.strip().upper())
    if verification_status and verification_status.upper() != "ALL":
        query = query.filter(InvestigationEvent.verification_status == verification_status.strip().upper())
    if entity_id:
        participant_event_ids = (
            db.query(EventParticipant.event_id).filter(EventParticipant.entity_id == entity_id).subquery()
        )
        query = query.filter(
            or_(
                InvestigationEvent.actor_entity_id == entity_id,
                InvestigationEvent.target_entity_id == entity_id,
                InvestigationEvent.location_entity_id == entity_id,
                InvestigationEvent.id.in_(participant_event_ids),
            )
        )
    if search:
        needle = f"%{search.strip()}%"
        query = query.filter(
            or_(
                InvestigationEvent.title.ilike(needle),
                InvestigationEvent.description.ilike(needle),
                InvestigationEvent.message_content.ilike(needle),
                InvestigationEvent.actor_label.ilike(needle),
                InvestigationEvent.target_label.ilike(needle),
                InvestigationEvent.communication_channel.ilike(needle),
                InvestigationEvent.location_label.ilike(needle),
                cast(InvestigationEvent.unknown_fields, Text).ilike(needle),
                cast(InvestigationEvent.attributes, Text).ilike(needle),
            )
        )

    total = query.count()
    rows = (
        query.order_by(
            InvestigationEvent.start_timestamp.asc().nullslast(),
            InvestigationEvent.created_at.asc(),
            InvestigationEvent.id.asc(),
        )
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    evidence_by_id = {item.id: item for item in db.query(Evidence).filter(Evidence.case_id == case_id).all()}
    chunk_ids = {item.chunk_id for item in rows if item.chunk_id}
    chunks = (
        {item.id: item for item in db.query(EvidenceChunk).filter(EvidenceChunk.id.in_(chunk_ids)).all()} if chunk_ids else {}
    )
    row_ids = [item.id for item in rows]
    participants_by_event: dict[str, list[EventParticipant]] = {}
    if row_ids:
        for part in db.query(EventParticipant).filter(EventParticipant.event_id.in_(row_ids)).all():
            participants_by_event.setdefault(part.event_id, []).append(part)

    data = [
        _serialize_investigation_event(
            event,
            evidence=evidence_by_id.get(event.evidence_id),
            chunk=chunks.get(event.chunk_id) if event.chunk_id else None,
            participants=participants_by_event.get(event.id, []),
        )
        for event in rows
    ]
    return {"data": data, "meta": {"page": page, "page_size": page_size, "total": total}}


@router.get("/investigation-events/{event_id}")
def get_investigation_event(case_id: str, event_id: str, db: Session = Depends(get_db)):
    get_case_or_404(db, case_id)
    event = (
        db.query(InvestigationEvent)
        .filter(InvestigationEvent.case_id == case_id, InvestigationEvent.id == event_id)
        .first()
    )
    if not event:
        raise HTTPException(
            status_code=404, detail={"code": "EVENT_NOT_FOUND", "message": "This investigation event was not found."}
        )
    evidence = db.get(Evidence, event.evidence_id)
    chunk = db.get(EvidenceChunk, event.chunk_id) if event.chunk_id else None
    participants = db.query(EventParticipant).filter(EventParticipant.event_id == event.id).all()
    return {
        "data": _serialize_investigation_event(
            event,
            evidence=evidence,
            chunk=chunk,
            participants=participants,
        )
    }

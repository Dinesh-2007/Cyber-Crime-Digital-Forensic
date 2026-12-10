from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import Text, cast, or_
from sqlalchemy.orm import Session

from app.api.cases import get_case_or_404
from app.api.entities import _pointer
from app.db import get_db
from app.models import (
    CanonicalEntity,
    Case,
    EntityAttribute,
    EntityOccurrence,
    Evidence,
    EvidenceChunk,
    IdentityAlias,
    InvestigationEvent,
)
from app.security import require_user

router = APIRouter(prefix="/cases/{case_id}", tags=["search"], dependencies=[Depends(require_user)])
global_router = APIRouter(tags=["search"], dependencies=[Depends(require_user)])


def _matching_unknown_fields(
    needle_lower: str,
    raw_record: dict[str, Any] | None,
    unknown_fields: dict[str, Any] | None,
    attrs: list[EntityAttribute],
) -> dict[str, Any]:
    matched: dict[str, Any] = {}
    if unknown_fields:
        for k, v in unknown_fields.items():
            if needle_lower in str(k).lower() or (v is not None and needle_lower in str(v).lower()):
                matched[str(k)] = v
    if raw_record:
        for k, v in raw_record.items():
            if str(k) not in matched and (
                needle_lower in str(k).lower() or (v is not None and needle_lower in str(v).lower())
            ):
                matched[str(k)] = v
    for attr in attrs:
        if needle_lower in attr.attribute_name.lower() or (
            attr.attribute_value and needle_lower in attr.attribute_value.lower()
        ):
            matched.setdefault(attr.attribute_name, attr.attribute_value)
    return matched


def _execute_search(
    db: Session,
    query_text: str,
    case_id: str | None = None,
    entity_type: str | None = None,
    evidence_type: str | None = None,
    include_unknown: bool = True,
    page: int = 1,
    page_size: int = 25,
    include_cases: bool = False,
) -> dict:
    needle = query_text.strip()
    needle_lower = needle.lower()
    if case_id:
        get_case_or_404(db, case_id)

    chunks_query = db.query(EvidenceChunk, Evidence).join(Evidence, EvidenceChunk.evidence_id == Evidence.id)
    if case_id:
        chunks_query = chunks_query.filter(Evidence.case_id == case_id)
    if evidence_type:
        extension = evidence_type.lower()
        chunks_query = chunks_query.filter(
            Evidence.file_extension == (extension if extension.startswith(".") else f".{extension}")
        )

    text_filter = EvidenceChunk.text.ilike(f"%{needle}%")
    if include_unknown:
        chunk_filter = or_(text_filter, cast(EvidenceChunk.raw_record, Text).ilike(f"%{needle}%"))
    else:
        chunk_filter = text_filter

    matched_chunk_ids = {row.id for row, _ in chunks_query.filter(chunk_filter).all()}

    entity_query = db.query(CanonicalEntity).filter(
        or_(CanonicalEntity.canonical_value.ilike(f"%{needle}%"), CanonicalEntity.display_value.ilike(f"%{needle}%"))
    )
    if case_id:
        entity_query = entity_query.filter(CanonicalEntity.case_id == case_id)
    if entity_type and entity_type.upper() != "ALL":
        entity_query = entity_query.filter(CanonicalEntity.entity_type == entity_type.upper())
    matching_entities = entity_query.all()
    entity_ids = {item.id for item in matching_entities}

    # Include IdentityAlias matches pointing to canonical entities
    alias_query = db.query(IdentityAlias).filter(
        or_(IdentityAlias.alias_value.ilike(f"%{needle}%"), IdentityAlias.canonical_alias_value.ilike(f"%{needle}%"))
    )
    if case_id:
        alias_query = alias_query.filter(IdentityAlias.case_id == case_id)
    for alias in alias_query.all():
        entity_ids.add(alias.primary_entity_id)
        if alias.alias_entity_id:
            entity_ids.add(alias.alias_entity_id)

    if entity_ids:
        matched_chunk_ids.update(
            row[0] for row in db.query(EntityOccurrence.chunk_id).filter(EntityOccurrence.entity_id.in_(entity_ids)).all()
        )

    if include_unknown:
        attr_query = db.query(EntityAttribute).filter(
            or_(
                EntityAttribute.attribute_name.ilike(f"%{needle}%"),
                EntityAttribute.attribute_value.ilike(f"%{needle}%"),
                EntityAttribute.source_field_path.ilike(f"%{needle}%"),
            )
        )
        if case_id:
            attr_query = attr_query.filter(EntityAttribute.case_id == case_id)
        for attr in attr_query.all():
            if attr.chunk_id:
                matched_chunk_ids.add(attr.chunk_id)

        inv_event_query = db.query(InvestigationEvent).filter(
            or_(
                cast(InvestigationEvent.unknown_fields, Text).ilike(f"%{needle}%"),
                cast(InvestigationEvent.attributes, Text).ilike(f"%{needle}%"),
                InvestigationEvent.message_content.ilike(f"%{needle}%"),
                InvestigationEvent.actor_label.ilike(f"%{needle}%"),
                InvestigationEvent.target_label.ilike(f"%{needle}%"),
            )
        )
        if case_id:
            inv_event_query = inv_event_query.filter(InvestigationEvent.case_id == case_id)
        for inv_ev in inv_event_query.all():
            if inv_ev.chunk_id:
                matched_chunk_ids.add(inv_ev.chunk_id)

    rows = chunks_query.filter(EvidenceChunk.id.in_(matched_chunk_ids)).all() if matched_chunk_ids else []
    rows.sort(key=lambda pair: (pair[1].uploaded_at, pair[0].sequence_number), reverse=True)
    total = len(rows)
    sliced = rows[(page - 1) * page_size : page * page_size]

    case_ids = {evidence.case_id for _, evidence in sliced}
    cases_by_id = {item.id: item for item in db.query(Case).filter(Case.id.in_(case_ids)).all()} if case_ids else {}
    entity_by_id = {item.id: item for item in matching_entities}
    sliced_chunk_ids = [chunk.id for chunk, _ in sliced]

    attrs_by_chunk: dict[str, list[EntityAttribute]] = {}
    unknown_by_chunk: dict[str, dict[str, Any]] = {}
    if sliced_chunk_ids:
        for attr in db.query(EntityAttribute).filter(EntityAttribute.chunk_id.in_(sliced_chunk_ids)).all():
            if attr.chunk_id:
                attrs_by_chunk.setdefault(attr.chunk_id, []).append(attr)
        for inv_ev in db.query(InvestigationEvent).filter(InvestigationEvent.chunk_id.in_(sliced_chunk_ids)).all():
            if inv_ev.chunk_id and inv_ev.unknown_fields:
                unknown_by_chunk[inv_ev.chunk_id] = dict(inv_ev.unknown_fields)

    results = []
    for chunk, evidence in sliced:
        occurrences = db.query(EntityOccurrence).filter(EntityOccurrence.chunk_id == chunk.id).all()
        associated = []
        for occurrence in occurrences:
            entity = db.get(CanonicalEntity, occurrence.entity_id)
            if entity:
                associated.append({"id": entity.id, "entity_type": entity.entity_type, "canonical_value": entity.canonical_value})
        matching_values = [
            item.canonical_value for item in entity_by_id.values() if item.id in {occ.entity_id for occ in occurrences}
        ]
        case = cases_by_id.get(evidence.case_id)
        matched_unknown = _matching_unknown_fields(
            needle_lower,
            chunk.raw_record if isinstance(chunk.raw_record, dict) else None,
            unknown_by_chunk.get(chunk.id),
            attrs_by_chunk.get(chunk.id, []),
        )
        results.append(
            {
                "case_id": evidence.case_id,
                "case_number": case.case_number if case else "",
                "case_title": case.title if case else "",
                "evidence_id": evidence.id,
                "evidence_filename": evidence.original_filename,
                "file_extension": evidence.file_extension,
                "chunk_id": chunk.id,
                "source_reference": _pointer(chunk),
                "text": chunk.text,
                "raw_record": chunk.raw_record,
                "matched_unknown_fields": matched_unknown,
                "matched_values": matching_values,
                "entities": associated,
                "uploaded_at": evidence.uploaded_at,
            }
        )

    meta: dict = {"page": page, "page_size": page_size, "total": total, "query": needle}
    if include_cases:
        case_query = db.query(Case).filter(
            or_(
                Case.title.ilike(f"%{needle}%"),
                Case.case_number.ilike(f"%{needle}%"),
                Case.incident_type.ilike(f"%{needle}%"),
            )
        )
        if case_id:
            case_query = case_query.filter(Case.id == case_id)
        matched_cases = case_query.order_by(Case.updated_at.desc(), Case.id.asc()).limit(10).all()
        meta["matching_cases"] = [
            {
                "id": item.id,
                "case_number": item.case_number,
                "title": item.title,
                "status": item.status,
                "priority": item.priority,
                "incident_type": item.incident_type,
            }
            for item in matched_cases
        ]
    return {"data": results, "meta": meta}


@router.get("/search")
def search_case(
    case_id: str,
    query: str = Query(min_length=1, max_length=300),
    entity_type: str | None = None,
    evidence_type: str | None = None,
    include_unknown: bool = True,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    db: Session = Depends(get_db),
):
    return _execute_search(
        db=db,
        query_text=query,
        case_id=case_id,
        entity_type=entity_type,
        evidence_type=evidence_type,
        include_unknown=include_unknown,
        page=page,
        page_size=page_size,
    )


@global_router.get("/search")
def global_search(
    query: str = Query(min_length=1, max_length=300),
    case_id: str | None = None,
    entity_type: str | None = None,
    evidence_type: str | None = None,
    include_unknown: bool = True,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    db: Session = Depends(get_db),
):
    return _execute_search(
        db=db,
        query_text=query,
        case_id=case_id,
        entity_type=entity_type,
        evidence_type=evidence_type,
        include_unknown=include_unknown,
        page=page,
        page_size=page_size,
        include_cases=True,
    )

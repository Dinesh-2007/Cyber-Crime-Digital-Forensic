import re
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.api.cases import get_case_or_404
from app.db import get_db
from app.models import (
    AuditEvent,
    CanonicalEntity,
    EntityAttribute,
    EntityOccurrence,
    EntityType,
    EventParticipant,
    Evidence,
    EvidenceChunk,
    IdentityAlias,
    InvestigationEvent,
    Relationship,
    RelationshipSupport,
)
from app.schemas import EntityTypeCreate, IdentityAliasCreate, IdentityAliasVerify
from app.security import require_investigator, require_user
from app.services.entity_filtering import (
    EntityFilterParams,
    compute_entity_facets,
    query_extracted_parameters,
)
from app.services.entity_registry import (
    ENTITY_CATEGORIES,
    create_identity_alias,
    get_entity_category,
    list_entity_types,
    list_identity_aliases,
    normalize_category_label,
    normalize_entity_type_name,
    register_custom_entity_type,
    verify_identity_alias,
)
from app.services.risk_scoring import score_entity

router = APIRouter(prefix="/cases/{case_id}", tags=["entities"], dependencies=[Depends(require_user)])
global_router = APIRouter(tags=["entity types"], dependencies=[Depends(require_user)])


def _pointer(chunk: EvidenceChunk) -> str:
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


def _serialize_entity_type(row: EntityType) -> dict[str, Any]:
    return {
        "id": row.id,
        "code": row.code,
        "display_name": row.display_name,
        "category": row.category,
        "description": row.description,
        "is_builtin": row.is_builtin,
        "is_active": row.is_active,
        "case_id": row.case_id,
        "normalizer_key": row.normalizer_key,
        "default_canonical_field": row.default_canonical_field,
        "validation_pattern": row.validation_pattern,
        "created_by": row.created_by,
        "created_at": row.created_at,
    }


def _serialize_attribute(attr: EntityAttribute) -> dict[str, Any]:
    return {
        "id": attr.id,
        "entity_id": attr.entity_id,
        "evidence_id": attr.evidence_id,
        "chunk_id": attr.chunk_id,
        "attribute_name": attr.attribute_name,
        "attribute_value": attr.attribute_value,
        "value_json": attr.value_json,
        "value_type": attr.value_type,
        "source_field_path": attr.source_field_path,
        "is_unknown_field": attr.is_unknown_field,
        "confidence": attr.confidence,
        "observed_at": attr.observed_at,
        "created_at": attr.created_at,
    }


def _serialize_alias(alias: IdentityAlias, entity_map: dict[str, CanonicalEntity] | None = None) -> dict[str, Any]:
    primary = entity_map.get(alias.primary_entity_id) if entity_map else None
    target = entity_map.get(alias.alias_entity_id) if (entity_map and alias.alias_entity_id) else None
    return {
        "id": alias.id,
        "case_id": alias.case_id,
        "primary_entity_id": alias.primary_entity_id,
        "primary_entity_type": primary.entity_type if primary else None,
        "primary_entity_value": primary.canonical_value if primary else None,
        "alias_entity_id": alias.alias_entity_id,
        "alias_entity_type": target.entity_type if target else None,
        "alias_entity_value": target.canonical_value if target else None,
        "alias_type": alias.alias_type,
        "alias_value": alias.alias_value,
        "canonical_alias_value": alias.canonical_alias_value,
        "verification_status": alias.verification_status,
        "confidence": alias.confidence,
        "link_basis": alias.link_basis,
        "explanation": alias.explanation,
        "evidence_id": alias.evidence_id,
        "chunk_id": alias.chunk_id,
        "verified_by": alias.verified_by,
        "verified_at": alias.verified_at,
        "created_at": alias.created_at,
    }


def _serialize_entity(db: Session, entity: CanonicalEntity, *, detailed: bool = False) -> dict:
    occurrences = db.query(EntityOccurrence).filter(EntityOccurrence.entity_id == entity.id).all()
    evidence_count = len({item.evidence_id for item in occurrences})
    relation_rows = (
        db.query(Relationship)
        .filter(or_(Relationship.source_entity_id == entity.id, Relationship.target_entity_id == entity.id))
        .all()
    )
    attr_rows = db.query(EntityAttribute).filter(EntityAttribute.entity_id == entity.id).all()
    alias_rows = (
        db.query(IdentityAlias)
        .filter(or_(IdentityAlias.primary_entity_id == entity.id, IdentityAlias.alias_entity_id == entity.id))
        .order_by(IdentityAlias.created_at.desc())
        .all()
    )
    participant_rows = db.query(EventParticipant).filter(EventParticipant.entity_id == entity.id).all()
    event_ids = {p.event_id for p in participant_rows}
    category = entity.category or get_entity_category(entity.entity_type, db=db, case_id=entity.case_id)
    entity_risk_score, entity_risk_level = score_entity(
        db,
        entity,
        relationship_count=len(relation_rows),
        occurrence_count=len(occurrences),
        evidence_count=evidence_count,
    )

    payload: dict[str, Any] = {
        "id": entity.id,
        "case_id": entity.case_id,
        "entity_type": entity.entity_type,
        "category": category,
        "canonical_value": entity.canonical_value,
        "display_value": entity.display_value,
        "normalization_version": entity.normalization_version,
        "confidence": entity.confidence,
        "is_verified": bool(entity.is_verified),
        "risk_score": entity_risk_score,
        "risk_level": entity_risk_level,
        "occurrence_count": len(occurrences),
        "evidence_count": evidence_count,
        "relationship_count": len(relation_rows),
        "attribute_count": len(attr_rows),
        "alias_count": len(alias_rows),
        "event_count": len(event_ids),
        "first_seen_at": entity.first_seen_at,
        "last_seen_at": entity.last_seen_at,
    }
    if detailed:
        payload["metadata"] = entity.metadata_json or {}
        payload["attributes"] = [_serialize_attribute(attr) for attr in attr_rows]

        related_entity_ids = {a.primary_entity_id for a in alias_rows} | {
            a.alias_entity_id for a in alias_rows if a.alias_entity_id
        }
        entity_map = (
            {row.id: row for row in db.query(CanonicalEntity).filter(CanonicalEntity.id.in_(related_entity_ids)).all()}
            if related_entity_ids
            else {}
        )
        payload["aliases"] = [_serialize_alias(a, entity_map) for a in alias_rows]

        events_by_id = (
            {
                row.id: row
                for row in db.query(InvestigationEvent)
                .filter(InvestigationEvent.id.in_(event_ids))
                .order_by(InvestigationEvent.start_timestamp.asc().nullslast())
                .all()
            }
            if event_ids
            else {}
        )
        role_by_event: dict[str, list[dict[str, Any]]] = {}
        for part in participant_rows:
            role_by_event.setdefault(part.event_id, []).append(
                {"role": part.role, "source_field": part.source_field, "confidence": part.confidence}
            )
        payload["events"] = [
            {
                "id": ev.id,
                "event_type": ev.event_type,
                "event_category": ev.event_category,
                "title": ev.title,
                "description": ev.description,
                "start_timestamp": ev.start_timestamp,
                "end_timestamp": ev.end_timestamp,
                "duration_seconds": ev.duration_seconds,
                "original_timezone": ev.original_timezone,
                "location_label": ev.location_label,
                "communication_channel": ev.communication_channel,
                "amount": ev.amount,
                "currency": ev.currency,
                "status": ev.status,
                "classification": ev.classification,
                "verification_status": ev.verification_status,
                "source_reference": ev.source_reference,
                "roles": role_by_event.get(ev.id, []),
            }
            for ev in sorted(events_by_id.values(), key=lambda x: (x.start_timestamp is None, x.start_timestamp or x.created_at))
        ]
        payload["relationships"] = [serialize_relationship(db, rel) for rel in relation_rows]
    return payload


@global_router.get("/entity-types")
def get_entity_types(
    case_id: str | None = None,
    category: str | None = None,
    include_inactive: bool = False,
    db: Session = Depends(get_db),
):
    rows = list_entity_types(db, case_id=case_id, category=category, include_inactive=include_inactive)
    db.commit()
    return {
        "data": [_serialize_entity_type(row) for row in rows],
        "meta": {"total": len(rows), "categories": list(ENTITY_CATEGORIES.values())},
    }


@global_router.post("/entity-types", status_code=201, dependencies=[Depends(require_investigator)])
def create_entity_type(
    body: EntityTypeCreate,
    db: Session = Depends(get_db),
    user: dict = Depends(require_investigator),
):
    normalized_code = normalize_entity_type_name(body.code)
    if not normalized_code or len(normalized_code) < 2:
        raise HTTPException(
            status_code=422, detail={"code": "INVALID_ENTITY_TYPE_CODE", "message": "Provide a valid entity type code."}
        )
    if body.case_id:
        get_case_or_404(db, body.case_id)
    if body.validation_pattern:
        try:
            re.compile(body.validation_pattern)
        except re.error as exc:
            raise HTTPException(
                status_code=422,
                detail={"code": "INVALID_VALIDATION_PATTERN", "message": f"Invalid regex pattern: {exc}"},
            ) from exc

    existing = db.query(EntityType).filter(EntityType.code == normalized_code).first()
    if existing:
        raise HTTPException(
            status_code=409,
            detail={"code": "ENTITY_TYPE_EXISTS", "message": f"Entity type '{normalized_code}' already exists."},
        )

    row = register_custom_entity_type(
        db,
        normalized_code,
        display_name=body.display_name,
        category=body.category,
        description=body.description,
        case_id=body.case_id,
        normalizer_key=body.normalizer_key,
        default_canonical_field=body.default_canonical_field,
        validation_pattern=body.validation_pattern,
        created_by=user.get("sub", "investigator"),
    )
    db.commit()
    db.refresh(row)
    return {"data": _serialize_entity_type(row)}


@router.get("/entity-types")
def get_case_entity_types(
    case_id: str,
    category: str | None = None,
    include_inactive: bool = False,
    db: Session = Depends(get_db),
):
    get_case_or_404(db, case_id)
    return get_entity_types(case_id=case_id, category=category, include_inactive=include_inactive, db=db)


@router.post("/entity-types", status_code=201, dependencies=[Depends(require_investigator)])
def create_case_entity_type(
    case_id: str,
    body: EntityTypeCreate,
    db: Session = Depends(get_db),
    user: dict = Depends(require_investigator),
):
    body_with_case = EntityTypeCreate(
        code=body.code,
        display_name=body.display_name,
        category=body.category,
        description=body.description,
        case_id=case_id,
        normalizer_key=body.normalizer_key,
        default_canonical_field=body.default_canonical_field,
        validation_pattern=body.validation_pattern,
    )
    return create_entity_type(body=body_with_case, db=db, user=user)


@router.get("/entities")
def list_entities(
    case_id: str,
    db: Session = Depends(get_db),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    entity_type: str | None = None,
    category: str | None = None,
    search: str | None = None,
    sort: str = "occurrence_count",
):
    get_case_or_404(db, case_id)
    query = db.query(CanonicalEntity).filter(CanonicalEntity.case_id == case_id)
    if entity_type and entity_type.upper() != "ALL":
        query = query.filter(CanonicalEntity.entity_type == entity_type.upper())
    if category and category.upper() != "ALL":
        cat_label = normalize_category_label(category)
        query = query.filter(CanonicalEntity.category == cat_label)
    if search:
        needle = f"%{search.strip()}%"
        query = query.filter(
            or_(CanonicalEntity.canonical_value.ilike(needle), CanonicalEntity.display_value.ilike(needle))
        )
    total = query.count()
    rows = (
        query.order_by(CanonicalEntity.entity_type.asc(), CanonicalEntity.canonical_value.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    records = [_serialize_entity(db, row) for row in rows]
    if sort == "occurrence_count":
        records.sort(key=lambda item: (-item["occurrence_count"], item["entity_type"], item["canonical_value"]))
    return {"data": records, "meta": {"page": page, "page_size": page_size, "total": total}}


def _parse_csv_list(values: list[str] | None) -> list[str]:
    if not values:
        return []
    out: list[str] = []
    for raw in values:
        for part in raw.split(","):
            cleaned = part.strip()
            if cleaned:
                out.append(cleaned)
    return out


@router.get("/entities/facets")
def get_entity_facets(
    case_id: str,
    record_kind: str = Query("ALL"),
    db: Session = Depends(get_db),
):
    get_case_or_404(db, case_id)
    rk = record_kind.strip().upper()
    if rk not in {"ALL", "ENTITY", "ATTRIBUTE"}:
        raise HTTPException(
            status_code=422,
            detail={"code": "INVALID_RECORD_KIND", "message": "record_kind must be ALL, ENTITY, or ATTRIBUTE."},
        )
    facets = compute_entity_facets(db, case_id, EntityFilterParams(record_kind=rk))
    return {"data": facets}


@router.get("/entities/explorer")
def explore_entities(
    case_id: str,
    categories: list[str] | None = Query(None),
    subcategories: list[str] | None = Query(None),
    record_kind: str = Query("ALL"),
    evidence_ids: list[str] | None = Query(None),
    datasets: list[str] | None = Query(None),
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    validation_statuses: list[str] | None = Query(None),
    mapping_statuses: list[str] | None = Query(None),
    extraction_methods: list[str] | None = Query(None),
    min_occurrences: int | None = Query(None, ge=0),
    max_occurrences: int | None = Query(None, ge=0),
    connectivity: str = Query("ALL"),
    match_mode: str = Query("PARTIAL"),
    search: str | None = None,
    num_min: float | None = None,
    num_max: float | None = None,
    suspicious: str = Query("ALL"),
    sort_by: str = Query("occurrences"),
    sort_dir: str = Query("desc"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    get_case_or_404(db, case_id)
    params = EntityFilterParams(
        categories=_parse_csv_list(categories),
        subcategories=_parse_csv_list(subcategories),
        record_kind=record_kind.strip().upper(),
        evidence_ids=_parse_csv_list(evidence_ids),
        datasets=_parse_csv_list(datasets),
        date_from=date_from,
        date_to=date_to,
        validation_statuses=_parse_csv_list(validation_statuses),
        mapping_statuses=_parse_csv_list(mapping_statuses),
        extraction_methods=_parse_csv_list(extraction_methods),
        min_occurrences=min_occurrences,
        max_occurrences=max_occurrences,
        connectivity=connectivity.strip().upper(),
        match_mode=match_mode.strip().upper(),
        search=search,
        num_min=num_min,
        num_max=num_max,
        suspicious=suspicious.strip().upper(),
        sort_by=sort_by.strip().lower(),
        sort_dir=sort_dir.strip().lower(),
        page=page,
        page_size=page_size,
    )
    result = query_extracted_parameters(db, case_id, params)
    return {
        "data": result["items"],
        "meta": {
            "page": result["page"],
            "page_size": result["page_size"],
            "total": result["total"],
            "total_pages": result["total_pages"],
            "counts": result["counts"],
        },
    }


@router.get("/entities/{entity_id}")
def get_entity(case_id: str, entity_id: str, db: Session = Depends(get_db)):
    get_case_or_404(db, case_id)
    entity = db.query(CanonicalEntity).filter(CanonicalEntity.id == entity_id, CanonicalEntity.case_id == case_id).first()
    if not entity:
        raise HTTPException(status_code=404, detail={"code": "ENTITY_NOT_FOUND", "message": "This entity was not found."})
    return {"data": _serialize_entity(db, entity, detailed=True)}


@router.get("/entities/{entity_id}/occurrences")
def list_occurrences(
    case_id: str,
    entity_id: str,
    db: Session = Depends(get_db),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
):
    get_case_or_404(db, case_id)
    entity = db.query(CanonicalEntity).filter(CanonicalEntity.id == entity_id, CanonicalEntity.case_id == case_id).first()
    if not entity:
        raise HTTPException(status_code=404, detail={"code": "ENTITY_NOT_FOUND", "message": "This entity was not found."})
    query = db.query(EntityOccurrence).filter(EntityOccurrence.entity_id == entity_id)
    total = query.count()
    rows = query.order_by(EntityOccurrence.evidence_id, EntityOccurrence.id).offset((page - 1) * page_size).limit(page_size).all()
    evidence_map = {item.id: item for item in db.query(Evidence).filter(Evidence.case_id == case_id).all()}
    chunk_map = (
        {item.id: item for item in db.query(EvidenceChunk).filter(EvidenceChunk.evidence_id.in_(evidence_map.keys())).all()}
        if evidence_map
        else {}
    )
    return {
        "data": [
            {
                "id": row.id,
                "entity_id": row.entity_id,
                "entity_type": row.entity_type or entity.entity_type,
                "evidence_id": row.evidence_id,
                "evidence_filename": evidence_map[row.evidence_id].original_filename,
                "chunk_id": row.chunk_id,
                "field_name": row.field_name,
                "canonical_field": row.canonical_field,
                "raw_value": row.raw_value,
                "normalized_value": row.normalized_value,
                "extraction_method": row.extraction_method,
                "extraction_rule": row.extraction_rule,
                "confidence": row.confidence,
                "char_start": row.char_start,
                "char_end": row.char_end,
                "source_reference": _pointer(chunk_map[row.chunk_id]) if row.chunk_id in chunk_map else "source unavailable",
                "source_text": chunk_map[row.chunk_id].text if row.chunk_id in chunk_map else "",
                "observed_at": row.observed_at,
            }
            for row in rows
        ],
        "meta": {"page": page, "page_size": page_size, "total": total},
    }


@router.get("/identity-aliases")
def get_identity_aliases(
    case_id: str,
    entity_id: str | None = None,
    verification_status: str | None = None,
    db: Session = Depends(get_db),
):
    get_case_or_404(db, case_id)
    rows = list_identity_aliases(db, case_id=case_id, entity_id=entity_id, verification_status=verification_status)
    entity_ids = {r.primary_entity_id for r in rows} | {r.alias_entity_id for r in rows if r.alias_entity_id}
    entity_map = (
        {row.id: row for row in db.query(CanonicalEntity).filter(CanonicalEntity.id.in_(entity_ids)).all()}
        if entity_ids
        else {}
    )
    return {"data": [_serialize_alias(row, entity_map) for row in rows], "meta": {"total": len(rows)}}


@router.post("/identity-aliases", status_code=201, dependencies=[Depends(require_investigator)])
def create_case_identity_alias(
    case_id: str,
    body: IdentityAliasCreate,
    db: Session = Depends(get_db),
    user: dict = Depends(require_investigator),
):
    get_case_or_404(db, case_id)
    actor_id = user.get("sub", "investigator")
    try:
        alias = create_identity_alias(
            db,
            case_id=case_id,
            primary_entity_id=body.primary_entity_id,
            alias_value=body.alias_value,
            alias_type=body.alias_type,
            alias_entity_id=body.alias_entity_id,
            link_basis=body.link_basis,
            explanation=body.explanation,
            verification_status=body.verification_status,
            confidence=body.confidence,
            evidence_id=body.evidence_id,
            chunk_id=body.chunk_id,
            verified_by=actor_id if body.verification_status == "VERIFIED" else None,
        )
    except ValueError as exc:
        msg = str(exc)
        if "does not exist" in msg:
            raise HTTPException(status_code=404, detail={"code": "ENTITY_NOT_FOUND", "message": msg}) from exc
        raise HTTPException(status_code=422, detail={"code": "UNSAFE_ALIAS_LINK", "message": msg}) from exc

    db.add(
        AuditEvent(
            case_id=case_id,
            evidence_id=body.evidence_id,
            actor_id=actor_id,
            action="IDENTITY_ALIAS_CREATED",
            details={
                "alias_id": alias.id,
                "primary_entity_id": alias.primary_entity_id,
                "alias_type": alias.alias_type,
                "verification_status": alias.verification_status,
            },
        )
    )
    db.commit()
    db.refresh(alias)
    entity_ids = {alias.primary_entity_id} | ({alias.alias_entity_id} if alias.alias_entity_id else set())
    entity_map = {row.id: row for row in db.query(CanonicalEntity).filter(CanonicalEntity.id.in_(entity_ids)).all()}
    return {"data": _serialize_alias(alias, entity_map)}


@router.patch("/identity-aliases/{alias_id}", dependencies=[Depends(require_investigator)])
def verify_case_identity_alias(
    case_id: str,
    alias_id: str,
    body: IdentityAliasVerify,
    db: Session = Depends(get_db),
    user: dict = Depends(require_investigator),
):
    get_case_or_404(db, case_id)
    actor_id = user.get("sub", "investigator")
    try:
        alias = verify_identity_alias(
            db,
            case_id=case_id,
            alias_id=alias_id,
            verification_status=body.verification_status,
            verified_by=actor_id,
            explanation=body.explanation,
        )
    except ValueError as exc:
        msg = str(exc)
        status_code = 404 if "not found" in msg.lower() else 422
        code = "ALIAS_NOT_FOUND" if status_code == 404 else "INVALID_ALIAS_STATUS"
        raise HTTPException(status_code=status_code, detail={"code": code, "message": msg}) from exc

    db.add(
        AuditEvent(
            case_id=case_id,
            actor_id=actor_id,
            action="IDENTITY_ALIAS_VERIFIED",
            details={"alias_id": alias.id, "verification_status": alias.verification_status},
        )
    )
    db.commit()
    db.refresh(alias)
    entity_ids = {alias.primary_entity_id} | ({alias.alias_entity_id} if alias.alias_entity_id else set())
    entity_map = {row.id: row for row in db.query(CanonicalEntity).filter(CanonicalEntity.id.in_(entity_ids)).all()}
    return {"data": _serialize_alias(alias, entity_map)}


def serialize_relationship(db: Session, relation: Relationship) -> dict:
    source = db.get(CanonicalEntity, relation.source_entity_id)
    target = db.get(CanonicalEntity, relation.target_entity_id)
    supports = db.query(RelationshipSupport).filter(RelationshipSupport.relationship_id == relation.id).all()
    files = (
        {item.id: item for item in db.query(Evidence).filter(Evidence.id.in_({s.evidence_id for s in supports})).all()}
        if supports
        else {}
    )
    chunks = (
        {
            item.id: item
            for item in db.query(EvidenceChunk).filter(EvidenceChunk.id.in_({s.chunk_id for s in supports if s.chunk_id})).all()
        }
        if supports
        else {}
    )
    return {
        "id": relation.id,
        "case_id": relation.case_id,
        "source": relation.source_entity_id,
        "target": relation.target_entity_id,
        "source_entity": source.canonical_value if source else "",
        "source_type": source.entity_type if source else "",
        "target_entity": target.canonical_value if target else "",
        "target_type": target.entity_type if target else "",
        "relationship_type": relation.relationship_type,
        "link_type": relation.link_type,
        "confidence": relation.confidence,
        "rule_id": relation.rule_id,
        "explanation": relation.explanation,
        "support_count": len(supports),
        "first_seen_at": relation.first_seen_at,
        "last_seen_at": relation.last_seen_at,
        "supports": [
            {
                "id": support.id,
                "evidence_id": support.evidence_id,
                "filename": files[support.evidence_id].original_filename if support.evidence_id in files else "",
                "chunk_id": support.chunk_id,
                "event_id": support.event_id,
                "source_reference": _pointer(chunks[support.chunk_id]) if support.chunk_id in chunks else "source unavailable",
                "reason": support.reason,
            }
            for support in supports
        ],
    }


@router.get("/relationships")
def list_relationships(
    case_id: str,
    db: Session = Depends(get_db),
    link_type: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
):
    get_case_or_404(db, case_id)
    query = db.query(Relationship).filter(Relationship.case_id == case_id)
    if link_type and link_type.upper() != "ALL":
        query = query.filter(Relationship.link_type == link_type.upper())
    total = query.count()
    rows = query.order_by(Relationship.relationship_type, Relationship.id).offset((page - 1) * page_size).limit(page_size).all()
    return {
        "data": [serialize_relationship(db, item) for item in rows],
        "meta": {"page": page, "page_size": page_size, "total": total},
    }


@router.get("/relationships/{relationship_id}")
def get_relationship(case_id: str, relationship_id: str, db: Session = Depends(get_db)):
    get_case_or_404(db, case_id)
    relation = db.query(Relationship).filter(Relationship.case_id == case_id, Relationship.id == relationship_id).first()
    if not relation:
        raise HTTPException(
            status_code=404, detail={"code": "RELATIONSHIP_NOT_FOUND", "message": "This relationship was not found."}
        )
    return {"data": serialize_relationship(db, relation)}

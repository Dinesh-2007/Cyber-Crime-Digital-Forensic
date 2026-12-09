from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.api.cases import get_case_or_404
from app.db import get_db
from app.models import CanonicalEntity, EntityOccurrence, Evidence, EvidenceChunk, Relationship, RelationshipSupport
from app.security import require_user

router = APIRouter(prefix="/cases/{case_id}", tags=["entities"], dependencies=[Depends(require_user)])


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


def _serialize_entity(db: Session, entity: CanonicalEntity) -> dict:
    occurrences = db.query(EntityOccurrence).filter(EntityOccurrence.entity_id == entity.id).all()
    evidence_count = len({item.evidence_id for item in occurrences})
    relation_count = (
        db.query(Relationship)
        .filter(or_(Relationship.source_entity_id == entity.id, Relationship.target_entity_id == entity.id))
        .count()
    )
    return {
        "id": entity.id,
        "case_id": entity.case_id,
        "entity_type": entity.entity_type,
        "canonical_value": entity.canonical_value,
        "display_value": entity.display_value,
        "normalization_version": entity.normalization_version,
        "occurrence_count": len(occurrences),
        "evidence_count": evidence_count,
        "relationship_count": relation_count,
        "first_seen_at": entity.first_seen_at,
        "last_seen_at": entity.last_seen_at,
    }


@router.get("/entities")
def list_entities(
    case_id: str,
    db: Session = Depends(get_db),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    entity_type: str | None = None,
    search: str | None = None,
    sort: str = "occurrence_count",
):
    get_case_or_404(db, case_id)
    query = db.query(CanonicalEntity).filter(CanonicalEntity.case_id == case_id)
    if entity_type and entity_type.upper() != "ALL":
        query = query.filter(CanonicalEntity.entity_type == entity_type.upper())
    if search:
        query = query.filter(CanonicalEntity.canonical_value.ilike(f"%{search.strip()}%"))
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


@router.get("/entities/{entity_id}")
def get_entity(case_id: str, entity_id: str, db: Session = Depends(get_db)):
    get_case_or_404(db, case_id)
    entity = db.query(CanonicalEntity).filter(CanonicalEntity.id == entity_id, CanonicalEntity.case_id == case_id).first()
    if not entity:
        raise HTTPException(status_code=404, detail={"code": "ENTITY_NOT_FOUND", "message": "This entity was not found."})
    return {"data": _serialize_entity(db, entity)}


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
                "evidence_id": row.evidence_id,
                "evidence_filename": evidence_map[row.evidence_id].original_filename,
                "chunk_id": row.chunk_id,
                "raw_value": row.raw_value,
                "normalized_value": row.normalized_value,
                "extraction_method": row.extraction_method,
                "extraction_rule": row.extraction_rule,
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
        "supports": [
            {
                "id": support.id,
                "evidence_id": support.evidence_id,
                "filename": files[support.evidence_id].original_filename if support.evidence_id in files else "",
                "chunk_id": support.chunk_id,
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

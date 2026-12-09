from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.api.cases import get_case_or_404
from app.api.entities import _pointer
from app.db import get_db
from app.models import CanonicalEntity, Case, EntityOccurrence, Evidence, EvidenceChunk
from app.security import require_user

router = APIRouter(prefix="/cases/{case_id}", tags=["search"], dependencies=[Depends(require_user)])
global_router = APIRouter(tags=["search"], dependencies=[Depends(require_user)])


def _execute_search(
    db: Session,
    query_text: str,
    case_id: str | None = None,
    entity_type: str | None = None,
    evidence_type: str | None = None,
    page: int = 1,
    page_size: int = 25,
    include_cases: bool = False,
) -> dict:
    needle = query_text.strip()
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

    matched_chunk_ids = {row.id for row, _ in chunks_query.filter(EvidenceChunk.text.ilike(f"%{needle}%")).all()}

    entity_query = db.query(CanonicalEntity).filter(CanonicalEntity.canonical_value.ilike(f"%{needle}%"))
    if case_id:
        entity_query = entity_query.filter(CanonicalEntity.case_id == case_id)
    if entity_type and entity_type.upper() != "ALL":
        entity_query = entity_query.filter(CanonicalEntity.entity_type == entity_type.upper())
    matching_entities = entity_query.all()
    entity_ids = {item.id for item in matching_entities}
    if entity_ids:
        matched_chunk_ids.update(
            row[0] for row in db.query(EntityOccurrence.chunk_id).filter(EntityOccurrence.entity_id.in_(entity_ids)).all()
        )

    rows = chunks_query.filter(EvidenceChunk.id.in_(matched_chunk_ids)).all() if matched_chunk_ids else []
    rows.sort(key=lambda pair: (pair[1].uploaded_at, pair[0].sequence_number), reverse=True)
    total = len(rows)
    sliced = rows[(page - 1) * page_size : page * page_size]

    case_ids = {evidence.case_id for _, evidence in sliced}
    cases_by_id = {item.id: item for item in db.query(Case).filter(Case.id.in_(case_ids)).all()} if case_ids else {}
    entity_by_id = {item.id: item for item in matching_entities}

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
        page=page,
        page_size=page_size,
    )


@global_router.get("/search")
def global_search(
    query: str = Query(min_length=1, max_length=300),
    case_id: str | None = None,
    entity_type: str | None = None,
    evidence_type: str | None = None,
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
        page=page,
        page_size=page_size,
        include_cases=True,
    )

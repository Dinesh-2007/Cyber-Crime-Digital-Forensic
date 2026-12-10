from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.api.cases import get_case_or_404
from app.db import get_db
from app.models import (
    AuditEvent,
    EntityType,
    Evidence,
    EvidenceSchema,
    FieldDefinition,
    FieldMapping,
    MappingTemplate,
    utcnow,
)
from app.schemas import (
    ApplyMappingTemplateRequest,
    FieldMappingActionItem,
    FieldMappingUpdateRequest,
    MappingTemplateCreate,
)
from app.security import require_investigator, require_user
from app.services.entity_registry import is_valid_entity_type, normalize_entity_type_name
from app.services.field_mapping import (
    DEFAULT_REGISTRY,
    build_mapping_template_dict,
    match_mapping_template,
)
from app.services.pipeline import apply_template_to_evidence, refresh_schema_counts, remap_evidence

router = APIRouter(prefix="/cases/{case_id}", tags=["schemas & field mappings"], dependencies=[Depends(require_user)])
global_router = APIRouter(tags=["schemas & field mappings"], dependencies=[Depends(require_user)])


def _serialize_field_def(row: FieldDefinition) -> dict[str, Any]:
    return {
        "id": row.id,
        "case_id": row.case_id,
        "evidence_id": row.evidence_id,
        "schema_id": row.schema_id,
        "field_name": row.field_name,
        "field_path": row.field_path,
        "normalized_field_name": row.normalized_field_name,
        "position": row.position,
        "source_kind": row.source_kind,
        "inferred_type": row.inferred_type,
        "sample_values": row.sample_values or [],
        "missing_count": row.missing_count,
        "non_null_count": row.non_null_count,
        "unique_count": row.unique_count,
        "detected_timestamp_format": row.detected_timestamp_format,
        "is_potential_identifier": row.is_potential_identifier,
        "is_timestamp_candidate": row.is_timestamp_candidate,
        "is_unknown_parameter": row.is_unknown_parameter,
        "stats_json": row.stats_json or {},
        "created_at": row.created_at,
    }


def _serialize_schema(
    db: Session,
    schema: EvidenceSchema,
    *,
    include_fields: bool = False,
    evidence: Evidence | None = None,
) -> dict[str, Any]:
    ev = evidence or db.get(Evidence, schema.evidence_id)
    payload: dict[str, Any] = {
        "id": schema.id,
        "case_id": schema.case_id,
        "evidence_id": schema.evidence_id,
        "evidence_filename": ev.original_filename if ev else "",
        "file_extension": ev.file_extension if ev else "",
        "schema_fingerprint": schema.schema_fingerprint,
        "evidence_category": schema.evidence_category,
        "source_format": schema.source_format,
        "detected_encoding": schema.detected_encoding,
        "record_count": schema.record_count,
        "field_count": schema.field_count,
        "mapped_field_count": schema.mapped_field_count,
        "unmapped_field_count": schema.unmapped_field_count,
        "ambiguous_field_count": schema.ambiguous_field_count,
        "status": schema.status,
        "timestamp_formats": schema.timestamp_formats or [],
        "sample_records": schema.sample_records or [],
        "schema_summary": schema.schema_summary or {},
        "discovered_at": schema.discovered_at,
        "updated_at": schema.updated_at,
    }
    if include_fields:
        field_defs = (
            db.query(FieldDefinition)
            .filter(FieldDefinition.schema_id == schema.id)
            .order_by(FieldDefinition.position.asc(), FieldDefinition.field_path.asc())
            .all()
        )
        payload["fields"] = [_serialize_field_def(f) for f in field_defs]
        templates = (
            db.query(MappingTemplate)
            .filter(
                MappingTemplate.is_active.is_(True),
                or_(MappingTemplate.case_id == schema.case_id, MappingTemplate.case_id.is_(None)),
            )
            .all()
        )
        pseudo_schema = SimpleNamespace(
            schema_fingerprint=schema.schema_fingerprint,
            fields=[SimpleNamespace(field_name=f.field_name) for f in field_defs],
        )
        tpl_dicts = [
            {
                "id": t.id,
                "name": t.name,
                "description": t.description,
                "evidence_category": t.evidence_category,
                "schema_fingerprint": t.schema_fingerprint,
                "source_format": t.source_format,
                "field_mappings": t.mappings_json or {},
                "is_global": t.case_id is None,
                "usage_count": t.usage_count,
            }
            for t in templates
        ]
        best_tpl, score = match_mapping_template(pseudo_schema, tpl_dicts)  # type: ignore[arg-type]
        matched = []
        if best_tpl is not None:
            matched.append(
                {
                    "id": best_tpl["id"],
                    "name": best_tpl["name"],
                    "description": best_tpl["description"],
                    "evidence_category": best_tpl["evidence_category"],
                    "is_global": best_tpl["is_global"],
                    "match_score": score,
                }
            )
        payload["matched_templates"] = matched
    return payload


def _serialize_mapping(row: FieldMapping, field_def: FieldDefinition | None = None) -> dict[str, Any]:
    meta = row.metadata_json or {}
    return {
        "id": row.id,
        "case_id": row.case_id,
        "evidence_id": row.evidence_id,
        "schema_id": row.schema_id,
        "field_definition_id": row.field_definition_id,
        "source_field_name": row.source_field_name,
        "source_field_path": row.source_field_path,
        "suggested_canonical_field": row.suggested_canonical_field,
        "canonical_field": row.canonical_field,
        "entity_type_code": row.entity_type_code,
        "status": row.status,
        "confidence": row.confidence,
        "match_method": row.match_method,
        "is_ambiguous": row.is_ambiguous,
        "requires_confirmation": bool(meta.get("requires_confirmation", row.is_ambiguous and row.status == "PENDING_REVIEW")),
        "is_unknown": bool(meta.get("is_unknown", row.status == "UNMAPPED" or not row.canonical_field)),
        "preserve_as_raw_attribute": bool(
            meta.get("preserve_as_raw_attribute", row.is_ambiguous or row.status in {"UNMAPPED", "REJECTED", "PENDING_REVIEW"})
        ),
        "ambiguity_reason": row.ambiguity_reason,
        "candidate_mappings": row.candidate_mappings or [],
        "match_reasons": meta.get("match_reasons", []),
        "is_locked": row.is_locked,
        "template_id": row.template_id,
        "reviewed_by": row.reviewed_by,
        "reviewed_at": row.reviewed_at,
        "notes": row.notes,
        "inferred_type": field_def.inferred_type if field_def else None,
        "sample_values": field_def.sample_values if field_def else [],
        "missing_count": field_def.missing_count if field_def else 0,
        "non_null_count": field_def.non_null_count if field_def else 0,
        "unique_count": field_def.unique_count if field_def else 0,
        "source_kind": field_def.source_kind if field_def else None,
        "is_potential_identifier": field_def.is_potential_identifier if field_def else False,
        "is_timestamp_candidate": field_def.is_timestamp_candidate if field_def else False,
        "is_unknown_parameter": field_def.is_unknown_parameter if field_def else True,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _serialize_template(row: MappingTemplate) -> dict[str, Any]:
    return {
        "id": row.id,
        "case_id": row.case_id,
        "is_global": row.case_id is None,
        "name": row.name,
        "description": row.description,
        "evidence_category": row.evidence_category,
        "schema_fingerprint": row.schema_fingerprint,
        "source_format": row.source_format,
        "mappings_json": row.mappings_json or {},
        "field_count": len(row.mappings_json or {}),
        "created_by": row.created_by,
        "is_active": row.is_active,
        "usage_count": row.usage_count,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _get_evidence_or_404(db: Session, case_id: str, evidence_id: str) -> Evidence:
    get_case_or_404(db, case_id)
    evidence = db.query(Evidence).filter(Evidence.id == evidence_id, Evidence.case_id == case_id).first()
    if not evidence:
        raise HTTPException(
            status_code=404, detail={"code": "EVIDENCE_NOT_FOUND", "message": "This evidence file was not found."}
        )
    return evidence


def _get_schema_or_404(db: Session, case_id: str, evidence_id: str) -> tuple[Evidence, EvidenceSchema]:
    evidence = _get_evidence_or_404(db, case_id, evidence_id)
    schema = db.query(EvidenceSchema).filter(EvidenceSchema.evidence_id == evidence.id).first()
    if not schema:
        raise HTTPException(
            status_code=404,
            detail={"code": "SCHEMA_NOT_FOUND", "message": "No discovered schema exists for this evidence file yet."},
        )
    return evidence, schema


@router.get("/schemas")
def list_case_schemas(
    case_id: str,
    db: Session = Depends(get_db),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    status: str | None = None,
    evidence_category: str | None = None,
):
    get_case_or_404(db, case_id)
    query = db.query(EvidenceSchema).filter(EvidenceSchema.case_id == case_id)
    if status:
        query = query.filter(EvidenceSchema.status == status.upper())
    if evidence_category:
        query = query.filter(EvidenceSchema.evidence_category == evidence_category.upper())
    total = query.count()
    rows = query.order_by(EvidenceSchema.discovered_at.desc(), EvidenceSchema.id.asc()).offset((page - 1) * page_size).limit(page_size).all()
    ev_map = {item.id: item for item in db.query(Evidence).filter(Evidence.case_id == case_id).all()}
    return {
        "data": [_serialize_schema(db, row, include_fields=False, evidence=ev_map.get(row.evidence_id)) for row in rows],
        "meta": {"page": page, "page_size": page_size, "total": total},
    }


@router.get("/evidence/{evidence_id}/schema")
def get_evidence_schema(case_id: str, evidence_id: str, db: Session = Depends(get_db)):
    evidence, schema = _get_schema_or_404(db, case_id, evidence_id)
    return {"data": _serialize_schema(db, schema, include_fields=True, evidence=evidence)}


def _mappings_response(db: Session, evidence: Evidence, schema: EvidenceSchema, mappings: list[FieldMapping]) -> dict[str, Any]:
    defs_by_id = {
        row.id: row for row in db.query(FieldDefinition).filter(FieldDefinition.schema_id == schema.id).all()
    }
    all_rows = db.query(FieldMapping).filter(FieldMapping.evidence_id == evidence.id).all()
    summary = {
        "total": len(all_rows),
        "approved": sum(1 for r in all_rows if r.status in {"APPROVED", "CONFIRMED"}),
        "overridden": sum(1 for r in all_rows if r.status == "OVERRIDDEN"),
        "suggested": sum(1 for r in all_rows if r.status == "SUGGESTED"),
        "pending_review": sum(1 for r in all_rows if r.status == "PENDING_REVIEW"),
        "rejected": sum(1 for r in all_rows if r.status == "REJECTED"),
        "unmapped": sum(1 for r in all_rows if r.status == "UNMAPPED"),
        "ambiguous": sum(1 for r in all_rows if r.is_ambiguous),
    }
    return {
        "data": [_serialize_mapping(row, defs_by_id.get(row.field_definition_id)) for row in mappings],
        "meta": {
            "total": len(mappings),
            "summary": summary,
            "schema_id": schema.id,
            "schema_status": schema.status,
            "schema_fingerprint": schema.schema_fingerprint,
            "evidence_category": schema.evidence_category,
        },
    }


@router.get("/evidence/{evidence_id}/mappings")
def list_evidence_mappings(
    case_id: str,
    evidence_id: str,
    status: str | None = None,
    ambiguous_only: bool = False,
    unmapped_only: bool = False,
    db: Session = Depends(get_db),
):
    evidence, schema = _get_schema_or_404(db, case_id, evidence_id)
    query = db.query(FieldMapping).filter(FieldMapping.evidence_id == evidence.id)
    if status:
        query = query.filter(FieldMapping.status == status.strip().upper())
    if ambiguous_only:
        query = query.filter(FieldMapping.is_ambiguous.is_(True))
    if unmapped_only:
        query = query.filter(or_(FieldMapping.status == "UNMAPPED", FieldMapping.canonical_field.is_(None)))
    rows = query.all()
    defs_pos = {
        row.id: row.position for row in db.query(FieldDefinition).filter(FieldDefinition.schema_id == schema.id).all()
    }
    rows.sort(key=lambda r: (defs_pos.get(r.field_definition_id, 0), r.source_field_path))
    return _mappings_response(db, evidence, schema, rows)


def _resolve_entity_type_code(
    db: Session,
    case_id: str,
    canonical_field: str,
    explicit_entity_type: str | None,
) -> str | None:
    if explicit_entity_type:
        normalized = normalize_entity_type_name(explicit_entity_type)
        if not is_valid_entity_type(normalized, db=db, case_id=case_id):
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "INVALID_ENTITY_TYPE",
                    "message": f"Unknown entity type '{explicit_entity_type}'. Register custom types via /api/v1/entity-types first.",
                },
            )
        return normalized
    spec = DEFAULT_REGISTRY.get(canonical_field)
    if spec is not None:
        return spec.entity_type
    row = (
        db.query(EntityType)
        .filter(
            EntityType.is_active.is_(True),
            or_(EntityType.code == canonical_field, EntityType.default_canonical_field == canonical_field),
            or_(EntityType.case_id.is_(None), EntityType.case_id == case_id),
        )
        .first()
    )
    return row.code if row else None


def _apply_mapping_action(
    db: Session,
    case_id: str,
    evidence: Evidence,
    mapping: FieldMapping,
    item: FieldMappingActionItem,
    actor_id: str | None,
) -> None:
    action = item.action
    if not action and item.status:
        status_map = {
            "APPROVED": "APPROVE",
            "CONFIRMED": "CONFIRM",
            "OVERRIDDEN": "OVERRIDE",
            "REJECTED": "REJECT",
            "PENDING_REVIEW": "RESET",
        }
        action = status_map.get(item.status)
        if not action:
            raise HTTPException(status_code=422, detail={"code": "INVALID_MAPPING_ACTION", "message": "Unsupported mapping action."})
    if not action:
        if item.canonical_field:
            action = "OVERRIDE"
        else:
            action = "APPROVE"

    meta = dict(mapping.metadata_json or {})
    if action in {"APPROVE", "CONFIRM"}:
        target_field = normalize_entity_type_name(item.canonical_field) if item.canonical_field else (
            mapping.canonical_field or mapping.suggested_canonical_field
        )
        if not target_field:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "CANONICAL_FIELD_REQUIRED",
                    "message": f"Field '{mapping.source_field_name}' has no suggested canonical field; provide canonical_field to approve.",
                },
            )
        mapping.canonical_field = target_field
        mapping.entity_type_code = _resolve_entity_type_code(db, case_id, target_field, item.entity_type_code)
        mapping.status = "CONFIRMED" if action == "CONFIRM" else "APPROVED"
        mapping.is_ambiguous = False
        mapping.is_locked = True if item.is_locked is None else item.is_locked
        mapping.reviewed_by = actor_id
        mapping.reviewed_at = utcnow()
        meta.update({"requires_confirmation": False, "is_unknown": False, "preserve_as_raw_attribute": False})
    elif action == "OVERRIDE":
        if not item.canonical_field or not item.canonical_field.strip():
            raise HTTPException(
                status_code=422,
                detail={"code": "CANONICAL_FIELD_REQUIRED", "message": "canonical_field is required for OVERRIDE."},
            )
        target_field = normalize_entity_type_name(item.canonical_field)
        mapping.canonical_field = target_field
        mapping.entity_type_code = _resolve_entity_type_code(db, case_id, target_field, item.entity_type_code)
        mapping.status = "OVERRIDDEN"
        mapping.match_method = "MANUAL_OVERRIDE"
        mapping.confidence = 1.0
        mapping.is_ambiguous = False
        mapping.is_locked = True if item.is_locked is None else item.is_locked
        mapping.reviewed_by = actor_id
        mapping.reviewed_at = utcnow()
        meta.update({"requires_confirmation": False, "is_unknown": False, "preserve_as_raw_attribute": False})
    elif action == "REJECT":
        mapping.canonical_field = None
        mapping.entity_type_code = None
        mapping.status = "REJECTED"
        mapping.is_ambiguous = False
        mapping.is_locked = True if item.is_locked is None else item.is_locked
        mapping.reviewed_by = actor_id
        mapping.reviewed_at = utcnow()
        meta.update({"requires_confirmation": False, "is_unknown": True, "preserve_as_raw_attribute": True})
    elif action == "RESET":
        mapping.canonical_field = mapping.suggested_canonical_field if not mapping.ambiguity_reason else None
        mapping.status = "PENDING_REVIEW" if mapping.ambiguity_reason else ("SUGGESTED" if mapping.suggested_canonical_field else "UNMAPPED")
        mapping.is_ambiguous = bool(mapping.ambiguity_reason)
        mapping.is_locked = False
        mapping.reviewed_by = None
        mapping.reviewed_at = None
        meta.update(
            {
                "requires_confirmation": mapping.is_ambiguous,
                "is_unknown": not bool(mapping.canonical_field),
                "preserve_as_raw_attribute": mapping.is_ambiguous or not bool(mapping.canonical_field),
            }
        )

    if item.notes is not None:
        mapping.notes = item.notes
    mapping.metadata_json = meta
    mapping.updated_at = utcnow()


@router.patch("/evidence/{evidence_id}/mappings", dependencies=[Depends(require_investigator)])
def update_evidence_mappings(
    case_id: str,
    evidence_id: str,
    body: FieldMappingUpdateRequest,
    db: Session = Depends(get_db),
    user: dict = Depends(require_investigator),
):
    evidence, schema = _get_schema_or_404(db, case_id, evidence_id)
    items: list[FieldMappingActionItem] = list(body.mappings or [])
    if not items and (body.mapping_id or body.source_field_path or body.source_field_name):
        items.append(
            FieldMappingActionItem(
                mapping_id=body.mapping_id,
                source_field_path=body.source_field_path,
                source_field_name=body.source_field_name,
                action=body.action,
                status=body.status,
                canonical_field=body.canonical_field,
                entity_type_code=body.entity_type_code,
                is_locked=body.is_locked,
                notes=body.notes,
            )
        )
    if not items:
        raise HTTPException(
            status_code=422, detail={"code": "MAPPINGS_REQUIRED", "message": "Provide at least one mapping update."}
        )

    all_mappings = db.query(FieldMapping).filter(FieldMapping.evidence_id == evidence.id).all()
    by_id = {m.id: m for m in all_mappings}
    by_path = {m.source_field_path: m for m in all_mappings}
    by_name = {m.source_field_name: m for m in all_mappings}
    actor_id = user.get("sub")

    for item in items:
        target = (
            by_id.get(item.mapping_id or "")
            or by_path.get(item.source_field_path or "")
            or by_name.get(item.source_field_name or "")
        )
        if not target:
            raise HTTPException(
                status_code=404,
                detail={
                    "code": "MAPPING_NOT_FOUND",
                    "message": "Target field mapping was not found for this evidence file.",
                },
            )
        _apply_mapping_action(db, case_id, evidence, target, item, actor_id)

    db.flush()
    refresh_schema_counts(db, schema, evidence)
    db.add(
        AuditEvent(
            case_id=case_id,
            evidence_id=evidence.id,
            actor_id=actor_id,
            action="FIELD_MAPPINGS_UPDATED",
            details={"updated_count": len(items), "remap": body.remap},
        )
    )
    if body.remap:
        remap_evidence(db, evidence, actor_id=actor_id)
    else:
        db.commit()

    db.refresh(schema)
    updated_rows = db.query(FieldMapping).filter(FieldMapping.evidence_id == evidence.id).all()
    defs_pos = {
        row.id: row.position for row in db.query(FieldDefinition).filter(FieldDefinition.schema_id == schema.id).all()
    }
    updated_rows.sort(key=lambda r: (defs_pos.get(r.field_definition_id, 0), r.source_field_path))
    return _mappings_response(db, evidence, schema, updated_rows)


@router.patch("/evidence/{evidence_id}/mappings/{mapping_id}", dependencies=[Depends(require_investigator)])
def update_single_mapping(
    case_id: str,
    evidence_id: str,
    mapping_id: str,
    body: FieldMappingActionItem,
    remap: bool = Query(True),
    db: Session = Depends(get_db),
    user: dict = Depends(require_investigator),
):
    wrapped = FieldMappingUpdateRequest(
        mappings=[
            FieldMappingActionItem(
                mapping_id=mapping_id,
                source_field_path=body.source_field_path,
                source_field_name=body.source_field_name,
                action=body.action,
                status=body.status,
                canonical_field=body.canonical_field,
                entity_type_code=body.entity_type_code,
                is_locked=body.is_locked,
                notes=body.notes,
            )
        ],
        remap=remap,
    )
    return update_evidence_mappings(case_id=case_id, evidence_id=evidence_id, body=wrapped, db=db, user=user)


def _create_mapping_template_record(
    db: Session,
    *,
    body: MappingTemplateCreate,
    case_id: str | None,
    actor_id: str,
) -> MappingTemplate:
    resolved_case_id = None if body.is_global else (case_id or body.case_id)
    if resolved_case_id:
        get_case_or_404(db, resolved_case_id)

    source_ev_id = body.source_evidence_id or body.evidence_id
    evidence_category = body.evidence_category
    schema_fingerprint = body.schema_fingerprint
    source_format = body.source_format
    mappings_dict: dict[str, Any] = {}

    if source_ev_id:
        ev = db.query(Evidence).filter(Evidence.id == source_ev_id).first()
        if not ev or (resolved_case_id and ev.case_id != resolved_case_id):
            raise HTTPException(
                status_code=404, detail={"code": "EVIDENCE_NOT_FOUND", "message": "Source evidence for template was not found."}
            )
        schema = db.query(EvidenceSchema).filter(EvidenceSchema.evidence_id == ev.id).first()
        ev_mappings = db.query(FieldMapping).filter(FieldMapping.evidence_id == ev.id).all()
        mapping_entries = [
            {
                "source_field": m.source_field_name,
                "canonical_field": m.canonical_field,
                "entity_type_code": m.entity_type_code,
                "status": m.status,
            }
            for m in ev_mappings
        ]
        built = build_mapping_template_dict(
            body.name,
            mapping_entries,
            source_format=source_format or (schema.source_format if schema else None),
            evidence_category=evidence_category or (schema.evidence_category if schema else ev.evidence_category),
            schema_fingerprint=schema_fingerprint or (schema.schema_fingerprint if schema else None),
            description=body.description,
        )
        mappings_dict = built["field_mappings"]
        for m in ev_mappings:
            if m.source_field_name in mappings_dict and m.entity_type_code:
                mappings_dict[m.source_field_name]["entity_type_code"] = m.entity_type_code
        evidence_category = built["evidence_category"]
        schema_fingerprint = built["schema_fingerprint"]
        source_format = built["source_format"]
    elif isinstance(body.mappings, dict):
        for k, v in body.mappings.items():
            if isinstance(v, dict):
                canon = v.get("canonical_field") or v.get("target_canonical_field")
                if canon:
                    mappings_dict[str(k)] = {
                        "source_field": str(k),
                        "canonical_field": str(canon).strip().upper(),
                        "entity_type_code": v.get("entity_type_code") or v.get("entity_type"),
                        "status": "APPROVED",
                    }
            elif v:
                mappings_dict[str(k)] = {
                    "source_field": str(k),
                    "canonical_field": str(v).strip().upper(),
                    "status": "APPROVED",
                }
    elif isinstance(body.mappings, list):
        built = build_mapping_template_dict(
            body.name,
            body.mappings,
            source_format=source_format,
            evidence_category=evidence_category,
            schema_fingerprint=schema_fingerprint,
            description=body.description,
        )
        mappings_dict = built["field_mappings"]

    if not mappings_dict:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "TEMPLATE_MAPPINGS_EMPTY",
                "message": "Provide confirmed/suggested mappings or a source_evidence_id with mapped fields.",
            },
        )

    existing = (
        db.query(MappingTemplate)
        .filter(MappingTemplate.case_id == resolved_case_id, MappingTemplate.name == body.name.strip())
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=409,
            detail={"code": "TEMPLATE_NAME_EXISTS", "message": "A mapping template with this name already exists."},
        )

    tpl = MappingTemplate(
        case_id=resolved_case_id,
        name=body.name.strip(),
        description=body.description.strip(),
        evidence_category=evidence_category,
        schema_fingerprint=schema_fingerprint,
        source_format=source_format,
        mappings_json=mappings_dict,
        created_by=actor_id,
        is_active=True,
    )
    db.add(tpl)
    if resolved_case_id:
        db.add(
            AuditEvent(
                case_id=resolved_case_id,
                actor_id=actor_id,
                action="MAPPING_TEMPLATE_CREATED",
                details={"template_name": tpl.name, "field_count": len(mappings_dict)},
            )
        )
    db.commit()
    db.refresh(tpl)
    return tpl


@router.get("/mapping-templates")
def list_case_mapping_templates(
    case_id: str,
    evidence_category: str | None = None,
    schema_fingerprint: str | None = None,
    db: Session = Depends(get_db),
):
    get_case_or_404(db, case_id)
    query = db.query(MappingTemplate).filter(
        MappingTemplate.is_active.is_(True),
        or_(MappingTemplate.case_id == case_id, MappingTemplate.case_id.is_(None)),
    )
    if evidence_category:
        query = query.filter(MappingTemplate.evidence_category == evidence_category.strip().upper())
    if schema_fingerprint:
        query = query.filter(MappingTemplate.schema_fingerprint == schema_fingerprint.strip())
    rows = query.order_by(MappingTemplate.usage_count.desc(), MappingTemplate.created_at.desc()).all()
    return {"data": [_serialize_template(row) for row in rows], "meta": {"total": len(rows)}}


@router.post("/mapping-templates", status_code=201, dependencies=[Depends(require_investigator)])
def create_case_mapping_template(
    case_id: str,
    body: MappingTemplateCreate,
    db: Session = Depends(get_db),
    user: dict = Depends(require_investigator),
):
    tpl = _create_mapping_template_record(
        db,
        body=body,
        case_id=case_id,
        actor_id=user.get("sub", "investigator"),
    )
    return {"data": _serialize_template(tpl)}


@router.post("/evidence/{evidence_id}/apply-template", dependencies=[Depends(require_investigator)])
def apply_template_to_case_evidence(
    case_id: str,
    evidence_id: str,
    body: ApplyMappingTemplateRequest,
    db: Session = Depends(get_db),
    user: dict = Depends(require_investigator),
):
    if not body.template_id:
        raise HTTPException(status_code=422, detail={"code": "TEMPLATE_ID_REQUIRED", "message": "template_id is required."})
    evidence, _ = _get_schema_or_404(db, case_id, evidence_id)
    template = db.query(MappingTemplate).filter(MappingTemplate.id == body.template_id, MappingTemplate.is_active.is_(True)).first()
    if not template or template.case_id not in {None, case_id}:
        raise HTTPException(status_code=404, detail={"code": "TEMPLATE_NOT_FOUND", "message": "Mapping template not found."})

    actor_id = user.get("sub")
    schema, applied_count = apply_template_to_evidence(
        db, evidence, template, overwrite_locked=body.overwrite_locked, actor_id=actor_id
    )
    db.add(
        AuditEvent(
            case_id=case_id,
            evidence_id=evidence.id,
            actor_id=actor_id,
            action="MAPPING_TEMPLATE_APPLIED",
            details={"template_id": template.id, "template_name": template.name, "applied_count": applied_count},
        )
    )
    if body.remap:
        remap_evidence(db, evidence, actor_id=actor_id)
    else:
        db.commit()
    db.refresh(schema)
    rows = db.query(FieldMapping).filter(FieldMapping.evidence_id == evidence.id).all()
    resp = _mappings_response(db, evidence, schema, rows)
    resp["meta"]["applied_count"] = applied_count
    resp["meta"]["template_id"] = template.id
    return resp


@router.post("/mapping-templates/{template_id}/apply", dependencies=[Depends(require_investigator)])
def apply_case_template(
    case_id: str,
    template_id: str,
    body: ApplyMappingTemplateRequest,
    db: Session = Depends(get_db),
    user: dict = Depends(require_investigator),
):
    if not body.evidence_id:
        raise HTTPException(status_code=422, detail={"code": "EVIDENCE_ID_REQUIRED", "message": "evidence_id is required."})
    wrapped = ApplyMappingTemplateRequest(
        template_id=template_id,
        evidence_id=body.evidence_id,
        overwrite_locked=body.overwrite_locked,
        remap=body.remap,
    )
    return apply_template_to_case_evidence(
        case_id=case_id, evidence_id=body.evidence_id, body=wrapped, db=db, user=user
    )


@global_router.get("/mapping-templates")
def list_global_mapping_templates(
    case_id: str | None = None,
    evidence_category: str | None = None,
    schema_fingerprint: str | None = None,
    db: Session = Depends(get_db),
):
    query = db.query(MappingTemplate).filter(MappingTemplate.is_active.is_(True))
    if case_id:
        query = query.filter(or_(MappingTemplate.case_id == case_id, MappingTemplate.case_id.is_(None)))
    if evidence_category:
        query = query.filter(MappingTemplate.evidence_category == evidence_category.strip().upper())
    if schema_fingerprint:
        query = query.filter(MappingTemplate.schema_fingerprint == schema_fingerprint.strip())
    rows = query.order_by(MappingTemplate.usage_count.desc(), MappingTemplate.created_at.desc()).all()
    return {"data": [_serialize_template(row) for row in rows], "meta": {"total": len(rows)}}


@global_router.post("/mapping-templates", status_code=201, dependencies=[Depends(require_investigator)])
def create_global_mapping_template(
    body: MappingTemplateCreate,
    db: Session = Depends(get_db),
    user: dict = Depends(require_investigator),
):
    tpl = _create_mapping_template_record(
        db,
        body=body,
        case_id=body.case_id,
        actor_id=user.get("sub", "investigator"),
    )
    return {"data": _serialize_template(tpl)}


@global_router.get("/canonical-fields")
def list_canonical_fields():
    specs = DEFAULT_REGISTRY.to_dict()
    return {"data": specs, "meta": {"total": len(specs)}}

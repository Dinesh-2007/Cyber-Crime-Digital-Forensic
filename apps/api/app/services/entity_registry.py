from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.models import CanonicalEntity, EntityAttribute, EntityOccurrence, EntityType, IdentityAlias, utcnow
from app.services.normalization import normalize, normalize_ip, normalize_phone
from app.services.seed_defaults import BUILTIN_ENTITY_TYPES as SEED_BUILTIN_ENTITY_TYPES
from app.services.seed_defaults import seed_default_entity_types

ENTITY_CATEGORIES: dict[str, str] = {
    "IDENTITY": "Identity",
    "COMMUNICATION": "Communication",
    "DEVICE_NETWORK": "Device & Network",
    "FINANCIAL": "Financial",
    "LOCATION": "Location",
    "DIGITAL_ARTIFACTS": "Digital Artifacts",
    "CUSTOM": "Custom",
}

CATEGORY_ALIASES: dict[str, str] = {
    "IDENTITY": "Identity",
    "COMMUNICATION": "Communication",
    "DEVICE_NETWORK": "Device & Network",
    "DEVICE & NETWORK": "Device & Network",
    "DEVICE_AND_NETWORK": "Device & Network",
    "FINANCIAL": "Financial",
    "LOCATION": "Location",
    "DIGITAL_ARTIFACTS": "Digital Artifacts",
    "DIGITAL ARTIFACTS": "Digital Artifacts",
    "CUSTOM": "Custom",
}

# Explicit event/record properties that MUST NOT become unnecessary graph nodes.
NON_ENTITY_EVENT_PROPERTIES: frozenset[str] = frozenset(
    {
        "AMOUNT",
        "CURRENCY",
        "TIMESTAMP",
        "START_TIMESTAMP",
        "END_TIMESTAMP",
        "EVENT_TIME",
        "DURATION",
        "DURATION_SECONDS",
        "STATUS",
        "EVENT_STATUS",
        "MESSAGE_CONTENT",
        "BODY",
        "CONTENT",
        "TEXT",
        "SUBJECT",
        "DESCRIPTION",
        "EVENT_TYPE",
        "ACTION",
        "NOTES",
        "PORT",
        "SOURCE_PORT",
        "DESTINATION_PORT",
        "PROTOCOL",
        "DIRECTION",
        "BYTES_IN",
        "BYTES_OUT",
        "PACKET_COUNT",
        "LATITUDE",
        "LONGITUDE",
        "TIMEZONE",
        "ORIGINAL_TIMEZONE",
        "UNKNOWN",
    }
)

# Merging individuals based on these weak shared signals is explicitly forbidden.
FORBIDDEN_AUTO_MERGE_SIGNALS: frozenset[str] = frozenset(
    {
        "SHARED_NAME",
        "NAME",
        "PERSON_NAME",
        "SHARED_IP",
        "IP",
        "IPV4",
        "IPV6",
        "SHARED_DEVICE",
        "DEVICE",
        "DEVICE_ID",
        "COMPUTER_ID",
        "MAC_ADDRESS",
        "IMEI",
        "APPROXIMATE_LOCATION",
        "LOCATION",
        "COORDINATES",
        "CITY",
        "CELL_TOWER_ID",
    }
)

ALLOWED_ALIAS_VERIFICATION_STATUSES: frozenset[str] = frozenset({"VERIFIED", "UNVERIFIED", "REJECTED"})


@dataclass(frozen=True)
class EntityTypeSpec:
    name: str
    category: str
    display_name: str
    description: str
    is_custom: bool = False
    namespace_supported: bool = False
    allow_auto_merge: bool = False
    default_normalization_rule: str = "canonical-v1"
    aliases: tuple[str, ...] = field(default_factory=tuple)


BUILTIN_ENTITY_TYPES: tuple[EntityTypeSpec, ...] = tuple(
    EntityTypeSpec(
        name=str(entry["code"]),
        category=str(entry["category"]),
        display_name=str(entry["display_name"]),
        description=str(entry["description"]),
        is_custom=False,
        namespace_supported=(entry.get("normalizer_key") == "namespaced_id"),
        allow_auto_merge=False,
        default_normalization_rule=str(entry.get("normalizer_key") or "canonical-v1"),
    )
    for entry in SEED_BUILTIN_ENTITY_TYPES
)

BUILTIN_TYPE_MAP: dict[str, EntityTypeSpec] = {spec.name: spec for spec in BUILTIN_ENTITY_TYPES}

# Maps canonical field names produced by field_mapping.py to entity types + participant roles.
CANONICAL_FIELD_TO_ENTITY_SPEC: dict[str, tuple[str, str]] = {
    "PERSON": ("PERSON", "PARTICIPANT"),
    "PERSON_NAME": ("PERSON", "PARTICIPANT"),
    "ACTOR": ("USERNAME", "ACTOR"),
    "TARGET": ("USERNAME", "TARGET"),
    "USER_IDENTIFIER": ("USER_ID", "ACTOR"),
    "USERNAME": ("USERNAME", "ACTOR"),
    "USER_ID": ("USER_ID", "ACTOR"),
    "ACCOUNT_ID": ("ACCOUNT_ID", "PARTICIPANT"),
    "SENDER_ACCOUNT": ("ACCOUNT_ID", "ACTOR"),
    "RECEIVER_ACCOUNT": ("ACCOUNT_ID", "TARGET"),
    "EMAIL": ("EMAIL", "PARTICIPANT"),
    "SENDER_EMAIL": ("EMAIL", "ACTOR"),
    "RECEIVER_EMAIL": ("EMAIL", "TARGET"),
    "PHONE": ("PHONE", "PARTICIPANT"),
    "CALLER": ("PHONE", "ACTOR"),
    "RECEIVER": ("PHONE", "TARGET"),
    "ORGANIZATION": ("ORGANIZATION", "PARTICIPANT"),
    "CONTACT_ID": ("CONTACT_ID", "PARTICIPANT"),
    "GROUP": ("GROUP", "CHANNEL"),
    "GROUP_ID": ("GROUP", "CHANNEL"),
    "CONVERSATION": ("CONVERSATION", "CHANNEL"),
    "CONVERSATION_ID": ("CONVERSATION", "CHANNEL"),
    "MESSAGE": ("MESSAGE", "ARTIFACT"),
    "CALL": ("CALL", "ARTIFACT"),
    "CALL_ID": ("CALL", "ARTIFACT"),
    "MESSAGE_ID": ("MESSAGE_ID", "ARTIFACT"),
    "ATTACHMENT": ("ATTACHMENT", "ARTIFACT"),
    "COMMUNICATION_PLATFORM": ("COMMUNICATION_PLATFORM", "CHANNEL"),
    "CHANNEL": ("COMMUNICATION_PLATFORM", "CHANNEL"),
    "IP_ADDRESS": ("IPV4", "DEVICE"),
    "SOURCE_IP": ("IPV4", "ACTOR"),
    "DESTINATION_IP": ("IPV4", "TARGET"),
    "IPV4": ("IPV4", "DEVICE"),
    "IPV6": ("IPV6", "DEVICE"),
    "MAC_ADDRESS": ("MAC_ADDRESS", "DEVICE"),
    "DEVICE_ID": ("DEVICE_ID", "DEVICE"),
    "COMPUTER_ID": ("COMPUTER_ID", "DEVICE"),
    "HOSTNAME": ("HOSTNAME", "DEVICE"),
    "SOURCE_HOST": ("HOSTNAME", "ACTOR"),
    "DESTINATION_HOST": ("HOSTNAME", "TARGET"),
    "IMEI": ("IMEI", "DEVICE"),
    "IMSI": ("IMSI", "DEVICE"),
    "SESSION_ID": ("SESSION_ID", "DEVICE"),
    "URL": ("URL", "ARTIFACT"),
    "DOMAIN": ("DOMAIN", "DEVICE"),
    "CELL_TOWER_ID": ("CELL_TOWER_ID", "LOCATION"),
    "TRANSACTION_ID": ("TRANSACTION_ID", "ARTIFACT"),
    "BANK_ACCOUNT": ("BANK_ACCOUNT", "PARTICIPANT"),
    "UPI_ID": ("UPI_ID", "PARTICIPANT"),
    "PAYMENT_REFERENCE": ("PAYMENT_REFERENCE", "ARTIFACT"),
    "MERCHANT": ("MERCHANT", "TARGET"),
    "BENEFICIARY": ("BENEFICIARY", "TARGET"),
    "COORDINATES": ("COORDINATES", "LOCATION"),
    "ADDRESS": ("ADDRESS", "LOCATION"),
    "CITY": ("CITY", "LOCATION"),
    "COUNTRY": ("COUNTRY", "LOCATION"),
    "NAMED_LOCATION": ("NAMED_LOCATION", "LOCATION"),
    "GEOFENCE": ("GEOFENCE", "LOCATION"),
    "FILENAME": ("FILENAME", "ARTIFACT"),
    "FILE_PATH": ("FILE_PATH", "ARTIFACT"),
    "FILE_HASH": ("FILE_HASH", "ARTIFACT"),
    "APPLICATION": ("APPLICATION", "ARTIFACT"),
    "PROCESS": ("PROCESS", "ARTIFACT"),
    "DIGITAL_ARTIFACT": ("DIGITAL_ARTIFACT", "ARTIFACT"),
}

_CUSTOM_ENTITY_TYPES: dict[str, EntityTypeSpec] = {}


def normalize_entity_type_name(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]+", "_", name.strip().upper()).strip("_")
    return cleaned[:64]


def normalize_category_label(category: str | None) -> str:
    if not category or not category.strip():
        return "Custom"
    raw = category.strip()
    upper = raw.upper()
    if upper in CATEGORY_ALIASES:
        return CATEGORY_ALIASES[upper]
    return raw[:64]


def should_create_entity_for_field(canonical_field: str) -> bool:
    key = normalize_entity_type_name(canonical_field)
    return key not in NON_ENTITY_EVENT_PROPERTIES


def list_builtin_entity_types() -> list[EntityTypeSpec]:
    return list(BUILTIN_ENTITY_TYPES)


def ensure_entity_types_seeded(db: Session) -> dict[str, EntityType]:
    return seed_default_entity_types(db)


def register_custom_entity_type_in_memory(
    name: str,
    category: str = "Custom",
    display_name: str | None = None,
    description: str = "",
) -> EntityTypeSpec:
    normalized_name = normalize_entity_type_name(name)
    if not normalized_name:
        raise ValueError("Entity type name cannot be empty.")
    if normalized_name in BUILTIN_TYPE_MAP:
        return BUILTIN_TYPE_MAP[normalized_name]
    cat_label = normalize_category_label(category)
    spec = EntityTypeSpec(
        name=normalized_name,
        category=cat_label,
        display_name=display_name or normalized_name.replace("_", " ").title(),
        description=description or f"Custom entity type {normalized_name}",
        is_custom=True,
        namespace_supported=True,
        allow_auto_merge=False,
    )
    _CUSTOM_ENTITY_TYPES[normalized_name] = spec
    return spec


def register_custom_entity_type(
    db: Session,
    code: str,
    *,
    display_name: str | None = None,
    category: str = "Custom",
    description: str = "",
    case_id: str | None = None,
    normalizer_key: str | None = "namespaced_id",
    default_canonical_field: str | None = None,
    validation_pattern: str | None = None,
    created_by: str = "investigator@cybertrace.ai",
    metadata: dict[str, Any] | None = None,
) -> EntityType:
    normalized_code = normalize_entity_type_name(code)
    if not normalized_code:
        raise ValueError("Entity type code cannot be empty.")
    ensure_entity_types_seeded(db)
    existing = db.query(EntityType).filter(EntityType.code == normalized_code).first()
    if existing:
        if not existing.is_active:
            existing.is_active = True
            db.flush()
        return existing

    cat_label = normalize_category_label(category)
    resolved_display = (display_name or normalized_code.replace("_", " ").title())[:120]
    row = EntityType(
        code=normalized_code,
        display_name=resolved_display,
        category=cat_label,
        description=description or f"Custom entity type {resolved_display}",
        is_builtin=False,
        is_active=True,
        case_id=case_id,
        normalizer_key=normalizer_key or "namespaced_id",
        default_canonical_field=normalize_entity_type_name(default_canonical_field) if default_canonical_field else normalized_code,
        validation_pattern=validation_pattern,
        metadata_json=metadata or {},
        created_by=created_by,
    )
    db.add(row)
    db.flush()
    _CUSTOM_ENTITY_TYPES[normalized_code] = EntityTypeSpec(
        name=row.code,
        category=row.category,
        display_name=row.display_name,
        description=row.description,
        is_custom=True,
        namespace_supported=True,
        allow_auto_merge=False,
    )
    return row


def list_entity_types(
    db: Session,
    *,
    case_id: str | None = None,
    category: str | None = None,
    include_inactive: bool = False,
) -> list[EntityType]:
    ensure_entity_types_seeded(db)
    query = db.query(EntityType)
    if not include_inactive:
        query = query.filter(EntityType.is_active.is_(True))
    if case_id is not None:
        query = query.filter(or_(EntityType.case_id.is_(None), EntityType.case_id == case_id))
    if category:
        cat_label = normalize_category_label(category)
        query = query.filter(EntityType.category == cat_label)
    return query.order_by(EntityType.is_builtin.desc(), EntityType.category.asc(), EntityType.code.asc()).all()


def get_entity_type_spec(entity_type: str, db: Session | None = None, case_id: str | None = None) -> EntityTypeSpec | None:
    key = normalize_entity_type_name(entity_type)
    if key in BUILTIN_TYPE_MAP:
        return BUILTIN_TYPE_MAP[key]
    if key in _CUSTOM_ENTITY_TYPES:
        return _CUSTOM_ENTITY_TYPES[key]
    if db is not None:
        return _lookup_db_entity_type(db, key, case_id=case_id)
    return None


def _lookup_db_entity_type(db: Session, normalized_code: str, case_id: str | None = None) -> EntityTypeSpec | None:
    query = db.query(EntityType).filter(EntityType.code == normalized_code, EntityType.is_active.is_(True))
    if case_id is not None:
        row = query.filter(or_(EntityType.case_id == case_id, EntityType.case_id.is_(None))).first()
    else:
        row = query.first()
    if row is None:
        return None
    return EntityTypeSpec(
        name=row.code,
        category=row.category,
        display_name=row.display_name,
        description=row.description or "",
        is_custom=not row.is_builtin,
        namespace_supported=True,
        allow_auto_merge=False,
        default_normalization_rule=row.normalizer_key or "canonical-v1",
    )


def is_valid_entity_type(entity_type: str, db: Session | None = None, case_id: str | None = None) -> bool:
    return get_entity_type_spec(entity_type, db=db, case_id=case_id) is not None


def get_entity_category(entity_type: str, db: Session | None = None, case_id: str | None = None) -> str:
    spec = get_entity_type_spec(entity_type, db=db, case_id=case_id)
    return spec.category if spec else "Custom"


def resolve_entity_type_for_mapped_field(
    canonical_field: str,
    raw_value: Any,
    *,
    default_region: str = "IN",
    custom_types: set[str] | None = None,
) -> tuple[str | None, str]:
    """Resolve a mapped canonical field + value into (entity_type, participant_role)."""
    key = normalize_entity_type_name(canonical_field)
    if not key or not should_create_entity_for_field(key):
        return None, "EVENT_PROPERTY"

    val_str = str(raw_value).strip() if raw_value is not None else ""

    if key in {"IP_ADDRESS", "SOURCE_IP", "DESTINATION_IP", "IPV4", "IPV6"}:
        role = "ACTOR" if key == "SOURCE_IP" else ("TARGET" if key == "DESTINATION_IP" else "DEVICE")
        parsed_ip = normalize_ip(val_str)
        if parsed_ip:
            return parsed_ip[0], role
        return ("IPV6" if ":" in val_str else "IPV4"), role

    if key in {"CALLER", "RECEIVER", "ACTOR", "TARGET", "USER_IDENTIFIER"}:
        role = "ACTOR" if key in {"CALLER", "ACTOR", "USER_IDENTIFIER"} else "TARGET"
        if "@" in val_str and normalize("EMAIL", val_str):
            return "EMAIL", role
        if key in {"CALLER", "RECEIVER"}:
            if normalize_phone(val_str, default_region=default_region) and not any(ch.isalpha() for ch in val_str):
                return "PHONE", role
            return "ACCOUNT_ID", role
        if val_str.isdigit() and len(val_str) >= 7:
            return "USER_ID", role
        return ("USER_ID" if key == "USER_IDENTIFIER" else "USERNAME"), role

    if key in CANONICAL_FIELD_TO_ENTITY_SPEC:
        return CANONICAL_FIELD_TO_ENTITY_SPEC[key]

    if key in BUILTIN_TYPE_MAP:
        return key, "PARTICIPANT"

    if custom_types and key in {normalize_entity_type_name(item) for item in custom_types}:
        return key, "PARTICIPANT"

    if key in _CUSTOM_ENTITY_TYPES:
        return key, "PARTICIPANT"

    return None, "ATTRIBUTE"


def can_auto_merge_entities(
    entity_type: str,
    shared_signal: str,
    *,
    same_canonical_value: bool = False,
) -> bool:
    """Strictly forbid merging individuals solely due to shared name, IP, device, or location."""
    etype = normalize_entity_type_name(entity_type)
    signal = normalize_entity_type_name(shared_signal)
    if signal in FORBIDDEN_AUTO_MERGE_SIGNALS:
        return False
    if etype == "PERSON":
        return False
    return bool(same_canonical_value and signal == "EXACT_CANONICAL_MATCH")


def validate_alias_link(
    source_entity_type: str,
    target_entity_type: str,
    reason: str,
    verification_status: str = "UNVERIFIED",
) -> tuple[bool, str | None]:
    """Validate an IdentityAlias creation request against safety invariants."""
    status = verification_status.strip().upper()
    if status not in ALLOWED_ALIAS_VERIFICATION_STATUSES:
        return False, f"Invalid verification status '{verification_status}'."
    reason_key = normalize_entity_type_name(reason)
    if reason_key in FORBIDDEN_AUTO_MERGE_SIGNALS:
        return (
            False,
            f"Cannot link or merge identities automatically based solely on weak signal '{reason}'.",
        )
    if not reason.strip():
        return False, "An explicit investigative reason is required for identity aliasing."
    return True, None


def detect_duplicate_values(records: list[dict[str, Any]], key_fields: list[str] | None = None) -> list[dict[str, Any]]:
    """Detect duplicate records in a batch without auto-merging PERSON records."""
    seen_records: dict[tuple[tuple[str, str], ...], list[int]] = {}
    for index, record in enumerate(records):
        keys = key_fields or sorted(record.keys())
        signature = tuple((k, str(record.get(k, "")).strip()) for k in keys if record.get(k) is not None)
        if signature:
            seen_records.setdefault(signature, []).append(index)
    duplicates: list[dict[str, Any]] = []
    for signature, indices in seen_records.items():
        if len(indices) > 1:
            duplicates.append({"record_indices": indices, "signature": dict(signature), "count": len(indices)})
    return duplicates


def _utc_or_none(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def upsert_canonical_entity(
    db: Session,
    *,
    case_id: str,
    entity_type: str,
    canonical_value: str,
    display_value: str | None = None,
    normalization_version: str = "cybertrace-normalization-v1",
    confidence: float | None = None,
    observed_at: datetime | None = None,
    metadata: dict[str, Any] | None = None,
) -> CanonicalEntity:
    etype = normalize_entity_type_name(entity_type)
    canon = canonical_value.strip()[:1024]
    if not etype or not canon:
        raise ValueError("entity_type and canonical_value are required.")

    type_row = db.query(EntityType).filter(EntityType.code == etype).first()
    category = type_row.category if type_row else get_entity_category(etype, db=db, case_id=case_id)

    entity = (
        db.query(CanonicalEntity)
        .filter_by(case_id=case_id, entity_type=etype, canonical_value=canon)
        .first()
    )
    obs_utc = _utc_or_none(observed_at)
    if entity is None:
        entity = CanonicalEntity(
            case_id=case_id,
            entity_type=etype,
            entity_type_id=type_row.id if type_row else None,
            category=category,
            canonical_value=canon,
            display_value=(display_value or canon)[:1024],
            normalization_version=normalization_version,
            confidence=confidence,
            first_seen_at=obs_utc,
            last_seen_at=obs_utc,
            metadata_json=metadata or {},
        )
        db.add(entity)
        db.flush()
        return entity

    if type_row and not entity.entity_type_id:
        entity.entity_type_id = type_row.id
    if category and not entity.category:
        entity.category = category
    if confidence is not None and (entity.confidence is None or confidence > entity.confidence):
        entity.confidence = confidence
    if obs_utc is not None:
        first_seen = _utc_or_none(entity.first_seen_at)
        last_seen = _utc_or_none(entity.last_seen_at)
        entity.first_seen_at = obs_utc if first_seen is None or obs_utc < first_seen else first_seen
        entity.last_seen_at = obs_utc if last_seen is None or obs_utc > last_seen else last_seen
    if metadata:
        merged = dict(entity.metadata_json or {})
        merged.update(metadata)
        entity.metadata_json = merged
    db.flush()
    return entity


def record_entity_occurrence(
    db: Session,
    *,
    case_id: str,
    evidence_id: str,
    chunk_id: str,
    entity: CanonicalEntity,
    raw_value: str,
    normalized_value: str,
    extraction_method: str = "REGEX",
    extraction_rule: str = "regex-v1",
    field_name: str | None = None,
    canonical_field: str | None = None,
    source_record_id: str | None = None,
    confidence: float | None = None,
    char_start: int | None = None,
    char_end: int | None = None,
    observed_at: datetime | None = None,
    metadata: dict[str, Any] | None = None,
) -> EntityOccurrence:
    occurrence = EntityOccurrence(
        case_id=case_id,
        evidence_id=evidence_id,
        chunk_id=chunk_id,
        entity_id=entity.id,
        entity_type=entity.entity_type,
        field_name=field_name[:255] if field_name else None,
        canonical_field=canonical_field[:120] if canonical_field else None,
        source_record_id=source_record_id[:255] if source_record_id else None,
        raw_value=raw_value[:1024],
        normalized_value=normalized_value[:1024],
        extraction_method=extraction_method[:32],
        extraction_rule=extraction_rule[:80],
        confidence=confidence,
        char_start=char_start,
        char_end=char_end,
        metadata_json=metadata or {},
        observed_at=_utc_or_none(observed_at),
    )
    db.add(occurrence)
    entity.occurrence_count = (entity.occurrence_count or 0) + 1
    db.flush()
    return occurrence


def upsert_entity_attribute(
    db: Session,
    *,
    case_id: str,
    entity_id: str,
    attribute_name: str,
    attribute_value: Any,
    evidence_id: str | None = None,
    chunk_id: str | None = None,
    source_field_path: str | None = None,
    is_unknown_field: bool = False,
    confidence: float | None = None,
    observed_at: datetime | None = None,
) -> EntityAttribute:
    attr_key = attribute_name.strip()[:255]
    if not attr_key:
        raise ValueError("attribute_name cannot be empty.")

    if isinstance(attribute_value, bool):
        val_type = "BOOLEAN"
    elif isinstance(attribute_value, (int, float)):
        val_type = "NUMBER"
    elif isinstance(attribute_value, (dict, list)):
        val_type = "JSON"
    else:
        val_type = "STRING"

    attr_text = None if attribute_value is None else str(attribute_value)
    existing = (
        db.query(EntityAttribute)
        .filter_by(entity_id=entity_id, evidence_id=evidence_id, chunk_id=chunk_id, attribute_name=attr_key)
        .first()
    )
    if existing is None:
        row = EntityAttribute(
            case_id=case_id,
            entity_id=entity_id,
            evidence_id=evidence_id,
            chunk_id=chunk_id,
            attribute_name=attr_key,
            attribute_value=attr_text,
            value_json=attribute_value,
            value_type=val_type,
            source_field_path=source_field_path[:512] if source_field_path else None,
            is_unknown_field=is_unknown_field,
            confidence=confidence,
            observed_at=_utc_or_none(observed_at),
        )
        db.add(row)
        db.flush()
        return row

    existing.attribute_value = attr_text
    existing.value_json = attribute_value
    existing.value_type = val_type
    existing.source_field_path = source_field_path[:512] if source_field_path else existing.source_field_path
    existing.is_unknown_field = is_unknown_field
    if confidence is not None:
        existing.confidence = confidence
    if observed_at is not None:
        existing.observed_at = _utc_or_none(observed_at)
    db.flush()
    return existing


def create_identity_alias(
    db: Session,
    *,
    case_id: str,
    primary_entity_id: str,
    alias_value: str,
    alias_type: str = "ALIAS",
    alias_entity_id: str | None = None,
    link_basis: str = "MANUAL",
    explanation: str = "",
    verification_status: str = "UNVERIFIED",
    confidence: float = 0.0,
    evidence_id: str | None = None,
    chunk_id: str | None = None,
    verified_by: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> IdentityAlias:
    primary = db.query(CanonicalEntity).filter_by(id=primary_entity_id, case_id=case_id).first()
    if not primary:
        raise ValueError("Primary entity does not exist in this case.")
    alias_entity = None
    if alias_entity_id:
        alias_entity = db.query(CanonicalEntity).filter_by(id=alias_entity_id, case_id=case_id).first()
        if not alias_entity:
            raise ValueError("Alias target entity does not exist in this case.")

    allowed, error_message = validate_alias_link(
        primary.entity_type,
        alias_entity.entity_type if alias_entity else alias_type,
        link_basis,
        verification_status=verification_status,
    )
    if not allowed:
        raise ValueError(error_message or "Invalid identity alias link.")

    norm_alias = normalize(alias_type, alias_value, from_mapped_field=True) or alias_value.strip()
    norm_alias_type = normalize_entity_type_name(alias_type) or "ALIAS"
    status = verification_status.strip().upper()

    existing = (
        db.query(IdentityAlias)
        .filter_by(
            case_id=case_id,
            primary_entity_id=primary_entity_id,
            alias_type=norm_alias_type,
            canonical_alias_value=norm_alias[:1024],
        )
        .first()
    )
    if existing:
        existing.alias_entity_id = alias_entity_id or existing.alias_entity_id
        existing.verification_status = status
        existing.confidence = confidence
        existing.link_basis = link_basis[:120]
        existing.explanation = explanation or existing.explanation
        if status == "VERIFIED":
            existing.verified_by = verified_by or existing.verified_by
            existing.verified_at = utcnow()
        db.flush()
        return existing

    alias = IdentityAlias(
        case_id=case_id,
        primary_entity_id=primary_entity_id,
        alias_entity_id=alias_entity_id,
        alias_type=norm_alias_type,
        alias_value=alias_value.strip()[:1024],
        canonical_alias_value=norm_alias[:1024],
        verification_status=status,
        confidence=confidence,
        link_basis=link_basis[:120],
        explanation=explanation,
        evidence_id=evidence_id,
        chunk_id=chunk_id,
        verified_by=verified_by if status == "VERIFIED" else None,
        verified_at=utcnow() if status == "VERIFIED" else None,
        metadata_json=metadata or {},
    )
    db.add(alias)
    db.flush()
    return alias


def verify_identity_alias(
    db: Session,
    *,
    case_id: str,
    alias_id: str,
    verification_status: str,
    verified_by: str,
    explanation: str | None = None,
) -> IdentityAlias:
    status = verification_status.strip().upper()
    if status not in ALLOWED_ALIAS_VERIFICATION_STATUSES:
        raise ValueError(f"Invalid verification status '{verification_status}'.")
    alias = db.query(IdentityAlias).filter_by(id=alias_id, case_id=case_id).first()
    if not alias:
        raise ValueError("Identity alias not found in this case.")
    alias.verification_status = status
    alias.verified_by = verified_by
    alias.verified_at = utcnow()
    if explanation is not None:
        alias.explanation = explanation
    db.flush()
    return alias


def list_identity_aliases(
    db: Session,
    *,
    case_id: str,
    entity_id: str | None = None,
    verification_status: str | None = None,
) -> list[IdentityAlias]:
    query = db.query(IdentityAlias).filter(IdentityAlias.case_id == case_id)
    if entity_id:
        query = query.filter(
            or_(IdentityAlias.primary_entity_id == entity_id, IdentityAlias.alias_entity_id == entity_id)
        )
    if verification_status:
        query = query.filter(IdentityAlias.verification_status == verification_status.strip().upper())
    return query.order_by(IdentityAlias.created_at.desc()).all()

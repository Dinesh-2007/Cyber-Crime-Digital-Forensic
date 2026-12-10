from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.models import CanonicalEntity, EventParticipant, InvestigationEvent
from app.services.extraction import MappedEntityCandidate, MappedExtractionResult, extract_from_mapped_record
from app.services.normalization import parse_timestamp

ALLOWED_EVENT_CLASSIFICATIONS: frozenset[str] = frozenset({"OBSERVED", "DERIVED", "INFERRED"})
ALLOWED_VERIFICATION_STATUSES: frozenset[str] = frozenset({"UNVERIFIED", "VERIFIED", "AMBIGUOUS", "DISPUTED"})

LOCATION_ENTITY_TYPES: frozenset[str] = frozenset(
    {"COORDINATES", "ADDRESS", "CITY", "COUNTRY", "NAMED_LOCATION", "GEOFENCE", "CELL_TOWER_ID"}
)


@dataclass
class EventParticipantSpec:
    entity_type: str
    canonical_value: str
    raw_value: str
    role: str = "PARTICIPANT"
    entity_id: str | None = None
    field_name: str | None = None
    confidence: float | None = None
    attributes: dict[str, Any] = field(default_factory=dict)


@dataclass
class InvestigationEventSpec:
    event_type: str
    title: str
    description: str
    event_category: str = "GENERAL"
    actor: EventParticipantSpec | None = None
    target: EventParticipantSpec | None = None
    participants: list[EventParticipantSpec] = field(default_factory=list)
    start_timestamp: datetime | None = None
    end_timestamp: datetime | None = None
    duration_seconds: float | None = None
    original_timezone: str | None = None
    timestamp_raw: str | None = None
    timestamp_precision: str | None = None
    location_text: str | None = None
    location_entity_type: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    communication_channel: str | None = None
    protocol: str | None = None
    amount: float | None = None
    currency: str | None = None
    status: str | None = None
    message_content: str | None = None
    attributes: dict[str, Any] = field(default_factory=dict)
    unknown_fields: dict[str, Any] = field(default_factory=dict)
    evidence_references: list[dict[str, Any]] = field(default_factory=list)
    verification_status: str = "UNVERIFIED"
    classification: str = "OBSERVED"
    confidence: float | None = None


def _utc_or_none(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _float_or_none(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(str(value).strip())
    except ValueError:
        return None


def _str_or_none(value: Any) -> str | None:
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned if cleaned else None


def _infer_event_type_and_category(
    event_properties: dict[str, Any],
    entities: list[MappedEntityCandidate],
    evidence_category: str | None = None,
) -> tuple[str, str]:
    explicit = event_properties.get("event_type") or event_properties.get("action")
    etypes = {item.entity_type for item in entities}

    category = "GENERAL"
    if event_properties.get("amount") is not None or etypes & {"TRANSACTION_ID", "UPI_ID", "BANK_ACCOUNT", "PAYMENT_REFERENCE"}:
        category = "FINANCIAL"
    elif "CALL" in etypes or event_properties.get("message_content") is not None or etypes & {"MESSAGE", "MESSAGE_ID", "CONVERSATION", "GROUP"}:
        category = "COMMUNICATION"
    elif etypes & {"IPV4", "IPV6", "SESSION_ID", "HOSTNAME", "COMPUTER_ID", "MAC_ADDRESS"}:
        category = "NETWORK_AUTH"
    elif etypes & LOCATION_ENTITY_TYPES:
        category = "LOCATION"
    elif etypes & {"FILE_PATH", "FILENAME", "FILE_HASH", "PROCESS", "APPLICATION"}:
        category = "DIGITAL_ARTIFACT"

    if explicit:
        cleaned = re.sub(r"[^A-Za-z0-9_]+", "_", str(explicit).strip().upper()).strip("_")
        if cleaned:
            return cleaned[:80], category

    if category == "FINANCIAL":
        return "FINANCIAL_EVENT", category
    if "CALL" in etypes or ({"PHONE"} <= etypes and event_properties.get("duration_seconds") is not None):
        return "COMMUNICATION_CALL", "COMMUNICATION"
    if category == "COMMUNICATION":
        return "COMMUNICATION_MESSAGE", category
    if category == "NETWORK_AUTH":
        return "NETWORK_OR_AUTH_EVENT", category
    if category == "LOCATION":
        return "LOCATION_OBSERVATION", category
    if category == "DIGITAL_ARTIFACT":
        return "ARTIFACT_ACTIVITY", category
    if evidence_category:
        cleaned_cat = re.sub(r"[^A-Za-z0-9_]+", "_", evidence_category.strip().upper()).strip("_")
        if cleaned_cat:
            return f"{cleaned_cat}_RECORD"[:80], cleaned_cat[:64]
    return "RECORD_OBSERVATION", "GENERAL"


def _to_participant(
    candidate: MappedEntityCandidate,
    entity_id_lookup: dict[tuple[str, str], str] | None = None,
) -> EventParticipantSpec:
    entity_id = entity_id_lookup.get((candidate.entity_type, candidate.canonical_value)) if entity_id_lookup else None
    return EventParticipantSpec(
        entity_type=candidate.entity_type,
        canonical_value=candidate.canonical_value,
        raw_value=candidate.raw_value,
        role=candidate.role,
        entity_id=entity_id,
        field_name=candidate.field_name,
        confidence=candidate.confidence,
        attributes=dict(candidate.attributes),
    )


def build_investigation_event_from_record(
    record: dict[str, Any],
    field_mappings: dict[str, str] | list[Any],
    *,
    evidence_id: str,
    evidence_filename: str,
    chunk_id: str | None = None,
    source_reference: str = "",
    chunk_text: str = "",
    observed_at: datetime | None = None,
    timestamp_raw: str | None = None,
    timestamp_precision: str | None = None,
    evidence_category: str | None = None,
    extraction_result: MappedExtractionResult | None = None,
    entity_id_lookup: dict[tuple[str, str], str] | None = None,
    classification: str = "OBSERVED",
    verification_status: str | None = None,
    namespace: str | None = None,
    default_region: str = "IN",
    default_timezone: str = "UTC",
    timestamp_formats: list[str] | None = None,
) -> InvestigationEventSpec:
    cls_val = classification.strip().upper()
    if cls_val not in ALLOWED_EVENT_CLASSIFICATIONS:
        raise ValueError(f"Unsupported event classification: {classification}")

    extracted = extraction_result or extract_from_mapped_record(
        record,
        field_mappings,
        chunk_text=chunk_text,
        namespace=namespace,
        default_region=default_region,
        timestamp_formats=timestamp_formats,
        default_timezone=default_timezone,
    )

    props = extracted.event_properties
    entities = extracted.entities

    # WHEN
    raw_start = props.get("start_timestamp") or props.get("timestamp") or props.get("event_time")
    raw_end = props.get("end_timestamp")
    start_ts: datetime | None = None
    end_ts: datetime | None = None
    orig_tz: str | None = _str_or_none(props.get("original_timezone") or props.get("timezone"))
    ts_raw: str | None = _str_or_none(props.get("timestamp_raw")) or timestamp_raw
    ts_precision: str | None = _str_or_none(props.get("timestamp_precision")) or timestamp_precision

    if isinstance(raw_start, datetime):
        start_ts = _utc_or_none(raw_start)
    elif raw_start is not None:
        parsed_start = parse_timestamp(raw_start, formats=timestamp_formats, default_timezone=default_timezone)
        if parsed_start:
            start_ts = parsed_start.utc_datetime
            orig_tz = orig_tz or parsed_start.original_timezone
            ts_raw = ts_raw or parsed_start.raw_value
            ts_precision = ts_precision or parsed_start.precision
    elif observed_at is not None:
        start_ts = _utc_or_none(observed_at)
        orig_tz = orig_tz or "UNKNOWN"

    if isinstance(raw_end, datetime):
        end_ts = _utc_or_none(raw_end)
    elif raw_end is not None:
        parsed_end = parse_timestamp(raw_end, formats=timestamp_formats, default_timezone=default_timezone)
        if parsed_end:
            end_ts = parsed_end.utc_datetime

    duration_seconds = _float_or_none(props.get("duration_seconds"))
    attributes: dict[str, Any] = {}
    if duration_seconds is None and start_ts is not None and end_ts is not None:
        duration_seconds = max(0.0, (end_ts - start_ts).total_seconds())
        attributes["duration_derived"] = True

    if start_ts is None:
        ts_precision = ts_precision or "UNKNOWN"

    # WHO
    participants = [_to_participant(candidate, entity_id_lookup) for candidate in entities]
    actor = next((p for p in participants if p.role == "ACTOR"), None)
    target = next((p for p in participants if p.role == "TARGET"), None)

    # WHERE
    lat = _float_or_none(props.get("latitude"))
    lng = _float_or_none(props.get("longitude"))
    location_participant = next((p for p in participants if p.entity_type in LOCATION_ENTITY_TYPES), None)
    location_text: str | None = location_participant.canonical_value if location_participant else None
    location_type: str | None = location_participant.entity_type if location_participant else None
    if location_participant and location_participant.entity_type == "COORDINATES" and (lat is None or lng is None):
        try:
            lat_part, lng_part = location_participant.canonical_value.split(",", 1)
            lat = float(lat_part)
            lng = float(lng_part)
        except ValueError:
            pass

    # WHAT & HOW
    event_type, event_category = _infer_event_type_and_category(props, entities, evidence_category=evidence_category)
    amount = _float_or_none(props.get("amount"))
    currency = _str_or_none(props.get("currency"))
    status = _str_or_none(props.get("status") or props.get("event_status"))
    message_content = _str_or_none(
        props.get("message_content") or props.get("body") or props.get("content") or props.get("text")
    )
    channel = _str_or_none(props.get("communication_channel"))
    protocol = _str_or_none(props.get("protocol"))
    if not channel:
        channel_entity = next((p for p in participants if p.entity_type == "COMMUNICATION_PLATFORM"), None)
        if channel_entity:
            channel = channel_entity.canonical_value

    reserved_prop_keys = {
        "start_timestamp",
        "end_timestamp",
        "timestamp",
        "event_time",
        "duration_seconds",
        "original_timezone",
        "timezone",
        "timestamp_raw",
        "timestamp_precision",
        "latitude",
        "longitude",
        "amount",
        "currency",
        "status",
        "event_status",
        "message_content",
        "body",
        "content",
        "text",
        "communication_channel",
        "protocol",
    }
    for key, val in props.items():
        if key not in reserved_prop_keys:
            attributes[key] = val

    unknown_fields = dict(extracted.unknown_attributes)

    # Verification status
    if verification_status:
        ver_status = verification_status.strip().upper()
        if ver_status not in ALLOWED_VERIFICATION_STATUSES:
            ver_status = "UNVERIFIED"
    else:
        has_ambiguous = any(
            isinstance(item, dict)
            and bool(item.get("ambiguous") or item.get("is_ambiguous"))
            and str(item.get("status") or "").upper() not in {"CONFIRMED", "APPROVED", "OVERRIDDEN"}
            for item in (field_mappings if isinstance(field_mappings, list) else [])
        )
        ver_status = "AMBIGUOUS" if has_ambiguous else "UNVERIFIED"

    snippet = re.sub(r"\s+", " ", chunk_text).strip()[:700] if chunk_text else ""
    if not snippet and message_content:
        snippet = message_content[:700]

    title_parts = [event_type.replace("_", " ").title()]
    if actor and target:
        title_parts.append(f"({actor.canonical_value} -> {target.canonical_value})")
    elif actor:
        title_parts.append(f"({actor.canonical_value})")
    elif evidence_filename:
        title_parts.append(f"in {evidence_filename}")
    title = " ".join(title_parts)[:240]

    evidence_ref = {
        "evidence_id": evidence_id,
        "evidence_filename": evidence_filename,
        "chunk_id": chunk_id,
        "source_reference": source_reference,
    }

    return InvestigationEventSpec(
        event_type=event_type,
        event_category=event_category,
        title=title,
        description=snippet,
        actor=actor,
        target=target,
        participants=participants,
        start_timestamp=start_ts,
        end_timestamp=end_ts,
        duration_seconds=duration_seconds,
        original_timezone=orig_tz,
        timestamp_raw=ts_raw,
        timestamp_precision=ts_precision,
        location_text=location_text,
        location_entity_type=location_type,
        latitude=lat,
        longitude=lng,
        communication_channel=channel,
        protocol=protocol,
        amount=amount,
        currency=currency,
        status=status,
        message_content=message_content,
        attributes=attributes,
        unknown_fields=unknown_fields,
        evidence_references=[evidence_ref],
        verification_status=ver_status,
        classification=cls_val,
    )


def build_investigation_event_from_chunk(
    *,
    evidence_id: str,
    evidence_filename: str,
    chunk_id: str | None,
    chunk_text: str,
    source_reference: str = "",
    observed_at: datetime | None = None,
    timestamp_raw: str | None = None,
    timestamp_precision: str | None = None,
    entities: list[MappedEntityCandidate] | None = None,
    entity_id_lookup: dict[tuple[str, str], str] | None = None,
    communication_channel: str | None = None,
    classification: str = "OBSERVED",
) -> InvestigationEventSpec:
    cls_val = classification.strip().upper()
    if cls_val not in ALLOWED_EVENT_CLASSIFICATIONS:
        raise ValueError(f"Unsupported event classification: {classification}")

    candidates = entities or []
    participants = [_to_participant(item, entity_id_lookup) for item in candidates]
    actor = next((p for p in participants if p.role == "ACTOR"), None)
    target = next((p for p in participants if p.role == "TARGET"), None)
    loc = next((p for p in participants if p.entity_type in LOCATION_ENTITY_TYPES), None)
    start_ts = _utc_or_none(observed_at)
    snippet = re.sub(r"\s+", " ", chunk_text).strip()[:700]
    event_type, event_category = _infer_event_type_and_category({}, candidates)

    return InvestigationEventSpec(
        event_type=event_type,
        event_category=event_category,
        title=f"Event recorded in {evidence_filename}"[:240],
        description=snippet,
        actor=actor,
        target=target,
        participants=participants,
        start_timestamp=start_ts,
        end_timestamp=None,
        duration_seconds=None,
        original_timezone="UNKNOWN" if start_ts is not None else None,
        timestamp_raw=timestamp_raw,
        timestamp_precision=timestamp_precision or ("UNKNOWN" if start_ts is None else "EXACT"),
        location_text=loc.canonical_value if loc else None,
        location_entity_type=loc.entity_type if loc else None,
        communication_channel=communication_channel,
        message_content=None,
        attributes={},
        unknown_fields={},
        evidence_references=[
            {
                "evidence_id": evidence_id,
                "evidence_filename": evidence_filename,
                "chunk_id": chunk_id,
                "source_reference": source_reference,
            }
        ],
        verification_status="UNVERIFIED",
        classification=cls_val,
    )


def compute_event_fingerprint(
    *,
    evidence_id: str,
    chunk_id: str | None,
    spec: InvestigationEventSpec,
    sequence_index: int = 0,
) -> str:
    payload = {
        "evidence_id": evidence_id,
        "chunk_id": chunk_id or "",
        "sequence_index": sequence_index,
        "event_type": spec.event_type,
        "classification": spec.classification,
        "start_timestamp": spec.start_timestamp.isoformat() if spec.start_timestamp else "",
        "source_reference": spec.evidence_references[0].get("source_reference", "") if spec.evidence_references else "",
        "actor": spec.actor.canonical_value if spec.actor else "",
        "target": spec.target.canonical_value if spec.target else "",
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:64]


def _resolve_entity_id(
    db: Session,
    case_id: str,
    participant: EventParticipantSpec | None,
    entity_id_lookup: dict[tuple[str, str], str] | None = None,
) -> str | None:
    if participant is None:
        return None
    if participant.entity_id:
        return participant.entity_id
    key = (participant.entity_type, participant.canonical_value)
    if entity_id_lookup and key in entity_id_lookup:
        return entity_id_lookup[key]
    row = (
        db.query(CanonicalEntity)
        .filter_by(case_id=case_id, entity_type=participant.entity_type, canonical_value=participant.canonical_value)
        .first()
    )
    return row.id if row else None


def persist_investigation_event(
    db: Session,
    *,
    case_id: str,
    evidence_id: str,
    chunk_id: str | None,
    spec: InvestigationEventSpec,
    legacy_event_id: str | None = None,
    event_fingerprint: str | None = None,
    sequence_index: int = 0,
    entity_id_lookup: dict[tuple[str, str], str] | None = None,
) -> InvestigationEvent:
    fingerprint = event_fingerprint or compute_event_fingerprint(
        evidence_id=evidence_id,
        chunk_id=chunk_id,
        spec=spec,
        sequence_index=sequence_index,
    )
    actor_entity_id = _resolve_entity_id(db, case_id, spec.actor, entity_id_lookup)
    target_entity_id = _resolve_entity_id(db, case_id, spec.target, entity_id_lookup)
    loc_participant = next((p for p in spec.participants if p.entity_type in LOCATION_ENTITY_TYPES), None)
    location_entity_id = _resolve_entity_id(db, case_id, loc_participant, entity_id_lookup)
    source_ref = ""
    if spec.evidence_references:
        source_ref = str(spec.evidence_references[0].get("source_reference") or "")[:255]

    existing = (
        db.query(InvestigationEvent)
        .filter_by(case_id=case_id, evidence_id=evidence_id, event_fingerprint=fingerprint)
        .first()
    )
    if existing is None:
        event = InvestigationEvent(
            case_id=case_id,
            evidence_id=evidence_id,
            chunk_id=chunk_id,
            legacy_event_id=legacy_event_id,
            event_fingerprint=fingerprint,
            event_type=spec.event_type[:80],
            event_category=spec.event_category[:64],
            title=spec.title[:240],
            description=spec.description,
            status=spec.status[:64] if spec.status else None,
            amount=spec.amount,
            currency=spec.currency[:16] if spec.currency else None,
            message_content=spec.message_content,
            actor_entity_id=actor_entity_id,
            target_entity_id=target_entity_id,
            actor_label=spec.actor.canonical_value[:512] if spec.actor else None,
            target_label=spec.target.canonical_value[:512] if spec.target else None,
            start_timestamp=spec.start_timestamp,
            end_timestamp=spec.end_timestamp,
            duration_seconds=spec.duration_seconds,
            original_timezone=spec.original_timezone[:64] if spec.original_timezone else None,
            timestamp_raw=spec.timestamp_raw[:120] if spec.timestamp_raw else None,
            timestamp_precision=(spec.timestamp_precision or "UNKNOWN")[:24],
            location_entity_id=location_entity_id,
            location_label=spec.location_text[:512] if spec.location_text else None,
            latitude=spec.latitude,
            longitude=spec.longitude,
            communication_channel=spec.communication_channel[:120] if spec.communication_channel else None,
            protocol=spec.protocol[:64] if spec.protocol else None,
            classification=spec.classification,
            verification_status=spec.verification_status,
            confidence=spec.confidence,
            source_reference=source_ref,
            evidence_references=spec.evidence_references,
            attributes=spec.attributes,
            unknown_fields=spec.unknown_fields,
        )
        db.add(event)
        db.flush()
    else:
        event = existing
        event.chunk_id = chunk_id
        event.legacy_event_id = legacy_event_id or event.legacy_event_id
        event.event_type = spec.event_type[:80]
        event.event_category = spec.event_category[:64]
        event.title = spec.title[:240]
        event.description = spec.description
        event.status = spec.status[:64] if spec.status else None
        event.amount = spec.amount
        event.currency = spec.currency[:16] if spec.currency else None
        event.message_content = spec.message_content
        event.actor_entity_id = actor_entity_id
        event.target_entity_id = target_entity_id
        event.actor_label = spec.actor.canonical_value[:512] if spec.actor else None
        event.target_label = spec.target.canonical_value[:512] if spec.target else None
        event.start_timestamp = spec.start_timestamp
        event.end_timestamp = spec.end_timestamp
        event.duration_seconds = spec.duration_seconds
        event.original_timezone = spec.original_timezone[:64] if spec.original_timezone else None
        event.timestamp_raw = spec.timestamp_raw[:120] if spec.timestamp_raw else None
        event.timestamp_precision = (spec.timestamp_precision or "UNKNOWN")[:24]
        event.location_entity_id = location_entity_id
        event.location_label = spec.location_text[:512] if spec.location_text else None
        event.latitude = spec.latitude
        event.longitude = spec.longitude
        event.communication_channel = spec.communication_channel[:120] if spec.communication_channel else None
        event.protocol = spec.protocol[:64] if spec.protocol else None
        event.classification = spec.classification
        event.verification_status = spec.verification_status
        event.confidence = spec.confidence
        event.source_reference = source_ref
        event.evidence_references = spec.evidence_references
        event.attributes = spec.attributes
        event.unknown_fields = spec.unknown_fields
        db.query(EventParticipant).filter(EventParticipant.event_id == event.id).delete(synchronize_session=False)
        db.flush()

    seen_participants: set[tuple[str | None, str, str]] = set()
    for participant in spec.participants:
        resolved_id = _resolve_entity_id(db, case_id, participant, entity_id_lookup)
        dedupe_key = (resolved_id, participant.role, participant.canonical_value)
        if dedupe_key in seen_participants:
            continue
        seen_participants.add(dedupe_key)
        # Enforce unique (event_id, entity_id, role) when entity_id is non-null.
        if resolved_id is not None and any(
            existing_id == resolved_id and existing_role == participant.role for existing_id, existing_role, _ in seen_participants - {dedupe_key}
        ):
            continue
        db.add(
            EventParticipant(
                case_id=case_id,
                event_id=event.id,
                entity_id=resolved_id,
                role=participant.role[:64],
                participant_label=participant.canonical_value[:512],
                entity_type=participant.entity_type[:64],
                source_field=participant.field_name[:255] if participant.field_name else None,
                confidence=participant.confidence,
                attributes=participant.attributes,
            )
        )
    db.flush()
    return event

from __future__ import annotations

import math
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.models import (
    CanonicalEntity,
    EntityAttribute,
    EntityOccurrence,
    EntityType,
    Evidence,
    FieldDefinition,
    FieldMapping,
    Finding,
    FindingSupport,
    InvestigationEvent,
    Relationship,
)
from app.services.risk_scoring import risk_level_for_score, score_entity

PRIMARY_CATEGORIES: tuple[tuple[str, str], ...] = (
    ("ALL", "All Parameters"),
    ("IDENTITY", "Identity"),
    ("NETWORK", "Network"),
    ("FINANCIAL", "Financial"),
    ("DEVICE", "Device"),
    ("COMMUNICATION", "Communication"),
    ("FILE_FORENSICS", "File Forensics"),
    ("EVENTS", "Events"),
    ("TEMPORAL", "Temporal"),
    ("TRAFFIC_STATISTICS", "Traffic Statistics"),
    ("RESEARCH_ATTRIBUTES", "Research Attributes"),
    ("CUSTOM_PARAMETERS", "Custom Parameters"),
)

PRIMARY_CATEGORY_LABELS: dict[str, str] = dict(PRIMARY_CATEGORIES)

_SUBCATEGORY_TO_PRIMARY: dict[str, str] = {
    # Identity
    "PERSON": "IDENTITY",
    "PERSON_NAME": "IDENTITY",
    "USERNAME": "IDENTITY",
    "USER_ID": "IDENTITY",
    "USER_IDENTIFIER": "IDENTITY",
    "EMPLOYEE_ID": "IDENTITY",
    "EMAIL": "IDENTITY",
    "PHONE": "IDENTITY",
    "ORGANIZATION": "IDENTITY",
    "CONTACT_ID": "IDENTITY",
    "ACCOUNT_ID": "IDENTITY",
    "ACTOR": "IDENTITY",
    "TARGET": "IDENTITY",
    # Network
    "IPV4": "NETWORK",
    "IPV6": "NETWORK",
    "IP_ADDRESS": "NETWORK",
    "SOURCE_IP": "NETWORK",
    "DESTINATION_IP": "NETWORK",
    "MAC_ADDRESS": "NETWORK",
    "PORT": "NETWORK",
    "SOURCE_PORT": "NETWORK",
    "DESTINATION_PORT": "NETWORK",
    "URL": "NETWORK",
    "DOMAIN": "NETWORK",
    "PROTOCOL": "NETWORK",
    "HOSTNAME": "NETWORK",
    "SOURCE_HOST": "NETWORK",
    "DESTINATION_HOST": "NETWORK",
    "CELL_TOWER_ID": "NETWORK",
    "COORDINATES": "NETWORK",
    "ADDRESS": "NETWORK",
    "CITY": "NETWORK",
    "COUNTRY": "NETWORK",
    "NAMED_LOCATION": "NETWORK",
    "GEOFENCE": "NETWORK",
    "LATITUDE": "NETWORK",
    "LONGITUDE": "NETWORK",
    # Financial
    "TRANSACTION_ID": "FINANCIAL",
    "UPI_ID": "FINANCIAL",
    "BANK_ACCOUNT": "FINANCIAL",
    "AMOUNT": "FINANCIAL",
    "CURRENCY": "FINANCIAL",
    "SENDER_ACCOUNT": "FINANCIAL",
    "RECEIVER_ACCOUNT": "FINANCIAL",
    "BALANCE": "FINANCIAL",
    "PAYMENT_REFERENCE": "FINANCIAL",
    "MERCHANT": "FINANCIAL",
    "BENEFICIARY": "FINANCIAL",
    # Device
    "DEVICE_ID": "DEVICE",
    "COMPUTER_ID": "DEVICE",
    "IMEI": "DEVICE",
    "IMSI": "DEVICE",
    "OPERATING_SYSTEM": "DEVICE",
    "OS": "DEVICE",
    "BROWSER": "DEVICE",
    "USER_AGENT": "DEVICE",
    "PROCESS": "DEVICE",
    "APPLICATION": "DEVICE",
    # Communication
    "SENDER": "COMMUNICATION",
    "RECIPIENT": "COMMUNICATION",
    "CALLER": "COMMUNICATION",
    "RECEIVER": "COMMUNICATION",
    "SENDER_EMAIL": "COMMUNICATION",
    "RECEIVER_EMAIL": "COMMUNICATION",
    "CC": "COMMUNICATION",
    "BCC": "COMMUNICATION",
    "MESSAGE": "COMMUNICATION",
    "MESSAGE_CONTENT": "COMMUNICATION",
    "SUBJECT": "COMMUNICATION",
    "ATTACHMENT": "COMMUNICATION",
    "GROUP": "COMMUNICATION",
    "GROUP_ID": "COMMUNICATION",
    "CONVERSATION": "COMMUNICATION",
    "CONVERSATION_ID": "COMMUNICATION",
    "MESSAGE_ID": "COMMUNICATION",
    "COMMUNICATION_PLATFORM": "COMMUNICATION",
    "CHANNEL": "COMMUNICATION",
    # File Forensics
    "FILENAME": "FILE_FORENSICS",
    "FILE_PATH": "FILE_FORENSICS",
    "FILE_TYPE": "FILE_FORENSICS",
    "FILE_SIZE": "FILE_FORENSICS",
    "SIZE": "FILE_FORENSICS",
    "HASH": "FILE_FORENSICS",
    "FILE_HASH": "FILE_FORENSICS",
    "METADATA": "FILE_FORENSICS",
    "DIGITAL_ARTIFACT": "FILE_FORENSICS",
    # Events
    "EVENT_ID": "EVENTS",
    "EVENT_TYPE": "EVENTS",
    "ACTIVITY": "EVENTS",
    "ACTION": "EVENTS",
    "LOGIN_STATUS": "EVENTS",
    "SESSION_ID": "EVENTS",
    "STATUS": "EVENTS",
    "EVENT_STATUS": "EVENTS",
    "CALL": "EVENTS",
    "CALL_ID": "EVENTS",
    # Temporal
    "TIMESTAMP": "TEMPORAL",
    "DATE": "TEMPORAL",
    "START_TIME": "TEMPORAL",
    "START_TIMESTAMP": "TEMPORAL",
    "END_TIME": "TEMPORAL",
    "END_TIMESTAMP": "TEMPORAL",
    "DURATION": "TEMPORAL",
    "DURATION_SECONDS": "TEMPORAL",
    "TIMEZONE": "TEMPORAL",
    "ORIGINAL_TIMEZONE": "TEMPORAL",
    # Traffic Statistics
    "BYTES": "TRAFFIC_STATISTICS",
    "BYTES_IN": "TRAFFIC_STATISTICS",
    "BYTES_OUT": "TRAFFIC_STATISTICS",
    "SBYTES": "TRAFFIC_STATISTICS",
    "DBYTES": "TRAFFIC_STATISTICS",
    "PACKETS": "TRAFFIC_STATISTICS",
    "SPKTS": "TRAFFIC_STATISTICS",
    "DPKTS": "TRAFFIC_STATISTICS",
    "TTL": "TRAFFIC_STATISTICS",
    "PACKET_LOSS": "TRAFFIC_STATISTICS",
    "CONNECTION_COUNT": "TRAFFIC_STATISTICS",
    # Research Attributes
    "ATTACK_CAT": "RESEARCH_ATTRIBUTES",
    "LABEL": "RESEARCH_ATTRIBUTES",
    "ISFRAUD": "RESEARCH_ATTRIBUTES",
    "IS_FRAUD": "RESEARCH_ATTRIBUTES",
    "ISFLAGGEDFRAUD": "RESEARCH_ATTRIBUTES",
    "IS_FLAGGED_FRAUD": "RESEARCH_ATTRIBUTES",
    "STTL": "RESEARCH_ATTRIBUTES",
    "DTTL": "RESEARCH_ATTRIBUTES",
    "VECTOR": "RESEARCH_ATTRIBUTES",
    "CT_STATE_TTL": "RESEARCH_ATTRIBUTES",
    "OLDBALANCEORG": "RESEARCH_ATTRIBUTES",
    "NEWBALANCEORIG": "RESEARCH_ATTRIBUTES",
    "OLDBALANCEDEST": "RESEARCH_ATTRIBUTES",
    "NEWBALANCEDEST": "RESEARCH_ATTRIBUTES",
    "RED_TEAM": "RESEARCH_ATTRIBUTES",
    "ORIENTATION": "RESEARCH_ATTRIBUTES",
}

_ENTITY_CATEGORY_TO_PRIMARY: dict[str, str] = {
    "IDENTITY": "IDENTITY",
    "COMMUNICATION": "COMMUNICATION",
    "DEVICE & NETWORK": "NETWORK",
    "DEVICE_NETWORK": "NETWORK",
    "FINANCIAL": "FINANCIAL",
    "LOCATION": "NETWORK",
    "DIGITAL ARTIFACTS": "FILE_FORENSICS",
    "DIGITAL_ARTIFACTS": "FILE_FORENSICS",
    "CUSTOM": "CUSTOM_PARAMETERS",
}

_FIELD_TOKEN_HINTS: tuple[tuple[tuple[str, ...], str, str], ...] = (
    (("attack_cat", "isfraud", "isflaggedfraud", "sttl", "dttl", "oldbalance", "newbalance", "red_team"), "RESEARCH_ATTRIBUTES", "RESEARCH_ATTRIBUTE"),
    (("sbytes", "dbytes", "bytes_in", "bytes_out", "byte_count", "bytes"), "TRAFFIC_STATISTICS", "BYTES"),
    (("spkts", "dpkts", "packet_count", "packets"), "TRAFFIC_STATISTICS", "PACKETS"),
    (("packet_loss",), "TRAFFIC_STATISTICS", "PACKET_LOSS"),
    (("connection_count", "conn_count"), "TRAFFIC_STATISTICS", "CONNECTION_COUNT"),
    (("ttl",), "TRAFFIC_STATISTICS", "TTL"),
    (("employee_id", "emp_id"), "IDENTITY", "EMPLOYEE_ID"),
    (("src_ip", "source_ip", "saddr", "client_ip"), "NETWORK", "SOURCE_IP"),
    (("dst_ip", "dest_ip", "destination_ip", "daddr", "server_ip"), "NETWORK", "DESTINATION_IP"),
    (("src_port", "source_port", "sport"), "NETWORK", "SOURCE_PORT"),
    (("dst_port", "dest_port", "destination_port", "dport"), "NETWORK", "DESTINATION_PORT"),
    (("port",), "NETWORK", "PORT"),
    (("proto", "protocol"), "NETWORK", "PROTOCOL"),
    (("os", "operating_system"), "DEVICE", "OPERATING_SYSTEM"),
    (("browser", "user_agent"), "DEVICE", "BROWSER"),
    (("file_type", "mime_type"), "FILE_FORENSICS", "FILE_TYPE"),
    (("file_size", "byte_size"), "FILE_FORENSICS", "FILE_SIZE"),
    (("login_status", "auth_status"), "EVENTS", "LOGIN_STATUS"),
    (("activity",), "EVENTS", "ACTIVITY"),
    (("action",), "EVENTS", "ACTION"),
    (("balance",), "FINANCIAL", "BALANCE"),
    (("amount",), "FINANCIAL", "AMOUNT"),
    (("currency",), "FINANCIAL", "CURRENCY"),
    (("duration",), "TEMPORAL", "DURATION"),
    (("timestamp", "event_time", "occurred_at"), "TEMPORAL", "TIMESTAMP"),
)


@dataclass
class EntityFilterParams:
    categories: list[str] = field(default_factory=list)
    subcategories: list[str] = field(default_factory=list)
    record_kind: str = "ALL"
    evidence_ids: list[str] = field(default_factory=list)
    datasets: list[str] = field(default_factory=list)
    date_from: datetime | None = None
    date_to: datetime | None = None
    validation_statuses: list[str] = field(default_factory=list)
    mapping_statuses: list[str] = field(default_factory=list)
    extraction_methods: list[str] = field(default_factory=list)
    min_occurrences: int | None = None
    max_occurrences: int | None = None
    connectivity: str = "ALL"
    match_mode: str = "PARTIAL"
    search: str | None = None
    num_min: float | None = None
    num_max: float | None = None
    suspicious: str = "ALL"
    sort_by: str = "occurrences"
    sort_dir: str = "desc"
    page: int = 1
    page_size: int = 50


def _utc_or_none(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _normalize_token(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]+", "_", value.strip().upper()).strip("_")


def _try_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def classify_parameter(
    raw_type_or_name: str,
    *,
    entity_category: str | None = None,
    is_unknown_field: bool = False,
) -> tuple[str, str]:
    """Resolve (primary_category_key, subcategory_key) for any entity type or attribute name."""
    norm = _normalize_token(raw_type_or_name)
    if norm in _SUBCATEGORY_TO_PRIMARY:
        return _SUBCATEGORY_TO_PRIMARY[norm], norm

    lower_raw = raw_type_or_name.strip().lower()
    for tokens, primary, subcat in _FIELD_TOKEN_HINTS:
        if any(token == lower_raw or token in lower_raw for token in tokens):
            # Keep exact normalized field name as subcategory for research/traffic parameters.
            return primary, norm or subcat

    if is_unknown_field:
        return "CUSTOM_PARAMETERS", norm or "CUSTOM"

    if entity_category:
        mapped_primary = _ENTITY_CATEGORY_TO_PRIMARY.get(entity_category.strip().upper())
        if mapped_primary:
            return mapped_primary, norm or "CUSTOM"

    return "CUSTOM_PARAMETERS", norm or "CUSTOM"


def detect_dataset_label(evidence: Evidence, field_names: set[str]) -> str:
    """Infer dataset family strictly from uploaded evidence metadata and discovered field names."""
    fname = (evidence.original_filename or "").lower()
    ecat = (evidence.evidence_category or "").upper()
    lower_fields = {f.lower() for f in field_names}

    if "unsw" in fname or {"sttl", "dttl", "attack_cat"} & lower_fields or {"sbytes", "dbytes"} <= lower_fields:
        return "UNSW-NB15"
    if "paysim" in fname or {"nameorig", "namedest", "isfraud", "isflaggedfraud", "oldbalanceorg"} & lower_fields:
        return "PaySim"
    if "cert" in fname or {"employee_id", "pc", "activity"} <= lower_fields or "insider" in fname:
        return "CERT Insider Threat"
    if "lanl" in fname or {"src_comp", "dst_comp", "auth_type"} & lower_fields:
        return "LANL Cybersecurity Events"
    if "cicids" in fname or {"flow_duration", "total_fwd_packets"} & lower_fields:
        return "CICIDS"
    if "ton_iot" in fname or "toniot" in fname:
        return "TON_IoT"
    if "whatsapp" in fname or "telegram" in fname or ecat == "STRUCTURED_COMMUNICATION":
        return "WhatsApp / Telegram"
    if ecat == "FINANCIAL_RECORD" or {"utr", "iban", "bank_account", "upi_id"} & lower_fields:
        return "Bank Transaction Records"
    if ecat and ecat != "UNKNOWN":
        return ecat.replace("_", " ").title()
    return "Custom / Unseen Dataset"


def _build_case_parameter_records(db: Session, case_id: str) -> list[dict[str, Any]]:
    evidences = {row.id: row for row in db.query(Evidence).filter(Evidence.case_id == case_id).all()}
    field_defs_by_ev: dict[str, set[str]] = defaultdict(set)
    for fdef in db.query(FieldDefinition).filter(FieldDefinition.case_id == case_id).all():
        field_defs_by_ev[fdef.evidence_id].add(fdef.field_name)

    dataset_by_ev = {
        ev_id: detect_dataset_label(ev, field_defs_by_ev.get(ev_id, set())) for ev_id, ev in evidences.items()
    }

    mappings_by_ev_field: dict[tuple[str, str], FieldMapping] = {}
    for fmap in db.query(FieldMapping).filter(FieldMapping.case_id == case_id).all():
        mappings_by_ev_field[(fmap.evidence_id, fmap.source_field_name)] = fmap
        mappings_by_ev_field[(fmap.evidence_id, fmap.source_field_path)] = fmap

    entity_types_by_code = {row.code: row for row in db.query(EntityType).all()}

    active_finding_severities: dict[str, list[str]] = defaultdict(list)
    for fs, finding in (
        db.query(FindingSupport, Finding)
        .join(Finding, FindingSupport.finding_id == Finding.id)
        .filter(Finding.case_id == case_id, Finding.status != "DISMISSED", FindingSupport.entity_id.is_not(None))
        .all()
    ):
        if fs.entity_id:
            active_finding_severities[fs.entity_id].append(finding.severity)
    active_finding_entity_ids: set[str] = set(active_finding_severities.keys())
    malicious_ev_ids: set[str] = {
        ev_id for ev_id, ev in evidences.items() if ev.vt_status == "MALICIOUS" or (ev.vt_malicious_count or 0) > 0
    }

    rel_counts: dict[str, int] = defaultdict(int)
    for rel in db.query(Relationship).filter(Relationship.case_id == case_id).all():
        rel_counts[rel.source_entity_id] += 1
        rel_counts[rel.target_entity_id] += 1

    occ_by_entity: dict[str, list[EntityOccurrence]] = defaultdict(list)
    for occ in db.query(EntityOccurrence).filter(EntityOccurrence.case_id == case_id).all():
        occ_by_entity[occ.entity_id].append(occ)

    records: list[dict[str, Any]] = []

    # 1) Correlatable CanonicalEntity rows
    entities = db.query(CanonicalEntity).filter(CanonicalEntity.case_id == case_id).all()
    for entity in entities:
        occs = occ_by_entity.get(entity.id, [])
        ev_ids = sorted({o.evidence_id for o in occs})
        ev_filenames = [evidences[eid].original_filename for eid in ev_ids if eid in evidences]
        datasets = sorted({dataset_by_ev[eid] for eid in ev_ids if eid in dataset_by_ev})
        methods = sorted({o.extraction_method for o in occs if o.extraction_method}) or ["UNKNOWN"]

        canonical_fields = [o.canonical_field for o in occs if o.canonical_field]
        raw_type = canonical_fields[0] if len(set(canonical_fields)) == 1 and canonical_fields[0] in {
            "SOURCE_IP",
            "DESTINATION_IP",
            "SENDER_ACCOUNT",
            "RECEIVER_ACCOUNT",
            "CALLER",
            "RECEIVER",
        } else entity.entity_type

        et_row = entity_types_by_code.get(entity.entity_type)
        entity_cat = entity.category or (et_row.category if et_row else None)
        primary_cat, subcat = classify_parameter(raw_type, entity_category=entity_cat, is_unknown_field=False)

        map_statuses: set[str] = set()
        for o in occs:
            if o.field_name and (o.evidence_id, o.field_name) in mappings_by_ev_field:
                map_statuses.add(mappings_by_ev_field[(o.evidence_id, o.field_name)].status)
        if not map_statuses:
            map_statuses.add("REGEX_EXTRACTED" if "REGEX" in methods else "UNMAPPED")

        rel_count = rel_counts.get(entity.id, 0)
        is_suspicious = entity.id in active_finding_entity_ids
        occ_total = len(occs) if occs else (entity.occurrence_count or 0)
        ent_risk_score, ent_risk_level = score_entity(
            None,
            entity,
            active_finding_severities=active_finding_severities.get(entity.id, []),
            relationship_count=rel_count,
            vt_malicious_evidence_count=len(set(ev_ids) & malicious_ev_ids),
            occurrence_count=occ_total,
            evidence_count=len(ev_ids),
        )
        obs_times = [_utc_or_none(o.observed_at) for o in occs if o.observed_at]
        first_seen = _utc_or_none(entity.first_seen_at) or (min(obs_times) if obs_times else None)
        last_seen = _utc_or_none(entity.last_seen_at) or (max(obs_times) if obs_times else None)

        records.append(
            {
                "id": entity.id,
                "record_kind": "ENTITY",
                "primary_category": primary_cat,
                "primary_category_label": PRIMARY_CATEGORY_LABELS.get(primary_cat, primary_cat),
                "subcategory": subcat,
                "entity_type": entity.entity_type,
                "value": entity.canonical_value,
                "canonical_value": entity.canonical_value,
                "display_value": entity.display_value,
                "numeric_value": _try_float(entity.canonical_value),
                "entity_id": entity.id,
                "evidence_id": ev_ids[0] if ev_ids else None,
                "evidence_ids": ev_ids,
                "evidence_filename": ev_filenames[0] if ev_filenames else "",
                "evidence_filenames": ev_filenames,
                "evidence_count": len(ev_ids),
                "dataset": datasets[0] if datasets else "Custom / Unseen Dataset",
                "datasets": datasets or ["Custom / Unseen Dataset"],
                "validation_status": "VERIFIED" if entity.is_verified else "UNVERIFIED",
                "mapping_status": sorted(map_statuses)[0],
                "mapping_statuses": sorted(map_statuses),
                "extraction_method": methods[0],
                "extraction_methods": methods,
                "occurrence_count": occ_total,
                "relationship_count": rel_count,
                "is_connected": rel_count > 0,
                "is_suspicious": is_suspicious,
                "risk_score": ent_risk_score,
                "risk_level": ent_risk_level,
                "first_seen_at": first_seen,
                "last_seen_at": last_seen,
                "source_field_path": occs[0].field_name if occs else None,
                "is_unknown_field": False,
                "chunk_id": occs[0].chunk_id if occs else None,
            }
        )

    # 2) Ordinary EntityAttribute & Custom / Event-property records
    seen_attr_keys: set[tuple[str | None, str | None, str, str]] = set()
    grouped_attrs: dict[tuple[str, str, str | None, str], dict[str, Any]] = {}

    attr_rows = db.query(EntityAttribute).filter(EntityAttribute.case_id == case_id).all()
    for attr in attr_rows:
        seen_attr_keys.add((attr.evidence_id, attr.chunk_id, attr.attribute_name, str(attr.attribute_value or "")))
        val_str = str(attr.attribute_value) if attr.attribute_value is not None else (
            str(attr.value_json) if attr.value_json is not None else ""
        )
        if not val_str.strip():
            continue
        ev = evidences.get(attr.evidence_id) if attr.evidence_id else None
        primary_cat, subcat = classify_parameter(
            attr.attribute_name,
            is_unknown_field=bool(attr.is_unknown_field),
        )
        fmap = mappings_by_ev_field.get((attr.evidence_id or "", attr.source_field_path or attr.attribute_name))
        map_status = fmap.status if fmap else ("UNMAPPED" if attr.is_unknown_field else "SUGGESTED")
        gkey = (primary_cat, subcat, attr.evidence_id, val_str)
        obs = _utc_or_none(attr.observed_at)
        if gkey not in grouped_attrs:
            ds = dataset_by_ev.get(attr.evidence_id, "Custom / Unseen Dataset") if attr.evidence_id else "Custom / Unseen Dataset"
            attr_suspicious = bool(attr.entity_id and attr.entity_id in active_finding_entity_ids)
            attr_risk_score = 15 if attr_suspicious else 0
            grouped_attrs[gkey] = {
                "id": f"attr:{attr.id}",
                "record_kind": "ATTRIBUTE",
                "primary_category": primary_cat,
                "primary_category_label": PRIMARY_CATEGORY_LABELS.get(primary_cat, primary_cat),
                "subcategory": subcat,
                "entity_type": subcat,
                "value": val_str,
                "canonical_value": val_str,
                "display_value": val_str,
                "numeric_value": _try_float(val_str),
                "entity_id": attr.entity_id,
                "evidence_id": attr.evidence_id,
                "evidence_ids": [attr.evidence_id] if attr.evidence_id else [],
                "evidence_filename": ev.original_filename if ev else "",
                "evidence_filenames": [ev.original_filename] if ev else [],
                "evidence_count": 1 if attr.evidence_id else 0,
                "dataset": ds,
                "datasets": [ds],
                "validation_status": "UNVERIFIED",
                "mapping_status": map_status,
                "mapping_statuses": [map_status],
                "extraction_method": "MAPPED_FIELD" if not attr.is_unknown_field else "UNMAPPED_ATTRIBUTE",
                "extraction_methods": ["MAPPED_FIELD" if not attr.is_unknown_field else "UNMAPPED_ATTRIBUTE"],
                "occurrence_count": 1,
                "relationship_count": 0,
                "is_connected": False,
                "is_suspicious": attr_suspicious,
                "risk_score": attr_risk_score,
                "risk_level": risk_level_for_score(attr_risk_score),
                "first_seen_at": obs,
                "last_seen_at": obs,
                "source_field_path": attr.source_field_path or attr.attribute_name,
                "is_unknown_field": bool(attr.is_unknown_field),
                "chunk_id": attr.chunk_id,
            }
        else:
            entry = grouped_attrs[gkey]
            entry["occurrence_count"] += 1
            if obs is not None:
                if entry["first_seen_at"] is None or obs < entry["first_seen_at"]:
                    entry["first_seen_at"] = obs
                if entry["last_seen_at"] is None or obs > entry["last_seen_at"]:
                    entry["last_seen_at"] = obs

    # Include InvestigationEvent unknown_fields and scalar event properties not already stored as EntityAttribute.
    events = db.query(InvestigationEvent).filter(InvestigationEvent.case_id == case_id).all()
    for ev_row in events:
        ev = evidences.get(ev_row.evidence_id)
        ds = dataset_by_ev.get(ev_row.evidence_id, "Custom / Unseen Dataset")
        obs = _utc_or_none(ev_row.start_timestamp)

        prop_pairs: list[tuple[str, Any, bool]] = []
        if ev_row.amount is not None:
            prop_pairs.append(("AMOUNT", ev_row.amount, False))
        if ev_row.currency:
            prop_pairs.append(("CURRENCY", ev_row.currency, False))
        if ev_row.status:
            prop_pairs.append(("STATUS", ev_row.status, False))
        if ev_row.duration_seconds is not None:
            prop_pairs.append(("DURATION_SECONDS", ev_row.duration_seconds, False))
        if ev_row.protocol:
            prop_pairs.append(("PROTOCOL", ev_row.protocol, False))
        if ev_row.start_timestamp is not None:
            prop_pairs.append(("TIMESTAMP", ev_row.timestamp_raw or ev_row.start_timestamp.isoformat(), False))
        for k, v in (ev_row.attributes or {}).items():
            if k != "duration_derived" and v is not None:
                prop_pairs.append((str(k), v, False))
        for k, v in (ev_row.unknown_fields or {}).items():
            if v is not None:
                prop_pairs.append((str(k), v, True))

        for prop_name, prop_val, is_unk in prop_pairs:
            val_str = str(prop_val).strip()
            if not val_str:
                continue
            if (ev_row.evidence_id, ev_row.chunk_id, prop_name, val_str) in seen_attr_keys:
                continue
            primary_cat, subcat = classify_parameter(prop_name, is_unknown_field=is_unk)
            fmap = mappings_by_ev_field.get((ev_row.evidence_id, prop_name))
            map_status = fmap.status if fmap else ("UNMAPPED" if is_unk else "CONFIRMED")
            gkey = (primary_cat, subcat, ev_row.evidence_id, val_str)
            if gkey not in grouped_attrs:
                method = "UNMAPPED_ATTRIBUTE" if is_unk else "EVENT_PROPERTY"
                evprop_suspicious = bool(ev_row.actor_entity_id and ev_row.actor_entity_id in active_finding_entity_ids)
                evprop_risk_score = 15 if evprop_suspicious else 0
                grouped_attrs[gkey] = {
                    "id": f"evprop:{ev_row.id}:{subcat}:{len(grouped_attrs)}",
                    "record_kind": "ATTRIBUTE",
                    "primary_category": primary_cat,
                    "primary_category_label": PRIMARY_CATEGORY_LABELS.get(primary_cat, primary_cat),
                    "subcategory": subcat,
                    "entity_type": subcat,
                    "value": val_str,
                    "canonical_value": val_str,
                    "display_value": val_str,
                    "numeric_value": _try_float(val_str),
                    "entity_id": ev_row.actor_entity_id,
                    "evidence_id": ev_row.evidence_id,
                    "evidence_ids": [ev_row.evidence_id],
                    "evidence_filename": ev.original_filename if ev else "",
                    "evidence_filenames": [ev.original_filename] if ev else [],
                    "evidence_count": 1,
                    "dataset": ds,
                    "datasets": [ds],
                    "validation_status": ev_row.verification_status or "UNVERIFIED",
                    "mapping_status": map_status,
                    "mapping_statuses": [map_status],
                    "extraction_method": method,
                    "extraction_methods": [method],
                    "occurrence_count": 1,
                    "relationship_count": 0,
                    "is_connected": False,
                    "is_suspicious": evprop_suspicious,
                    "risk_score": evprop_risk_score,
                    "risk_level": risk_level_for_score(evprop_risk_score),
                    "first_seen_at": obs,
                    "last_seen_at": obs,
                    "source_field_path": prop_name,
                    "is_unknown_field": is_unk,
                    "chunk_id": ev_row.chunk_id,
                }
            else:
                entry = grouped_attrs[gkey]
                entry["occurrence_count"] += 1
                if obs is not None:
                    if entry["first_seen_at"] is None or obs < entry["first_seen_at"]:
                        entry["first_seen_at"] = obs
                    if entry["last_seen_at"] is None or obs > entry["last_seen_at"]:
                        entry["last_seen_at"] = obs

    records.extend(grouped_attrs.values())
    return records


def _apply_filters(records: list[dict[str, Any]], filters: EntityFilterParams) -> list[dict[str, Any]]:
    cat_filter = {_normalize_token(c) for c in filters.categories if c and _normalize_token(c) != "ALL"}
    sub_filter = {_normalize_token(s) for s in filters.subcategories if s and _normalize_token(s) != "ALL"}
    rk_filter = (filters.record_kind or "ALL").strip().upper()
    ev_filter = {e for e in filters.evidence_ids if e}
    ds_filter = {d.strip().lower() for d in filters.datasets if d and d.strip()}
    val_filter = {v.strip().upper() for v in filters.validation_statuses if v and v.strip()}
    map_filter = {m.strip().upper() for m in filters.mapping_statuses if m and m.strip()}
    meth_filter = {m.strip().upper() for m in filters.extraction_methods if m and m.strip()}
    conn_filter = (filters.connectivity or "ALL").strip().upper()
    susp_filter = (filters.suspicious or "ALL").strip().upper()
    match_mode = (filters.match_mode or "PARTIAL").strip().upper()
    needle = (filters.search or "").strip().lower()
    date_from = _utc_or_none(filters.date_from)
    date_to = _utc_or_none(filters.date_to)

    out: list[dict[str, Any]] = []
    for rec in records:
        if rk_filter in {"ENTITY", "ATTRIBUTE"} and rec["record_kind"] != rk_filter:
            continue
        if cat_filter and rec["primary_category"] not in cat_filter:
            continue
        if sub_filter and rec["subcategory"] not in sub_filter:
            continue
        if ev_filter and not (set(rec["evidence_ids"]) & ev_filter):
            continue
        if ds_filter and not ({d.lower() for d in rec["datasets"]} & ds_filter):
            continue
        if val_filter and rec["validation_status"].upper() not in val_filter:
            continue
        if map_filter and not ({m.upper() for m in rec["mapping_statuses"]} & map_filter):
            continue
        if meth_filter and not ({m.upper() for m in rec["extraction_methods"]} & meth_filter):
            continue
        if filters.min_occurrences is not None and rec["occurrence_count"] < filters.min_occurrences:
            continue
        if filters.max_occurrences is not None and rec["occurrence_count"] > filters.max_occurrences:
            continue
        if conn_filter == "CONNECTED" and not rec["is_connected"]:
            continue
        if conn_filter == "ISOLATED" and rec["is_connected"]:
            continue
        if susp_filter == "SUSPICIOUS" and not rec["is_suspicious"]:
            continue
        if susp_filter == "UNFLAGGED" and rec["is_suspicious"]:
            continue

        if date_from is not None:
            rec_last = rec["last_seen_at"] or rec["first_seen_at"]
            if rec_last is None or rec_last < date_from:
                continue
        if date_to is not None:
            rec_first = rec["first_seen_at"] or rec["last_seen_at"]
            if rec_first is None or rec_first > date_to:
                continue

        if filters.num_min is not None or filters.num_max is not None:
            num_val = rec["numeric_value"]
            if num_val is None:
                continue
            if filters.num_min is not None and num_val < filters.num_min:
                continue
            if filters.num_max is not None and num_val > filters.num_max:
                continue

        if needle:
            val_low = str(rec["canonical_value"]).lower()
            disp_low = str(rec["display_value"]).lower()
            if match_mode == "EXACT":
                if val_low != needle and disp_low != needle:
                    continue
            else:
                if needle not in val_low and needle not in disp_low and needle not in str(rec["subcategory"]).lower():
                    continue

        out.append(rec)
    return out


def compute_entity_facets(
    db: Session,
    case_id: str,
    filters: EntityFilterParams | None = None,
) -> dict[str, Any]:
    records = _build_case_parameter_records(db, case_id)
    if filters and filters.record_kind in {"ENTITY", "ATTRIBUTE"}:
        scoped = [r for r in records if r["record_kind"] == filters.record_kind]
    else:
        scoped = records

    cat_counts: dict[str, int] = defaultdict(int)
    sub_counts: dict[tuple[str, str], int] = defaultdict(int)
    ev_counts: dict[tuple[str, str], int] = defaultdict(int)
    ds_counts: dict[str, int] = defaultdict(int)
    val_counts: dict[str, int] = defaultdict(int)
    map_counts: dict[str, int] = defaultdict(int)
    meth_counts: dict[str, int] = defaultdict(int)

    entity_total = 0
    attr_total = 0

    for rec in scoped:
        if rec["record_kind"] == "ENTITY":
            entity_total += 1
        else:
            attr_total += 1
        pcat = rec["primary_category"]
        sub = rec["subcategory"]
        cat_counts[pcat] += 1
        sub_counts[(pcat, sub)] += 1
        for eid, ename in zip(rec["evidence_ids"], rec["evidence_filenames"], strict=False):
            ev_counts[(eid, ename)] += 1
        for ds in rec["datasets"]:
            ds_counts[ds] += 1
        val_counts[rec["validation_status"]] += 1
        for ms in rec["mapping_statuses"]:
            map_counts[ms] += 1
        for meth in rec["extraction_methods"]:
            meth_counts[meth] += 1

    categories_tree: list[dict[str, Any]] = []
    for key, label in PRIMARY_CATEGORIES:
        if key == "ALL":
            categories_tree.append(
                {
                    "key": "ALL",
                    "label": label,
                    "count": len(scoped),
                    "subcategories": [],
                }
            )
            continue
        subs = [
            {
                "key": sub_key,
                "label": sub_key.replace("_", " ").title(),
                "count": count,
            }
            for (cat_key, sub_key), count in sorted(sub_counts.items(), key=lambda x: (-x[1], x[0][1]))
            if cat_key == key and count > 0
        ]
        categories_tree.append(
            {
                "key": key,
                "label": label,
                "count": cat_counts.get(key, 0),
                "subcategories": subs,
            }
        )

    return {
        "categories": categories_tree,
        "evidence_files": [
            {"id": eid, "filename": ename, "count": cnt}
            for (eid, ename), cnt in sorted(ev_counts.items(), key=lambda x: (-x[1], x[0][1]))
        ],
        "datasets": [
            {"key": ds, "label": ds, "count": cnt}
            for ds, cnt in sorted(ds_counts.items(), key=lambda x: (-x[1], x[0]))
        ],
        "validation_statuses": [
            {"key": k, "label": k.replace("_", " ").title(), "count": cnt}
            for k, cnt in sorted(val_counts.items(), key=lambda x: (-x[1], x[0]))
        ],
        "mapping_statuses": [
            {"key": k, "label": k.replace("_", " ").title(), "count": cnt}
            for k, cnt in sorted(map_counts.items(), key=lambda x: (-x[1], x[0]))
        ],
        "extraction_methods": [
            {"key": k, "label": k.replace("_", " ").title(), "count": cnt}
            for k, cnt in sorted(meth_counts.items(), key=lambda x: (-x[1], x[0]))
        ],
        "counts": {
            "entities": entity_total,
            "attributes": attr_total,
            "total": len(scoped),
        },
    }


def query_extracted_parameters(
    db: Session,
    case_id: str,
    filters: EntityFilterParams | None = None,
) -> dict[str, Any]:
    params = filters or EntityFilterParams()
    records = _build_case_parameter_records(db, case_id)
    filtered = _apply_filters(records, params)

    sort_by = (params.sort_by or "occurrences").strip().lower()
    reverse = (params.sort_dir or "desc").strip().lower() != "asc"

    def sort_key(item: dict[str, Any]) -> tuple[Any, ...]:
        if sort_by == "value":
            return (str(item["canonical_value"]).lower(), item["subcategory"])
        if sort_by == "type":
            return (item["subcategory"], str(item["canonical_value"]).lower())
        if sort_by == "category":
            return (item["primary_category"], item["subcategory"], str(item["canonical_value"]).lower())
        if sort_by == "evidence_count":
            return (item["evidence_count"], item["occurrence_count"], str(item["canonical_value"]).lower())
        if sort_by == "relationships":
            return (item["relationship_count"], item["occurrence_count"], str(item["canonical_value"]).lower())
        if sort_by == "risk_score":
            return (item["risk_score"], item["occurrence_count"], str(item["canonical_value"]).lower())
        if sort_by == "first_seen":
            dt = item["first_seen_at"]
            null_rank = (0 if dt is not None else 1) if not reverse else (1 if dt is not None else 0)
            return (null_rank, dt or datetime.min.replace(tzinfo=timezone.utc), str(item["canonical_value"]).lower())
        if sort_by == "last_seen":
            dt = item["last_seen_at"]
            null_rank = (0 if dt is not None else 1) if not reverse else (1 if dt is not None else 0)
            return (null_rank, dt or datetime.min.replace(tzinfo=timezone.utc), str(item["canonical_value"]).lower())
        return (item["occurrence_count"], item["relationship_count"], str(item["canonical_value"]).lower())

    filtered.sort(key=sort_key, reverse=reverse)

    total = len(filtered)
    entity_count = sum(1 for item in filtered if item["record_kind"] == "ENTITY")
    attr_count = total - entity_count
    page = max(1, params.page)
    page_size = max(1, min(200, params.page_size))
    total_pages = max(1, math.ceil(total / page_size)) if total else 1
    start = (page - 1) * page_size
    page_items = filtered[start : start + page_size]

    return {
        "items": page_items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
        "counts": {
            "entities": entity_count,
            "attributes": attr_count,
            "total": total,
        },
    }

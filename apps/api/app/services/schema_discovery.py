from __future__ import annotations

import hashlib
import ipaddress
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
from dateutil import parser as date_parser

from app.services.parsing import (
    ParsedEvidence,
    detect_evidence_category,
    extract_structured_records,
    parse_evidence,
)

try:
    from app.config import MAX_SCHEMA_SAMPLE_VALUES as _CONFIG_MAX_SAMPLES
except Exception:  # pragma: no cover
    _CONFIG_MAX_SAMPLES = 5

MAX_SAMPLE_VALUES = int(_CONFIG_MAX_SAMPLES)

_EMAIL_RE = re.compile(
    r"^[A-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?(?:\.[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?)+$",
    re.I,
)
_URL_RE = re.compile(r"^https?://[^\s<>\"']+$", re.I)
_MAC_RE = re.compile(r"^(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}$|^(?:[0-9A-Fa-f]{4}\.){2}[0-9A-Fa-f]{4}$")
_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$", re.I)
_HASH_RE = re.compile(r"^(?:[0-9a-f]{32}|[0-9a-f]{40}|[0-9a-f]{64}|[0-9a-f]{128})$", re.I)
_TXN_RE = re.compile(r"^(?:TXN|UPI|UTR|REF|TRX|TNO|INV|PAY)[-_]?(?=[A-Z0-9]*\d)[A-Z0-9_-]{3,}$", re.I)
_IMEI_RE = re.compile(r"^\d{15}$")
_IMSI_RE = re.compile(r"^\d{14,15}$")
_PHONE_RE = re.compile(r"^\+?\d[\d\s()\-]{6,18}\d$")
_COORDS_RE = re.compile(r"^-?\d{1,2}(?:\.\d+)?\s*,\s*-?\d{1,3}(?:\.\d+)?$")
_INT_RE = re.compile(r"^[+-]?\d+$")
_FLOAT_RE = re.compile(r"^[+-]?(?:\d+\.\d+|\d+\.|\.\d+)(?:[eE][+-]?\d+)?$")
_BOOL_VALUES = {"true", "false", "yes", "no", "y", "n"}

_TIMESTAMP_FORMAT_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("ISO_8601_Z", re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z$")),
    ("ISO_8601_OFFSET", re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?[+-]\d{2}:?\d{2}$")),
    ("ISO_8601_NAIVE", re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?$")),
    ("YYYY_MM_DD_HH_MM_SS", re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?$")),
    ("YYYY_MM_DD", re.compile(r"^\d{4}-\d{2}-\d{2}$")),
    ("SLASH_DATE_TIME", re.compile(r"^\d{1,2}/\d{1,2}/\d{4}\s+\d{1,2}:\d{2}(?::\d{2})?$")),
    ("SLASH_DATE", re.compile(r"^\d{1,2}/\d{1,2}/\d{4}$")),
    ("RFC_2822", re.compile(r"^[A-Z][a-z]{2},\s+\d{1,2}\s+[A-Z][a-z]{2}\s+\d{4}\s+\d{2}:\d{2}(?::\d{2})?\s+[+-]\d{4}$")),
    ("MONTH_NAME_DATE", re.compile(r"^[A-Z][a-z]{2,8}\s+\d{1,2},?\s+\d{4}(?:,?\s+\d{1,2}:\d{2}(?::\d{2})?(?:\s*[AP]M)?)?$")),
    ("EPOCH_SECONDS", re.compile(r"^1[4-9]\d{8}(?:\.\d+)?$")),
    ("EPOCH_MILLIS", re.compile(r"^1[4-9]\d{11}$")),
]

_KNOWN_IDENTIFIER_NAME_HINTS: dict[str, str] = {
    "email": "EMAIL",
    "mail": "EMAIL",
    "phone": "PHONE",
    "mobile": "PHONE",
    "msisdn": "PHONE",
    "caller": "PHONE",
    "callee": "PHONE",
    "calling_number": "PHONE",
    "called_number": "PHONE",
    "from_number": "PHONE",
    "to_number": "PHONE",
    "ip": "IP_ADDRESS",
    "src_ip": "IPV4",
    "dst_ip": "IPV4",
    "source_ip": "IPV4",
    "dest_ip": "IPV4",
    "source_address": "IPV4",
    "destination_ip": "IPV4",
    "ip_address": "IP_ADDRESS",
    "mac": "MAC_ADDRESS",
    "mac_address": "MAC_ADDRESS",
    "imei": "IMEI",
    "imsi": "IMSI",
    "url": "URL",
    "uri": "URL",
    "domain": "DOMAIN",
    "host": "HOSTNAME",
    "hostname": "HOSTNAME",
    "computer_id": "COMPUTER_ID",
    "device_id": "DEVICE_ID",
    "session_id": "SESSION_ID",
    "user": "USER_IDENTIFIER",
    "username": "USER_IDENTIFIER",
    "user_id": "USER_IDENTIFIER",
    "account_id": "ACCOUNT_ID",
    "txn_id": "TRANSACTION_ID",
    "transaction_id": "TRANSACTION_ID",
    "transaction_ref": "TRANSACTION_ID",
    "utr": "TRANSACTION_ID",
    "upi_id": "UPI_ID",
    "bank_account": "BANK_ACCOUNT",
    "chat_id": "CONVERSATION_ID",
    "conversation_id": "CONVERSATION_ID",
    "group_id": "CONVERSATION_ID",
    "message_id": "MESSAGE_ID",
    "cell_tower_id": "CELL_TOWER_ID",
    "tower_id": "CELL_TOWER_ID",
    "file_hash": "FILE_HASH",
    "sha256": "FILE_HASH",
    "md5": "FILE_HASH",
}

_KNOWN_FORENSIC_FIELD_NAMES = set(_KNOWN_IDENTIFIER_NAME_HINTS.keys()) | {
    "timestamp",
    "event_time",
    "created_at",
    "updated_at",
    "date",
    "time",
    "call_start",
    "call_end",
    "start_time",
    "end_time",
    "start_timestamp",
    "end_timestamp",
    "duration",
    "lat",
    "latitude",
    "lng",
    "lon",
    "longitude",
    "altitude",
    "speed",
    "accuracy",
    "amount",
    "currency",
    "status",
    "channel",
    "platform",
    "event_type",
    "action",
    "message",
    "body",
    "subject",
    "from",
    "to",
    "cc",
    "sender",
    "receiver",
    "recipient",
    "actor",
    "target",
    "merchant",
    "beneficiary",
    "filename",
    "file_path",
    "application",
    "process",
    "organization",
    "person",
    "name",
    "address",
    "city",
    "country",
    "location",
    "protocol",
    "src_port",
    "dst_port",
    "port",
}


@dataclass
class DiscoveredField:
    field_name: str
    field_path: str
    source_format: str
    inferred_type: str
    sample_values: list[str]
    missing_count: int
    unique_count: int
    total_count: int
    detected_timestamp_formats: list[str] = field(default_factory=list)
    is_potential_identifier: bool = False
    identifier_hints: list[str] = field(default_factory=list)
    is_nested: bool = False
    is_xml_attribute: bool = False
    is_unknown_parameter: bool = False
    ordinal_position: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def normalized_field_name(self) -> str:
        return str(self.metadata.get("normalized_leaf") or _normalize_field_leaf(self.field_name))

    @property
    def source_kind(self) -> str:
        if self.is_xml_attribute:
            return "XML_ATTRIBUTE"
        if self.source_format == "xml":
            return "XML_TAG"
        if self.source_format == "json":
            return "JSON_FIELD"
        return "COLUMN"

    @property
    def non_null_count(self) -> int:
        return max(0, self.total_count - self.missing_count)

    @property
    def is_timestamp_candidate(self) -> bool:
        return bool(self.detected_timestamp_formats) or self.inferred_type == "datetime"

    def to_dict(self) -> dict[str, Any]:
        return {
            "field_name": self.field_name,
            "field_path": self.field_path,
            "normalized_field_name": self.normalized_field_name,
            "position": self.ordinal_position,
            "source_format": self.source_format,
            "source_kind": self.source_kind,
            "inferred_type": self.inferred_type,
            "sample_values": list(self.sample_values),
            "missing_count": self.missing_count,
            "non_null_count": self.non_null_count,
            "unique_count": self.unique_count,
            "total_count": self.total_count,
            "detected_timestamp_format": self.detected_timestamp_formats[0] if self.detected_timestamp_formats else None,
            "detected_timestamp_formats": list(self.detected_timestamp_formats),
            "is_potential_identifier": self.is_potential_identifier,
            "is_timestamp_candidate": self.is_timestamp_candidate,
            "identifier_hints": list(self.identifier_hints),
            "is_nested": self.is_nested,
            "is_xml_attribute": self.is_xml_attribute,
            "is_unknown_parameter": self.is_unknown_parameter,
            "ordinal_position": self.ordinal_position,
            "stats_json": {
                "total_count": self.total_count,
                "non_null_count": self.non_null_count,
                "missing_count": self.missing_count,
                "unique_count": self.unique_count,
                "identifier_hints": list(self.identifier_hints),
                "detected_timestamp_formats": list(self.detected_timestamp_formats),
                "is_nested": self.is_nested,
                "is_xml_attribute": self.is_xml_attribute,
            },
            "metadata": dict(self.metadata),
        }


@dataclass
class DiscoveredSchema:
    schema_fingerprint: str
    source_format: str
    encoding: str
    evidence_category: str
    record_count: int
    field_count: int
    detected_timestamp_formats: list[str]
    identifier_fields: list[str]
    unknown_fields: list[str]
    fields: list[DiscoveredField]
    discovery_summary: dict[str, Any] = field(default_factory=dict)
    sample_records: list[dict[str, Any]] = field(default_factory=list)

    def to_evidence_schema_dict(self) -> dict[str, Any]:
        return {
            "schema_fingerprint": self.schema_fingerprint,
            "source_format": self.source_format,
            "encoding": self.encoding,
            "detected_encoding": self.encoding,
            "evidence_category": self.evidence_category,
            "record_count": self.record_count,
            "field_count": self.field_count,
            "timestamp_formats": list(self.detected_timestamp_formats),
            "detected_timestamp_formats": list(self.detected_timestamp_formats),
            "identifier_fields": list(self.identifier_fields),
            "unknown_fields": list(self.unknown_fields),
            "sample_records": list(self.sample_records),
            "schema_summary": dict(self.discovery_summary),
            "discovery_summary": dict(self.discovery_summary),
        }

    def to_field_definition_dicts(self) -> list[dict[str, Any]]:
        return [item.to_dict() for item in self.fields]

    def to_dict(self) -> dict[str, Any]:
        payload = self.to_evidence_schema_dict()
        payload["fields"] = self.to_field_definition_dicts()
        return payload


def _normalize_field_leaf(field_name: str) -> str:
    leaf = field_name.split(".")[-1].lstrip("@")
    leaf = re.sub(r"\[\d+\]$", "", leaf)
    s1 = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", leaf)
    return re.sub(r"[^a-z0-9]+", "_", s1.lower()).strip("_")


def _is_missing(value: Any) -> bool:
    if value is None:
        return True
    try:
        if pd.isna(value):
            return True
    except (TypeError, ValueError):
        pass
    if isinstance(value, str) and value.strip() == "":
        return True
    return False


def _detect_timestamp_format(text: str) -> str | None:
    stripped = text.strip()
    if not stripped:
        return None
    for fmt_name, pattern in _TIMESTAMP_FORMAT_RULES:
        if pattern.match(stripped):
            if fmt_name in {"EPOCH_SECONDS", "EPOCH_MILLIS"}:
                try:
                    val = float(stripped) / (1000.0 if fmt_name == "EPOCH_MILLIS" else 1.0)
                    if 946684800 <= val <= 4102444800:  # 2000-01-01 to 2100-01-01
                        datetime.fromtimestamp(val, tz=timezone.utc)
                        return fmt_name
                except (ValueError, OverflowError, OSError):
                    return None
                return None
            try:
                date_parser.parse(stripped, fuzzy=False)
                return fmt_name
            except (ValueError, OverflowError):
                return None
    return None


def _is_valid_ip(text: str) -> str | None:
    try:
        ip = ipaddress.ip_address(text.strip())
        return "ipv4" if ip.version == 4 else "ipv6"
    except ValueError:
        return None


def _classify_value(value_str: str, norm_name: str) -> tuple[str, str | None, str | None]:
    """Return (inferred_value_type, timestamp_format, identifier_hint)."""
    s = value_str.strip()
    if _EMAIL_RE.fullmatch(s):
        return "email", None, "EMAIL"
    if _URL_RE.fullmatch(s):
        return "url", None, "URL"
    ip_ver = _is_valid_ip(s)
    if ip_ver is not None:
        return "ip_address", None, "IPV4" if ip_ver == "ipv4" else "IPV6"
    if _MAC_RE.fullmatch(s):
        return "mac_address", None, "MAC_ADDRESS"
    if _UUID_RE.fullmatch(s):
        return "uuid", None, "UUID"
    if _HASH_RE.fullmatch(s):
        return "hash", None, "FILE_HASH"
    if _TXN_RE.fullmatch(s):
        return "string", None, "TRANSACTION_ID"
    if _COORDS_RE.fullmatch(s):
        return "coordinates", None, "COORDINATES"

    ts_fmt = _detect_timestamp_format(s)
    if ts_fmt is not None and (
        ts_fmt not in {"EPOCH_SECONDS", "EPOCH_MILLIS"}
        or any(tok in norm_name for tok in ("time", "ts", "date", "epoch", "created", "updated", "start", "end"))
    ):
        return "datetime", ts_fmt, None

    if "imei" in norm_name and _IMEI_RE.fullmatch(s):
        return "imei", None, "IMEI"
    if "imsi" in norm_name and _IMSI_RE.fullmatch(s):
        return "imsi", None, "IMSI"
    if _PHONE_RE.fullmatch(s) and (s.startswith("+") or any(k in norm_name for k in ("phone", "caller", "callee", "number", "msisdn", "mobile", "tel"))):
        digits = re.sub(r"\D", "", s)
        if 7 <= len(digits) <= 15:
            return "phone", None, "PHONE"

    if s.lower() in _BOOL_VALUES:
        return "boolean", None, None
    if _INT_RE.fullmatch(s):
        return "integer", None, None
    if _FLOAT_RE.fullmatch(s):
        return "float", None, None
    return "string", None, None


def _infer_column_profile(
    col_name: str,
    series: pd.Series,
    source_format: str,
    ordinal: int,
) -> DiscoveredField:
    total_count = int(len(series))
    non_null_values: list[str] = []
    missing_count = 0

    for raw in series.tolist():
        if _is_missing(raw):
            missing_count += 1
        else:
            non_null_values.append(str(raw).strip())

    unique_values = list(dict.fromkeys(non_null_values))
    unique_count = len(unique_values)
    sample_values = unique_values[:MAX_SAMPLE_VALUES]

    norm_name = _normalize_field_leaf(col_name)
    type_counts: dict[str, int] = {}
    ts_formats: list[str] = []
    hint_counts: dict[str, int] = {}

    name_hint = _KNOWN_IDENTIFIER_NAME_HINTS.get(norm_name)
    if name_hint:
        hint_counts[name_hint] = len(non_null_values) or 1

    # Inspect up to 200 distinct values for deterministic O(1)-bounded type inference per column
    inspected = unique_values[:200]
    for val in inspected:
        vtype, ts_fmt, id_hint = _classify_value(val, norm_name)
        type_counts[vtype] = type_counts.get(vtype, 0) + 1
        if ts_fmt and ts_fmt not in ts_formats:
            ts_formats.append(ts_fmt)
        if id_hint:
            hint_counts[id_hint] = hint_counts.get(id_hint, 0) + 1

    if not inspected:
        inferred_type = "null"
    else:
        total_inspected = len(inspected)
        dominant_type, dominant_count = max(type_counts.items(), key=lambda item: item[1])
        if dominant_count / total_inspected >= 0.7:
            inferred_type = dominant_type
        elif set(type_counts.keys()).issubset({"integer", "float"}):
            inferred_type = "float"
        else:
            inferred_type = "string"

    identifier_hints = [hint for hint, _ in sorted(hint_counts.items(), key=lambda x: (-x[1], x[0]))]
    is_potential_identifier = bool(
        name_hint
        or (
            identifier_hints
            and any(
                hint_counts[h] / max(len(inspected), 1) >= 0.5
                for h in identifier_hints
            )
        )
        or norm_name.endswith("_id")
        or norm_name == "id"
    )

    is_xml_attr = "@" in col_name.split(".")[-1]
    is_nested = "." in col_name or "[" in col_name
    is_unknown = norm_name not in _KNOWN_FORENSIC_FIELD_NAMES and not any(
        token in norm_name for token in ("id", "ip", "time", "date", "email", "phone", "url", "mac", "lat", "lon", "lng")
    )

    return DiscoveredField(
        field_name=col_name,
        field_path=col_name,
        source_format=source_format,
        inferred_type=inferred_type,
        sample_values=sample_values,
        missing_count=missing_count,
        unique_count=unique_count,
        total_count=total_count,
        detected_timestamp_formats=ts_formats,
        is_potential_identifier=is_potential_identifier,
        identifier_hints=identifier_hints,
        is_nested=is_nested,
        is_xml_attribute=is_xml_attr,
        is_unknown_parameter=is_unknown,
        ordinal_position=ordinal,
        metadata={"normalized_leaf": norm_name},
    )


def compute_schema_fingerprint(source_format: str, fields: list[DiscoveredField]) -> str:
    """Compute a deterministic SHA-256 fingerprint for the discovered schema shape."""
    canonical_items = sorted(
        (
            {
                "name": item.field_name,
                "type": item.inferred_type,
                "xml_attr": item.is_xml_attribute,
            }
            for item in fields
        ),
        key=lambda x: (x["name"], x["type"], x["xml_attr"]),
    )
    payload = json.dumps({"source_format": source_format, "fields": canonical_items}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def discover_schema_from_records(
    records: list[dict[str, Any]],
    *,
    filename: str = "records.json",
    source_format: str | None = None,
    encoding: str = "utf-8",
    evidence_category: str | None = None,
) -> DiscoveredSchema:
    """Discover schema metadata across arbitrary records (including 100+ columns) via Pandas."""
    ext = Path(filename).suffix.lower().lstrip(".")
    resolved_format = (source_format or ext or "unknown").lower()

    # Preserve column order across all records without discarding sparse or trailing columns
    ordered_columns: list[str] = []
    seen_cols: set[str] = set()
    normalized_rows: list[dict[str, Any]] = []
    for row in records:
        clean_row: dict[str, Any] = {}
        for key, value in row.items():
            key_str = str(key)
            if key_str not in seen_cols:
                seen_cols.add(key_str)
                ordered_columns.append(key_str)
            clean_row[key_str] = None if value is None else str(value)
        normalized_rows.append(clean_row)

    if ordered_columns:
        df = pd.DataFrame(normalized_rows, columns=ordered_columns, dtype="object")
    else:
        df = pd.DataFrame()

    discovered_fields: list[DiscoveredField] = []
    all_ts_formats: list[str] = []
    identifier_fields: list[str] = []
    unknown_fields: list[str] = []

    for ordinal, col in enumerate(df.columns.tolist(), start=1):
        profile = _infer_column_profile(str(col), df[col], resolved_format, ordinal)
        discovered_fields.append(profile)
        for fmt in profile.detected_timestamp_formats:
            if fmt not in all_ts_formats:
                all_ts_formats.append(fmt)
        if profile.is_potential_identifier:
            identifier_fields.append(profile.field_name)
        if profile.is_unknown_parameter:
            unknown_fields.append(profile.field_name)

    resolved_category = evidence_category or detect_evidence_category(
        filename,
        columns=ordered_columns,
    )
    fingerprint = compute_schema_fingerprint(resolved_format, discovered_fields)

    return DiscoveredSchema(
        schema_fingerprint=fingerprint,
        source_format=resolved_format,
        encoding=encoding,
        evidence_category=resolved_category,
        record_count=len(normalized_rows),
        field_count=len(discovered_fields),
        detected_timestamp_formats=all_ts_formats,
        identifier_fields=identifier_fields,
        unknown_fields=unknown_fields,
        fields=discovered_fields,
        sample_records=normalized_rows[:5],
        discovery_summary={
            "nested_field_count": sum(1 for f in discovered_fields if f.is_nested),
            "xml_attribute_count": sum(1 for f in discovered_fields if f.is_xml_attribute),
            "identifier_field_count": len(identifier_fields),
            "unknown_parameter_count": len(unknown_fields),
            "timestamp_field_count": sum(1 for f in discovered_fields if f.detected_timestamp_formats),
        },
    )


def discover_schema(
    filename: str,
    data: bytes,
    *,
    parsed: ParsedEvidence | None = None,
) -> DiscoveredSchema:
    """Parse an evidence file if needed and run full Pandas schema discovery."""
    if parsed is not None:
        records = list(parsed.structured_records)
        if not records and parsed.chunks:
            records, meta = extract_structured_records(filename, data)
        else:
            meta = {
                "encoding": parsed.encoding,
                "evidence_category": parsed.evidence_category,
                "parser_name": parsed.parser_name,
            }
    else:
        parsed_res = parse_evidence(filename, data)
        records = list(parsed_res.structured_records)
        if not records:
            records, meta = extract_structured_records(filename, data)
        else:
            meta = {
                "encoding": parsed_res.encoding,
                "evidence_category": parsed_res.evidence_category,
                "parser_name": parsed_res.parser_name,
            }

    source_format = Path(filename).suffix.lower().lstrip(".") or str(meta.get("parser_name") or "unknown")
    return discover_schema_from_records(
        records,
        filename=filename,
        source_format=source_format,
        encoding=str(meta.get("encoding") or "utf-8"),
        evidence_category=str(meta.get("evidence_category") or "") or None,
    )

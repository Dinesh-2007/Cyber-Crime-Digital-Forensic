from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.services.entity_registry import (
    NON_ENTITY_EVENT_PROPERTIES,
    normalize_entity_type_name,
    resolve_entity_type_for_mapped_field,
)
from app.services.normalization import (
    normalize,
    normalize_coordinates,
    normalize_coordinates_pair,
    normalize_domain,
    normalize_email,
    normalize_file_hash,
    normalize_file_path,
    normalize_ip,
    normalize_mac_address,
    normalize_phone,
    normalize_transaction_id,
    normalize_upi_id,
    normalize_url,
    parse_timestamp,
)

EMAIL_PATTERN = re.compile(
    r"(?<![\w.+-])[A-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?(?:\.[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?)+",
    re.I,
)
URL_PATTERN = re.compile(r"https?://[^\s<>\"']+", re.I)
IPV4_PATTERN = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
IPV6_PATTERN = re.compile(r"(?<![\w:])(?:[0-9a-fA-F]{0,4}:){2,}[0-9a-fA-F]{0,4}(?![\w:])")
TRANSACTION_PATTERN = re.compile(r"\b(?:TXN|UPI|UTR|REF|TRX|TNO)[-_]?(?=[A-Z0-9]*\d)[A-Z0-9]{3,}\b", re.I)
PHONE_PATTERN = re.compile(r"(?<![\w])\+?\d[\d\s()\-]{5,}\d(?![\w])")
DATE_OR_TIME_PATTERN = re.compile(
    r"\b(?:\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:\s*(?:Z|UTC|GMT|[+-](?:[01]\d|2[0-3]):?[0-5]\d))?)?|\d{1,2}:\d{2}(?::\d{2})?)\b"
)

# Extended Phase 1 regex patterns (opt-in via include_extended=True or allowed_types).
MAC_PATTERN = re.compile(r"\b(?:(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}|(?:[0-9A-Fa-f]{4}\.){2}[0-9A-Fa-f]{4})\b")
FILE_HASH_PATTERN = re.compile(r"\b(?:[0-9a-fA-F]{128}|[0-9a-fA-F]{64}|[0-9a-fA-F]{40}|[0-9a-fA-F]{32})\b")
UPI_PATTERN = re.compile(r"(?<![\w.+-])[a-zA-Z0-9._-]{2,64}@[a-zA-Z0-9]{2,32}(?![.\w-])")
COORDINATES_PATTERN = re.compile(
    r"(?<![\d.])[-+]?(?:[1-8]?\d\.\d+|90\.0+)\s*,\s*[-+]?(?:180\.0+|(?:1[0-7]\d|[1-9]?\d)\.\d+)(?![\d.])"
)
DOMAIN_PATTERN = re.compile(r"\b(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}\b", re.I)
WIN_PATH_PATTERN = re.compile(r"(?<![\w])[A-Za-z]:\\(?:[^\\/:*?\"<>|\r\n]+\\)*[^\\/:*?\"<>|\r\n]*")
POSIX_PATH_PATTERN = re.compile(r"(?<![\w:/])/(?:[A-Za-z0-9._-]+/)+[A-Za-z0-9._-]+")

CORE_ENTITY_TYPES = frozenset({"EMAIL", "URL", "IPV4", "IPV6", "TRANSACTION_ID", "PHONE"})


@dataclass(frozen=True)
class ExtractedEntity:
    entity_type: str
    raw_value: str
    canonical_value: str
    start: int
    end: int


@dataclass(frozen=True)
class MappedEntityCandidate:
    entity_type: str
    raw_value: str
    canonical_value: str
    field_name: str | None = None
    role: str = "PARTICIPANT"
    char_start: int | None = None
    char_end: int | None = None
    extraction_method: str = "MAPPED_FIELD"
    extraction_rule: str = "field-mapping-v1"
    confidence: float | None = None
    attributes: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class EntityAttributeCandidate:
    entity_type: str
    canonical_value: str
    attribute_key: str
    attribute_value: Any
    value_type: str = "STRING"
    source_field: str | None = None
    confidence: float | None = None


@dataclass
class MappedExtractionResult:
    entities: list[MappedEntityCandidate] = field(default_factory=list)
    entity_attributes: list[EntityAttributeCandidate] = field(default_factory=list)
    event_properties: dict[str, Any] = field(default_factory=dict)
    unknown_attributes: dict[str, Any] = field(default_factory=dict)


def extract_entities(
    text: str,
    *,
    include_extended: bool = False,
    allowed_types: set[str] | None = None,
    default_region: str = "IN",
) -> list[ExtractedEntity]:
    if not text:
        return []
    requested = {item.upper() for item in allowed_types} if allowed_types is not None else None
    candidates: list[ExtractedEntity] = []
    protected_spans: list[tuple[int, int]] = [(match.start(), match.end()) for match in DATE_OR_TIME_PATTERN.finditer(text)]
    url_email_spans: list[tuple[int, int]] = []

    def want(etype: str) -> bool:
        if requested is not None:
            return etype in requested
        if etype in CORE_ENTITY_TYPES:
            return True
        return include_extended

    for pattern, entity_type, normalizer in (
        (EMAIL_PATTERN, "EMAIL", normalize_email),
        (URL_PATTERN, "URL", normalize_url),
        (IPV4_PATTERN, "IPV4", None),
        (IPV6_PATTERN, "IPV6", None),
        (TRANSACTION_PATTERN, "TRANSACTION_ID", normalize_transaction_id),
    ):
        if not want(entity_type):
            continue
        for match in pattern.finditer(text):
            raw = match.group(0).rstrip('.,;:!?)"]}')
            span_end = match.start() + len(raw)
            if span_end <= match.start():
                continue
            if entity_type in {"IPV4", "IPV6"}:
                normalized_ip = normalize_ip(raw)
                value = normalized_ip[1] if normalized_ip and normalized_ip[0] == entity_type else None
                if not value:
                    continue
            else:
                value = normalizer(raw) if normalizer else None
            if value:
                candidates.append(ExtractedEntity(entity_type, raw, value, match.start(), span_end))
                protected_spans.append((match.start(), span_end))
                if entity_type in {"EMAIL", "URL"}:
                    url_email_spans.append((match.start(), span_end))

    if want("PHONE"):
        for match in PHONE_PATTERN.finditer(text):
            raw = match.group(0).strip()
            start = match.start() + (len(match.group(0)) - len(match.group(0).lstrip()))
            end = start + len(raw)
            if any(start < protected_end and end > protected_start for protected_start, protected_end in protected_spans):
                continue
            # Avoid interpreting dotted network addresses and identifier fragments as phone numbers.
            if "." in raw or len(re.sub(r"\D", "", raw)) < 7:
                continue
            canonical = normalize_phone(raw, default_region=default_region)
            if canonical:
                candidates.append(ExtractedEntity("PHONE", raw, canonical, start, end))

    if include_extended or (requested is not None and not requested.issubset(CORE_ENTITY_TYPES)):
        if want("MAC_ADDRESS"):
            for match in MAC_PATTERN.finditer(text):
                raw = match.group(0)
                canonical = normalize_mac_address(raw)
                if canonical:
                    candidates.append(ExtractedEntity("MAC_ADDRESS", raw, canonical, match.start(), match.end()))
                    protected_spans.append((match.start(), match.end()))

        if want("FILE_HASH"):
            for match in FILE_HASH_PATTERN.finditer(text):
                raw = match.group(0)
                canonical = normalize_file_hash(raw)
                if canonical:
                    candidates.append(ExtractedEntity("FILE_HASH", raw, canonical, match.start(), match.end()))
                    protected_spans.append((match.start(), match.end()))

        if want("UPI_ID"):
            for match in UPI_PATTERN.finditer(text):
                start, end = match.start(), match.end()
                if any(start < u_end and end > u_start for u_start, u_end in url_email_spans):
                    continue
                raw = match.group(0)
                canonical = normalize_upi_id(raw)
                if canonical:
                    candidates.append(ExtractedEntity("UPI_ID", raw, canonical, start, end))
                    protected_spans.append((start, end))

        if want("COORDINATES"):
            for match in COORDINATES_PATTERN.finditer(text):
                raw = match.group(0)
                canonical = normalize_coordinates(raw)
                if canonical:
                    candidates.append(ExtractedEntity("COORDINATES", raw, canonical, match.start(), match.end()))
                    protected_spans.append((match.start(), match.end()))

        if want("FILE_PATH"):
            for pattern in (WIN_PATH_PATTERN, POSIX_PATH_PATTERN):
                for match in pattern.finditer(text):
                    start, end = match.start(), match.end()
                    if any(start < u_end and end > u_start for u_start, u_end in url_email_spans):
                        continue
                    raw = match.group(0)
                    canonical = normalize_file_path(raw)
                    if canonical:
                        candidates.append(ExtractedEntity("FILE_PATH", raw, canonical, start, end))
                        protected_spans.append((start, end))

        if want("DOMAIN"):
            for match in DOMAIN_PATTERN.finditer(text):
                start, end = match.start(), match.end()
                if any(start < p_end and end > p_start for p_start, p_end in protected_spans):
                    continue
                raw = match.group(0)
                canonical = normalize_domain(raw)
                if canonical:
                    candidates.append(ExtractedEntity("DOMAIN", raw, canonical, start, end))

    # Keep different entity types inside a larger token (for example, a transaction ID in a URL).
    # Remove only overlapping duplicates of the same type.
    candidates.sort(key=lambda item: (item.start, -(item.end - item.start), item.entity_type))
    result: list[ExtractedEntity] = []
    for candidate in candidates:
        if any(
            candidate.entity_type == item.entity_type and candidate.start < item.end and candidate.end > item.start
            for item in result
        ):
            continue
        result.append(candidate)
    return result


def _locate_span(chunk_text: str, field_name: str, raw_str: str) -> tuple[int | None, int | None]:
    if not chunk_text or not raw_str:
        return None, None
    labeled = f"{field_name}: {raw_str}"
    idx = chunk_text.find(labeled)
    if idx != -1:
        start = idx + len(field_name) + 2
        return start, start + len(raw_str)
    idx = chunk_text.find(raw_str)
    if idx != -1:
        return idx, idx + len(raw_str)
    return None, None


def _normalize_mapping_dict(field_mappings: dict[str, str] | list[Any]) -> dict[str, dict[str, Any]]:
    """Convert either {source: canonical} or list of mapping objects/dicts into {source: {canonical_field, ...}}."""
    resolved: dict[str, dict[str, Any]] = {}
    if isinstance(field_mappings, dict):
        for source_field, target in field_mappings.items():
            if isinstance(target, dict):
                resolved[source_field] = dict(target)
            else:
                resolved[source_field] = {"canonical_field": str(target), "status": "CONFIRMED"}
        return resolved
    for item in field_mappings:
        if isinstance(item, dict):
            src = item.get("source_field") or item.get("field_name") or item.get("name")
            canonical = item.get("canonical_field") or item.get("target_field")
            status = str(item.get("status") or "SUGGESTED").upper()
            if src and canonical and status != "REJECTED":
                resolved[str(src)] = {
                    "canonical_field": str(canonical),
                    "status": status,
                    "ambiguous": bool(item.get("ambiguous", False)),
                    "confidence": item.get("confidence"),
                    "entity_type": item.get("entity_type"),
                }
        else:
            src = getattr(item, "source_field", None) or getattr(item, "field_name", None)
            canonical = getattr(item, "canonical_field", None) or getattr(item, "target_field", None)
            status = str(getattr(item, "status", "SUGGESTED") or "SUGGESTED").upper()
            if src and canonical and status != "REJECTED":
                resolved[str(src)] = {
                    "canonical_field": str(canonical),
                    "status": status,
                    "ambiguous": bool(getattr(item, "ambiguous", False)),
                    "confidence": getattr(item, "confidence", None),
                    "entity_type": getattr(item, "entity_type", None),
                }
    return resolved


def extract_from_mapped_record(
    record: dict[str, Any],
    field_mappings: dict[str, str] | list[Any],
    *,
    chunk_text: str = "",
    namespace: str | None = None,
    default_region: str = "IN",
    custom_types: set[str] | None = None,
    include_text_extraction: bool = True,
    timestamp_formats: list[str] | None = None,
    default_timezone: str = "UTC",
) -> MappedExtractionResult:
    result = MappedExtractionResult()
    mapping_map = _normalize_mapping_dict(field_mappings)
    lat_val: Any = None
    lng_val: Any = None
    lat_raw: str | None = None
    lng_raw: str | None = None
    lat_field: str | None = None
    lng_field: str | None = None

    for source_field, value in record.items():
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        raw_str = str(value).strip()
        mapping_info = mapping_map.get(source_field)
        if not mapping_info:
            result.unknown_attributes[source_field] = value
            continue

        # Never silently act on unconfirmed ambiguous mappings as confirmed entity types;
        # keep them as unknown/unconfirmed attributes until investigator confirmation.
        is_ambiguous = bool(mapping_info.get("ambiguous"))
        status = str(mapping_info.get("status") or "CONFIRMED").upper()
        if is_ambiguous and status not in {"CONFIRMED", "APPROVED", "OVERRIDDEN"}:
            result.unknown_attributes[source_field] = value
            continue

        canonical_field = normalize_entity_type_name(str(mapping_info.get("canonical_field") or ""))
        if not canonical_field or canonical_field == "UNKNOWN":
            result.unknown_attributes[source_field] = value
            continue

        if canonical_field in {"LATITUDE", "LAT"}:
            lat_val = value
            lat_raw = raw_str
            lat_field = source_field
            result.event_properties["latitude"] = value
            continue
        if canonical_field in {"LONGITUDE", "LNG", "LON"}:
            lng_val = value
            lng_raw = raw_str
            lng_field = source_field
            result.event_properties["longitude"] = value
            continue

        if canonical_field in NON_ENTITY_EVENT_PROPERTIES:
            if canonical_field in {"TIMESTAMP", "START_TIMESTAMP", "END_TIMESTAMP", "EVENT_TIME"}:
                parsed_ts = parse_timestamp(
                    value, formats=timestamp_formats, default_timezone=default_timezone
                )
                prop_key = canonical_field.lower()
                result.event_properties[prop_key] = parsed_ts.utc_datetime if parsed_ts else raw_str
                if parsed_ts and parsed_ts.original_timezone:
                    result.event_properties.setdefault("original_timezone", parsed_ts.original_timezone)
                if parsed_ts:
                    result.event_properties.setdefault("timestamp_raw", parsed_ts.raw_value)
                    result.event_properties.setdefault("timestamp_precision", parsed_ts.precision)
            elif canonical_field == "AMOUNT":
                try:
                    cleaned = re.sub(r"[^\d.\-+]", "", raw_str)
                    result.event_properties["amount"] = float(cleaned) if cleaned else value
                except ValueError:
                    result.event_properties["amount"] = value
            elif canonical_field in {"DURATION", "DURATION_SECONDS"}:
                try:
                    result.event_properties["duration_seconds"] = float(re.sub(r"[^\d.\-+]", "", raw_str))
                except ValueError:
                    result.event_properties["duration_seconds"] = value
            else:
                result.event_properties[canonical_field.lower()] = value
            continue

        explicit_etype = mapping_info.get("entity_type")
        if explicit_etype:
            entity_type = normalize_entity_type_name(str(explicit_etype))
            role = "PARTICIPANT"
        else:
            entity_type, role = resolve_entity_type_for_mapped_field(
                canonical_field,
                value,
                default_region=default_region,
                custom_types=custom_types,
            )

        if not entity_type:
            result.event_properties[canonical_field.lower()] = value
            continue

        canonical_value = normalize(
            entity_type,
            raw_str,
            default_region=default_region,
            namespace=namespace,
            from_mapped_field=True,
        )
        if not canonical_value:
            result.unknown_attributes[source_field] = value
            continue

        start, end = _locate_span(chunk_text, source_field, raw_str)
        result.entities.append(
            MappedEntityCandidate(
                entity_type=entity_type,
                raw_value=raw_str,
                canonical_value=canonical_value,
                field_name=source_field,
                role=role,
                char_start=start,
                char_end=end,
                extraction_method="MAPPED_FIELD",
                extraction_rule=f"mapped:{canonical_field.lower()}-v1",
                confidence=mapping_info.get("confidence"),
                attributes={"canonical_field": canonical_field, "source_field": source_field},
            )
        )

        # Preserve channel/platform also as event HOW property.
        if canonical_field in {"COMMUNICATION_PLATFORM", "CHANNEL"}:
            result.event_properties.setdefault("communication_channel", canonical_value)

    if lat_val is not None and lng_val is not None:
        coords = normalize_coordinates_pair(lat_val, lng_val)
        if coords:
            result.entities.append(
                MappedEntityCandidate(
                    entity_type="COORDINATES",
                    raw_value=f"{lat_raw},{lng_raw}",
                    canonical_value=coords,
                    field_name=f"{lat_field}+{lng_field}",
                    role="LOCATION",
                    extraction_method="MAPPED_FIELD",
                    extraction_rule="mapped:coordinates-pair-v1",
                )
            )

    if include_text_extraction and chunk_text:
        seen = {(e.entity_type, e.canonical_value, e.char_start, e.char_end) for e in result.entities}
        for extracted in extract_entities(chunk_text, default_region=default_region):
            key = (extracted.entity_type, extracted.canonical_value, extracted.start, extracted.end)
            if key in seen:
                continue
            # Avoid duplicate entity when mapped field already captured same canonical value without offsets.
            if any(
                existing.entity_type == extracted.entity_type and existing.canonical_value == extracted.canonical_value
                for existing in result.entities
            ):
                continue
            seen.add(key)
            result.entities.append(
                MappedEntityCandidate(
                    entity_type=extracted.entity_type,
                    raw_value=extracted.raw_value,
                    canonical_value=extracted.canonical_value,
                    field_name=None,
                    role="OBSERVED_ENTITY",
                    char_start=extracted.start,
                    char_end=extracted.end,
                    extraction_method="REGEX",
                    extraction_rule=f"{extracted.entity_type.lower()}-regex-v1",
                )
            )

    # Associate unknown/unmapped attributes with the primary actor/subject entity if unambiguous.
    primary_entities = [e for e in result.entities if e.role in {"ACTOR", "PARTICIPANT"}]
    if len(primary_entities) == 1 and result.unknown_attributes:
        primary = primary_entities[0]
        for attr_key, attr_val in result.unknown_attributes.items():
            val_type = "NUMBER" if isinstance(attr_val, (int, float)) and not isinstance(attr_val, bool) else (
                "BOOLEAN" if isinstance(attr_val, bool) else "STRING"
            )
            result.entity_attributes.append(
                EntityAttributeCandidate(
                    entity_type=primary.entity_type,
                    canonical_value=primary.canonical_value,
                    attribute_key=attr_key,
                    attribute_value=attr_val,
                    value_type=val_type,
                    source_field=attr_key,
                )
            )

    return result

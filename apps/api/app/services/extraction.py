from __future__ import annotations

import re
from dataclasses import dataclass

from app.services.normalization import (
    normalize_email,
    normalize_ip,
    normalize_phone,
    normalize_transaction_id,
    normalize_url,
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


@dataclass(frozen=True)
class ExtractedEntity:
    entity_type: str
    raw_value: str
    canonical_value: str
    start: int
    end: int


def extract_entities(text: str) -> list[ExtractedEntity]:
    candidates: list[ExtractedEntity] = []
    protected_spans: list[tuple[int, int]] = [(match.start(), match.end()) for match in DATE_OR_TIME_PATTERN.finditer(text)]

    for pattern, entity_type, normalizer in (
        (EMAIL_PATTERN, "EMAIL", normalize_email),
        (URL_PATTERN, "URL", normalize_url),
        (IPV4_PATTERN, "IPV4", None),
        (IPV6_PATTERN, "IPV6", None),
        (TRANSACTION_PATTERN, "TRANSACTION_ID", normalize_transaction_id),
    ):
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

    for match in PHONE_PATTERN.finditer(text):
        raw = match.group(0).strip()
        start = match.start() + (len(match.group(0)) - len(match.group(0).lstrip()))
        end = start + len(raw)
        if any(start < protected_end and end > protected_start for protected_start, protected_end in protected_spans):
            continue
        # Avoid interpreting dotted network addresses and identifier fragments as phone numbers.
        if "." in raw or len(re.sub(r"\D", "", raw)) < 7:
            continue
        canonical = normalize_phone(raw)
        if canonical:
            candidates.append(ExtractedEntity("PHONE", raw, canonical, start, end))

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

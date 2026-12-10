from __future__ import annotations

import csv
import inspect
import io
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email import policy
from email.parser import BytesParser
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from dateutil import parser as date_parser

try:
    from charset_normalizer import from_bytes as _charset_from_bytes
except ImportError:  # pragma: no cover - fallback when optional package absent
    _charset_from_bytes = None

try:
    from PIL import Image, ImageOps, UnidentifiedImageError
except ImportError:  # pragma: no cover
    Image = None  # type: ignore[assignment]
    ImageOps = None  # type: ignore[assignment]
    UnidentifiedImageError = OSError  # type: ignore[assignment,misc]

try:
    csv.field_size_limit(min(sys.maxsize, 10 * 1024 * 1024))
except (OverflowError, ValueError):  # pragma: no cover
    pass


CATEGORY_STRUCTURED_COMMUNICATION = "STRUCTURED_COMMUNICATION"
CATEGORY_CDR = "CDR"
CATEGORY_GPS_RECORD = "GPS_RECORD"
CATEGORY_NETWORK_AUTH_LOG = "NETWORK_AUTH_LOG"
CATEGORY_FINANCIAL_RECORD = "FINANCIAL_RECORD"
CATEGORY_GENERIC_LOG = "GENERIC_LOG"
CATEGORY_GENERIC_DOCUMENT = "GENERIC_DOCUMENT"
CATEGORY_IMAGE_OCR = "IMAGE_OCR"
CATEGORY_GENERIC_STRUCTURED = "GENERIC_STRUCTURED"

SUPPORTED_TEXT_EXTENSIONS = {".txt", ".log", ".csv", ".json", ".xml", ".eml"}
SUPPORTED_STRUCTURED_EXTENSIONS = {".csv", ".json", ".xlsx", ".xml"}
SUPPORTED_OCR_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg"}
SUPPORTED_DOCUMENT_EXTENSIONS = {".pdf"}
SUPPORTED_PARSING_EXTENSIONS = (
    SUPPORTED_TEXT_EXTENSIONS | SUPPORTED_DOCUMENT_EXTENSIONS | {".xlsx"} | SUPPORTED_OCR_IMAGE_EXTENSIONS
)

MIME_BY_EXTENSION = {
    ".txt": "text/plain",
    ".log": "text/plain",
    ".csv": "text/csv",
    ".json": "application/json",
    ".xml": "application/xml",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pdf": "application/pdf",
    ".eml": "message/rfc822",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}


class FileSignatureError(ValueError):
    """Raised when a file fails magic-byte or structural signature validation."""

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


class EvidenceParseError(ValueError):
    """Raised when an evidence file cannot be parsed deterministically."""

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


class OcrUnavailableError(RuntimeError):
    """Raised when local PNG/JPG OCR via PaddleOCR is unavailable or fails initialization."""

    def __init__(
        self,
        code: str = "OCR_ENGINE_UNAVAILABLE",
        message: str = (
            "Local PaddleOCR engine is unavailable or failed to initialize. "
            "Check paddleocr/paddlepaddle installation or use the Image AI upload flow."
        ),
        details: dict[str, Any] | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.message = message
        self.warning = message
        self.details = details or {}


@dataclass
class ParsedChunk:
    text: str
    chunk_type: str = "TEXT"
    page_number: int | None = None
    row_number: int | None = None
    line_start: int | None = None
    line_end: int | None = None
    message_id: str | None = None
    field_name: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    observed_at: datetime | None = None
    timestamp_raw: str | None = None
    timestamp_precision: str | None = None


@dataclass
class ParsedEvidence:
    chunks: list[ParsedChunk]
    parser_name: str
    warning: str | None = None
    encoding: str = "utf-8"
    encoding_confidence: float = 1.0
    evidence_category: str = CATEGORY_GENERIC_DOCUMENT
    structured_records: list[dict[str, Any]] = field(default_factory=list)


class _HTMLTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        if data.strip():
            self.parts.append(data.strip())


DATETIME_PATTERNS = [
    re.compile(
        r"\b\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:\s*(?:Z|UTC|GMT|[+-](?:[01]\d|2[0-3]):?[0-5]\d))?\b"
    ),
    re.compile(r"\b[A-Z][a-z]{2,8}\s+\d{1,2},?\s+\d{4},?\s+\d{1,2}:\d{2}(?::\d{2})?(?:\s*[AP]M)?(?:\s+[+-]\d{4})?\b"),
    re.compile(r"\b\d{1,2}/\d{1,2}/\d{4}\s+\d{1,2}:\d{2}(?::\d{2})?\b"),
]
DATE_PATTERNS = [
    re.compile(r"\b\d{4}-\d{2}-\d{2}\b"),
    re.compile(r"\b[A-Z][a-z]{2,8}\s+\d{1,2},?\s+\d{4}\b"),
]

_XML_UNSAFE_DECL_RE = re.compile(r"<!(?:DOCTYPE|ENTITY)\b", re.I)

_CATEGORY_KEYWORDS: dict[str, set[str]] = {
    CATEGORY_CDR: {
        "caller",
        "callee",
        "calling_number",
        "called_number",
        "from_number",
        "to_number",
        "imei",
        "imsi",
        "cell_tower",
        "cell_tower_id",
        "tower_id",
        "call_duration",
        "call_start",
        "call_end",
        "call_type",
        "msisdn",
        "lac",
        "cid",
        "cdr",
    },
    CATEGORY_GPS_RECORD: {
        "latitude",
        "longitude",
        "lat",
        "lng",
        "lon",
        "altitude",
        "gps",
        "geofence",
        "waypoint",
        "heading",
        "bearing",
        "speed",
        "accuracy",
        "coordinates",
        "location_lat",
        "location_lon",
    },
    CATEGORY_FINANCIAL_RECORD: {
        "txn_id",
        "transaction_id",
        "transaction_ref",
        "utr",
        "upi",
        "upi_id",
        "amount",
        "currency",
        "bank_account",
        "account_number",
        "iban",
        "ifsc",
        "merchant",
        "beneficiary",
        "nameorig",
        "namedest",
        "oldbalanceorg",
        "newbalancedest",
        "debit",
        "credit",
        "payment_reference",
        "ledger",
        "transfer",
    },
    CATEGORY_NETWORK_AUTH_LOG: {
        "src_ip",
        "dst_ip",
        "source_ip",
        "dest_ip",
        "destination_ip",
        "source_address",
        "dest_address",
        "src_port",
        "dst_port",
        "protocol",
        "mac_address",
        "mac",
        "hostname",
        "computer_id",
        "session_id",
        "logon",
        "login",
        "auth",
        "authentication",
        "user_agent",
        "firewall",
        "bytes_sent",
        "bytes_recv",
        "sbytes",
        "dbytes",
        "proto",
        "service",
        "attack_cat",
        "syslog",
    },
    CATEGORY_STRUCTURED_COMMUNICATION: {
        "message_id",
        "chat_id",
        "conversation_id",
        "group_id",
        "thread_id",
        "sender",
        "recipient",
        "from_user",
        "to_user",
        "message",
        "message_text",
        "body",
        "subject",
        "channel",
        "platform",
        "whatsapp",
        "telegram",
        "sms",
        "attachment",
        "participants",
    },
}


def _has_unicode_bom(data: bytes) -> str | None:
    if data.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    if data.startswith(b"\xff\xfe\x00\x00"):
        return "utf-32-le"
    if data.startswith(b"\x00\x00\xfe\xff"):
        return "utf-32-be"
    if data.startswith(b"\xff\xfe"):
        return "utf-16-le"
    if data.startswith(b"\xfe\xff"):
        return "utf-16-be"
    return None


def detect_encoding(data: bytes) -> tuple[str, float]:
    """Detect text encoding using BOM inspection, strict UTF-8, then charset-normalizer."""
    if not data:
        return "utf-8", 1.0
    bom_encoding = _has_unicode_bom(data)
    if bom_encoding:
        return bom_encoding, 1.0
    try:
        data.decode("utf-8", errors="strict")
        return "utf-8", 1.0
    except UnicodeDecodeError:
        pass
    if _charset_from_bytes is not None:
        best = _charset_from_bytes(data).best()
        if best and best.encoding:
            confidence = getattr(best, "coherence", None)
            if confidence is None:
                confidence = 0.85
            return str(best.encoding), float(confidence)
    return "utf-8", 0.0


def decode_text(data: bytes, *, strip_bom: bool = True) -> tuple[str, str, float]:
    """Decode bytes to string using detected encoding with safe replacement fallback."""
    encoding, confidence = detect_encoding(data)
    try:
        text = data.decode(encoding, errors="replace")
    except LookupError:
        encoding = "utf-8"
        confidence = 0.0
        text = data.decode("utf-8", errors="replace")
    if strip_bom and text.startswith("\ufeff"):
        text = text.lstrip("\ufeff")
    return text, encoding, confidence


def validate_file_signature(filename: str, data: bytes) -> dict[str, Any]:
    """Validate file extension and magic bytes/structure without executing uploaded content."""
    display_name = filename.replace("\\", "/").split("/")[-1].strip() or "evidence"
    extension = Path(display_name).suffix.lower()
    if not data:
        return {
            "valid": False,
            "extension": extension,
            "detected_mime": "application/octet-stream",
            "encoding": None,
            "code": "EVIDENCE_EMPTY",
            "message": "The uploaded file is empty.",
        }
    if extension not in SUPPORTED_PARSING_EXTENSIONS:
        return {
            "valid": False,
            "extension": extension,
            "detected_mime": "application/octet-stream",
            "encoding": None,
            "code": "EVIDENCE_UNSUPPORTED_TYPE",
            "message": "This file type is not supported.",
        }

    detected_mime = MIME_BY_EXTENSION.get(extension, "application/octet-stream")
    if extension == ".pdf":
        if not data.lstrip().startswith(b"%PDF-"):
            return {
                "valid": False,
                "extension": extension,
                "detected_mime": detected_mime,
                "encoding": None,
                "code": "EVIDENCE_SIGNATURE_MISMATCH",
                "message": "The file content does not match its .pdf extension.",
            }
        return {"valid": True, "extension": extension, "detected_mime": detected_mime, "encoding": None, "code": None, "message": None}

    if extension == ".xlsx":
        has_xl = b"xl/" in data[: min(len(data), 2_000_000)] or b"xl/" in data[-min(len(data), 65536) :]
        if not data.startswith(b"PK") or not has_xl:
            return {
                "valid": False,
                "extension": extension,
                "detected_mime": detected_mime,
                "encoding": None,
                "code": "EVIDENCE_SIGNATURE_MISMATCH",
                "message": "The file content does not match its .xlsx extension.",
            }
        return {"valid": True, "extension": extension, "detected_mime": detected_mime, "encoding": None, "code": None, "message": None}

    if extension in SUPPORTED_OCR_IMAGE_EXTENSIONS:
        if extension == ".png" and not data.startswith(b"\x89PNG\r\n\x1a\n"):
            return {
                "valid": False,
                "extension": extension,
                "detected_mime": detected_mime,
                "encoding": None,
                "code": "EVIDENCE_SIGNATURE_MISMATCH",
                "message": "The file content does not match its .png extension.",
            }
        if extension in {".jpg", ".jpeg"} and not data.startswith(b"\xff\xd8\xff"):
            return {
                "valid": False,
                "extension": extension,
                "detected_mime": detected_mime,
                "encoding": None,
                "code": "EVIDENCE_SIGNATURE_MISMATCH",
                "message": f"The file content does not match its {extension} extension.",
            }
        if Image is not None:
            try:
                with Image.open(io.BytesIO(data)) as verified:
                    verified.verify()
            except Exception:
                return {
                    "valid": False,
                    "extension": extension,
                    "detected_mime": detected_mime,
                    "encoding": None,
                    "code": "EVIDENCE_SIGNATURE_MISMATCH",
                    "message": f"The file content is not a valid {extension} image.",
                }
        return {"valid": True, "extension": extension, "detected_mime": detected_mime, "encoding": None, "code": None, "message": None}

    bom_encoding = _has_unicode_bom(data)
    if bom_encoding not in {"utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be"}:
        if b"\x00" in data[: min(len(data), 8192)]:
            return {
                "valid": False,
                "extension": extension,
                "detected_mime": detected_mime,
                "encoding": None,
                "code": "EVIDENCE_BINARY_NOT_ALLOWED",
                "message": "Binary content is not accepted for this file type.",
            }

    text_head, encoding, _ = decode_text(data[: min(len(data), 16384)])
    if extension == ".xml":
        stripped = text_head.lstrip()
        if not stripped.startswith("<"):
            return {
                "valid": False,
                "extension": extension,
                "detected_mime": detected_mime,
                "encoding": encoding,
                "code": "EVIDENCE_SIGNATURE_MISMATCH",
                "message": "The file content does not match its .xml extension.",
            }
    elif extension == ".json":
        stripped = text_head.lstrip()
        if stripped and stripped[0] not in {'{', '[', '"', "-", "0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "t", "f", "n"}:
            return {
                "valid": False,
                "extension": extension,
                "detected_mime": detected_mime,
                "encoding": encoding,
                "code": "EVIDENCE_SIGNATURE_MISMATCH",
                "message": "The file content does not match its .json extension.",
            }

    return {
        "valid": True,
        "extension": extension,
        "detected_mime": detected_mime,
        "encoding": encoding,
        "code": None,
        "message": None,
    }


def _normalize_token(name: str) -> str:
    s1 = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name)
    return re.sub(r"[^a-z0-9]+", "_", s1.lower()).strip("_")


def detect_evidence_category(
    filename: str,
    *,
    text_sample: str = "",
    columns: list[str] | None = None,
    parser_name: str | None = None,
) -> str:
    """Heuristically classify an evidence file into a forensic evidence category."""
    ext = Path(filename).suffix.lower()
    if ext in SUPPORTED_OCR_IMAGE_EXTENSIONS or (parser_name and ("paddleocr" in parser_name or "ocr" in parser_name)):
        return CATEGORY_IMAGE_OCR
    if ext == ".eml":
        return CATEGORY_STRUCTURED_COMMUNICATION

    tokens: set[str] = set()
    stem_tokens = _normalize_token(Path(filename).stem).split("_")
    tokens.update(t for t in stem_tokens if t)

    if columns:
        for col in columns:
            leaf = col.split(".")[-1].lstrip("@")
            norm = _normalize_token(leaf)
            if norm:
                tokens.add(norm)
                tokens.update(part for part in norm.split("_") if part)

    sample_lower = text_sample[:4096].lower()
    scores: dict[str, int] = {category: 0 for category in _CATEGORY_KEYWORDS}
    for category, keywords in _CATEGORY_KEYWORDS.items():
        for kw in keywords:
            if kw in tokens:
                scores[category] += 3
            elif re.search(rf"\b{re.escape(kw)}\b", sample_lower):
                scores[category] += 1

    if ext == ".log":
        scores[CATEGORY_NETWORK_AUTH_LOG] += 1

    best_category, best_score = max(scores.items(), key=lambda item: item[1])
    if best_score >= 3:
        return best_category
    if ext == ".log":
        return CATEGORY_GENERIC_LOG
    if ext in SUPPORTED_STRUCTURED_EXTENSIONS:
        return CATEGORY_GENERIC_STRUCTURED
    return CATEGORY_GENERIC_DOCUMENT


def extract_timestamps_with_unparsed(text: str) -> tuple[list[tuple[datetime, str, str]], list[str]]:
    found: list[tuple[int, int, datetime, str, str]] = []
    unparsed: list[str] = []
    for pattern in DATETIME_PATTERNS:
        for match in pattern.finditer(text):
            raw = match.group(0).strip().rstrip(",")
            try:
                parsed = date_parser.parse(raw, fuzzy=False)
            except (ValueError, OverflowError):
                unparsed.append(raw)
                continue
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            found.append((match.start(), match.end(), parsed.astimezone(timezone.utc), raw, "EXACT"))
    occupied = [(start, end) for start, end, *_ in found]
    for pattern in DATE_PATTERNS:
        for match in pattern.finditer(text):
            if any(match.start() < end and match.end() > start for start, end in occupied):
                continue
            raw = match.group(0).strip().rstrip(",")
            try:
                parsed = date_parser.parse(raw, fuzzy=False).replace(tzinfo=timezone.utc)
            except (ValueError, OverflowError):
                unparsed.append(raw)
                continue
            found.append((match.start(), match.end(), parsed, raw, "DATE_ONLY"))
            occupied.append((match.start(), match.end()))
    found.sort(key=lambda item: (item[0], item[1]))
    unique: list[tuple[datetime, str, str]] = []
    seen: set[tuple[str, str]] = set()
    for _, _, moment, raw, precision in found:
        key = (moment.isoformat(), precision)
        if key not in seen:
            unique.append((moment, raw, precision))
            seen.add(key)
    return unique, unparsed


def extract_timestamps(text: str) -> list[tuple[datetime, str, str]]:
    timestamps, _ = extract_timestamps_with_unparsed(text)
    return timestamps


def _with_timestamp(chunk: ParsedChunk) -> ParsedChunk:
    timestamps, unparsed = extract_timestamps_with_unparsed(chunk.text)
    if timestamps:
        chunk.observed_at, chunk.timestamp_raw, chunk.timestamp_precision = timestamps[0]
    if unparsed:
        chunk.metadata["unparsed_timestamps"] = unparsed
    return chunk


def _deduplicate_headers(raw_headers: list[str]) -> list[str]:
    counts: dict[str, int] = {}
    result: list[str] = []
    for index, raw in enumerate(raw_headers):
        base = raw.strip() if raw and raw.strip() else f"column_{index + 1}"
        count = counts.get(base, 0) + 1
        counts[base] = count
        result.append(base if count == 1 else f"{base}__{count}")
    return result


def _json_chunks(value: Any, path: str = "$", row_number: int = 1) -> list[ParsedChunk]:
    chunks: list[ParsedChunk] = []
    if isinstance(value, dict):
        scalar_lines = [
            f"{path}.{key}: {item}" for key, item in value.items() if item is None or isinstance(item, (str, int, float, bool))
        ]
        if scalar_lines:
            chunks.append(
                ParsedChunk("\n".join(scalar_lines), "JSON_RECORD", row_number=row_number, metadata={"json_path": path})
            )
        for key, item in value.items():
            if isinstance(item, (dict, list)):
                chunks.extend(_json_chunks(item, f"{path}.{key}", row_number))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            chunks.extend(_json_chunks(item, f"{path}[{index}]", index + 1))
        if value and all(not isinstance(item, (dict, list)) for item in value):
            chunks.append(
                ParsedChunk(
                    f"{path}: " + ", ".join(str(item) for item in value),
                    "JSON_ARRAY",
                    row_number=row_number,
                    metadata={"json_path": path},
                )
            )
    else:
        chunks.append(ParsedChunk(f"{path}: {value}", "JSON_VALUE", row_number=row_number, metadata={"json_path": path}))
    return chunks


def _flatten_json_record(value: Any, prefix: str = "") -> dict[str, Any]:
    """Flatten a nested JSON object into dot-delimited fields without discarding nested data."""
    flat: dict[str, Any] = {}
    if isinstance(value, dict):
        for key, item in value.items():
            next_key = f"{prefix}.{key}" if prefix else str(key)
            if isinstance(item, dict):
                if item:
                    flat.update(_flatten_json_record(item, next_key))
                else:
                    flat[next_key] = "{}"
            elif isinstance(item, list):
                if not item:
                    flat[next_key] = "[]"
                elif all(not isinstance(sub, (dict, list)) for sub in item):
                    flat[next_key] = ", ".join("" if sub is None else str(sub) for sub in item)
                else:
                    for idx, sub in enumerate(item):
                        flat.update(_flatten_json_record(sub, f"{next_key}[{idx}]"))
            else:
                flat[next_key] = item
    elif isinstance(value, list):
        for idx, sub in enumerate(value):
            flat.update(_flatten_json_record(sub, f"{prefix}[{idx}]" if prefix else f"[{idx}]"))
    else:
        flat[prefix or "value"] = value
    return flat


def _extract_json_records(parsed: Any) -> list[dict[str, Any]]:
    """Extract lossless flattened records from arbitrary JSON payloads."""
    if isinstance(parsed, list):
        if not parsed:
            return []
        return [_flatten_json_record(item) if isinstance(item, dict) else {"value": item} for item in parsed]
    if isinstance(parsed, dict):
        list_candidates = [(k, v) for k, v in parsed.items() if isinstance(v, list) and any(isinstance(x, dict) for x in v)]
        if len(list_candidates) == 1:
            array_key, array_val = list_candidates[0]
            top_meta = {
                f"meta.{k}": v
                for k, v in parsed.items()
                if k != array_key and (v is None or isinstance(v, (str, int, float, bool)))
            }
            records: list[dict[str, Any]] = []
            for item in array_val:
                rec = dict(top_meta)
                rec.update(_flatten_json_record(item) if isinstance(item, dict) else {"value": item})
                records.append(rec)
            return records
        return [_flatten_json_record(parsed)]
    return [{"value": parsed}]


def _strip_xml_ns(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def _flatten_xml_element(element: ET.Element, prefix: str = "") -> dict[str, Any]:
    """Flatten XML tags, text, and attributes without discarding nested or repeated nodes."""
    fields: dict[str, Any] = {}
    for attr_name, attr_val in element.attrib.items():
        clean_attr = _strip_xml_ns(attr_name)
        attr_key = f"{prefix}.@{clean_attr}" if prefix else f"@{clean_attr}"
        fields[attr_key] = attr_val

    children = list(element)
    text_val = (element.text or "").strip()
    if not children:
        if text_val or not element.attrib:
            fields[prefix or _strip_xml_ns(element.tag)] = text_val
        return fields

    if text_val:
        text_key = f"{prefix}._text" if prefix else "_text"
        fields[text_key] = text_val

    tag_totals: dict[str, int] = {}
    for child in children:
        child_tag = _strip_xml_ns(child.tag)
        tag_totals[child_tag] = tag_totals.get(child_tag, 0) + 1

    tag_seen: dict[str, int] = {}
    for child in children:
        child_tag = _strip_xml_ns(child.tag)
        idx = tag_seen.get(child_tag, 0)
        tag_seen[child_tag] = idx + 1
        indexed_tag = f"{child_tag}[{idx}]" if tag_totals[child_tag] > 1 else child_tag
        child_prefix = f"{prefix}.{indexed_tag}" if prefix else indexed_tag
        fields.update(_flatten_xml_element(child, child_prefix))
    return fields


def parse_xml_bytes(data: bytes) -> tuple[list[ParsedChunk], list[dict[str, Any]], str, float]:
    """Parse XML bytes safely while preserving XML tag paths and attributes."""
    text, encoding, confidence = decode_text(data)
    if _XML_UNSAFE_DECL_RE.search(text[:8192]):
        raise EvidenceParseError(
            "XML_UNSAFE_DECLARATION",
            "XML DOCTYPE/ENTITY declarations are rejected for security reasons.",
        )
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise EvidenceParseError("XML_PARSE_ERROR", "The XML file is malformed and could not be parsed.") from exc

    root_tag = _strip_xml_ns(root.tag)
    root_attrs = {_strip_xml_ns(k): v for k, v in root.attrib.items()}
    children = list(root)

    chunks: list[ParsedChunk] = []
    records: list[dict[str, Any]] = []

    has_structured_children = bool(children) and any(len(list(c)) > 0 or bool(c.attrib) for c in children)
    child_tags = [_strip_xml_ns(c.tag) for c in children]
    has_repeated_children = len(children) > 1 and len(set(child_tags)) < len(child_tags)

    if has_structured_children or has_repeated_children:
        tag_counts: dict[str, int] = {}
        for row_idx, child in enumerate(children, start=1):
            c_tag = _strip_xml_ns(child.tag)
            occurrence_idx = tag_counts.get(c_tag, 0)
            tag_counts[c_tag] = occurrence_idx + 1
            xml_path = f"/{root_tag}/{c_tag}[{occurrence_idx}]"
            child_attrs = {_strip_xml_ns(k): v for k, v in child.attrib.items()}
            flat = _flatten_xml_element(child)
            if root_attrs:
                for rk, rv in root_attrs.items():
                    flat.setdefault(f"_root.@{rk}", rv)
            records.append(flat)
            lines = [f"{k}: {v}" for k, v in flat.items() if v is not None and str(v) != ""]
            if lines:
                chunks.append(
                    _with_timestamp(
                        ParsedChunk(
                            text="\n".join(lines),
                            chunk_type="XML_RECORD",
                            row_number=row_idx,
                            field_name=c_tag,
                            metadata={
                                "xml_tag": c_tag,
                                "xml_path": xml_path,
                                "xml_attributes": child_attrs,
                                "root_tag": root_tag,
                                "root_attributes": root_attrs,
                                "columns": list(flat.keys()),
                            },
                        )
                    )
                )
    else:
        flat = _flatten_xml_element(root)
        records.append(flat)
        lines = [f"{k}: {v}" for k, v in flat.items() if v is not None and str(v) != ""]
        if lines:
            chunks.append(
                _with_timestamp(
                    ParsedChunk(
                        text="\n".join(lines),
                        chunk_type="XML_RECORD",
                        row_number=1,
                        field_name=root_tag,
                        metadata={
                            "xml_tag": root_tag,
                            "xml_path": f"/{root_tag}",
                            "xml_attributes": root_attrs,
                            "root_tag": root_tag,
                            "root_attributes": root_attrs,
                            "columns": list(flat.keys()),
                        },
                    )
                )
            )

    return chunks, records, encoding, confidence


_PADDLE_OCR_INSTANCE: Any = None
_RAPID_OCR_INSTANCE: Any = None


def _ocr_config() -> tuple[str, str]:
    engine = "auto"
    lang = "en"
    try:
        from app import config as app_config

        engine = str(getattr(app_config, "OCR_ENGINE", "paddle") or "paddle").strip().lower()
        lang = str(getattr(app_config, "OCR_LANG", "en") or "en").strip()
    except Exception:  # pragma: no cover
        engine = os.getenv("OCR_ENGINE", "paddle").strip().lower() or "paddle"
        lang = os.getenv("OCR_LANG", "en").strip() or "en"
    return engine, lang


def is_paddleocr_available() -> bool:
    """Return True when PaddleOCR (paddleocr+paddle or rapidocr PP-OCR ONNX) is available."""
    try:
        import paddle  # noqa: F401
        from paddleocr import PaddleOCR  # noqa: F401

        return True
    except Exception:
        pass
    try:
        from rapidocr import RapidOCR  # noqa: F401

        return True
    except Exception:
        try:
            from rapidocr_onnxruntime import RapidOCR  # noqa: F401

            return True
        except Exception:
            return False


def _get_paddleocr_engine() -> Any:
    global _PADDLE_OCR_INSTANCE
    if _PADDLE_OCR_INSTANCE is not None:
        return _PADDLE_OCR_INSTANCE

    import paddle  # noqa: F401
    from paddleocr import PaddleOCR

    _, lang = _ocr_config()
    sig = inspect.signature(PaddleOCR.__init__)
    kwargs: dict[str, Any] = {"lang": lang}
    if "use_angle_cls" in sig.parameters:
        kwargs["use_angle_cls"] = True
    elif "use_textline_orientation" in sig.parameters:
        kwargs["use_textline_orientation"] = True
    if "show_log" in sig.parameters:
        kwargs["show_log"] = False
    _PADDLE_OCR_INSTANCE = PaddleOCR(**kwargs)
    return _PADDLE_OCR_INSTANCE


def _get_rapidocr_engine() -> Any:
    global _RAPID_OCR_INSTANCE
    if _RAPID_OCR_INSTANCE is not None:
        return _RAPID_OCR_INSTANCE
    try:
        from rapidocr import RapidOCR
    except ImportError:
        from rapidocr_onnxruntime import RapidOCR  # type: ignore[no-redef]
    _RAPID_OCR_INSTANCE = RapidOCR()
    return _RAPID_OCR_INSTANCE


def _extract_paddleocr_lines(raw_result: Any) -> list[tuple[str, float | None]]:
    """Normalize PaddleOCR v2/v3 outputs into (text, confidence) pairs."""
    lines: list[tuple[str, float | None]] = []
    if not raw_result:
        return lines

    if isinstance(raw_result, list) and raw_result and isinstance(raw_result[0], dict):
        for page_item in raw_result:
            rec_texts = page_item.get("rec_texts") or []
            rec_scores = page_item.get("rec_scores") or []
            for idx, text in enumerate(rec_texts):
                cleaned = str(text or "").strip()
                if cleaned:
                    score = float(rec_scores[idx]) if idx < len(rec_scores) and rec_scores[idx] is not None else None
                    lines.append((cleaned, score))
        return lines

    for page_item in raw_result:
        if not isinstance(page_item, (list, tuple)):
            continue
        for detection in page_item:
            if not isinstance(detection, (list, tuple)) or len(detection) < 2:
                continue
            text_info = detection[1]
            if isinstance(text_info, (list, tuple)) and text_info:
                cleaned = str(text_info[0] or "").strip()
                score = float(text_info[1]) if len(text_info) > 1 and text_info[1] is not None else None
                if cleaned:
                    lines.append((cleaned, score))
    return lines


def _extract_rapidocr_lines(raw_result: Any) -> list[tuple[str, float | None]]:
    """Normalize RapidOCR (PP-OCR ONNX) v1/v2/v3 outputs into (text, confidence) pairs."""
    lines: list[tuple[str, float | None]] = []
    if raw_result is None:
        return lines

    # RapidOCR v2/v3 RapidOCROutput object with .txts and .scores
    txts = getattr(raw_result, "txts", None)
    scores = getattr(raw_result, "scores", None)
    if txts is not None:
        score_list = list(scores) if scores is not None else []
        for idx, text in enumerate(txts):
            cleaned = str(text or "").strip()
            if cleaned:
                score = float(score_list[idx]) if idx < len(score_list) and score_list[idx] is not None else None
                lines.append((cleaned, score))
        return lines

    # RapidOCR v1 / rapidocr_onnxruntime: tuple ([[box, text, score], ...], elapse)
    items = raw_result[0] if isinstance(raw_result, tuple) and raw_result else raw_result
    if isinstance(items, (list, tuple)):
        for det in items:
            if isinstance(det, (list, tuple)) and len(det) >= 2:
                cleaned = str(det[1] or "").strip()
                score = float(det[2]) if len(det) > 2 and det[2] is not None else None
                if cleaned:
                    lines.append((cleaned, score))
    return lines


def _run_local_ppocr(image_array: Any) -> tuple[list[tuple[str, float | None]], str]:
    """Run local PaddleOCR (paddleocr.PaddleOCR when available, else rapidocr.RapidOCR)."""
    engine_pref, _ = _ocr_config()
    errors: list[str] = []

    if engine_pref in {"paddle", "auto"}:
        try:
            engine = _get_paddleocr_engine()
            if hasattr(engine, "predict") and not hasattr(engine, "ocr"):
                raw_result = engine.predict(image_array)
            else:
                raw_result = engine.ocr(image_array)
            return _extract_paddleocr_lines(raw_result), "paddleocr"
        except Exception as exc:
            errors.append(f"paddleocr: {exc}")

    if engine_pref in {"rapidocr", "paddle", "auto"}:
        try:
            engine = _get_rapidocr_engine()
            raw_result = engine(image_array)
            return _extract_rapidocr_lines(raw_result), "paddleocr-rapidocr"
        except Exception as exc:
            errors.append(f"rapidocr: {exc}")

    raise OcrUnavailableError(
        "OCR_ENGINE_UNAVAILABLE",
        (
            "Local PaddleOCR/RapidOCR engine is unavailable or failed to initialize. "
            "Check installed OCR dependencies/model weights or use the Image AI upload flow."
        ),
        {"errors": errors},
    )


def parse_image_ocr(filename: str, data: bytes, *, strict: bool = True) -> ParsedEvidence:
    """Extract text from PNG/JPG images using local PaddleOCR (or RapidOCR PP-OCR ONNX fallback)."""
    extension = Path(filename).suffix.lower()
    if extension not in SUPPORTED_OCR_IMAGE_EXTENSIONS:
        raise ValueError(f"Unsupported OCR image extension: {extension}")
    if Image is None:
        raise OcrUnavailableError(
            "OCR_DEPENDENCY_MISSING",
            "Pillow is required for local OCR image decoding.",
            {"filename": filename, "extension": extension},
        )

    try:
        with Image.open(io.BytesIO(data)) as verified:
            verified.verify()
        with Image.open(io.BytesIO(data)) as opened:
            image_format = (opened.format or extension.lstrip(".")).upper()
            transposed = ImageOps.exif_transpose(opened) if ImageOps is not None else opened
            rgb_image = transposed.convert("RGB")
            width, height = rgb_image.size
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError) as exc:
        raise FileSignatureError(
            "EVIDENCE_SIGNATURE_MISMATCH",
            f"The file content is not a valid {extension} image.",
            {"filename": filename},
        ) from exc

    try:
        import numpy as np

        image_array = np.asarray(rgb_image)
        extracted_lines, ocr_parser_name = _run_local_ppocr(image_array)
    except OcrUnavailableError as exc:
        if not strict:
            return ParsedEvidence(
                chunks=[],
                parser_name="paddleocr-unavailable",
                warning=exc.message,
                evidence_category=CATEGORY_IMAGE_OCR,
            )
        raise
    except Exception as exc:
        if not strict:
            return ParsedEvidence(
                chunks=[],
                parser_name="paddleocr-unavailable",
                warning=f"Local PaddleOCR failed to process this image: {exc}. Image AI upload remains available.",
                evidence_category=CATEGORY_IMAGE_OCR,
            )
        raise OcrUnavailableError(
            "OCR_FAILURE",
            "Local PaddleOCR failed to extract text from the image.",
            {"filename": filename, "reason": str(exc)},
        ) from exc

    chunks: list[ParsedChunk] = []
    structured_records: list[dict[str, Any]] = []
    for line_number, (line_text, ocr_conf) in enumerate(extracted_lines, start=1):
        chunks.append(
            _with_timestamp(
                ParsedChunk(
                    text=line_text,
                    chunk_type="OCR_LINE",
                    line_start=line_number,
                    line_end=line_number,
                    metadata={
                        "ocr_engine": ocr_parser_name,
                        "ocr_confidence": round(ocr_conf, 4) if ocr_conf is not None else None,
                        "image_format": image_format,
                        "width": width,
                        "height": height,
                    },
                )
            )
        )
        structured_records.append(
            {
                "line_number": line_number,
                "text": line_text,
                "ocr_confidence": round(ocr_conf, 4) if ocr_conf is not None else None,
            }
        )

    warning = None if chunks else "PaddleOCR completed, but no readable text was detected in the image."
    return ParsedEvidence(
        chunks=chunks,
        parser_name=ocr_parser_name,
        warning=warning,
        encoding="utf-8",
        encoding_confidence=1.0,
        evidence_category=CATEGORY_IMAGE_OCR,
        structured_records=structured_records,
    )


def parse_evidence(filename: str, data: bytes) -> ParsedEvidence:
    extension = Path(filename).suffix.lower()
    chunks: list[ParsedChunk] = []
    structured_records: list[dict[str, Any]] = []
    warning: str | None = None
    encoding = "utf-8"
    encoding_confidence = 1.0
    columns_for_category: list[str] = []

    if extension in {".txt", ".log"}:
        text, encoding, encoding_confidence = decode_text(data)
        for line_number, line in enumerate(text.splitlines(), start=1):
            if line.strip():
                chunks.append(
                    _with_timestamp(
                        ParsedChunk(
                            line,
                            "LOG_LINE" if extension == ".log" else "TEXT_LINE",
                            line_start=line_number,
                            line_end=line_number,
                        )
                    )
                )
        parser_name = "plain-text"
        text_sample = text[:4096]
    elif extension == ".csv":
        text, encoding, encoding_confidence = decode_text(data)
        csv_reader = csv.reader(io.StringIO(text))
        raw_headers = next(csv_reader, None)
        if raw_headers is not None:
            headers = _deduplicate_headers(raw_headers)
            columns_for_category = list(headers)
            for row_number, raw_row in enumerate(csv_reader, start=2):
                if not any(cell != "" for cell in raw_row):
                    continue
                row_headers = list(headers)
                if len(raw_row) > len(headers):
                    for extra_idx in range(len(headers), len(raw_row)):
                        extra_name = f"extra_column_{extra_idx + 1}"
                        row_headers.append(extra_name)
                        if extra_name not in columns_for_category:
                            columns_for_category.append(extra_name)
                row_dict: dict[str, Any] = {}
                items: list[str] = []
                for idx, header in enumerate(row_headers):
                    value = raw_row[idx] if idx < len(raw_row) else None
                    row_dict[header] = value
                    if header and value is not None:
                        items.append(f"{header}: {value}")
                structured_records.append(row_dict)
                if items:
                    chunks.append(
                        _with_timestamp(
                            ParsedChunk(
                                "\n".join(items),
                                "CSV_ROW",
                                row_number=row_number,
                                metadata={"columns": list(row_dict.keys())},
                            )
                        )
                    )
        parser_name = "csv"
        text_sample = text[:4096]
    elif extension == ".json":
        text, encoding, encoding_confidence = decode_text(data)
        parsed = json.loads(text)
        chunks = [_with_timestamp(chunk) for chunk in _json_chunks(parsed)]
        structured_records = _extract_json_records(parsed)
        if structured_records:
            seen_cols: list[str] = []
            seen_set: set[str] = set()
            for rec in structured_records[:100]:
                for k in rec:
                    if k not in seen_set:
                        seen_set.add(k)
                        seen_cols.append(k)
            columns_for_category = seen_cols
        parser_name = "json"
        text_sample = text[:4096]
    elif extension == ".xml":
        chunks, structured_records, encoding, encoding_confidence = parse_xml_bytes(data)
        if structured_records:
            seen_cols = []
            seen_set = set()
            for rec in structured_records[:100]:
                for k in rec:
                    if k not in seen_set:
                        seen_set.add(k)
                        seen_cols.append(k)
            columns_for_category = seen_cols
        parser_name = "xml"
        text_sample = "\n".join(chunk.text for chunk in chunks[:10])[:4096]
    elif extension == ".xlsx":
        from openpyxl import load_workbook

        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        try:
            for sheet in workbook.worksheets:
                rows = sheet.iter_rows(values_only=True)
                first_row = next(rows, ())
                headers = _deduplicate_headers(
                    [str(value) if value is not None else f"column_{index + 1}" for index, value in enumerate(first_row)]
                )
                for header in headers:
                    if header not in columns_for_category:
                        columns_for_category.append(header)
                for row_number, row in enumerate(rows, start=2):
                    row_dict: dict[str, Any] = {}
                    items: list[str] = []
                    width = max(len(headers), len(row))
                    for index in range(width):
                        header = headers[index] if index < len(headers) else f"column_{index + 1}"
                        if header not in columns_for_category:
                            columns_for_category.append(header)
                        value = row[index] if index < len(row) else None
                        row_dict[header] = value
                        if value is not None:
                            items.append(f"{header}: {value}")
                    if items:
                        structured_records.append(row_dict)
                        chunks.append(
                            _with_timestamp(
                                ParsedChunk(
                                    "\n".join(items),
                                    "XLSX_ROW",
                                    row_number=row_number,
                                    metadata={"sheet": sheet.title, "headers": list(row_dict.keys())},
                                )
                            )
                        )
        finally:
            workbook.close()
        parser_name = "xlsx"
        text_sample = "\n".join(chunk.text for chunk in chunks[:10])[:4096]
    elif extension == ".pdf":
        import pymupdf

        document = pymupdf.open(stream=data, filetype="pdf")
        try:
            for page_index, page in enumerate(document, start=1):
                text = page.get_text("text")
                if text.strip():
                    chunks.append(_with_timestamp(ParsedChunk(text, "PDF_PAGE", page_number=page_index)))
        finally:
            document.close()
        warning = "PDF text extraction follows the file's text layer; visual reading order may differ."
        parser_name = "pymupdf"
        text_sample = "\n".join(chunk.text for chunk in chunks[:5])[:4096]
    elif extension == ".eml":
        message = BytesParser(policy=policy.default).parsebytes(data)
        header_lines = [
            f"From: {message.get('From', '')}",
            f"To: {message.get('To', '')}",
            f"Cc: {message.get('Cc', '')}",
            f"Subject: {message.get('Subject', '')}",
            f"Date: {message.get('Date', '')}",
        ]
        message_id = str(message.get("Message-ID", "")) or None
        header_chunk = ParsedChunk(
            "\n".join(line for line in header_lines if line.split(":", 1)[1].strip()), "EMAIL_HEADERS", message_id=message_id
        )
        try:
            if message.get("Date"):
                parsed_date = parsedate_to_datetime(str(message.get("Date")))
                if parsed_date.tzinfo is None:
                    parsed_date = parsed_date.replace(tzinfo=timezone.utc)
                header_chunk.observed_at = parsed_date.astimezone(timezone.utc)
                header_chunk.timestamp_raw = str(message.get("Date"))
                header_chunk.timestamp_precision = "EXACT"
        except (TypeError, ValueError, OverflowError):
            header_chunk.metadata["unparsed_timestamps"] = [str(message.get("Date"))]
        if header_chunk.text or header_chunk.message_id:
            chunks.append(header_chunk)
        bodies: list[str] = []
        html_body = ""
        if message.is_multipart():
            parts = message.walk()
        else:
            parts = [message]
        for part in parts:
            if part.get_content_disposition() == "attachment":
                continue
            content_type = part.get_content_type()
            if content_type not in {"text/plain", "text/html"}:
                continue
            try:
                content = part.get_content()
            except (LookupError, UnicodeError, AttributeError):
                payload = part.get_payload(decode=True) or b""
                content = payload.decode(part.get_content_charset() or "utf-8", errors="replace")
            if content_type == "text/plain":
                bodies.append(str(content))
            elif not html_body:
                html_body = str(content)
        body = "\n".join(bodies).strip()
        if not body and html_body:
            parser = _HTMLTextParser()
            parser.feed(html_body)
            body = "\n".join(parser.parts)
        if body:
            chunks.append(_with_timestamp(ParsedChunk(body, "EMAIL_BODY", message_id=message_id)))
        structured_records.append(
            {
                "from": str(message.get("From", "") or ""),
                "to": str(message.get("To", "") or ""),
                "cc": str(message.get("Cc", "") or ""),
                "subject": str(message.get("Subject", "") or ""),
                "date": str(message.get("Date", "") or ""),
                "message_id": message_id or "",
                "body": body,
            }
        )
        columns_for_category = ["from", "to", "cc", "subject", "date", "message_id", "body"]
        parser_name = "stdlib-email"
        text_sample = "\n".join(chunk.text for chunk in chunks)[:4096]
    elif extension in SUPPORTED_OCR_IMAGE_EXTENSIONS:
        return parse_image_ocr(filename, data, strict=True)
    else:
        raise ValueError("This file type is not supported.")

    category = detect_evidence_category(
        filename,
        text_sample=text_sample,
        columns=columns_for_category,
        parser_name=parser_name,
    )
    return ParsedEvidence(
        chunks=chunks,
        parser_name=parser_name,
        warning=warning,
        encoding=encoding,
        encoding_confidence=encoding_confidence,
        evidence_category=category,
        structured_records=structured_records,
    )


def extract_structured_records(filename: str, data: bytes) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Extract lossless structured records and parsing metadata for schema discovery."""
    parsed = parse_evidence(filename, data)
    records = list(parsed.structured_records)
    if not records and parsed.chunks:
        for idx, chunk in enumerate(parsed.chunks, start=1):
            kv_pairs: dict[str, Any] = {}
            for line in chunk.text.splitlines():
                if ":" in line:
                    left, right = line.split(":", 1)
                    if left.strip() and not re.search(r"\s{2,}", left.strip()) and len(left.strip()) <= 64:
                        kv_pairs[left.strip()] = right.strip()
                elif "=" in line and not line.strip().startswith("http"):
                    for m in re.finditer(r"([A-Za-z_][A-Za-z0-9_.-]*)=([^\s]+)", line):
                        kv_pairs[m.group(1)] = m.group(2)
            record: dict[str, Any] = {
                "_chunk_type": chunk.chunk_type,
                "_line_or_row": chunk.row_number or chunk.line_start or chunk.page_number or idx,
                "timestamp_raw": chunk.timestamp_raw,
                "text": chunk.text,
            }
            record.update(kv_pairs)
            records.append(record)
    meta = {
        "parser_name": parsed.parser_name,
        "encoding": parsed.encoding,
        "encoding_confidence": parsed.encoding_confidence,
        "evidence_category": parsed.evidence_category,
        "warning": parsed.warning,
        "chunk_count": len(parsed.chunks),
    }
    return records, meta

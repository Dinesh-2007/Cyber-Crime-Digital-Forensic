from __future__ import annotations

import csv
import io
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email import policy
from email.parser import BytesParser
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from dateutil import parser as date_parser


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


class _HTMLTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        if data.strip():
            self.parts.append(data.strip())


DATETIME_PATTERNS = [
    re.compile(r"\b\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:\s*(?:Z|UTC|GMT|[+-](?:[01]\d|2[0-3]):?[0-5]\d))?\b"),
    re.compile(r"\b[A-Z][a-z]{2,8}\s+\d{1,2},?\s+\d{4},?\s+\d{1,2}:\d{2}(?::\d{2})?(?:\s*[AP]M)?(?:\s+[+-]\d{4})?\b"),
    re.compile(r"\b\d{1,2}/\d{1,2}/\d{4}\s+\d{1,2}:\d{2}(?::\d{2})?\b"),
]
DATE_PATTERNS = [
    re.compile(r"\b\d{4}-\d{2}-\d{2}\b"),
    re.compile(r"\b[A-Z][a-z]{2,8}\s+\d{1,2},?\s+\d{4}\b"),
]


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


def parse_evidence(filename: str, data: bytes) -> ParsedEvidence:
    extension = Path(filename).suffix.lower()
    chunks: list[ParsedChunk] = []
    warning = None

    if extension in {".txt", ".log"}:
        text = data.decode("utf-8", errors="replace")
        for line_number, line in enumerate(text.splitlines(), start=1):
            if line.strip():
                chunks.append(
                    _with_timestamp(
                        ParsedChunk(
                            line, "LOG_LINE" if extension == ".log" else "TEXT_LINE", line_start=line_number, line_end=line_number
                        )
                    )
                )
        parser_name = "plain-text"
    elif extension == ".csv":
        text = data.decode("utf-8-sig", errors="replace")
        reader = csv.DictReader(io.StringIO(text))
        for row_number, row in enumerate(reader, start=2):
            items = [f"{key}: {value}" for key, value in row.items() if key and value is not None]
            if items:
                chunks.append(
                    _with_timestamp(
                        ParsedChunk("\n".join(items), "CSV_ROW", row_number=row_number, metadata={"columns": list(row.keys())})
                    )
                )
        parser_name = "csv"
    elif extension == ".json":
        parsed = json.loads(data.decode("utf-8-sig", errors="replace"))
        chunks = [_with_timestamp(chunk) for chunk in _json_chunks(parsed)]
        parser_name = "json"
    elif extension == ".xlsx":
        from openpyxl import load_workbook

        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        try:
            for sheet in workbook.worksheets:
                rows = sheet.iter_rows(values_only=True)
                headers = [str(value) if value is not None else f"column_{index + 1}" for index, value in enumerate(next(rows, ()))]
                for row_number, row in enumerate(rows, start=2):
                    items = [
                        f"{headers[index] if index < len(headers) else f'column_{index + 1}'}: {value}"
                        for index, value in enumerate(row)
                        if value is not None
                    ]
                    if items:
                        chunks.append(
                            _with_timestamp(
                                ParsedChunk(
                                    "\n".join(items),
                                    "XLSX_ROW",
                                    row_number=row_number,
                                    metadata={"sheet": sheet.title, "headers": headers},
                                )
                            )
                        )
        finally:
            workbook.close()
        parser_name = "xlsx"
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
        parser_name = "stdlib-email"
    else:
        raise ValueError("This file type is not supported.")

    return ParsedEvidence(chunks=chunks, parser_name=parser_name, warning=warning)

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit, urlunsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dateutil import parser as date_parser

from app.config import DEFAULT_PHONE_REGION

try:
    import phonenumbers
    from phonenumbers import NumberParseException, PhoneNumberFormat
except ImportError:  # pragma: no cover - fallback when phonenumbers is not yet installed
    phonenumbers = None  # type: ignore[assignment]
    NumberParseException = Exception  # type: ignore[assignment,misc]
    PhoneNumberFormat = None  # type: ignore[assignment]

EMAIL_RE = re.compile(
    r"^[A-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?(?:\.[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?)+$",
    re.I,
)
DOMAIN_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$", re.I)
HOSTNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,253}[a-z0-9]?$", re.I)
UPI_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}@[a-z0-9]{2,32}$", re.I)
HEX_HASH_RE = re.compile(r"^[0-9a-f]+$", re.I)
COORDS_RE = re.compile(r"^\s*\(?\s*([+-]?\d{1,3}(?:\.\d+)?)\s*[,;\s]\s*([+-]?\d{1,3}(?:\.\d+)?)\s*\)?\s*$")
TZ_TOKEN_RE = re.compile(r"(Z|UTC|GMT|[+-](?:[01]\d|2[0-3]):?[0-5]\d|[A-Z]{2,5}|[A-Za-z_]+/[A-Za-z_]+)\s*$")

PLACEHOLDER_VALUES = {
    "",
    "-",
    "--",
    "n/a",
    "na",
    "none",
    "null",
    "nil",
    "nan",
    "unknown",
    "undefined",
    "(none)",
    "(null)",
}

NAMESPACED_ID_TYPES = {
    "USERNAME",
    "USER_ID",
    "ACCOUNT_ID",
    "CONTACT_ID",
    "GROUP",
    "CONVERSATION",
    "MESSAGE",
    "CALL",
    "MESSAGE_ID",
    "DEVICE_ID",
    "COMPUTER_ID",
    "SESSION_ID",
    "CELL_TOWER_ID",
    "BANK_ACCOUNT",
    "PAYMENT_REFERENCE",
}

TEXT_LABEL_LOWER_TYPES = {
    "COMMUNICATION_PLATFORM",
    "APPLICATION",
    "PROCESS",
}

TEXT_LABEL_PRESERVE_TYPES = {
    "PERSON",
    "ORGANIZATION",
    "ATTACHMENT",
    "MERCHANT",
    "BENEFICIARY",
    "ADDRESS",
    "CITY",
    "COUNTRY",
    "NAMED_LOCATION",
    "GEOFENCE",
    "FILENAME",
    "DIGITAL_ARTIFACT",
}

DEFAULT_TIMESTAMP_FORMATS = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d %H:%M:%S.%f",
    "%Y-%m-%dT%H:%M:%S.%f",
    "%Y/%m/%d %H:%M:%S",
    "%d/%m/%Y %H:%M:%S",
    "%m/%d/%Y %H:%M:%S",
    "%d-%m-%Y %H:%M:%S",
    "%Y-%m-%d",
)


@dataclass(frozen=True)
class ParsedTimestamp:
    utc_datetime: datetime
    raw_value: str
    original_timezone: str | None
    precision: str


def _is_placeholder(value: str) -> bool:
    return value.strip().lower() in PLACEHOLDER_VALUES


def normalize_email(raw: str) -> str | None:
    value = raw.strip().strip("<>()[]{}.,;:")
    if len(value) > 254 or not EMAIL_RE.fullmatch(value):
        return None
    local, domain = value.rsplit("@", 1)
    return f"{local.lower()}@{domain.lower()}"


def normalize_phone(raw: str, default_region: str = DEFAULT_PHONE_REGION) -> str | None:
    value = raw.strip()
    if not value or _is_placeholder(value):
        return None
    digits = re.sub(r"\D", "", value)
    if not 7 <= len(digits) <= 15:
        return None

    region = (default_region or "IN").strip().upper()
    if phonenumbers is not None:
        try:
            parse_region = None if value.startswith("+") else region
            parsed = phonenumbers.parse(value, parse_region)
            if phonenumbers.is_possible_number(parsed):
                return phonenumbers.format_number(parsed, PhoneNumberFormat.E164)
        except NumberParseException:
            pass

    if value.startswith("+"):
        return f"+{digits}"
    if region == "IN":
        if len(digits) == 10:
            return f"+91{digits}"
        if len(digits) == 11 and digits.startswith("0"):
            return f"+91{digits[1:]}"
        if len(digits) == 12 and digits.startswith("91"):
            return f"+{digits}"
    if region == "US" and len(digits) == 10:
        return f"+1{digits}"
    # Preserve a deterministic normalized representation without claiming an E.164 country code.
    return digits


def normalize_ip(raw: str) -> tuple[str, str] | None:
    try:
        parsed = ipaddress.ip_address(raw.strip().strip("[](),;"))
        return ("IPV4" if parsed.version == 4 else "IPV6", parsed.compressed.lower())
    except ValueError:
        return None


def normalize_url(raw: str) -> str | None:
    value = raw.strip().rstrip('.,;:!?)"]}')
    try:
        parts = urlsplit(value)
        if parts.scheme.lower() not in {"http", "https"} or not parts.hostname:
            return None
        scheme = parts.scheme.lower()
        host = parts.hostname.lower()
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        try:
            port = parts.port
        except ValueError:
            return None
        netloc = host
        if parts.username:
            netloc = f"{parts.username}:{parts.password or ''}@{netloc}"
        if port and not ((scheme == "http" and port == 80) or (scheme == "https" and port == 443)):
            netloc += f":{port}"
        return urlunsplit((scheme, netloc, parts.path or "/", parts.query, parts.fragment))
    except (ValueError, UnicodeError):
        return None


def normalize_domain(raw: str) -> str | None:
    value = raw.strip().strip("<>()[]{}.,;:\"'").rstrip(".").lower()
    if not value or _is_placeholder(value):
        return None
    if ":" in value:
        host_part, port_part = value.rsplit(":", 1)
        if port_part.isdigit() and 1 <= int(port_part) <= 65535:
            value = host_part
        else:
            return None
    if normalize_ip(value) is not None:
        return None
    if len(value) > 253 or "." not in value:
        return None
    labels = value.split(".")
    if any(not DOMAIN_LABEL_RE.fullmatch(label) for label in labels):
        return None
    tld = labels[-1]
    if not (len(tld) >= 2 and (tld.isalpha() or tld.startswith("xn--"))):
        return None
    return value


def normalize_hostname(raw: str) -> str | None:
    value = raw.strip().strip("\"'").rstrip(".").lower()
    if not value or _is_placeholder(value):
        return None
    if normalize_ip(value) is not None:
        return None
    if not HOSTNAME_RE.fullmatch(value):
        return None
    return value


def normalize_mac_address(raw: str) -> str | None:
    value = raw.strip().strip("[](){}\"'").lower()
    if not value or _is_placeholder(value):
        return None
    hex_only = re.sub(r"[:\-.]", "", value)
    if len(hex_only) != 12 or not re.fullmatch(r"[0-9a-f]{12}", hex_only):
        return None
    return ":".join(hex_only[idx : idx + 2] for idx in range(0, 12, 2))


def normalize_imei(raw: str) -> str | None:
    digits = re.sub(r"[\s\-]", "", raw.strip())
    if len(digits) not in {14, 15} or not digits.isdigit():
        return None
    return digits


def normalize_imsi(raw: str) -> str | None:
    digits = re.sub(r"[\s\-]", "", raw.strip())
    if len(digits) not in {14, 15} or not digits.isdigit():
        return None
    return digits


def normalize_file_hash(raw: str) -> str | None:
    value = raw.strip().lower()
    if not value or len(value) not in {32, 40, 64, 128}:
        return None
    if not HEX_HASH_RE.fullmatch(value):
        return None
    return value


def normalize_upi_id(raw: str) -> str | None:
    value = raw.strip().strip("<>()[]{}.,;:").lower()
    if not value or _is_placeholder(value) or not UPI_RE.fullmatch(value):
        return None
    return value


def normalize_transaction_id(raw: str, *, allow_generic: bool = False) -> str | None:
    value = raw.strip()
    if not value or _is_placeholder(value):
        return None
    if re.fullmatch(r"(?:TXN|UPI|UTR|REF|TRX|TNO)[-_]?(?=[A-Z0-9]*\d)[A-Z0-9]{3,}", value, re.I):
        return value.upper()
    if allow_generic:
        collapsed = re.sub(r"\s+", "", value)
        if collapsed.lower() in PLACEHOLDER_VALUES or collapsed.lower() in {"reference", "txn", "id"}:
            return None
        if re.fullmatch(r"[A-Z0-9][A-Z0-9._:/-]{1,127}", collapsed, re.I):
            return collapsed.upper()
    return None


def normalize_coordinates(raw: str) -> str | None:
    match = COORDS_RE.fullmatch(raw)
    if not match:
        return None
    try:
        lat = float(match.group(1))
        lng = float(match.group(2))
    except ValueError:
        return None
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0):
        return None
    return f"{lat:.6f},{lng:.6f}"


def normalize_coordinates_pair(lat: Any, lng: Any) -> str | None:
    if lat is None or lng is None:
        return None
    try:
        lat_val = float(str(lat).strip())
        lng_val = float(str(lng).strip())
    except ValueError:
        return None
    if not (-90.0 <= lat_val <= 90.0 and -180.0 <= lng_val <= 180.0):
        return None
    return f"{lat_val:.6f},{lng_val:.6f}"


def normalize_file_path(raw: str) -> str | None:
    value = raw.strip().strip("\"'")
    if not value or _is_placeholder(value):
        return None
    if "\\" in value and not value.startswith("/"):
        value = re.sub(r"\\{2,}", r"\\", value)
    else:
        value = re.sub(r"/{2,}", "/", value)
    return value[:1024]


def _clean_namespace(namespace: str) -> str:
    cleaned = re.sub(r"[^a-z0-9._-]+", "_", namespace.strip().lower()).strip("_")
    return cleaned


def normalize_namespaced_id(entity_type: str, raw: str, namespace: str | None = None) -> str | None:
    value = re.sub(r"\s+", " ", raw.strip())
    if not value or _is_placeholder(value):
        return None
    if namespace:
        ns = _clean_namespace(namespace)
        if ns:
            if ":" in value:
                prefix, rest = value.split(":", 1)
                if _clean_namespace(prefix) == ns and rest.strip():
                    return f"{ns}:{rest.strip()}"[:1024]
            return f"{ns}:{value}"[:1024]
    if ":" in value:
        prefix, rest = value.split(":", 1)
        if prefix and rest.strip() and re.fullmatch(r"[a-z0-9._-]{1,32}", prefix, re.I):
            return f"{prefix.lower()}:{rest.strip()}"[:1024]
    return value[:1024]


def normalize_text_label(raw: str, *, lowercase: bool = False) -> str | None:
    value = re.sub(r"\s+", " ", raw.strip())
    if not value or _is_placeholder(value):
        return None
    return (value.lower() if lowercase else value)[:1024]


def _resolve_tzinfo(tz_name: str | None) -> timezone | ZoneInfo:
    if not tz_name or tz_name.upper() in {"UTC", "Z", "GMT"}:
        return timezone.utc
    offset_match = re.fullmatch(r"([+-])(\d{2}):?(\d{2})", tz_name.strip())
    if offset_match:
        sign = 1 if offset_match.group(1) == "+" else -1
        hours = int(offset_match.group(2))
        minutes = int(offset_match.group(3))
        from datetime import timedelta

        return timezone(sign * timedelta(hours=hours, minutes=minutes))
    try:
        return ZoneInfo(tz_name.strip())
    except ZoneInfoNotFoundError:
        return timezone.utc


def parse_timestamp(
    raw: Any,
    *,
    formats: list[str] | tuple[str, ...] | None = None,
    default_timezone: str = "UTC",
    dayfirst: bool = False,
) -> ParsedTimestamp | None:
    if raw is None:
        return None
    if isinstance(raw, datetime):
        tz_label = raw.tzname() or (default_timezone if raw.tzinfo is None else None)
        aware = raw.replace(tzinfo=_resolve_tzinfo(default_timezone)) if raw.tzinfo is None else raw
        return ParsedTimestamp(
            utc_datetime=aware.astimezone(timezone.utc),
            raw_value=raw.isoformat(),
            original_timezone=tz_label,
            precision="EXACT",
        )

    raw_str = str(raw).strip()
    if not raw_str or _is_placeholder(raw_str):
        return None

    # Handle numeric Unix epochs (seconds, milliseconds, microseconds).
    if re.fullmatch(r"\d{10}(?:\.\d+)?|\d{13}|\d{16}", raw_str):
        num = float(raw_str)
        if len(raw_str.split(".")[0]) == 13:
            num /= 1_000.0
        elif len(raw_str.split(".")[0]) == 16:
            num /= 1_000_000.0
        # Restrict to sane investigative range (1980-01-01 to 2100-01-01).
        if 315_532_800 <= num <= 4_102_444_800:
            return ParsedTimestamp(
                utc_datetime=datetime.fromtimestamp(num, tz=timezone.utc),
                raw_value=raw_str,
                original_timezone="UTC",
                precision="EPOCH",
            )

    candidate_formats = list(formats or ()) + list(DEFAULT_TIMESTAMP_FORMATS)
    for fmt in candidate_formats:
        try:
            parsed = datetime.strptime(raw_str, fmt)
            precision = "DATE_ONLY" if fmt == "%Y-%m-%d" else "EXACT"
            aware = parsed.replace(tzinfo=_resolve_tzinfo(default_timezone))
            return ParsedTimestamp(
                utc_datetime=aware.astimezone(timezone.utc),
                raw_value=raw_str,
                original_timezone=default_timezone,
                precision=precision,
            )
        except ValueError:
            continue

    try:
        parsed = date_parser.parse(raw_str, fuzzy=False, dayfirst=dayfirst)
    except (ValueError, OverflowError, TypeError):
        return None

    tz_match = TZ_TOKEN_RE.search(raw_str)
    if parsed.tzinfo is None:
        original_tz = default_timezone if default_timezone else "UNKNOWN"
        aware = parsed.replace(tzinfo=_resolve_tzinfo(default_timezone))
    else:
        original_tz = tz_match.group(1) if tz_match else (parsed.tzname() or "UTC")
        aware = parsed
    has_time = any(sep in raw_str for sep in (":", "T"))
    return ParsedTimestamp(
        utc_datetime=aware.astimezone(timezone.utc),
        raw_value=raw_str,
        original_timezone=original_tz,
        precision="EXACT" if has_time else "DATE_ONLY",
    )


def normalize(
    entity_type: str,
    raw: str,
    *,
    default_region: str = DEFAULT_PHONE_REGION,
    namespace: str | None = None,
    from_mapped_field: bool = False,
) -> str | None:
    etype = entity_type.strip().upper()
    if not etype or raw is None:
        return None
    raw_str = str(raw)
    if etype == "EMAIL":
        return normalize_email(raw_str)
    if etype == "PHONE":
        return normalize_phone(raw_str, default_region=default_region)
    if etype in {"IPV4", "IPV6"}:
        result = normalize_ip(raw_str)
        return result[1] if result and result[0] == etype else None
    if etype == "URL":
        return normalize_url(raw_str)
    if etype == "DOMAIN":
        return normalize_domain(raw_str)
    if etype == "HOSTNAME":
        return normalize_hostname(raw_str)
    if etype == "MAC_ADDRESS":
        return normalize_mac_address(raw_str)
    if etype == "IMEI":
        return normalize_imei(raw_str)
    if etype == "IMSI":
        return normalize_imsi(raw_str)
    if etype == "FILE_HASH":
        return normalize_file_hash(raw_str)
    if etype == "UPI_ID":
        return normalize_upi_id(raw_str)
    if etype == "TRANSACTION_ID":
        return normalize_transaction_id(raw_str, allow_generic=from_mapped_field)
    if etype == "COORDINATES":
        return normalize_coordinates(raw_str)
    if etype == "FILE_PATH":
        return normalize_file_path(raw_str)
    if etype in NAMESPACED_ID_TYPES:
        return normalize_namespaced_id(etype, raw_str, namespace=namespace)
    if etype in TEXT_LABEL_LOWER_TYPES:
        return normalize_text_label(raw_str, lowercase=True)
    if etype in TEXT_LABEL_PRESERVE_TYPES:
        return normalize_text_label(raw_str, lowercase=False)
    if from_mapped_field:
        # Custom or dynamic entity type supplied from a mapped field or explicit custom registration.
        return normalize_namespaced_id(etype, raw_str, namespace=namespace)
    return None

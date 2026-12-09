from __future__ import annotations

import ipaddress
import re
from urllib.parse import urlsplit, urlunsplit

EMAIL_RE = re.compile(
    r"^[A-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?(?:\.[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?)+$", re.I
)


def normalize_email(raw: str) -> str | None:
    value = raw.strip().strip("<>()[]{}.,;:")
    if len(value) > 254 or not EMAIL_RE.fullmatch(value):
        return None
    local, domain = value.rsplit("@", 1)
    return f"{local.lower()}@{domain.lower()}"


def normalize_phone(raw: str, default_region: str = "IN") -> str | None:
    value = raw.strip()
    digits = re.sub(r"\D", "", value)
    if not 7 <= len(digits) <= 15:
        return None
    if value.startswith("+"):
        return f"+{digits}"
    if default_region.upper() == "IN":
        if len(digits) == 10:
            return f"+91{digits}"
        if len(digits) == 11 and digits.startswith("0"):
            return f"+91{digits[1:]}"
        if len(digits) == 12 and digits.startswith("91"):
            return f"+{digits}"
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


def normalize_transaction_id(raw: str) -> str | None:
    value = raw.strip()
    if not re.fullmatch(r"(?:TXN|UPI|UTR|REF|TRX|TNO)[-_]?(?=[A-Z0-9]*\d)[A-Z0-9]{3,}", value, re.I):
        return None
    return value.upper()


def normalize(entity_type: str, raw: str) -> str | None:
    if entity_type == "EMAIL":
        return normalize_email(raw)
    if entity_type == "PHONE":
        return normalize_phone(raw)
    if entity_type in {"IPV4", "IPV6"}:
        result = normalize_ip(raw)
        return result[1] if result and result[0] == entity_type else None
    if entity_type == "URL":
        return normalize_url(raw)
    if entity_type == "TRANSACTION_ID":
        return normalize_transaction_id(raw)
    return None

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from rapidfuzz import fuzz

from app.services.parsing import (
    CATEGORY_CDR,
    CATEGORY_FINANCIAL_RECORD,
    CATEGORY_GPS_RECORD,
    CATEGORY_NETWORK_AUTH_LOG,
    CATEGORY_STRUCTURED_COMMUNICATION,
)
from app.services.schema_discovery import DiscoveredField, DiscoveredSchema

AMBIGUITY_SCORE_MARGIN = 0.16
MIN_SUGGESTION_SCORE = 0.58
HIGH_CONFIDENCE_THRESHOLD = 0.88


@dataclass(frozen=True)
class CanonicalFieldSpec:
    canonical_name: str
    category: str
    entity_type: str | None
    expected_types: tuple[str, ...]
    aliases: tuple[str, ...]
    context_categories: tuple[str, ...] = ()
    description: str = ""
    is_event_property: bool = False


DEFAULT_CANONICAL_SPECS: tuple[CanonicalFieldSpec, ...] = (
    # Timestamps & Duration
    CanonicalFieldSpec(
        canonical_name="TIMESTAMP",
        category="TIME",
        entity_type=None,
        expected_types=("datetime", "string", "integer"),
        aliases=("timestamp", "event_time", "created_at", "occurred_at", "log_time", "datetime", "date_time", "ts", "time", "date"),
        description="Primary event timestamp",
        is_event_property=True,
    ),
    CanonicalFieldSpec(
        canonical_name="START_TIMESTAMP",
        category="TIME",
        entity_type=None,
        expected_types=("datetime", "string", "integer"),
        aliases=("call_start", "start_time", "start_timestamp", "session_start", "begin_time", "started_at", "stime"),
        description="Event or session start timestamp",
        is_event_property=True,
    ),
    CanonicalFieldSpec(
        canonical_name="END_TIMESTAMP",
        category="TIME",
        entity_type=None,
        expected_types=("datetime", "string", "integer"),
        aliases=("call_end", "end_time", "end_timestamp", "session_end", "finish_time", "ended_at", "ltime"),
        description="Event or session end timestamp",
        is_event_property=True,
    ),
    CanonicalFieldSpec(
        canonical_name="DURATION",
        category="TIME",
        entity_type=None,
        expected_types=("integer", "float", "string"),
        aliases=("duration", "call_duration", "duration_sec", "duration_seconds", "elapsed", "dur"),
        description="Event duration in seconds or source units",
        is_event_property=True,
    ),
    # Device & Network
    CanonicalFieldSpec(
        canonical_name="SOURCE_IP",
        category="DEVICE_NETWORK",
        entity_type="IPV4",
        expected_types=("ip_address", "string"),
        aliases=("src_ip", "srcip", "source_ip", "sourceip", "source_address", "src_addr", "client_ip", "origin_ip", "saddr"),
        context_categories=(CATEGORY_NETWORK_AUTH_LOG,),
        description="Source IPv4 or IPv6 address",
    ),
    CanonicalFieldSpec(
        canonical_name="DESTINATION_IP",
        category="DEVICE_NETWORK",
        entity_type="IPV4",
        expected_types=("ip_address", "string"),
        aliases=("dst_ip", "dstip", "dest_ip", "destip", "destination_ip", "destination_address", "dst_addr", "server_ip", "target_ip", "daddr"),
        context_categories=(CATEGORY_NETWORK_AUTH_LOG,),
        description="Destination IPv4 or IPv6 address",
    ),
    CanonicalFieldSpec(
        canonical_name="IP_ADDRESS",
        category="DEVICE_NETWORK",
        entity_type="IPV4",
        expected_types=("ip_address", "string"),
        aliases=("ip", "ip_address", "ip_addr", "host_ip", "remote_ip"),
        description="Generic IP address",
    ),
    CanonicalFieldSpec(
        canonical_name="MAC_ADDRESS",
        category="DEVICE_NETWORK",
        entity_type="MAC_ADDRESS",
        expected_types=("mac_address", "string"),
        aliases=("mac", "mac_address", "mac_addr", "src_mac", "dst_mac", "hardware_address"),
        context_categories=(CATEGORY_NETWORK_AUTH_LOG,),
        description="Hardware MAC address",
    ),
    CanonicalFieldSpec(
        canonical_name="IMEI",
        category="DEVICE_NETWORK",
        entity_type="IMEI",
        expected_types=("imei", "integer", "string"),
        aliases=("imei", "device_imei", "handset_imei", "calling_imei"),
        context_categories=(CATEGORY_CDR,),
        description="15-digit mobile equipment identifier",
    ),
    CanonicalFieldSpec(
        canonical_name="IMSI",
        category="DEVICE_NETWORK",
        entity_type="IMSI",
        expected_types=("imsi", "integer", "string"),
        aliases=("imsi", "subscriber_imsi", "sim_imsi"),
        context_categories=(CATEGORY_CDR,),
        description="International Mobile Subscriber Identity",
    ),
    CanonicalFieldSpec(
        canonical_name="DEVICE_ID",
        category="DEVICE_NETWORK",
        entity_type="DEVICE_ID",
        expected_types=("string", "uuid", "integer"),
        aliases=("device_id", "device", "device_serial", "terminal_id", "endpoint_id"),
        description="Device identifier",
    ),
    CanonicalFieldSpec(
        canonical_name="COMPUTER_ID",
        category="DEVICE_NETWORK",
        entity_type="COMPUTER_ID",
        expected_types=("string",),
        aliases=("computer_id", "pc", "workstation", "computer_name", "asset_id"),
        context_categories=(CATEGORY_NETWORK_AUTH_LOG,),
        description="Workstation or host identifier",
    ),
    CanonicalFieldSpec(
        canonical_name="HOSTNAME",
        category="DEVICE_NETWORK",
        entity_type="HOSTNAME",
        expected_types=("string",),
        aliases=("hostname", "host_name", "src_host", "dst_host", "fqdn"),
        context_categories=(CATEGORY_NETWORK_AUTH_LOG,),
        description="Network hostname",
    ),
    CanonicalFieldSpec(
        canonical_name="SESSION_ID",
        category="DEVICE_NETWORK",
        entity_type="SESSION_ID",
        expected_types=("string", "uuid"),
        aliases=("session_id", "session", "auth_session", "logon_id", "conn_id"),
        context_categories=(CATEGORY_NETWORK_AUTH_LOG,),
        description="Authentication or network session ID",
    ),
    CanonicalFieldSpec(
        canonical_name="CELL_TOWER_ID",
        category="DEVICE_NETWORK",
        entity_type="CELL_TOWER_ID",
        expected_types=("string", "integer"),
        aliases=("cell_tower_id", "cell_tower", "tower_id", "cgi", "cell_id", "lac_cid"),
        context_categories=(CATEGORY_CDR,),
        description="Cell tower identifier",
    ),
    CanonicalFieldSpec(
        canonical_name="URL",
        category="DEVICE_NETWORK",
        entity_type="URL",
        expected_types=("url", "string"),
        aliases=("url", "uri", "request_url", "target_url", "link", "href"),
        description="HTTP/HTTPS URL",
    ),
    CanonicalFieldSpec(
        canonical_name="DOMAIN",
        category="DEVICE_NETWORK",
        entity_type="DOMAIN",
        expected_types=("string",),
        aliases=("domain", "domain_name", "host_domain", "dns_query"),
        description="DNS domain name",
    ),
    # Identity & Communication Participants
    CanonicalFieldSpec(
        canonical_name="CALLER",
        category="COMMUNICATION",
        entity_type="PHONE",
        expected_types=("phone", "string", "integer"),
        aliases=("caller", "calling_number", "from_number", "a_party", "calling_party", "caller_id", "src_phone"),
        context_categories=(CATEGORY_CDR, CATEGORY_STRUCTURED_COMMUNICATION),
        description="Originating caller or phone number",
    ),
    CanonicalFieldSpec(
        canonical_name="RECEIVER",
        category="COMMUNICATION",
        entity_type="PHONE",
        expected_types=("phone", "string", "integer"),
        aliases=("callee", "called_number", "to_number", "b_party", "called_party", "callee_id", "dst_phone"),
        context_categories=(CATEGORY_CDR, CATEGORY_STRUCTURED_COMMUNICATION),
        description="Receiving party or called phone number",
    ),
    CanonicalFieldSpec(
        canonical_name="USER_IDENTIFIER",
        category="IDENTITY",
        entity_type="USER_ID",
        expected_types=("string", "email", "integer"),
        aliases=("user", "username", "user_id", "userid", "actor_id", "login_user", "employee_id", "uid"),
        description="User or account handle",
    ),
    CanonicalFieldSpec(
        canonical_name="ACCOUNT_ID",
        category="IDENTITY",
        entity_type="ACCOUNT_ID",
        expected_types=("string", "integer"),
        aliases=("account_id", "acct_id", "customer_id", "client_id"),
        description="Account identifier",
    ),
    CanonicalFieldSpec(
        canonical_name="PERSON_NAME",
        category="IDENTITY",
        entity_type="PERSON",
        expected_types=("string",),
        aliases=("person", "person_name", "full_name", "display_name", "subscriber_name", "contact_name"),
        description="Person or subscriber display name",
    ),
    CanonicalFieldSpec(
        canonical_name="ORGANIZATION",
        category="IDENTITY",
        entity_type="ORGANIZATION",
        expected_types=("string",),
        aliases=("organization", "org", "company", "employer", "department"),
        description="Organization name",
    ),
    CanonicalFieldSpec(
        canonical_name="EMAIL",
        category="IDENTITY",
        entity_type="EMAIL",
        expected_types=("email", "string"),
        aliases=("email", "email_address", "e_mail", "mail"),
        description="Email address",
    ),
    CanonicalFieldSpec(
        canonical_name="SENDER_EMAIL",
        category="IDENTITY",
        entity_type="EMAIL",
        expected_types=("email", "string"),
        aliases=("sender_email", "from_email", "from_address", "mail_from"),
        context_categories=(CATEGORY_STRUCTURED_COMMUNICATION,),
        description="Sender email address",
    ),
    CanonicalFieldSpec(
        canonical_name="RECEIVER_EMAIL",
        category="IDENTITY",
        entity_type="EMAIL",
        expected_types=("email", "string"),
        aliases=("receiver_email", "recipient_email", "to_email", "to_address", "rcpt_to"),
        context_categories=(CATEGORY_STRUCTURED_COMMUNICATION,),
        description="Recipient email address",
    ),
    CanonicalFieldSpec(
        canonical_name="PHONE",
        category="IDENTITY",
        entity_type="PHONE",
        expected_types=("phone", "string", "integer"),
        aliases=("phone", "phone_number", "mobile", "mobile_number", "msisdn", "telephone", "contact_number"),
        description="Phone number",
    ),
    # Communication Metadata
    CanonicalFieldSpec(
        canonical_name="CONVERSATION_ID",
        category="COMMUNICATION",
        entity_type="CONVERSATION",
        expected_types=("string", "integer", "uuid"),
        aliases=("conversation_id", "chat_id", "group_id", "thread_id", "room_id", "channel_id"),
        context_categories=(CATEGORY_STRUCTURED_COMMUNICATION, CATEGORY_CDR),
        description="Chat, group, or conversation thread identifier",
    ),
    CanonicalFieldSpec(
        canonical_name="GROUP_ID",
        category="IDENTITY",
        entity_type="GROUP",
        expected_types=("string", "integer"),
        aliases=("group_id", "iam_group", "security_group", "role_group"),
        context_categories=(CATEGORY_NETWORK_AUTH_LOG,),
        description="Security or organizational group identifier",
    ),
    CanonicalFieldSpec(
        canonical_name="MESSAGE_ID",
        category="COMMUNICATION",
        entity_type="MESSAGE_ID",
        expected_types=("string", "uuid"),
        aliases=("message_id", "msg_id", "mid", "sms_id"),
        context_categories=(CATEGORY_STRUCTURED_COMMUNICATION,),
        description="Unique message identifier",
    ),
    CanonicalFieldSpec(
        canonical_name="MESSAGE_CONTENT",
        category="COMMUNICATION",
        entity_type=None,
        expected_types=("string",),
        aliases=("message", "message_text", "body", "text", "content", "chat_text", "sms_body"),
        context_categories=(CATEGORY_STRUCTURED_COMMUNICATION,),
        description="Message body text",
        is_event_property=True,
    ),
    CanonicalFieldSpec(
        canonical_name="SUBJECT",
        category="COMMUNICATION",
        entity_type=None,
        expected_types=("string",),
        aliases=("subject", "email_subject", "title"),
        context_categories=(CATEGORY_STRUCTURED_COMMUNICATION,),
        description="Communication subject",
        is_event_property=True,
    ),
    CanonicalFieldSpec(
        canonical_name="CHANNEL",
        category="COMMUNICATION",
        entity_type="COMMUNICATION_PLATFORM",
        expected_types=("string",),
        aliases=("channel", "platform", "app", "communication_channel", "protocol", "proto", "medium"),
        description="Communication channel or transport protocol",
        is_event_property=True,
    ),
    CanonicalFieldSpec(
        canonical_name="ATTACHMENT",
        category="COMMUNICATION",
        entity_type="ATTACHMENT",
        expected_types=("string",),
        aliases=("attachment", "attachment_name", "media_file", "attachments"),
        context_categories=(CATEGORY_STRUCTURED_COMMUNICATION,),
        description="Attachment filename or reference",
    ),
    # Financial
    CanonicalFieldSpec(
        canonical_name="TRANSACTION_ID",
        category="FINANCIAL",
        entity_type="TRANSACTION_ID",
        expected_types=("string", "uuid"),
        aliases=("txn_id", "transaction_id", "transaction_ref", "tx_id", "utr", "payment_id", "ref_no", "reference_id"),
        context_categories=(CATEGORY_FINANCIAL_RECORD,),
        description="Financial transaction identifier",
    ),
    CanonicalFieldSpec(
        canonical_name="AMOUNT",
        category="FINANCIAL",
        entity_type=None,
        expected_types=("float", "integer", "string"),
        aliases=("amount", "txn_amount", "transfer_amount", "value", "total_amount", "debit_amount", "credit_amount"),
        context_categories=(CATEGORY_FINANCIAL_RECORD,),
        description="Monetary amount",
        is_event_property=True,
    ),
    CanonicalFieldSpec(
        canonical_name="CURRENCY",
        category="FINANCIAL",
        entity_type=None,
        expected_types=("string",),
        aliases=("currency", "curr", "currency_code", "ccy"),
        context_categories=(CATEGORY_FINANCIAL_RECORD,),
        description="ISO currency code",
        is_event_property=True,
    ),
    CanonicalFieldSpec(
        canonical_name="BANK_ACCOUNT",
        category="FINANCIAL",
        entity_type="BANK_ACCOUNT",
        expected_types=("string", "integer"),
        aliases=("bank_account", "account_number", "acct_no", "iban", "from_account", "to_account", "nameorig", "name_orig", "namedest", "name_dest"),
        context_categories=(CATEGORY_FINANCIAL_RECORD,),
        description="Bank or financial account identifier",
    ),
    CanonicalFieldSpec(
        canonical_name="UPI_ID",
        category="FINANCIAL",
        entity_type="UPI_ID",
        expected_types=("string", "email"),
        aliases=("upi_id", "vpa", "payer_vpa", "payee_vpa"),
        context_categories=(CATEGORY_FINANCIAL_RECORD,),
        description="UPI virtual payment address",
    ),
    CanonicalFieldSpec(
        canonical_name="PAYMENT_REFERENCE",
        category="FINANCIAL",
        entity_type="PAYMENT_REFERENCE",
        expected_types=("string",),
        aliases=("payment_reference", "payment_ref", "remittance_info", "invoice_no"),
        context_categories=(CATEGORY_FINANCIAL_RECORD,),
        description="Payment or invoice reference",
    ),
    CanonicalFieldSpec(
        canonical_name="MERCHANT",
        category="FINANCIAL",
        entity_type="MERCHANT",
        expected_types=("string",),
        aliases=("merchant", "merchant_name", "vendor", "payee_name"),
        context_categories=(CATEGORY_FINANCIAL_RECORD,),
        description="Merchant name or identifier",
    ),
    CanonicalFieldSpec(
        canonical_name="BENEFICIARY",
        category="FINANCIAL",
        entity_type="BENEFICIARY",
        expected_types=("string",),
        aliases=("beneficiary", "beneficiary_name", "payee", "recipient_account"),
        context_categories=(CATEGORY_FINANCIAL_RECORD,),
        description="Beneficiary or payee",
    ),
    # Location
    CanonicalFieldSpec(
        canonical_name="LATITUDE",
        category="LOCATION",
        entity_type="COORDINATES",
        expected_types=("float", "string"),
        aliases=("lat", "latitude", "gps_lat", "location_lat", "y_coord"),
        context_categories=(CATEGORY_GPS_RECORD, CATEGORY_CDR),
        description="WGS84 latitude in decimal degrees",
    ),
    CanonicalFieldSpec(
        canonical_name="LONGITUDE",
        category="LOCATION",
        entity_type="COORDINATES",
        expected_types=("float", "string"),
        aliases=("lng", "lon", "long", "longitude", "gps_lon", "gps_lng", "location_lon", "x_coord"),
        context_categories=(CATEGORY_GPS_RECORD, CATEGORY_CDR),
        description="WGS84 longitude in decimal degrees",
    ),
    CanonicalFieldSpec(
        canonical_name="COORDINATES",
        category="LOCATION",
        entity_type="COORDINATES",
        expected_types=("coordinates", "string"),
        aliases=("coordinates", "coords", "lat_lon", "gps_coordinates", "geo_point"),
        context_categories=(CATEGORY_GPS_RECORD,),
        description="Combined lat,lon coordinate pair",
    ),
    CanonicalFieldSpec(
        canonical_name="LOCATION_NAME",
        category="LOCATION",
        entity_type="NAMED_LOCATION",
        expected_types=("string",),
        aliases=("location", "location_name", "place", "site", "tower_location"),
        description="Named location",
    ),
    CanonicalFieldSpec(
        canonical_name="ADDRESS",
        category="LOCATION",
        entity_type="ADDRESS",
        expected_types=("string",),
        aliases=("address", "street_address", "postal_address", "mailing_address"),
        description="Street or physical address",
    ),
    CanonicalFieldSpec(
        canonical_name="CITY",
        category="LOCATION",
        entity_type="CITY",
        expected_types=("string",),
        aliases=("city", "town", "municipality"),
        description="City name",
    ),
    CanonicalFieldSpec(
        canonical_name="COUNTRY",
        category="LOCATION",
        entity_type="COUNTRY",
        expected_types=("string",),
        aliases=("country", "country_code", "nation"),
        description="Country name or ISO code",
    ),
    # Digital Artifacts & Event Metadata
    CanonicalFieldSpec(
        canonical_name="FILENAME",
        category="DIGITAL_ARTIFACTS",
        entity_type="FILENAME",
        expected_types=("string",),
        aliases=("filename", "file_name", "document_name"),
        description="Artifact filename",
    ),
    CanonicalFieldSpec(
        canonical_name="FILE_PATH",
        category="DIGITAL_ARTIFACTS",
        entity_type="FILE_PATH",
        expected_types=("string",),
        aliases=("file_path", "filepath", "path", "target_path"),
        description="File system path",
    ),
    CanonicalFieldSpec(
        canonical_name="FILE_HASH",
        category="DIGITAL_ARTIFACTS",
        entity_type="FILE_HASH",
        expected_types=("hash", "string"),
        aliases=("file_hash", "hash", "sha256", "sha1", "md5", "checksum"),
        description="Cryptographic file hash",
    ),
    CanonicalFieldSpec(
        canonical_name="APPLICATION",
        category="DIGITAL_ARTIFACTS",
        entity_type="APPLICATION",
        expected_types=("string",),
        aliases=("application", "app_name", "software", "client_app"),
        description="Application name",
    ),
    CanonicalFieldSpec(
        canonical_name="PROCESS",
        category="DIGITAL_ARTIFACTS",
        entity_type="PROCESS",
        expected_types=("string",),
        aliases=("process", "process_name", "proc", "executable"),
        context_categories=(CATEGORY_NETWORK_AUTH_LOG,),
        description="OS process or executable name",
    ),
    CanonicalFieldSpec(
        canonical_name="EVENT_TYPE",
        category="EVENT",
        entity_type=None,
        expected_types=("string",),
        aliases=("event_type", "activity", "action", "operation", "tx_type", "log_type", "event_name", "auth_type"),
        description="Event action or activity type",
        is_event_property=True,
    ),
    CanonicalFieldSpec(
        canonical_name="STATUS",
        category="EVENT",
        entity_type=None,
        expected_types=("string", "integer", "boolean"),
        aliases=("status", "result", "outcome", "auth_result", "call_status", "tx_status", "state", "success_failure"),
        description="Event status or outcome",
        is_event_property=True,
    ),
)

_INHERENTLY_AMBIGUOUS_TOKENS = {
    "id",
    "ref",
    "reference",
    "addr",
    "address",
    "number",
    "no",
    "num",
    "name",
    "from",
    "to",
    "source",
    "target",
    "dest",
    "destination",
    "type",
    "value",
    "data",
    "info",
    "tag",
    "code",
    "key",
}


def _normalize_field_name(name: str) -> str:
    leaf = name.split(".")[-1].lstrip("@")
    leaf = re.sub(r"\[\d+\]$", "", leaf)
    s1 = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", leaf)
    return re.sub(r"[^a-z0-9]+", "_", s1.lower()).strip("_")


@dataclass
class MappingCandidate:
    canonical_field: str
    score: float
    match_reason: str
    category: str
    entity_type: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "canonical_field": self.canonical_field,
            "score": round(self.score, 4),
            "match_reason": self.match_reason,
            "category": self.category,
            "entity_type": self.entity_type,
        }


@dataclass
class FieldMappingSuggestion:
    source_field: str
    source_path: str
    suggested_canonical_field: str | None
    canonical_field: str | None
    confidence: float
    status: str  # PENDING_REVIEW | SUGGESTED | APPROVED | OVERRIDDEN | REJECTED | UNMAPPED
    ambiguous: bool
    requires_confirmation: bool
    is_unknown: bool
    preserve_as_raw_attribute: bool
    match_reasons: list[str] = field(default_factory=list)
    candidates: list[MappingCandidate] = field(default_factory=list)
    ambiguity_reason: str | None = None
    template_applied: bool = False
    entity_type_code: str | None = None
    match_method: str = "UNMAPPED"

    def to_dict(self) -> dict[str, Any]:
        serialized_candidates = [c.to_dict() for c in self.candidates]
        return {
            "source_field": self.source_field,
            "source_field_name": self.source_field,
            "source_path": self.source_path,
            "source_field_path": self.source_path,
            "suggested_canonical_field": self.suggested_canonical_field,
            "canonical_field": self.canonical_field,
            "entity_type_code": self.entity_type_code,
            "confidence": round(self.confidence, 4),
            "status": self.status,
            "match_method": self.match_method,
            "ambiguous": self.ambiguous,
            "is_ambiguous": self.ambiguous,
            "requires_confirmation": self.requires_confirmation,
            "is_unknown": self.is_unknown,
            "preserve_as_raw_attribute": self.preserve_as_raw_attribute,
            "match_reasons": list(self.match_reasons),
            "candidates": serialized_candidates,
            "candidate_mappings": serialized_candidates,
            "ambiguity_reason": self.ambiguity_reason,
            "template_applied": self.template_applied,
        }


class CanonicalFieldRegistry:
    """Configurable registry of canonical fields, aliases, expected types, and context preferences."""

    def __init__(self, specs: tuple[CanonicalFieldSpec, ...] | list[CanonicalFieldSpec] = DEFAULT_CANONICAL_SPECS) -> None:
        self._specs: dict[str, CanonicalFieldSpec] = {spec.canonical_name: spec for spec in specs}

    def register(self, spec: CanonicalFieldSpec) -> None:
        self._specs[spec.canonical_name] = spec

    def get(self, canonical_name: str) -> CanonicalFieldSpec | None:
        return self._specs.get(canonical_name.upper())

    def all_specs(self) -> list[CanonicalFieldSpec]:
        return list(self._specs.values())

    def to_dict(self) -> list[dict[str, Any]]:
        return [
            {
                "canonical_name": s.canonical_name,
                "category": s.category,
                "entity_type": s.entity_type,
                "expected_types": list(s.expected_types),
                "aliases": list(s.aliases),
                "context_categories": list(s.context_categories),
                "description": s.description,
                "is_event_property": s.is_event_property,
            }
            for s in self._specs.values()
        ]


DEFAULT_REGISTRY = CanonicalFieldRegistry()


def _check_value_pattern_compatibility(spec: CanonicalFieldSpec, field_def: DiscoveredField) -> tuple[float, str | None]:
    """Adjust candidate score based on inferred type, identifier hints, and sample value bounds."""
    inferred = field_def.inferred_type
    hints = set(field_def.identifier_hints)

    if spec.canonical_name in {"LATITUDE", "LONGITUDE"}:
        if inferred in {"float", "integer"} and field_def.sample_values:
            try:
                nums = [float(v) for v in field_def.sample_values]
                limit = 90.0 if spec.canonical_name == "LATITUDE" else 180.0
                if all(-limit <= n <= limit for n in nums):
                    return 0.10, "coordinate_range_match"
                return -0.35, "coordinate_range_mismatch"
            except ValueError:
                return -0.25, "non_numeric_coordinate"
        if inferred not in {"float", "integer", "string", "null"}:
            return -0.30, "type_mismatch"

    if spec.entity_type and spec.entity_type in hints:
        return 0.14, f"value_pattern:{spec.entity_type}"

    if spec.canonical_name in {"SOURCE_IP", "DESTINATION_IP", "IP_ADDRESS"}:
        if inferred == "ip_address" or "IPV4" in hints or "IPV6" in hints:
            return 0.14, "value_pattern:IP"
        if inferred in {"email", "url", "datetime", "float"}:
            return -0.35, "type_mismatch"

    if spec.canonical_name in {"TIMESTAMP", "START_TIMESTAMP", "END_TIMESTAMP"}:
        if inferred == "datetime" or field_def.detected_timestamp_formats:
            return 0.14, "value_pattern:datetime"
        if inferred in {"email", "url", "ip_address", "boolean"}:
            return -0.35, "type_mismatch"

    if spec.canonical_name in {"CALLER", "RECEIVER", "PHONE"}:
        if inferred == "phone" or "PHONE" in hints:
            return 0.12, "value_pattern:PHONE"
        if inferred in {"email", "url", "ip_address", "datetime"}:
            return -0.35, "type_mismatch"

    if spec.canonical_name in {"EMAIL", "SENDER_EMAIL", "RECEIVER_EMAIL"}:
        if inferred == "email" or "EMAIL" in hints:
            return 0.14, "value_pattern:EMAIL"
        if inferred in {"ip_address", "datetime", "float", "integer"}:
            return -0.35, "type_mismatch"

    if spec.canonical_name == "AMOUNT":
        if inferred in {"float", "integer"}:
            return 0.10, "numeric_amount"
        if inferred in {"datetime", "email", "ip_address", "url"}:
            return -0.35, "type_mismatch"

    if inferred == "null":
        return 0.0, None
    if inferred in spec.expected_types:
        return 0.05, f"type_match:{inferred}"
    return -0.10, f"type_mismatch:{inferred}"


def _score_candidate(
    spec: CanonicalFieldSpec,
    field_def: DiscoveredField,
    evidence_category: str,
) -> MappingCandidate | None:
    norm_source = _normalize_field_name(field_def.field_name)
    if not norm_source:
        return None

    norm_canonical = _normalize_field_name(spec.canonical_name)
    alias_norms = [_normalize_field_name(a) for a in spec.aliases]
    reasons: list[str] = []

    if norm_source == norm_canonical or norm_source in alias_norms:
        base_score = 0.84
        reasons.append("exact_alias_match" if norm_source in alias_norms else "exact_canonical_match")
        match_kind = "exact"
    else:
        # RapidFuzz used strictly as a suggestion signal alongside type & context.
        # Avoid WRatio/partial_ratio so short aliases (e.g. "ip", "vendor") do not match unrelated long columns.
        targets = [t for t in (norm_canonical, *alias_norms) if len(t) >= 4]
        if len(norm_source) < 4 or not targets:
            return None
        best_fuzzy = max(
            max(fuzz.ratio(norm_source, target), fuzz.token_sort_ratio(norm_source, target)) / 100.0
            for target in targets
        )
        if best_fuzzy < 0.72:
            return None
        # Cap fuzzy base contribution below high-confidence exact match so fuzzy alone never auto-approves
        base_score = 0.48 + (best_fuzzy - 0.72) * (0.30 / 0.28)
        reasons.append(f"rapidfuzz_similarity:{best_fuzzy:.2f}")
        match_kind = "fuzzy"

    # Context boost or penalty
    if spec.context_categories:
        if evidence_category in spec.context_categories:
            base_score += 0.08
            reasons.append(f"context_match:{evidence_category}")
        elif match_kind == "exact" and norm_source in alias_norms:
            # e.g., group_id outside communication context should not automatically resolve with high confidence
            if norm_source == "group_id" and spec.canonical_name == "CONVERSATION_ID":
                base_score -= 0.14
                reasons.append("context_ambiguous:group_id")

    type_delta, type_reason = _check_value_pattern_compatibility(spec, field_def)
    base_score += type_delta
    if type_reason:
        reasons.append(type_reason)

    # Full-path parent context clue (e.g., sender.email or caller.number)
    if "." in field_def.field_path:
        parent_tokens = _normalize_field_name(field_def.field_path.rsplit(".", 1)[0])
        if ("sender" in parent_tokens or "from" in parent_tokens or "src" in parent_tokens) and spec.canonical_name in {
            "SOURCE_IP",
            "SENDER_EMAIL",
            "CALLER",
        }:
            base_score += 0.06
            reasons.append("parent_path_origin_clue")
        elif ("receiver" in parent_tokens or "dest" in parent_tokens or "to" in parent_tokens or "dst" in parent_tokens) and spec.canonical_name in {
            "DESTINATION_IP",
            "RECEIVER_EMAIL",
            "RECEIVER",
        }:
            base_score += 0.06
            reasons.append("parent_path_target_clue")

    clamped = max(0.0, min(0.99, base_score))
    if clamped < MIN_SUGGESTION_SCORE:
        return None
    return MappingCandidate(
        canonical_field=spec.canonical_name,
        score=clamped,
        match_reason=", ".join(reasons),
        category=spec.category,
        entity_type=spec.entity_type,
    )


def suggest_field_mapping(
    field_def: DiscoveredField,
    *,
    evidence_category: str = "",
    registry: CanonicalFieldRegistry | None = None,
) -> FieldMappingSuggestion:
    """Suggest canonical field mapping for a single discovered field, flagging ambiguity without auto-approving."""
    active_registry = registry or DEFAULT_REGISTRY
    candidates: list[MappingCandidate] = []
    for spec in active_registry.all_specs():
        candidate = _score_candidate(spec, field_def, evidence_category)
        if candidate is not None:
            candidates.append(candidate)

    candidates.sort(key=lambda c: (-c.score, c.canonical_field))
    top_candidates = candidates[:5]

    if not top_candidates:
        return FieldMappingSuggestion(
            source_field=field_def.field_name,
            source_path=field_def.field_path,
            suggested_canonical_field=None,
            canonical_field=None,
            confidence=0.0,
            status="UNMAPPED",
            ambiguous=False,
            requires_confirmation=False,
            is_unknown=True,
            preserve_as_raw_attribute=True,
            match_reasons=["no_canonical_match"],
            candidates=[],
        )

    best = top_candidates[0]
    norm_leaf = _normalize_field_name(field_def.field_name)
    is_fuzzy_only = "exact_" not in best.match_reason

    ambiguity_reasons: list[str] = []
    if len(top_candidates) > 1 and (best.score - top_candidates[1].score) < AMBIGUITY_SCORE_MARGIN:
        ambiguity_reasons.append(
            f"Close competing canonical candidates: {best.canonical_field} ({best.score:.2f}) vs "
            f"{top_candidates[1].canonical_field} ({top_candidates[1].score:.2f})"
        )
    if norm_leaf in _INHERENTLY_AMBIGUOUS_TOKENS:
        ambiguity_reasons.append(f"Generic field name '{field_def.field_name}' requires investigator confirmation")
    if is_fuzzy_only:
        ambiguity_reasons.append("Fuzzy name match via RapidFuzz requires investigator confirmation")
    if best.score < HIGH_CONFIDENCE_THRESHOLD:
        ambiguity_reasons.append(f"Confidence {best.score:.2f} is below auto-suggestion threshold")

    ambiguous = bool(ambiguity_reasons)
    status = "PENDING_REVIEW" if ambiguous else "SUGGESTED"
    match_method = "RAPIDFUZZ" if is_fuzzy_only else "EXACT_ALIAS"

    return FieldMappingSuggestion(
        source_field=field_def.field_name,
        source_path=field_def.field_path,
        suggested_canonical_field=best.canonical_field,
        canonical_field=best.canonical_field if not ambiguous else None,
        confidence=best.score,
        status=status,
        ambiguous=ambiguous,
        requires_confirmation=ambiguous,
        is_unknown=False,
        preserve_as_raw_attribute=ambiguous,
        match_reasons=[best.match_reason],
        candidates=top_candidates,
        ambiguity_reason="; ".join(ambiguity_reasons) if ambiguity_reasons else None,
        entity_type_code=best.entity_type,
        match_method=match_method,
    )


def suggest_schema_mappings(
    discovered_schema: DiscoveredSchema,
    *,
    registry: CanonicalFieldRegistry | None = None,
) -> list[FieldMappingSuggestion]:
    """Generate field mapping suggestions for every discovered field (including 100+ fields)."""
    suggestions = [
        suggest_field_mapping(
            field_def,
            evidence_category=discovered_schema.evidence_category,
            registry=registry,
        )
        for field_def in discovered_schema.fields
    ]

    # Detect collisions where multiple distinct source fields map to the exact same canonical field
    canonical_owners: dict[str, list[FieldMappingSuggestion]] = {}
    for s in suggestions:
        if s.suggested_canonical_field:
            canonical_owners.setdefault(s.suggested_canonical_field, []).append(s)

    for canonical_name, group in canonical_owners.items():
        if len(group) > 1:
            for item in group:
                if item.status != "PENDING_REVIEW":
                    item.ambiguous = True
                    item.requires_confirmation = True
                    item.status = "PENDING_REVIEW"
                    item.canonical_field = None
                    item.preserve_as_raw_attribute = True
                    collision_note = f"Multiple source fields match {canonical_name}"
                    item.ambiguity_reason = (
                        f"{item.ambiguity_reason}; {collision_note}" if item.ambiguity_reason else collision_note
                    )

    return suggestions


def build_mapping_template_dict(
    name: str,
    mappings: list[dict[str, Any]] | list[FieldMappingSuggestion],
    *,
    source_format: str | None = None,
    evidence_category: str | None = None,
    schema_fingerprint: str | None = None,
    description: str = "",
) -> dict[str, Any]:
    """Build a reusable mapping template dictionary from confirmed/active field mappings."""
    field_rules: dict[str, dict[str, Any]] = {}
    for entry in mappings:
        data = entry.to_dict() if isinstance(entry, FieldMappingSuggestion) else dict(entry)
        src = str(data.get("source_field") or "").strip()
        canonical = data.get("canonical_field") or data.get("target_canonical_field")
        status = str(data.get("status") or "").upper()
        if not src or not canonical:
            continue
        if status in {"REJECTED", "UNMAPPED"}:
            continue
        field_rules[src] = {
            "source_field": src,
            "canonical_field": str(canonical).upper(),
            "status": "APPROVED",
        }
    return {
        "name": name.strip(),
        "description": description.strip(),
        "source_format": source_format,
        "evidence_category": evidence_category,
        "schema_fingerprint": schema_fingerprint,
        "field_mappings": field_rules,
    }


def apply_mapping_template(
    discovered_schema: DiscoveredSchema,
    template_field_mappings: dict[str, Any],
    *,
    registry: CanonicalFieldRegistry | None = None,
) -> list[FieldMappingSuggestion]:
    """Apply a reusable mapping template to a discovered schema without discarding unmapped fields."""
    base_suggestions = suggest_schema_mappings(discovered_schema, registry=registry)
    normalized_template: dict[str, str] = {}
    for raw_key, raw_val in template_field_mappings.items():
        if isinstance(raw_val, dict):
            canonical = raw_val.get("canonical_field") or raw_val.get("target_canonical_field")
        else:
            canonical = raw_val
        if canonical:
            normalized_template[str(raw_key)] = str(canonical).upper()
            normalized_template[_normalize_field_name(str(raw_key))] = str(canonical).upper()

    for suggestion in base_suggestions:
        matched_canonical = normalized_template.get(suggestion.source_field) or normalized_template.get(
            _normalize_field_name(suggestion.source_field)
        )
        if matched_canonical:
            suggestion.suggested_canonical_field = matched_canonical
            suggestion.canonical_field = matched_canonical
            suggestion.confidence = 1.0
            suggestion.status = "APPROVED"
            suggestion.ambiguous = False
            suggestion.requires_confirmation = False
            suggestion.is_unknown = False
            suggestion.preserve_as_raw_attribute = False
            suggestion.template_applied = True
            suggestion.ambiguity_reason = None
            suggestion.match_reasons = ["mapping_template"]
            suggestion.match_method = "TEMPLATE"
            spec = (registry or DEFAULT_REGISTRY).get(matched_canonical)
            if spec:
                suggestion.entity_type_code = spec.entity_type
    return base_suggestions


def match_mapping_template(
    discovered_schema: DiscoveredSchema,
    templates: list[dict[str, Any]],
    *,
    min_overlap_ratio: float = 0.5,
) -> tuple[dict[str, Any] | None, float]:
    """Find the best matching reusable template by exact schema fingerprint or field overlap."""
    schema_fields = {f.field_name for f in discovered_schema.fields}
    schema_norms = {_normalize_field_name(f.field_name) for f in discovered_schema.fields}
    if not schema_fields or not templates:
        return None, 0.0

    best_template: dict[str, Any] | None = None
    best_score = 0.0
    for tpl in templates:
        if tpl.get("schema_fingerprint") and tpl["schema_fingerprint"] == discovered_schema.schema_fingerprint:
            return tpl, 1.0
        rules = tpl.get("field_mappings") or {}
        if not isinstance(rules, dict) or not rules:
            continue
        tpl_keys = set(rules.keys())
        tpl_norms = {_normalize_field_name(k) for k in tpl_keys}
        overlap = len(schema_norms & tpl_norms)
        union = len(schema_norms | tpl_norms)
        score = overlap / union if union else 0.0
        if score >= min_overlap_ratio and score > best_score:
            best_score = score
            best_template = tpl
    return best_template, round(best_score, 4)


def extract_record_mapped_and_raw_fields(
    record: dict[str, Any],
    mappings: list[dict[str, Any]] | list[FieldMappingSuggestion],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Split a parsed record into canonical mapped fields and preserved raw/unknown attributes."""
    by_source: dict[str, dict[str, Any]] = {}
    for m in mappings:
        d = m.to_dict() if isinstance(m, FieldMappingSuggestion) else dict(m)
        src = str(d.get("source_field") or "")
        if src:
            by_source[src] = d

    canonical_values: dict[str, Any] = {}
    raw_unknown: dict[str, Any] = {}
    for key, value in record.items():
        if value is None or (isinstance(value, str) and value.strip() == ""):
            continue
        mapping = by_source.get(str(key))
        canonical = mapping.get("canonical_field") if mapping else None
        status = str(mapping.get("status") or "").upper() if mapping else "UNMAPPED"
        ambiguous = bool(mapping.get("ambiguous")) if mapping else False
        if canonical and not ambiguous and status in {"APPROVED", "CONFIRMED", "OVERRIDDEN", "SUGGESTED"}:
            if canonical in canonical_values:
                existing = canonical_values[canonical]
                if isinstance(existing, list):
                    existing.append(value)
                else:
                    canonical_values[canonical] = [existing, value]
            else:
                canonical_values[canonical] = value
        else:
            raw_unknown[str(key)] = value
    return canonical_values, raw_unknown

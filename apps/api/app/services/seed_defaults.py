from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.models import EntityType

ENTITY_CATEGORIES: tuple[str, ...] = (
    "Identity",
    "Communication",
    "Device & Network",
    "Financial",
    "Location",
    "Digital Artifacts",
)

BUILTIN_ENTITY_TYPES: list[dict[str, Any]] = [
    # Identity
    {"code": "PERSON", "display_name": "Person", "category": "Identity", "normalizer_key": "generic", "default_canonical_field": "PERSON_NAME", "description": "Named individual referenced in evidence."},
    {"code": "USERNAME", "display_name": "Username", "category": "Identity", "normalizer_key": "username", "default_canonical_field": "USERNAME", "description": "Account handle or login username."},
    {"code": "USER_ID", "display_name": "User ID", "category": "Identity", "normalizer_key": "namespaced_id", "default_canonical_field": "USER_IDENTIFIER", "description": "System or platform user identifier."},
    {"code": "ACCOUNT_ID", "display_name": "Account ID", "category": "Identity", "normalizer_key": "namespaced_id", "default_canonical_field": "ACCOUNT_ID", "description": "Service or platform account identifier."},
    {"code": "EMAIL", "display_name": "Email Address", "category": "Identity", "normalizer_key": "email", "default_canonical_field": "EMAIL", "description": "RFC-style email address."},
    {"code": "PHONE", "display_name": "Phone Number", "category": "Identity", "normalizer_key": "phone", "default_canonical_field": "PHONE", "description": "Telephone number normalized with region awareness."},
    {"code": "ORGANIZATION", "display_name": "Organization", "category": "Identity", "normalizer_key": "generic", "default_canonical_field": "ORGANIZATION", "description": "Company, institution, or organizational entity."},
    {"code": "CONTACT_ID", "display_name": "Contact ID", "category": "Identity", "normalizer_key": "namespaced_id", "default_canonical_field": "CONTACT_ID", "description": "Address book or messaging contact identifier."},
    # Communication
    {"code": "GROUP", "display_name": "Group", "category": "Communication", "normalizer_key": "namespaced_id", "default_canonical_field": "GROUP_ID", "description": "Chat group, channel, or distribution list."},
    {"code": "CONVERSATION", "display_name": "Conversation", "category": "Communication", "normalizer_key": "namespaced_id", "default_canonical_field": "CONVERSATION_ID", "description": "Thread or conversation container."},
    {"code": "MESSAGE", "display_name": "Message", "category": "Communication", "normalizer_key": "generic", "default_canonical_field": "MESSAGE_CONTENT", "description": "Communication message reference."},
    {"code": "CALL", "display_name": "Call", "category": "Communication", "normalizer_key": "namespaced_id", "default_canonical_field": "CALL_ID", "description": "Voice or video call record identifier."},
    {"code": "MESSAGE_ID", "display_name": "Message ID", "category": "Communication", "normalizer_key": "namespaced_id", "default_canonical_field": "MESSAGE_ID", "description": "Unique message or email Message-ID header."},
    {"code": "ATTACHMENT", "display_name": "Attachment", "category": "Communication", "normalizer_key": "filename", "default_canonical_field": "ATTACHMENT", "description": "File attachment referenced in communications."},
    {"code": "COMMUNICATION_PLATFORM", "display_name": "Communication Platform", "category": "Communication", "normalizer_key": "generic_lower", "default_canonical_field": "COMMUNICATION_PLATFORM", "description": "Messaging or calling platform (e.g., WhatsApp, Telegram, SMS)."},
    # Device & Network
    {"code": "IPV4", "display_name": "IPv4 Address", "category": "Device & Network", "normalizer_key": "ip", "default_canonical_field": "SOURCE_IP", "description": "IPv4 network address."},
    {"code": "IPV6", "display_name": "IPv6 Address", "category": "Device & Network", "normalizer_key": "ip", "default_canonical_field": "SOURCE_IP", "description": "IPv6 network address."},
    {"code": "MAC_ADDRESS", "display_name": "MAC Address", "category": "Device & Network", "normalizer_key": "mac", "default_canonical_field": "MAC_ADDRESS", "description": "Hardware network interface MAC address."},
    {"code": "DEVICE_ID", "display_name": "Device ID", "category": "Device & Network", "normalizer_key": "namespaced_id", "default_canonical_field": "DEVICE_ID", "description": "Hardware or mobile device identifier."},
    {"code": "COMPUTER_ID", "display_name": "Computer ID", "category": "Device & Network", "normalizer_key": "namespaced_id", "default_canonical_field": "COMPUTER_ID", "description": "Workstation or server asset identifier."},
    {"code": "HOSTNAME", "display_name": "Hostname", "category": "Device & Network", "normalizer_key": "hostname", "default_canonical_field": "HOSTNAME", "description": "Host or endpoint machine name."},
    {"code": "IMEI", "display_name": "IMEI", "category": "Device & Network", "normalizer_key": "digits", "default_canonical_field": "IMEI", "description": "Mobile equipment identity number."},
    {"code": "IMSI", "display_name": "IMSI", "category": "Device & Network", "normalizer_key": "digits", "default_canonical_field": "IMSI", "description": "International mobile subscriber identity."},
    {"code": "SESSION_ID", "display_name": "Session ID", "category": "Device & Network", "normalizer_key": "namespaced_id", "default_canonical_field": "SESSION_ID", "description": "Authentication or network session identifier."},
    {"code": "URL", "display_name": "URL", "category": "Device & Network", "normalizer_key": "url", "default_canonical_field": "URL", "description": "Normalized HTTP/HTTPS URL."},
    {"code": "DOMAIN", "display_name": "Domain", "category": "Device & Network", "normalizer_key": "domain", "default_canonical_field": "DOMAIN", "description": "DNS domain name."},
    {"code": "CELL_TOWER_ID", "display_name": "Cell Tower ID", "category": "Device & Network", "normalizer_key": "namespaced_id", "default_canonical_field": "CELL_TOWER_ID", "description": "Cellular base station or CGI/LAC/CID identifier."},
    # Financial
    {"code": "TRANSACTION_ID", "display_name": "Transaction ID", "category": "Financial", "normalizer_key": "transaction_id", "default_canonical_field": "TRANSACTION_ID", "description": "Financial transaction or reference identifier."},
    {"code": "BANK_ACCOUNT", "display_name": "Bank Account", "category": "Financial", "normalizer_key": "namespaced_id", "default_canonical_field": "BANK_ACCOUNT", "description": "Bank account or IBAN identifier."},
    {"code": "UPI_ID", "display_name": "UPI ID", "category": "Financial", "normalizer_key": "email", "default_canonical_field": "UPI_ID", "description": "Unified Payments Interface virtual payment address."},
    {"code": "PAYMENT_REFERENCE", "display_name": "Payment Reference", "category": "Financial", "normalizer_key": "transaction_id", "default_canonical_field": "PAYMENT_REFERENCE", "description": "Payment gateway or settlement reference."},
    {"code": "MERCHANT", "display_name": "Merchant", "category": "Financial", "normalizer_key": "generic", "default_canonical_field": "MERCHANT", "description": "Merchant or payee business identifier."},
    {"code": "BENEFICIARY", "display_name": "Beneficiary", "category": "Financial", "normalizer_key": "generic", "default_canonical_field": "BENEFICIARY", "description": "Recipient or beneficiary of a transfer."},
    # Location
    {"code": "COORDINATES", "display_name": "Coordinates", "category": "Location", "normalizer_key": "coordinates", "default_canonical_field": "COORDINATES", "description": "Geographic latitude/longitude coordinate pair."},
    {"code": "ADDRESS", "display_name": "Address", "category": "Location", "normalizer_key": "generic", "default_canonical_field": "ADDRESS", "description": "Street or physical location address."},
    {"code": "CITY", "display_name": "City", "category": "Location", "normalizer_key": "generic", "default_canonical_field": "CITY", "description": "City or locality name."},
    {"code": "COUNTRY", "display_name": "Country", "category": "Location", "normalizer_key": "generic", "default_canonical_field": "COUNTRY", "description": "Country name or ISO country code."},
    {"code": "NAMED_LOCATION", "display_name": "Named Location", "category": "Location", "normalizer_key": "generic", "default_canonical_field": "NAMED_LOCATION", "description": "Named place, facility, or landmark."},
    {"code": "GEOFENCE", "display_name": "Geofence", "category": "Location", "normalizer_key": "generic", "default_canonical_field": "GEOFENCE", "description": "Geofenced region or perimeter label."},
    # Digital Artifacts
    {"code": "FILENAME", "display_name": "Filename", "category": "Digital Artifacts", "normalizer_key": "filename", "default_canonical_field": "FILENAME", "description": "File basename observed in evidence."},
    {"code": "FILE_PATH", "display_name": "File Path", "category": "Digital Artifacts", "normalizer_key": "filepath", "default_canonical_field": "FILE_PATH", "description": "Filesystem path observed in evidence."},
    {"code": "FILE_HASH", "display_name": "File Hash", "category": "Digital Artifacts", "normalizer_key": "hex_lower", "default_canonical_field": "FILE_HASH", "description": "Cryptographic hash (MD5/SHA1/SHA256)."},
    {"code": "APPLICATION", "display_name": "Application", "category": "Digital Artifacts", "normalizer_key": "generic", "default_canonical_field": "APPLICATION", "description": "Software application or client name."},
    {"code": "PROCESS", "display_name": "Process", "category": "Digital Artifacts", "normalizer_key": "generic", "default_canonical_field": "PROCESS", "description": "OS process or executable name."},
    {"code": "DIGITAL_ARTIFACT", "display_name": "Digital Artifact", "category": "Digital Artifacts", "normalizer_key": "generic", "default_canonical_field": "DIGITAL_ARTIFACT", "description": "Generic digital forensic artifact."},
]

DEFAULT_CANONICAL_FIELDS: list[dict[str, Any]] = [
    {"canonical_field": "SOURCE_IP", "entity_type": "IPV4", "role": "ACTOR", "aliases": ["src_ip", "sourceip", "source_ip", "source_address", "srcaddr", "client_ip", "origin_ip"]},
    {"canonical_field": "DESTINATION_IP", "entity_type": "IPV4", "role": "TARGET", "aliases": ["dst_ip", "dest_ip", "destination_ip", "destination_address", "dstaddr", "target_ip", "server_ip"]},
    {"canonical_field": "CALLER", "entity_type": "PHONE", "role": "ACTOR", "aliases": ["caller", "calling_number", "from_number", "a_party", "msisdn_a", "sender_phone", "caller_id"]},
    {"canonical_field": "RECEIVER", "entity_type": "PHONE", "role": "TARGET", "aliases": ["callee", "called_number", "to_number", "b_party", "msisdn_b", "recipient_phone", "receiver_id"]},
    {"canonical_field": "USER_IDENTIFIER", "entity_type": "USER_ID", "role": "ACTOR", "aliases": ["user", "username", "user_id", "userid", "uid", "actor_id", "account_user"]},
    {"canonical_field": "ACCOUNT_ID", "entity_type": "ACCOUNT_ID", "role": "ACTOR", "aliases": ["account", "account_id", "acct_id", "nameorig", "namedest"]},
    {"canonical_field": "EMAIL", "entity_type": "EMAIL", "role": "PARTICIPANT", "aliases": ["email", "email_address", "mail", "from_email", "to_email", "sender_email", "recipient_email"]},
    {"canonical_field": "PHONE", "entity_type": "PHONE", "role": "PARTICIPANT", "aliases": ["phone", "phone_number", "mobile", "msisdn", "telephone", "contact_number"]},
    {"canonical_field": "PERSON_NAME", "entity_type": "PERSON", "role": "PARTICIPANT", "aliases": ["person", "full_name", "display_name", "contact_name", "subscriber_name"]},
    {"canonical_field": "CONVERSATION_ID", "entity_type": "CONVERSATION", "role": "CONTEXT", "aliases": ["group_id", "chat_id", "conversation_id", "thread_id", "channel_id", "room_id"]},
    {"canonical_field": "MESSAGE_ID", "entity_type": "MESSAGE_ID", "role": "ARTIFACT", "aliases": ["message_id", "msg_id", "mail_id"]},
    {"canonical_field": "MESSAGE_CONTENT", "entity_type": None, "role": "EVENT_PROPERTY", "aliases": ["message", "body", "text", "content", "snippet", "sms_text", "chat_body"]},
    {"canonical_field": "COMMUNICATION_PLATFORM", "entity_type": "COMMUNICATION_PLATFORM", "role": "HOW", "aliases": ["platform", "channel", "app", "messenger", "medium", "service"]},
    {"canonical_field": "START_TIMESTAMP", "entity_type": None, "role": "WHEN", "aliases": ["call_start", "start_time", "started_at", "start_timestamp", "begin_time"]},
    {"canonical_field": "END_TIMESTAMP", "entity_type": None, "role": "WHEN", "aliases": ["call_end", "end_time", "ended_at", "end_timestamp", "stop_time"]},
    {"canonical_field": "TIMESTAMP", "entity_type": None, "role": "WHEN", "aliases": ["timestamp", "event_time", "occurred_at", "date_time", "datetime", "created_at", "time", "date"]},
    {"canonical_field": "DURATION_SECONDS", "entity_type": None, "role": "EVENT_PROPERTY", "aliases": ["duration", "duration_sec", "duration_seconds", "call_duration", "dur"]},
    {"canonical_field": "TIMEZONE", "entity_type": None, "role": "WHEN", "aliases": ["timezone", "tz", "tz_offset", "utc_offset"]},
    {"canonical_field": "LATITUDE", "entity_type": None, "role": "WHERE", "aliases": ["lat", "latitude", "gps_lat"]},
    {"canonical_field": "LONGITUDE", "entity_type": None, "role": "WHERE", "aliases": ["lng", "lon", "long", "longitude", "gps_lon", "gps_lng"]},
    {"canonical_field": "COORDINATES", "entity_type": "COORDINATES", "role": "WHERE", "aliases": ["coords", "coordinates", "lat_lon", "geo", "gps"]},
    {"canonical_field": "ADDRESS", "entity_type": "ADDRESS", "role": "WHERE", "aliases": ["address", "street_address", "location_address"]},
    {"canonical_field": "CITY", "entity_type": "CITY", "role": "WHERE", "aliases": ["city", "town", "locality"]},
    {"canonical_field": "COUNTRY", "entity_type": "COUNTRY", "role": "WHERE", "aliases": ["country", "country_code", "nation"]},
    {"canonical_field": "NAMED_LOCATION", "entity_type": "NAMED_LOCATION", "role": "WHERE", "aliases": ["location", "location_name", "site", "tower_location", "place"]},
    {"canonical_field": "CELL_TOWER_ID", "entity_type": "CELL_TOWER_ID", "role": "WHERE", "aliases": ["cell_id", "tower_id", "cell_tower", "lac_cid", "cgi", "bts_id"]},
    {"canonical_field": "MAC_ADDRESS", "entity_type": "MAC_ADDRESS", "role": "DEVICE", "aliases": ["mac", "mac_address", "mac_addr", "hw_addr"]},
    {"canonical_field": "DEVICE_ID", "entity_type": "DEVICE_ID", "role": "DEVICE", "aliases": ["device", "device_id", "dev_id", "endpoint_id"]},
    {"canonical_field": "COMPUTER_ID", "entity_type": "COMPUTER_ID", "role": "DEVICE", "aliases": ["computer", "computer_id", "pc", "workstation_id", "src_comp", "dst_comp"]},
    {"canonical_field": "HOSTNAME", "entity_type": "HOSTNAME", "role": "DEVICE", "aliases": ["hostname", "host", "server_name", "machine_name"]},
    {"canonical_field": "IMEI", "entity_type": "IMEI", "role": "DEVICE", "aliases": ["imei", "device_imei"]},
    {"canonical_field": "IMSI", "entity_type": "IMSI", "role": "DEVICE", "aliases": ["imsi", "subscriber_imsi"]},
    {"canonical_field": "SESSION_ID", "entity_type": "SESSION_ID", "role": "DEVICE", "aliases": ["session_id", "sess_id", "logon_id"]},
    {"canonical_field": "URL", "entity_type": "URL", "role": "NETWORK", "aliases": ["url", "uri", "request_url", "target_url"]},
    {"canonical_field": "DOMAIN", "entity_type": "DOMAIN", "role": "NETWORK", "aliases": ["domain", "domain_name", "http_host", "fqdn"]},
    {"canonical_field": "TRANSACTION_ID", "entity_type": "TRANSACTION_ID", "role": "FINANCIAL", "aliases": ["txn_id", "transaction_id", "transaction_ref", "utr", "trx_id"]},
    {"canonical_field": "BANK_ACCOUNT", "entity_type": "BANK_ACCOUNT", "role": "FINANCIAL", "aliases": ["bank_account", "iban", "account_number", "acct_no"]},
    {"canonical_field": "UPI_ID", "entity_type": "UPI_ID", "role": "FINANCIAL", "aliases": ["upi", "upi_id", "vpa", "payer_vpa", "payee_vpa"]},
    {"canonical_field": "PAYMENT_REFERENCE", "entity_type": "PAYMENT_REFERENCE", "role": "FINANCIAL", "aliases": ["payment_ref", "payment_reference", "invoice_ref", "order_id"]},
    {"canonical_field": "MERCHANT", "entity_type": "MERCHANT", "role": "FINANCIAL", "aliases": ["merchant", "merchant_name", "vendor"]},
    {"canonical_field": "BENEFICIARY", "entity_type": "BENEFICIARY", "role": "FINANCIAL", "aliases": ["beneficiary", "payee", "recipient_account_name"]},
    {"canonical_field": "AMOUNT", "entity_type": None, "role": "EVENT_PROPERTY", "aliases": ["amount", "txn_amount", "value", "total_amount", "transfer_amount"]},
    {"canonical_field": "CURRENCY", "entity_type": None, "role": "EVENT_PROPERTY", "aliases": ["currency", "ccy", "curr"]},
    {"canonical_field": "FILENAME", "entity_type": "FILENAME", "role": "ARTIFACT", "aliases": ["filename", "file_name", "attachment_name"]},
    {"canonical_field": "FILE_PATH", "entity_type": "FILE_PATH", "role": "ARTIFACT", "aliases": ["file_path", "filepath", "path", "target_path"]},
    {"canonical_field": "FILE_HASH", "entity_type": "FILE_HASH", "role": "ARTIFACT", "aliases": ["file_hash", "sha256", "sha1", "md5", "hash"]},
    {"canonical_field": "APPLICATION", "entity_type": "APPLICATION", "role": "ARTIFACT", "aliases": ["application", "app_name", "user_agent"]},
    {"canonical_field": "PROCESS", "entity_type": "PROCESS", "role": "ARTIFACT", "aliases": ["process", "process_name", "proc", "command_line"]},
    {"canonical_field": "EVENT_TYPE", "entity_type": None, "role": "WHAT", "aliases": ["event_type", "activity", "action", "record_type", "log_type", "type"]},
    {"canonical_field": "STATUS", "entity_type": None, "role": "EVENT_PROPERTY", "aliases": ["status", "outcome", "result", "disposition", "call_status"]},
    {"canonical_field": "PROTOCOL", "entity_type": None, "role": "HOW", "aliases": ["protocol", "proto", "service_proto"]},
]


def get_entity_type_category(code: str) -> str | None:
    normalized = code.strip().upper()
    for entry in BUILTIN_ENTITY_TYPES:
        if entry["code"] == normalized:
            return str(entry["category"])
    return None


def get_default_canonical_fields() -> list[dict[str, Any]]:
    return [dict(item) for item in DEFAULT_CANONICAL_FIELDS]


def seed_default_entity_types(db: Session) -> dict[str, EntityType]:
    existing = {row.code: row for row in db.query(EntityType).all()}
    created_or_existing: dict[str, EntityType] = dict(existing)

    for entry in BUILTIN_ENTITY_TYPES:
        code = entry["code"]
        if code in existing:
            row = existing[code]
            if not row.category:
                row.category = entry["category"]
            if not row.normalizer_key:
                row.normalizer_key = entry["normalizer_key"]
            if not row.default_canonical_field:
                row.default_canonical_field = entry["default_canonical_field"]
            continue

        row = EntityType(
            code=code,
            display_name=entry["display_name"],
            category=entry["category"],
            description=entry["description"],
            is_builtin=True,
            is_active=True,
            case_id=None,
            normalizer_key=entry["normalizer_key"],
            default_canonical_field=entry["default_canonical_field"],
            created_by="system",
        )
        db.add(row)
        created_or_existing[code] = row

    db.flush()
    return created_or_existing

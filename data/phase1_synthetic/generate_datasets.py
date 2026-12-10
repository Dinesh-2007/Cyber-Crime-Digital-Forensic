#!/usr/bin/env python3
"""Generate deterministic synthetic Phase 1 datasets and isolated ground-truth fixtures."""
from __future__ import annotations

import csv
import json
import xml.etree.ElementTree as ET
from io import BytesIO
from pathlib import Path

from openpyxl import Workbook

ROOT = Path(__file__).resolve().parents[2]
SYNTH_DIR = ROOT / "data" / "phase1_synthetic"
GT_DIR = ROOT / "data" / "ground_truth" / "phase1_synthetic"


def write_csv(path: Path, headers: list[str], rows: list[list[object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(headers)
        writer.writerows(rows)


def write_xlsx(path: Path, sheet_name: str, headers: list[str], rows: list[list[object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = sheet_name
    ws.append(headers)
    for row in rows:
        ws.append(row)
    buf = BytesIO()
    wb.save(buf)
    wb.close()
    path.write_bytes(buf.getvalue())


def generate_5_field_csv() -> dict:
    headers = ["event_ts", "src_ip", "user_email", "txn_ref", "status"]
    rows = [
        ["2026-01-10T08:15:00Z", "192.0.2.10", "alice.dev@cybertrace.test", "TXN-P1-1001", "COMPLETED"],
        ["2026-01-10T08:17:30+05:30", "198.51.100.20", "bob.ops@cybertrace.test", "TXN-P1-1002", "FAILED"],
        ["2026-01-10T08:20:00Z", "203.0.113.30", "carol.fin@cybertrace.test", "TXN-P1-1003", "PENDING"],
        ["2026-01-10T08:22:00Z", "192.0.2.10", "alice.dev@cybertrace.test", "TXN-P1-1004", "COMPLETED"],
    ]
    write_csv(SYNTH_DIR / "csv_5_fields.csv", headers, rows)
    return {
        "file": "csv_5_fields.csv",
        "field_count": len(headers),
        "row_count": len(rows),
        "expected_mappings": {
            "event_ts": "TIMESTAMP",
            "src_ip": "SOURCE_IP",
            "user_email": "EMAIL",
            "txn_ref": "TRANSACTION_ID",
        },
    }


def generate_20_field_xlsx() -> dict:
    headers = [
        "call_start",
        "call_end",
        "duration_sec",
        "calling_number",
        "called_number",
        "caller_imei",
        "callee_imsi",
        "cell_tower_id",
        "tower_lat",
        "tower_lon",
        "city",
        "country",
        "platform",
        "session_id",
        "device_id",
        "src_ip",
        "dst_ip",
        "custom_carrier_tag",
        "custom_switch_id",
        "call_status",
    ]
    rows = [
        [
            "2026-02-01T10:00:00Z",
            "2026-02-01T10:04:12Z",
            252,
            "+91 98765 10001",
            "+91 98765 20002",
            "356938035643809",
            "404451234567890",
            "TOWER-MUM-401",
            19.0760,
            72.8777,
            "Mumbai",
            "IN",
            "VOLTE",
            "SESS-CDR-001",
            "DEV-AND-9001",
            "198.51.100.41",
            "203.0.113.41",
            "AIRTEL-WEST-01",
            "SW-MUM-9",
            "ANSWERED",
        ],
        [
            "2026-02-01T10:12:00+05:30",
            "2026-02-01T10:12:00+05:30",
            0,
            "+91 98765 10001",
            "+91 91234 55566",
            "356938035643809",
            "404459876543210",
            "TOWER-DEL-102",
            28.6139,
            77.2090,
            "Delhi",
            "IN",
            "WHATSAPP_CALL",
            "SESS-CDR-002",
            "DEV-AND-9001",
            "198.51.100.41",
            "203.0.113.88",
            "JIO-NORTH-04",
            "SW-DEL-2",
            "MISSED",
        ],
        [
            "",
            "",
            45,
            "+1-415-555-0199",
            "+91 98765 20002",
            "358240051111110",
            "310260000000001",
            "TOWER-BLR-88",
            12.9716,
            77.5946,
            "Bengaluru",
            "IN",
            "SIGNAL",
            "SESS-CDR-003",
            "DEV-IOS-7712",
            "192.0.2.99",
            "203.0.113.41",
            "VI-SOUTH-02",
            "SW-BLR-5",
            "DROPPED",
        ],
    ]
    write_xlsx(SYNTH_DIR / "xlsx_20_fields.xlsx", "CDR_Records", headers, rows)
    return {
        "file": "xlsx_20_fields.xlsx",
        "field_count": len(headers),
        "row_count": len(rows),
        "expected_mappings": {
            "call_start": "START_TIMESTAMP",
            "call_end": "END_TIMESTAMP",
            "calling_number": "CALLER",
            "called_number": "RECEIVER",
            "caller_imei": "IMEI",
            "callee_imsi": "IMSI",
            "cell_tower_id": "CELL_TOWER_ID",
            "tower_lat": "LATITUDE",
            "tower_lon": "LONGITUDE",
            "src_ip": "SOURCE_IP",
        },
        "expected_unknown_fields": ["custom_carrier_tag", "custom_switch_id"],
    }


def generate_50_field_csv() -> dict:
    known_headers = [
        "timestamp",
        "start_time",
        "end_time",
        "user_id",
        "username",
        "email",
        "phone_number",
        "person_name",
        "organization",
        "src_ip",
        "dst_ip",
        "ipv6_addr",
        "mac_address",
        "device_id",
        "hostname",
        "imei",
        "imsi",
        "session_id",
        "url",
        "domain",
        "txn_id",
        "bank_account",
        "upi_id",
        "amount",
        "currency",
        "merchant",
        "beneficiary",
        "lat",
        "lng",
        "city",
        "country",
        "address",
        "conversation_id",
        "message_id",
        "channel",
        "filename",
        "file_path",
        "file_hash",
        "application",
        "process_name",
    ]
    custom_headers = [f"custom_attr_{i:02d}" for i in range(1, 11)]
    headers = known_headers + custom_headers
    assert len(headers) == 50

    rows = []
    for idx in range(1, 5):
        row = [
            f"2026-02-14T11:0{idx}:00Z",
            f"2026-02-14T11:0{idx}:00Z",
            f"2026-02-14T11:1{idx}:00Z",
            f"USR-{100 + idx}",
            f"analyst_{idx}",
            f"suspect{idx}@fraud.example",
            f"+91 98111 0000{idx}",
            f"Person Synthetic {idx}",
            "Acme Shell Ltd",
            f"198.51.100.{10 + idx}",
            f"203.0.113.{20 + idx}",
            f"2001:db8::10{idx}",
            f"00:1A:2B:3C:4D:5{idx}",
            f"DEV-50-{idx}",
            f"wkstn-0{idx}.corp.example",
            f"35693803564380{idx}",
            f"40445123456789{idx}",
            f"SESS-50-{idx}",
            f"https://portal.fraud.example/login?s={idx}",
            "portal.fraud.example",
            f"TXN-50-{1000 + idx}",
            f"ACCT-998800{idx}",
            f"payee{idx}@okbank",
            12500.50 * idx,
            "INR",
            "QuickPay Merchant",
            f"Beneficiary {idx}",
            19.07 + idx * 0.01,
            72.87 + idx * 0.01,
            "Mumbai",
            "India",
            f"{idx}00 Harbor Road",
            f"CONV-50-{idx}",
            f"MSG-50-{idx}",
            "TELEGRAM",
            f"payload_{idx}.pdf",
            f"/tmp/drop/payload_{idx}.pdf",
            f"{idx}" * 64,
            "TelegramDesktop",
            "telegram.exe",
        ] + [f"val_{idx}_{j}" for j in range(1, 11)]
        rows.append(row)

    write_csv(SYNTH_DIR / "csv_50_fields.csv", headers, rows)
    return {
        "file": "csv_50_fields.csv",
        "field_count": len(headers),
        "row_count": len(rows),
        "expected_unknown_fields": custom_headers,
    }


def generate_105_field_datasets() -> dict:
    core_headers = [
        "event_timestamp",
        "src_ip",
        "dst_ip",
        "user_email",
        "username",
        "phone",
        "txn_id",
        "device_id",
        "mac_address",
        "url",
        "lat",
        "lng",
        "file_hash",
        "filename",
        "channel",
    ]
    extra_headers = [f"telemetry_dim_{i:03d}" for i in range(1, 91)]
    headers = core_headers + extra_headers
    assert len(headers) == 105

    rows = []
    for idx in range(1, 6):
        core_vals = [
            f"2026-03-01T14:2{idx}:00Z",
            f"192.0.2.{50 + idx}",
            f"203.0.113.{60 + idx}",
            f"target{idx}@highdim.example",
            f"hd_user_{idx}",
            f"+91 99000 1110{idx}",
            f"TXN-HD-{2000 + idx}",
            f"DEV-HD-{idx}",
            f"AA:BB:CC:11:22:3{idx}",
            f"https://c2.highdim.example/beaconing/{idx}",
            12.9716 + idx * 0.002,
            77.5946 + idx * 0.002,
            f"a{idx}" * 32,
            f"dropper_{idx}.bin",
            "HTTPS",
        ]
        extra_vals = [f"dim_{i}_r{idx}" if (i + idx) % 7 != 0 else "" for i in range(1, 91)]
        rows.append(core_vals + extra_vals)

    write_csv(SYNTH_DIR / "csv_105_fields.csv", headers, rows)
    write_xlsx(SYNTH_DIR / "xlsx_105_fields.xlsx", "HighDimTelemetry", headers, rows)
    return {
        "files": ["csv_105_fields.csv", "xlsx_105_fields.xlsx"],
        "field_count": len(headers),
        "row_count": len(rows),
        "expected_unknown_fields": extra_headers[:10],
    }


def generate_nested_json() -> dict:
    payload = {
        "schema_meta": {"source_system": "siem-collector-v3", "export_region": "ap-south-1"},
        "events": [
            {
                "event_id": "EVT-JSON-001",
                "timing": {"observed_utc": "2026-03-05T09:10:00Z", "tz": "Asia/Kolkata"},
                "actor": {
                    "identity": {
                        "person_name": "Vikram Rao",
                        "username": "vrao_admin",
                        "user_id": "UID-4401",
                        "email": "vrao@enterprise.example",
                        "phone": "+91 98200 12345",
                    },
                    "device": {
                        "device_id": "DEV-MBP-44",
                        "hostname": "mbp-vrao.corp.example",
                        "hardware": {"mac_address": "11:22:33:44:55:66"},
                    },
                },
                "network": {
                    "source": {"ip": "198.51.100.77", "port": 54211},
                    "destination": {"ip": "203.0.113.199", "domain": "exfil.bad.example", "url": "https://exfil.bad.example/upload?k=1"},
                },
                "geo": {"coordinates": {"lat": 19.076, "lng": 72.8777}, "city": "Mumbai", "country": "IN"},
                "artifact": {"filename": "secrets.tar", "sha256": "b" * 64},
                "custom_extensions": {"risk_band": "CRITICAL", "sensor_cluster": "edge-gw-09"},
            },
            {
                "event_id": "EVT-JSON-002",
                "timing": {"observed_utc": "2026-03-05T09:15:30Z", "tz": "UTC"},
                "actor": {
                    "identity": {
                        "person_name": "Neha Patel",
                        "username": "npatel",
                        "user_id": "UID-4402",
                        "email": "npatel@enterprise.example",
                        "phone": "+91 98200 67890",
                    },
                    "device": {
                        "device_id": "DEV-WIN-88",
                        "hostname": "win-npatel.corp.example",
                        "hardware": {"mac_address": "22:33:44:55:66:77"},
                    },
                },
                "network": {
                    "source": {"ip": "192.0.2.88", "port": 51100},
                    "destination": {"ip": "203.0.113.200", "domain": "billing.corp.example", "url": "https://billing.corp.example/invoice"},
                },
                "geo": {"coordinates": {"lat": 28.6139, "lng": 77.209}, "city": "Delhi", "country": "IN"},
                "artifact": {"filename": "invoice_q1.pdf", "sha256": "c" * 64},
                "custom_extensions": {"risk_band": "LOW", "sensor_cluster": "edge-gw-02"},
            },
        ],
    }
    (SYNTH_DIR / "nested_telemetry.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return {
        "file": "nested_telemetry.json",
        "expected_nested_paths": [
            "actor.identity.email",
            "actor.device.hardware.mac_address",
            "network.source.ip",
            "network.destination.url",
            "geo.coordinates.lat",
            "custom_extensions.risk_band",
        ],
    }


def generate_xml_with_attributes() -> dict:
    root = ET.Element("InvestigationExport", attrib={"version": "1.2", "case_hint": "XML-SYNTH"})

    rec1 = ET.SubElement(
        root,
        "Record",
        attrib={"id": "REC-XML-1", "timestamp": "2026-03-06T12:00:00Z", "channel": "WHATSAPP", "severity": "HIGH"},
    )
    ET.SubElement(
        rec1,
        "Actor",
        attrib={
            "role": "CALLER",
            "account_id": "ACC-XML-101",
            "email": "xml.sender@example.test",
            "phone": "+91 98765 33311",
        },
    ).text = "Arjun Mehta"
    ET.SubElement(
        rec1,
        "Target",
        attrib={"role": "RECEIVER", "account_id": "ACC-XML-102", "phone": "+91 98765 33322"},
    ).text = "Priya Nair"
    ET.SubElement(
        rec1,
        "Network",
        attrib={"src_ip": "198.51.100.120", "dst_ip": "203.0.113.120", "mac": "AA:11:BB:22:CC:33"},
    )
    ET.SubElement(
        rec1,
        "Financial",
        attrib={"txn_id": "TXN-XML-7001", "amount": "45000.00", "currency": "INR", "upi_id": "arjun@upi"},
    )
    ET.SubElement(
        rec1,
        "CustomMeta",
        attrib={"xml_audit_tag": "forensic-xml-attr-check", "retention_bucket": "tier-1"},
    )

    rec2 = ET.SubElement(
        root,
        "Record",
        attrib={"id": "REC-XML-2", "timestamp": "2026-03-06T12:05:00+05:30", "channel": "EMAIL", "severity": "MEDIUM"},
    )
    ET.SubElement(
        rec2,
        "Actor",
        attrib={"role": "SENDER", "account_id": "ACC-XML-103", "email": "xml.ops@example.test"},
    ).text = "Operations Bot"
    ET.SubElement(
        rec2,
        "Artifact",
        attrib={"filename": "dispatch.xlsx", "sha256": "d" * 64, "url": "https://cdn.example.test/dispatch.xlsx"},
    )
    ET.SubElement(rec2, "CustomMeta", attrib={"xml_audit_tag": "secondary-record", "retention_bucket": "tier-2"})

    tree = ET.ElementTree(root)
    ET.indent(tree, space="  ")
    tree.write(SYNTH_DIR / "incident_records.xml", encoding="utf-8", xml_declaration=True)
    return {
        "file": "incident_records.xml",
        "expected_xml_attributes": ["@id", "@timestamp", "@channel", "@src_ip", "@txn_id", "@xml_audit_tag"],
    }


def generate_ambiguous_edge_cases() -> dict:
    # Ambiguous headers (id, address, source, target, date, code), missing timestamps, duplicate rows,
    # shared name/IP/device/location across distinct people (MUST NOT auto-merge!), and unmapped custom fields.
    headers = [
        "id",
        "date",
        "person",
        "address",
        "source",
        "target",
        "device",
        "location",
        "code",
        "x_analyst_bucket",
        "x_model_score",
    ]
    rows = [
        # Person 1: Rahul Sharma with ACC-101, shares IP 198.51.100.88, device DEV-SHARED-01, location Mumbai
        [
            "ACC-101",
            "2026-03-10T09:00:00Z",
            "Rahul Sharma",
            "rahul.sharma.one@example.test",
            "198.51.100.88",
            "https://portal.example.test/a",
            "DEV-SHARED-01",
            "Mumbai",
            "TXN-AMB-001",
            "bucket_alpha",
            "0.87",
        ],
        # Exact duplicate of row 1 (tests duplicate handling & idempotency)
        [
            "ACC-101",
            "2026-03-10T09:00:00Z",
            "Rahul Sharma",
            "rahul.sharma.one@example.test",
            "198.51.100.88",
            "https://portal.example.test/a",
            "DEV-SHARED-01",
            "Mumbai",
            "TXN-AMB-001",
            "bucket_alpha",
            "0.87",
        ],
        # Person 2: Different individual ALSO named Rahul Sharma, sharing same IP/device/city, DIFFERENT account/email!
        [
            "ACC-202",
            "",  # missing timestamp
            "Rahul Sharma",
            "rahul.sharma.two@example.test",
            "198.51.100.88",
            "https://portal.example.test/b",
            "DEV-SHARED-01",
            "Mumbai",
            "TXN-AMB-002",
            "bucket_beta",
            "0.42",
        ],
        # Row with invalid/unparseable timestamp and ambiguous address (street vs email)
        [
            "SESS-999",
            "not-a-timestamp",
            "Kavita Iyer",
            "221B Marine Drive",
            "+91 98123 45678",
            "203.0.113.15",
            "DEV-KI-09",
            "Pune",
            "REF-991",
            "bucket_gamma",
            "0.15",
        ],
    ]
    write_csv(SYNTH_DIR / "edge_cases_ambiguous.csv", headers, rows)
    return {
        "file": "edge_cases_ambiguous.csv",
        "ambiguous_columns": ["id", "address", "source", "target", "code", "date"],
        "shared_name_no_merge": [
            {"person": "Rahul Sharma", "distinct_accounts": ["ACC-101", "ACC-202"], "distinct_emails": ["rahul.sharma.one@example.test", "rahul.sharma.two@example.test"]}
        ],
        "expected_unknown_fields": ["x_analyst_bucket", "x_model_score"],
    }


def generate_benchmark_subsets() -> dict:
    # 1. CERT Insider Threat style subset
    cert_headers = ["id", "date", "user", "pc", "activity", "from", "to", "filename", "url", "content"]
    cert_rows = [
        ["{CERT-001}", "2026-03-11T08:05:00Z", "ACM0042", "PC-1042", "Logon", "", "", "", "", "Interactive logon on PC-1042"],
        ["{CERT-002}", "2026-03-11T08:42:00Z", "ACM0042", "PC-1042", "File", "", "", "D:\\classified\\payroll_q1.xlsx", "", "Copied payroll_q1.xlsx to USB"],
        ["{CERT-003}", "2026-03-11T09:10:00Z", "ACM0042", "PC-1042", "Email", "acm0042@corp.example", "external.drop@rival.example", "payroll_q1.xlsx", "", "Sent quarterly spreadsheet externally"],
        ["{CERT-004}", "2026-03-11T09:15:00Z", "ACM0042", "PC-1042", "Http", "", "", "", "https://upload.rival.example/drop", "HTTP POST upload from PC-1042"],
    ]
    write_csv(SYNTH_DIR / "cert_insider_threat_subset.csv", cert_headers, cert_rows)

    # 2. LANL auth/network style subset
    lanl_headers = [
        "time",
        "source_user",
        "dest_user",
        "source_computer",
        "dest_computer",
        "auth_type",
        "logon_type",
        "auth_orientation",
        "success_failure",
        "src_ip",
        "dst_ip",
    ]
    lanl_rows = [
        ["2026-03-11T10:00:01Z", "U101@DOM1", "U101@DOM1", "C101", "C450", "Kerberos", "Network", "LogOn", "Success", "192.0.2.101", "192.0.2.250"],
        ["2026-03-11T10:01:15Z", "U101@DOM1", "ADMIN@DOM1", "C101", "DC01", "NTLM", "Network", "LogOn", "Fail", "192.0.2.101", "192.0.2.10"],
        ["2026-03-11T10:01:22Z", "U101@DOM1", "ADMIN@DOM1", "C101", "DC01", "NTLM", "Network", "LogOn", "Fail", "192.0.2.101", "192.0.2.10"],
        ["2026-03-11T10:01:30Z", "U101@DOM1", "ADMIN@DOM1", "C101", "DC01", "NTLM", "Network", "LogOn", "Fail", "192.0.2.101", "192.0.2.10"],
        ["2026-03-11T10:02:05Z", "U101@DOM1", "ADMIN@DOM1", "C101", "DC01", "Kerberos", "Interactive", "LogOn", "Success", "192.0.2.101", "192.0.2.10"],
    ]
    write_csv(SYNTH_DIR / "lanl_auth_flows_subset.csv", lanl_headers, lanl_rows)

    # 3. PaySim financial transfers style subset
    paysim_headers = [
        "step",
        "timestamp",
        "type",
        "amount",
        "nameOrig",
        "oldbalanceOrg",
        "newbalanceOrig",
        "nameDest",
        "oldbalanceDest",
        "newbalanceDest",
        "transaction_ref",
        "isFraud",
        "isFlaggedFraud",
    ]
    paysim_rows = [
        [1, "2026-03-12T01:00:00Z", "TRANSFER", 181000.00, "C1231006815", 181000.00, 0.00, "C553264065", 0.00, 181000.00, "TXN-PS-0001", 1, 0],
        [1, "2026-03-12T01:05:00Z", "CASH_OUT", 181000.00, "C553264065", 181000.00, 0.00, "M1979787155", 21182.00, 202182.00, "TXN-PS-0002", 1, 0],
        [2, "2026-03-12T02:00:00Z", "PAYMENT", 9839.64, "C1666544295", 170136.00, 160296.36, "M2044282225", 0.00, 0.00, "TXN-PS-0003", 0, 0],
    ]
    write_csv(SYNTH_DIR / "paysim_transfers_subset.csv", paysim_headers, paysim_rows)

    # 4. UNSW-NB15 network flows style subset
    unsw_headers = [
        "srcip",
        "sport",
        "dstip",
        "dsport",
        "proto",
        "state",
        "dur",
        "sbytes",
        "dbytes",
        "service",
        "stime",
        "ltime",
        "attack_cat",
        "label",
    ]
    unsw_rows = [
        ["198.51.100.14", 49152, "203.0.113.80", 443, "tcp", "FIN", 0.412, 1420, 8920, "ssl", "2026-03-12T04:00:00Z", "2026-03-12T04:00:01Z", "Normal", 0],
        ["198.51.100.66", 55104, "203.0.113.80", 22, "tcp", "CON", 2.850, 4800, 1200, "ssh", "2026-03-12T04:02:10Z", "2026-03-12T04:02:13Z", "Exploits", 1],
        ["198.51.100.66", 55105, "203.0.113.80", 80, "tcp", "RST", 0.120, 640, 220, "http", "2026-03-12T04:03:00Z", "2026-03-12T04:03:00Z", "Fuzzers", 1],
    ]
    write_csv(SYNTH_DIR / "unsw_nb15_flows_subset.csv", unsw_headers, unsw_rows)

    return {
        "files": [
            "cert_insider_threat_subset.csv",
            "lanl_auth_flows_subset.csv",
            "paysim_transfers_subset.csv",
            "unsw_nb15_flows_subset.csv",
        ]
    }


def write_ground_truth(manifests: dict) -> None:
    GT_DIR.mkdir(parents=True, exist_ok=True)
    # Standard evaluation-compatible ground truth files + Phase 1 schema/mapping/identity expectations
    (GT_DIR / "manifest.json").write_text(json.dumps(manifests, indent=2), encoding="utf-8")

    entities = {
        "dataset_version": "phase1-synthetic-v1",
        "items": [
            {"entity_type": "EMAIL", "canonical_value": "alice.dev@cybertrace.test"},
            {"entity_type": "EMAIL", "canonical_value": "bob.ops@cybertrace.test"},
            {"entity_type": "EMAIL", "canonical_value": "vrao@enterprise.example"},
            {"entity_type": "EMAIL", "canonical_value": "xml.sender@example.test"},
            {"entity_type": "EMAIL", "canonical_value": "acm0042@corp.example"},
            {"entity_type": "EMAIL", "canonical_value": "external.drop@rival.example"},
            {"entity_type": "IPV4", "canonical_value": "192.0.2.10"},
            {"entity_type": "IPV4", "canonical_value": "198.51.100.41"},
            {"entity_type": "IPV4", "canonical_value": "198.51.100.77"},
            {"entity_type": "IPV4", "canonical_value": "198.51.100.88"},
            {"entity_type": "PHONE", "canonical_value": "+919876510001"},
            {"entity_type": "PHONE", "canonical_value": "+919820012345"},
            {"entity_type": "TRANSACTION_ID", "canonical_value": "TXN-P1-1001"},
            {"entity_type": "TRANSACTION_ID", "canonical_value": "TXN-XML-7001"},
            {"entity_type": "TRANSACTION_ID", "canonical_value": "TXN-PS-0001"},
            {"entity_type": "URL", "canonical_value": "https://upload.rival.example/drop"},
        ],
    }
    (GT_DIR / "entities.json").write_text(json.dumps(entities, indent=2), encoding="utf-8")

    relationships = {
        "dataset_version": "phase1-synthetic-v1",
        "items": [
            {
                "source_type": "EMAIL",
                "source_value": "alice.dev@cybertrace.test",
                "target_type": "IPV4",
                "target_value": "192.0.2.10",
                "relationship_type": "CO_OCCURS_IN_RECORD",
            },
            {
                "source_type": "EMAIL",
                "source_value": "alice.dev@cybertrace.test",
                "target_type": "TRANSACTION_ID",
                "target_value": "TXN-P1-1001",
                "relationship_type": "CO_OCCURS_IN_RECORD",
            },
            {
                "source_type": "EMAIL",
                "source_value": "acm0042@corp.example",
                "target_type": "EMAIL",
                "target_value": "external.drop@rival.example",
                "relationship_type": "CO_OCCURS_IN_RECORD",
            },
        ],
    }
    (GT_DIR / "relationships.json").write_text(json.dumps(relationships, indent=2), encoding="utf-8")

    events = {
        "dataset_version": "phase1-synthetic-v1",
        "items": [
            {"evidence_filename": "csv_5_fields.csv", "source_reference": ""},
            {"evidence_filename": "nested_telemetry.json", "source_reference": ""},
            {"evidence_filename": "incident_records.xml", "source_reference": ""},
            {"evidence_filename": "cert_insider_threat_subset.csv", "source_reference": ""},
        ],
    }
    (GT_DIR / "events.json").write_text(json.dumps(events, indent=2), encoding="utf-8")

    queries = {
        "dataset_version": "phase1-synthetic-v1",
        "items": [
            {"query": "TXN-P1-1001", "relevant_evidence_filenames": ["csv_5_fields.csv"]},
            {"query": "TXN-XML-7001", "relevant_evidence_filenames": ["incident_records.xml"]},
            {"query": "bucket_alpha", "relevant_evidence_filenames": ["edge_cases_ambiguous.csv"]},
        ],
    }
    (GT_DIR / "retrieval_queries.json").write_text(json.dumps(queries, indent=2), encoding="utf-8")


def main() -> None:
    SYNTH_DIR.mkdir(parents=True, exist_ok=True)
    manifests = {
        "dataset_version": "phase1-synthetic-v1",
        "note": "Synthetic datasets for Phase 1 QA. Ground truth lives separately under data/ground_truth/phase1_synthetic/.",
        "datasets": {
            "5_field_csv": generate_5_field_csv(),
            "20_field_xlsx": generate_20_field_xlsx(),
            "50_field_csv": generate_50_field_csv(),
            "105_field_datasets": generate_105_field_datasets(),
            "nested_json": generate_nested_json(),
            "xml_with_attributes": generate_xml_with_attributes(),
            "ambiguous_edge_cases": generate_ambiguous_edge_cases(),
            "benchmark_subsets": generate_benchmark_subsets(),
        },
    }
    write_ground_truth(manifests)
    print(f"Generated synthetic datasets in {SYNTH_DIR} and ground truth in {GT_DIR}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Seed synthetic demo evidence and separate, manually declared ground-truth labels."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))

import pymupdf  # noqa: E402
from openpyxl import Workbook  # noqa: E402

from app.config import GROUND_TRUTH_ROOT, STORAGE_ROOT  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.models import Case, utcnow  # noqa: E402
from app.services.pipeline import create_evidence, process_evidence_job  # noqa: E402

DEMO_ROOT = ROOT / "data" / "demo"

CASE_DATA = [
    {
        "folder": "case-001-phishing", "title": "Online Shopping Fraud", "case_number_hint": "CASE-001",
        "incident_type": "Financial Fraud", "priority": "HIGH",
        "description": "Synthetic phishing payment incident for demonstration. All identifiers and records are fictional.",
        "files": ["phishing_email.eml", "victim_chat.txt", "browser_log.csv", "login_log.json", "transactions.csv", "complaint.pdf"],
        "pdf": ("complaint.pdf", "Synthetic complaint record\n2025-03-18 10:15:00 +05:30\nVictim reported payment TXN1001 for account ACC001.\nTraining data only."),
        "entities": [
            ("EMAIL", "alerts@shop-secure.example"), ("EMAIL", "victim@example.test"),
            ("EMAIL", "unrelated@innocent.example"), ("IPV4", "192.0.2.15"), ("IPV4", "198.51.100.9"),
            ("PHONE", "+919876543210"), ("PHONE", "+919123456789"),
            ("URL", "https://shop-secure.example/pay?id=TXN1001"), ("URL", "https://news.example.org/"),
            ("TRANSACTION_ID", "TXN1001"), ("TRANSACTION_ID", "TXN2020"),
        ],
        "relationships": [
            ("EMAIL", "victim@example.test", "IPV4", "192.0.2.15"),
            ("PHONE", "+919876543210", "TRANSACTION_ID", "TXN1001"),
            ("URL", "https://shop-secure.example/pay?id=TXN1001", "IPV4", "192.0.2.15"),
            ("URL", "https://shop-secure.example/pay?id=TXN1001", "TRANSACTION_ID", "TXN1001"),
        ],
        "events": ["phishing_email.eml", "victim_chat.txt", "browser_log.csv", "login_log.json", "transactions.csv", "complaint.pdf"],
        "queries": [
            {"query": "TXN1001", "relevant_evidence_filenames": ["phishing_email.eml", "victim_chat.txt", "browser_log.csv", "transactions.csv", "complaint.pdf"]},
            {"query": "192.0.2.15", "relevant_evidence_filenames": ["browser_log.csv", "login_log.json"]},
        ],
    },
    {
        "folder": "case-002-upi", "title": "UPI Collection Request Review", "case_number_hint": "CASE-002",
        "incident_type": "UPI Fraud", "priority": "HIGH",
        "description": "Synthetic UPI collection request review with unrelated negative controls.",
        "files": ["upi_chat.txt", "gateway.log", "upi_transactions.csv", "device_events.json", "support_email.eml", "upi_transactions.xlsx", "upi_complaint.pdf"],
        "pdf": ("upi_complaint.pdf", "Synthetic UPI complaint\n2025-04-02 11:30:00 +05:30\nCustomer disputes collection UPI77881.\nTraining data only."),
        "xlsx": ("upi_transactions.xlsx", [["timestamp", "reference", "recipient", "amount"],
            ["2025-04-02T11:17:00+05:30", "UPI77881", "+91 99887 76655", 18000],
            ["2025-04-02T11:22:00+05:30", "REF90001", "+91 90000 11111", 35]]),
        "entities": [
            ("EMAIL", "support@pay-check.example"), ("EMAIL", "customer@example.test"),
            ("PHONE", "+919988776655"), ("PHONE", "+919000011111"),
            ("IPV4", "203.0.113.44"), ("IPV4", "203.0.113.77"),
            ("URL", "https://pay-check.example/collect?ref=UPI77881"),
            ("TRANSACTION_ID", "UPI77881"), ("TRANSACTION_ID", "UTR-UPI77881"), ("TRANSACTION_ID", "REF90001"),
        ],
        "relationships": [
            ("PHONE", "+919988776655", "TRANSACTION_ID", "UPI77881"),
            ("IPV4", "203.0.113.44", "URL", "https://pay-check.example/collect?ref=UPI77881"),
            ("URL", "https://pay-check.example/collect?ref=UPI77881", "TRANSACTION_ID", "UPI77881"),
        ],
        "events": ["support_email.eml", "upi_chat.txt", "gateway.log", "device_events.json", "upi_transactions.csv", "upi_transactions.xlsx", "upi_complaint.pdf"],
        "queries": [
            {"query": "UPI77881", "relevant_evidence_filenames": ["upi_chat.txt", "gateway.log", "upi_transactions.csv", "device_events.json", "support_email.eml", "upi_transactions.xlsx", "upi_complaint.pdf"]},
            {"query": "203.0.113.44", "relevant_evidence_filenames": ["gateway.log", "device_events.json"]},
        ],
    },
    {
        "folder": "case-003-account-takeover", "title": "Account Access Anomaly", "case_number_hint": "CASE-003",
        "incident_type": "Account Takeover", "priority": "CRITICAL",
        "description": "Synthetic account-access review with an unrelated session included as a negative control.",
        "files": ["account_alert.eml", "security_events.log", "account_sessions.csv", "support_chat.txt", "account_export.json", "account_takeover.pdf"],
        "pdf": ("account_takeover.pdf", "Synthetic account access report\n2025-05-09 07:40:00 +05:30\nReview transfer TXN3001 and cited access records.\nTraining data only."),
        "entities": [
            ("EMAIL", "security@secure-login.example"), ("EMAIL", "account.owner@example.test"),
            ("EMAIL", "unrelated@innocent.example"), ("IPV4", "198.51.100.22"), ("IPV4", "203.0.113.99"),
            ("PHONE", "+919870012345"), ("URL", "https://secure-login.example/session"),
            ("URL", "https://status.example.org/"), ("TRANSACTION_ID", "TXN3001"), ("TRANSACTION_ID", "REF3002"),
        ],
        "relationships": [
            ("EMAIL", "account.owner@example.test", "IPV4", "198.51.100.22"),
            ("EMAIL", "account.owner@example.test", "URL", "https://secure-login.example/session"),
            ("EMAIL", "account.owner@example.test", "TRANSACTION_ID", "TXN3001"),
            ("IPV4", "198.51.100.22", "TRANSACTION_ID", "TXN3001"),
        ],
        "events": ["account_alert.eml", "security_events.log", "account_sessions.csv", "support_chat.txt", "account_export.json", "account_takeover.pdf"],
        "queries": [
            {"query": "TXN3001", "relevant_evidence_filenames": ["account_sessions.csv", "support_chat.txt", "account_takeover.pdf"]},
            {"query": "198.51.100.22", "relevant_evidence_filenames": ["account_alert.eml", "security_events.log", "account_sessions.csv", "account_export.json"]},
        ],
    },
]


def create_pdf(path: Path, text: str) -> None:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((56, 72), text, fontsize=11)
    document.save(path)
    document.close()


def create_xlsx(path: Path, rows: list[list[object]]) -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Transactions"
    for row in rows:
        sheet.append(row)
    workbook.save(path)


def write_ground_truth(case_number: str, spec: dict) -> None:
    output = GROUND_TRUTH_ROOT / case_number
    output.mkdir(parents=True, exist_ok=True)
    entities = [{"entity_type": entity_type, "canonical_value": value} for entity_type, value in spec["entities"]]
    relationships = [{"source_type": a_type, "source_value": a_value,
                      "target_type": b_type, "target_value": b_value,
                      "relationship_type": "CO_OCCURS_IN_RECORD"}
                     for a_type, a_value, b_type, b_value in spec["relationships"]]
    events = [{"evidence_filename": filename, "source_reference": ""} for filename in spec["events"]]
    datasets = {
        "entities": {"dataset_version": "cybertrace-synthetic-v1", "items": entities},
        "relationships": {"dataset_version": "cybertrace-synthetic-v1", "items": relationships},
        "events": {"dataset_version": "cybertrace-synthetic-v1", "items": events},
        "retrieval_queries": {"dataset_version": "cybertrace-synthetic-v1", "items": spec["queries"]},
    }
    for name, payload in datasets.items():
        (output / f"{name}.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    STORAGE_ROOT.mkdir(parents=True, exist_ok=True)
    GROUND_TRUTH_ROOT.mkdir(parents=True, exist_ok=True)
    with SessionLocal() as db:
        for index, spec in enumerate(CASE_DATA, start=1):
            case = db.query(Case).filter(Case.title == spec["title"]).first()
            if not case:
                year = datetime.now(timezone.utc).year
                latest = db.query(Case.case_number).filter(Case.case_number.like(f"CT-{year}-%")).order_by(Case.case_number.desc()).first()
                sequence = int(latest[0].rsplit("-", 1)[-1]) + 1 if latest else 1
                case = Case(case_number=f"CT-{year}-{sequence:04d}", title=spec["title"],
                            description=spec["description"], incident_type=spec["incident_type"],
                            priority=spec["priority"], status="OPEN", investigator="investigator@cybertrace.ai")
                db.add(case)
                db.commit()
                db.refresh(case)
            source_dir = DEMO_ROOT / spec["folder"]
            if spec.get("pdf"):
                create_pdf(source_dir / spec["pdf"][0], spec["pdf"][1])
            if spec.get("xlsx"):
                create_xlsx(source_dir / spec["xlsx"][0], spec["xlsx"][1])
            for filename in spec["files"]:
                exists = db.query(Case).filter(Case.id == case.id).first()
                existing_evidence = None
                if exists:
                    from app.models import Evidence
                    existing_evidence = db.query(Evidence).filter(Evidence.case_id == case.id,
                                                                  Evidence.original_filename == filename).first()
                if existing_evidence:
                    continue
                path = source_dir / filename
                evidence, job, _duplicate = create_evidence(db, case.id, filename, path.read_bytes(),
                                                            "investigator@cybertrace.ai")
                process_evidence_job(job.id)
                print(f"Seeded {case.case_number}: {evidence.original_filename}")
            write_ground_truth(case.case_number, spec)
    print("Synthetic cases and separate ground-truth labels are ready.")


if __name__ == "__main__":
    main()

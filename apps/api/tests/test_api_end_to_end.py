from __future__ import annotations

import json
from io import BytesIO

import pymupdf
import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import create_engine, event
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from app.api import evidence as evidence_api
from app.config import DEMO_EMAIL, DEMO_PASSWORD
from app.db import Base, get_db
from app.main import app
from app.services import evaluation as evaluation_service
from app.services import pipeline as pipeline_service


def _make_pdf_bytes(text: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 50), text)
    data = doc.tobytes()
    doc.close()
    return data


def _make_xlsx_bytes(headers: list[str], rows: list[list[object]]) -> bytes:
    wb = Workbook()
    sheet = wb.active
    sheet.title = "Records"
    sheet.append(headers)
    for row in rows:
        sheet.append(row)
    stream = BytesIO()
    wb.save(stream)
    wb.close()
    return stream.getvalue()


@pytest.fixture()
def isolated_client(tmp_path, monkeypatch):
    db_path = tmp_path / "test.db"
    storage_root = tmp_path / "storage"
    gt_root = tmp_path / "ground_truth"
    storage_root.mkdir(parents=True, exist_ok=True)
    gt_root.mkdir(parents=True, exist_ok=True)

    test_engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})

    @event.listens_for(test_engine, "connect")
    def _fk_on(conn, _record):
        cursor = conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(test_engine)
    test_session_local = sessionmaker(bind=test_engine, autoflush=False, expire_on_commit=False)

    monkeypatch.setattr(pipeline_service, "SessionLocal", test_session_local)
    monkeypatch.setattr(pipeline_service, "STORAGE_ROOT", storage_root)
    monkeypatch.setattr(evidence_api, "STORAGE_ROOT", storage_root)
    monkeypatch.setattr(evaluation_service, "GROUND_TRUTH_ROOT", gt_root)

    def _override_get_db():
        db = test_session_local()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as client:
        yield client, test_session_local, gt_root
    app.dependency_overrides.clear()
    test_engine.dispose()


def _auth_headers(client: TestClient) -> dict[str, str]:
    response = client.post("/api/v1/auth/login", json={"email": DEMO_EMAIL, "password": DEMO_PASSWORD})
    assert response.status_code == 200
    token = response.json()["data"]["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_health_endpoints_and_cors(isolated_client):
    client, _, _ = isolated_client

    live = client.get("/api/v1/health/live")
    assert live.status_code == 200
    assert live.json() == {"data": {"status": "live"}}

    ready = client.get("/api/v1/health/ready")
    assert ready.status_code == 200
    assert ready.json() == {"data": {"status": "ready", "components": {"api": "ready", "database": "ready"}}}

    # Root health compatibility aliases remain functional
    assert client.get("/health/live").status_code == 200
    assert client.get("/health/ready").status_code == 200

    # CORS preflight
    preflight = client.options(
        "/api/v1/cases",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Authorization,Content-Type",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_health_ready_returns_503_when_db_unavailable(isolated_client):
    client, _, _ = isolated_client

    class BrokenSession:
        def execute(self, *_args, **_kwargs):
            raise SQLAlchemyError("db down")

    def _broken_db():
        yield BrokenSession()

    app.dependency_overrides[get_db] = _broken_db
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 503
    body = response.json()
    assert body["error"]["code"] == "DATABASE_UNAVAILABLE"
    assert body["error"]["retryable"] is True


def test_disallowed_upload_rejection_and_case_validation(isolated_client, monkeypatch):
    client, _, _ = isolated_client
    headers = _auth_headers(client)

    bad_case = client.post("/api/v1/cases", json={"title": "   ", "incident_type": "Fraud"}, headers=headers)
    assert bad_case.status_code == 422
    assert bad_case.json()["error"]["code"] == "VALIDATION_ERROR"

    case = client.post(
        "/api/v1/cases",
        json={"title": "Upload Rejection Check", "incident_type": "Phishing", "priority": "HIGH"},
        headers=headers,
    ).json()["data"]
    case_id = case["id"]

    for filename, payload, expected_status, expected_code in [
        ("malware.exe", b"MZ...", 415, "EVIDENCE_UNSUPPORTED_TYPE"),
        ("phish.html", b"<html>hello</html>", 415, "EVIDENCE_UNSUPPORTED_TYPE"),
        ("archive.zip", b"PK\x03\x04...", 415, "EVIDENCE_UNSUPPORTED_TYPE"),
        ("macro.docm", b"PK\x03\x04...", 415, "EVIDENCE_UNSUPPORTED_TYPE"),
        ("empty.txt", b"", 400, "EVIDENCE_EMPTY"),
        ("spoofed.pdf", b"not a real pdf", 415, "EVIDENCE_SIGNATURE_MISMATCH"),
        ("spoofed.xlsx", b"not a real xlsx", 415, "EVIDENCE_SIGNATURE_MISMATCH"),
        ("binary.txt", b"hello\x00world", 415, "EVIDENCE_BINARY_NOT_ALLOWED"),
    ]:
        res = client.post(
            f"/api/v1/cases/{case_id}/evidence",
            files={"files": (filename, payload, "application/octet-stream")},
            headers=headers,
        )
        assert res.status_code == expected_status, filename
        assert res.json()["error"]["code"] == expected_code, filename

    monkeypatch.setattr(evidence_api, "MAX_FILE_BYTES", 32)
    monkeypatch.setattr(pipeline_service, "MAX_FILE_BYTES", 32)
    too_big = client.post(
        f"/api/v1/cases/{case_id}/evidence",
        files={"files": ("big.txt", b"A" * 64, "text/plain")},
        headers=headers,
    )
    assert too_big.status_code == 413
    assert too_big.json()["error"]["code"] == "EVIDENCE_TOO_LARGE"


def test_planted_multiformat_benign_control_isolation_and_evaluations(isolated_client):
    client, _, gt_root = isolated_client
    headers = _auth_headers(client)

    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["data"]["email"] == DEMO_EMAIL

    # 1. Create Planted Case (all 7 formats) and Benign Control Case
    planted = client.post(
        "/api/v1/cases",
        json={"title": "Planted Multi-Format Case", "incident_type": "Financial Fraud", "priority": "CRITICAL"},
        headers=headers,
    ).json()["data"]
    planted_id = planted["id"]

    benign = client.post(
        "/api/v1/cases",
        json={"title": "Benign Control Case", "incident_type": "Routine Audit", "priority": "LOW"},
        headers=headers,
    ).json()["data"]
    benign_id = benign["id"]

    planted_files = [
        (
            "chat.txt",
            b"2025-06-01 09:00:00 +05:30 Victim reported https://pay-fraud.example/go?id=TXN7701 and +91 98765 00001\n",
        ),
        (
            "auth.log",
            (
                b"2025-06-01T09:05:00+05:30 failed login for suspect@fraud.example from 203.0.113.55\n"
                b"2025-06-01T09:06:00+05:30 login failed for suspect@fraud.example from 203.0.113.55\n"
                b"2025-06-01T09:07:00+05:30 authentication failure for suspect@fraud.example from 2001:0db8::55\n"
            ),
        ),
        (
            "ledger.csv",
            b"timestamp,reference,phone,ip\n2025-06-01T09:10:00+05:30,TXN7701,+91 98765 00001,203.0.113.55\n",
        ),
        (
            "events.json",
            json.dumps(
                {
                    "records": [
                        {
                            "timestamp": "2025-06-01T09:12:00+05:30",
                            "url": "https://pay-fraud.example/go?id=TXN7701",
                            "ipv6": "2001:db8::55",
                        }
                    ]
                }
            ).encode(),
        ),
        (
            "transfers.xlsx",
            _make_xlsx_bytes(
                ["timestamp", "reference", "contact"],
                [["2025-06-01T09:15:00+05:30", "TXN7701", "suspect@fraud.example"]],
            ),
        ),
        (
            "alert.eml",
            (
                b"From: Alerts <alerts@fraud-notice.example>\r\n"
                b"To: suspect@fraud.example\r\n"
                b"Date: Sun, 01 Jun 2025 08:55:00 +0530\r\n"
                b"Message-ID: <planted-001@cybertrace.example>\r\n"
                b"Content-Type: text/plain; charset=utf-8\r\n\r\n"
                b"Verify TXN7701 at https://pay-fraud.example/go?id=TXN7701\r\n"
            ),
        ),
        (
            "statement.pdf",
            _make_pdf_bytes("2025-06-01 09:20:00 +05:30 Statement for TXN7701 via 203.0.113.55"),
        ),
    ]

    upload_resp = client.post(
        f"/api/v1/cases/{planted_id}/evidence",
        files=[("files", (name, data, "application/octet-stream")) for name, data in planted_files],
        headers=headers,
    )
    assert upload_resp.status_code == 202
    assert upload_resp.json()["data"]["counts"] == {"accepted": 7, "rejected": 0}

    # Upload clean benign control files (single appearances, no shared IP co-occurrence, <3 failed logins)
    benign_resp = client.post(
        f"/api/v1/cases/{benign_id}/evidence",
        files=[
            ("files", ("clean_note.txt", b"2025-06-02T10:00:00Z Routine inquiry by clean.user@benign.example\n", "text/plain")),
            ("files", ("clean_net.log", b"2025-06-02T10:05:00Z Health probe from 198.51.100.77\n", "text/plain")),
        ],
        headers=headers,
    )
    assert benign_resp.status_code == 202

    # Check evidence & jobs
    ev_list = client.get(f"/api/v1/cases/{planted_id}/evidence", headers=headers).json()["data"]
    assert len(ev_list) == 7
    assert {item["file_extension"] for item in ev_list} == {".txt", ".log", ".csv", ".json", ".xlsx", ".pdf", ".eml"}
    assert all(item["status"] in {"PROCESSED", "PARTIAL"} for item in ev_list)

    # Check content and raw download on one evidence file
    first_ev_id = ev_list[0]["id"]
    content_resp = client.get(f"/api/v1/cases/{planted_id}/evidence/{first_ev_id}/content", headers=headers)
    assert content_resp.status_code == 200
    assert content_resp.json()["data"]["chunks"]
    raw_resp = client.get(f"/api/v1/cases/{planted_id}/evidence/{first_ev_id}/raw", headers=headers)
    assert raw_resp.status_code == 200

    # Check all 6 entity types extracted with exact character offsets
    entities = client.get(f"/api/v1/cases/{planted_id}/entities", headers=headers).json()["data"]
    entity_types = {item["entity_type"] for item in entities}
    assert entity_types == {"EMAIL", "PHONE", "IPV4", "IPV6", "URL", "TRANSACTION_ID"}
    assert not any(item["canonical_value"] == "REFERENCE" for item in entities)

    for entity in entities:
        occs = client.get(f"/api/v1/cases/{planted_id}/entities/{entity['id']}/occurrences", headers=headers).json()["data"]
        assert occs
        for occ in occs:
            assert 0 <= occ["char_start"] < occ["char_end"] <= len(occ["source_text"])
            assert occ["source_text"][occ["char_start"] : occ["char_end"]] == occ["raw_value"]

    # Check graph: exact CO_OCCURS_IN_RECORD only, zero inferred edges
    graph = client.get(f"/api/v1/cases/{planted_id}/graph", headers=headers).json()["data"]
    assert graph["stats"]["edge_count"] > 0
    assert graph["stats"]["inferred_count"] == 0
    for edge in graph["edges"]:
        assert edge["relationship_type"] == "CO_OCCURS_IN_RECORD"
        assert edge["link_type"] == "EXACT"
        assert edge["support_count"] >= 1

    # Check timeline chronological order & UTC normalization
    events = client.get(f"/api/v1/cases/{planted_id}/events", headers=headers).json()["data"]
    assert len(events) >= 7
    times = [item["event_time"] for item in events]
    assert times == sorted(times)
    # 08:55 +05:30 -> 03:25 UTC comes first
    assert events[0]["event_time"].startswith("2025-06-01T03:25:00")

    # Check suspicious findings & review status persistence
    findings = client.get(f"/api/v1/cases/{planted_id}/findings", headers=headers).json()["data"]
    rules = {item["rule_id"] for item in findings}
    assert {
        "R001_REUSED_CONTACT",
        "R002_REUSED_URL",
        "R003_SHARED_IP",
        "R005_REPEATED_FAILED_LOGIN",
        "R006_TRANSACTION_REFERENCE_CROSS_SOURCE",
    }.issubset(rules)

    reviewed_id = findings[0]["id"]
    patch_resp = client.patch(
        f"/api/v1/cases/{planted_id}/findings/{reviewed_id}",
        json={"status": "CONFIRMED"},
        headers=headers,
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["data"]["status"] == "CONFIRMED"

    # Uploading an extra benign note to the planted case must preserve finding review status
    client.post(
        f"/api/v1/cases/{planted_id}/evidence",
        files={"files": ("extra.txt", b"2025-06-01T09:30:00+05:30 Analyst follow-up note\n", "text/plain")},
        headers=headers,
    )
    refetched = client.get(f"/api/v1/cases/{planted_id}/findings", headers=headers).json()["data"]
    assert any(item["rule_id"] == findings[0]["rule_id"] and item["status"] == "CONFIRMED" for item in refetched)

    # Benign control case must have 0 false findings and 0 fabricated edges
    benign_findings = client.get(f"/api/v1/cases/{benign_id}/findings", headers=headers).json()["data"]
    assert benign_findings == []
    benign_graph = client.get(f"/api/v1/cases/{benign_id}/graph", headers=headers).json()["data"]
    assert benign_graph["edges"] == []

    # Cross-case isolation checks
    benign_entities = client.get(f"/api/v1/cases/{benign_id}/entities", headers=headers).json()["data"]
    assert all("fraud" not in item["canonical_value"] for item in benign_entities)
    assert all("benign" not in item["canonical_value"] for item in entities)
    cross_ev = client.get(f"/api/v1/cases/{benign_id}/evidence/{first_ev_id}", headers=headers)
    assert cross_ev.status_code == 404
    case_search = client.get(f"/api/v1/cases/{benign_id}/search?query=TXN7701", headers=headers).json()["data"]
    assert case_search == []

    # Global search endpoint
    global_res = client.get("/api/v1/search?query=TXN7701", headers=headers)
    assert global_res.status_code == 200
    global_body = global_res.json()
    assert global_body["data"]
    assert all(item["case_id"] == planted_id for item in global_body["data"])

    case_title_search = client.get("/api/v1/search?query=Benign", headers=headers).json()
    assert any(item["id"] == benign_id for item in case_title_search["meta"]["matching_cases"])

    # Versioned traceable reports
    r1 = client.post(f"/api/v1/cases/{planted_id}/reports", headers=headers)
    assert r1.status_code == 201
    assert r1.json()["data"]["version"] == 1
    r2 = client.post(f"/api/v1/cases/{planted_id}/reports", headers=headers)
    assert r2.status_code == 201
    assert r2.json()["data"]["version"] == 2
    r2_id = r2.json()["data"]["id"]
    detail = client.get(f"/api/v1/cases/{planted_id}/reports/{r2_id}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["data"]["payload"]["findings"]
    dl = client.get(f"/api/v1/cases/{planted_id}/reports/{r2_id}/download", headers=headers)
    assert dl.status_code == 200
    assert dl.headers["content-type"].startswith("application/pdf")
    assert ".pdf" in dl.headers.get("content-disposition", "")
    assert dl.content.startswith(b"%PDF-")

    # Explicit evaluation endpoint with all 6 metrics
    gt_dir = gt_root / planted["case_number"]
    gt_dir.mkdir(parents=True, exist_ok=True)
    gt_files = {
        "entities.json": {
            "dataset_version": "planted-v1",
            "items": [
                {"entity_type": "EMAIL", "canonical_value": "suspect@fraud.example"},
                {"entity_type": "TRANSACTION_ID", "canonical_value": "TXN7701"},
            ],
        },
        "relationships.json": {
            "dataset_version": "planted-v1",
            "items": [
                {
                    "source_type": "EMAIL",
                    "source_value": "suspect@fraud.example",
                    "target_type": "IPV4",
                    "target_value": "203.0.113.55",
                    "relationship_type": "CO_OCCURS_IN_RECORD",
                }
            ],
        },
        "events.json": {
            "dataset_version": "planted-v1",
            "items": [
                {"evidence_filename": "alert.eml", "source_reference": ""},
                {"evidence_filename": "statement.pdf", "source_reference": ""},
            ],
        },
        "retrieval_queries.json": {
            "dataset_version": "planted-v1",
            "items": [
                {"query": "TXN7701", "relevant_evidence_filenames": ["chat.txt", "ledger.csv", "statement.pdf"]},
            ],
        },
    }
    for name, payload in gt_files.items():
        (gt_dir / name).write_text(json.dumps(payload), encoding="utf-8")

    eval_resp = client.post(f"/api/v1/cases/{planted_id}/evaluations", json={}, headers=headers)
    assert eval_resp.status_code == 201
    eval_data = eval_resp.json()["data"]
    assert eval_data["entity_recall"] == 1.0
    assert eval_data["relationship_accuracy"] == 1.0
    assert eval_data["timeline_ordering_accuracy"] == 1.0
    assert eval_data["avg_processing_ms"] is not None
    assert eval_data["evidence_retrieval_pct"] == 100.0
    assert eval_data["report_traceability_pct"] == 100.0

    # Dashboard aggregates work cleanly
    dash = client.get("/api/v1/dashboard", headers=headers)
    assert dash.status_code == 200
    assert dash.json()["data"]["active_cases"] >= 2

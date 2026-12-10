from __future__ import annotations

import hashlib
import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.api import evidence as evidence_api
from app.config import DEMO_EMAIL, DEMO_PASSWORD
from app.db import Base, get_db
from app.main import app
from app.models import (
    CanonicalEntity,
    EntityAttribute,
    EntityOccurrence,
    Evidence,
    EvidenceChunk,
    EvidenceSchema,
    FieldDefinition,
    FieldMapping,
    Finding,
    InvestigationEvent,
    Relationship,
)
from app.services import pipeline as pipeline_service

REPO_ROOT = Path(__file__).resolve().parents[3]
SYNTH_DIR = REPO_ROOT / "data" / "phase1_synthetic"


def _load_synth(name: str) -> bytes:
    path = SYNTH_DIR / name
    assert path.exists(), f"Missing synthetic dataset: {path}"
    return path.read_bytes()


@pytest.fixture()
def phase1_client(tmp_path, monkeypatch):
    db_path = tmp_path / "phase1_test.db"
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

    def _override_get_db():
        db = test_session_local()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as client:
        yield client, test_session_local
    app.dependency_overrides.clear()
    test_engine.dispose()


def _auth_headers(client: TestClient) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": DEMO_EMAIL, "password": DEMO_PASSWORD})
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['data']['access_token']}"}


def _create_case(client: TestClient, headers: dict[str, str], title: str) -> str:
    resp = client.post(
        "/api/v1/cases",
        json={"title": title, "incident_type": "Cyber Investigation", "priority": "HIGH"},
        headers=headers,
    )
    assert resp.status_code == 201
    return resp.json()["data"]["id"]


def test_phase1_schema_discovery_mappings_templates_and_unknown_search(phase1_client):
    client, _ = phase1_client
    headers = _auth_headers(client)
    case_id = _create_case(client, headers, "Phase 1 Schema & Mapping Case")

    # Upload limits include .xml, .png, .jpg alongside existing formats
    limits = client.get(f"/api/v1/cases/{case_id}/evidence/upload-limits", headers=headers)
    assert limits.status_code == 200
    supported = set(limits.json()["data"]["supported_extensions"])
    assert {".csv", ".xlsx", ".json", ".xml", ".png", ".jpg", ".jpeg", ".pdf", ".eml", ".txt", ".log"}.issubset(supported)

    # Canonical fields registry endpoint
    canon_resp = client.get("/api/v1/canonical-fields", headers=headers)
    assert canon_resp.status_code == 200
    assert any(item["canonical_name"] == "SOURCE_IP" for item in canon_resp.json()["data"])

    # Upload 5, 20, 50, 105 field files + nested JSON + XML with attributes
    files = [
        ("files", ("csv_5_fields.csv", _load_synth("csv_5_fields.csv"), "text/csv")),
        ("files", ("xlsx_20_fields.xlsx", _load_synth("xlsx_20_fields.xlsx"), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")),
        ("files", ("csv_50_fields.csv", _load_synth("csv_50_fields.csv"), "text/csv")),
        ("files", ("csv_105_fields.csv", _load_synth("csv_105_fields.csv"), "text/csv")),
        ("files", ("nested_telemetry.json", _load_synth("nested_telemetry.json"), "application/json")),
        ("files", ("incident_records.xml", _load_synth("incident_records.xml"), "application/xml")),
    ]
    up = client.post(f"/api/v1/cases/{case_id}/evidence", files=files, headers=headers)
    assert up.status_code == 202
    assert up.json()["data"]["counts"] == {"accepted": 6, "rejected": 0}

    schemas_resp = client.get(f"/api/v1/cases/{case_id}/schemas", headers=headers)
    assert schemas_resp.status_code == 200
    schemas_by_name = {item["evidence_filename"]: item for item in schemas_resp.json()["data"]}
    assert schemas_by_name["csv_5_fields.csv"]["field_count"] == 5
    assert schemas_by_name["xlsx_20_fields.xlsx"]["field_count"] == 20
    assert schemas_by_name["csv_50_fields.csv"]["field_count"] == 50
    assert schemas_by_name["csv_105_fields.csv"]["field_count"] == 105

    # Inspect 105-field schema + XML attribute schema + JSON nested schema
    ev_105_id = schemas_by_name["csv_105_fields.csv"]["evidence_id"]
    schema_105 = client.get(f"/api/v1/cases/{case_id}/evidence/{ev_105_id}/schema", headers=headers).json()["data"]
    assert len(schema_105["fields"]) == 105

    ev_xml_id = schemas_by_name["incident_records.xml"]["evidence_id"]
    schema_xml = client.get(f"/api/v1/cases/{case_id}/evidence/{ev_xml_id}/schema", headers=headers).json()["data"]
    assert any(f["source_kind"] == "XML_ATTRIBUTE" and f["field_path"] == "Network.@src_ip" for f in schema_xml["fields"])

    # Unknown custom fields on 105-field CSV are preserved & searchable
    mappings_105 = client.get(f"/api/v1/cases/{case_id}/evidence/{ev_105_id}/mappings?unmapped_only=true", headers=headers).json()
    assert any(m["source_field_name"] == "telemetry_dim_001" and m["preserve_as_raw_attribute"] is True for m in mappings_105["data"])

    search_unknown = client.get(f"/api/v1/cases/{case_id}/search?query=dim_1_r1&include_unknown=true", headers=headers)
    assert search_unknown.status_code == 200
    assert search_unknown.json()["data"]

    global_unknown = client.get("/api/v1/search?query=forensic-xml-attr-check&include_unknown=true", headers=headers)
    assert global_unknown.status_code == 200
    assert global_unknown.json()["data"]

    # Confirm/override mappings on csv_5_fields.csv, save reusable template, and apply to a new file
    ev_5_id = schemas_by_name["csv_5_fields.csv"]["evidence_id"]
    m5_resp = client.get(f"/api/v1/cases/{case_id}/evidence/{ev_5_id}/mappings", headers=headers).json()["data"]
    status_row = next(m for m in m5_resp if m["source_field_name"] == "status")
    patch_resp = client.patch(
        f"/api/v1/cases/{case_id}/evidence/{ev_5_id}/mappings",
        json={
            "mappings": [
                {"mapping_id": status_row["id"], "action": "OVERRIDE", "canonical_field": "STATUS", "notes": "Confirmed status"}
            ],
            "remap": True,
        },
        headers=headers,
    )
    assert patch_resp.status_code == 200
    updated_status = next(m for m in patch_resp.json()["data"] if m["id"] == status_row["id"])
    assert updated_status["status"] == "OVERRIDDEN"
    assert updated_status["is_locked"] is True

    tpl_resp = client.post(
        f"/api/v1/cases/{case_id}/mapping-templates",
        json={"name": "5-Field Template", "description": "Reusable 5-field CSV mapping", "source_evidence_id": ev_5_id, "is_global": True},
        headers=headers,
    )
    assert tpl_resp.status_code == 201
    tpl_id = tpl_resp.json()["data"]["id"]

    case2_id = _create_case(client, headers, "Template Reuse Target Case")
    up2 = client.post(
        f"/api/v1/cases/{case2_id}/evidence?template_id={tpl_id}",
        files={"files": ("csv_5_fields_copy.csv", _load_synth("csv_5_fields.csv"), "text/csv")},
        headers=headers,
    )
    assert up2.status_code == 202
    ev2_id = up2.json()["data"]["accepted"][0]["evidence"]["id"]
    m2_rows = client.get(f"/api/v1/cases/{case2_id}/evidence/{ev2_id}/mappings", headers=headers).json()["data"]
    assert any(r["source_field_name"] == "status" and r["status"] == "APPROVED" and r["template_id"] == tpl_id for r in m2_rows)


def test_phase1_ambiguity_no_unsafe_merge_custom_entities_and_unified_events(phase1_client):
    client, _ = phase1_client
    headers = _auth_headers(client)
    case_id = _create_case(client, headers, "Ambiguity, Alias Safety & Unified Events")

    # Register a custom entity type
    ct_resp = client.post(
        "/api/v1/entity-types",
        json={"code": "THREAT_ACTOR_HANDLE", "display_name": "Threat Actor Handle", "category": "Identity", "case_id": case_id},
        headers=headers,
    )
    assert ct_resp.status_code == 201
    assert ct_resp.json()["data"]["code"] == "THREAT_ACTOR_HANDLE"

    types_resp = client.get(f"/api/v1/entity-types?case_id={case_id}", headers=headers)
    assert types_resp.status_code == 200
    assert any(t["code"] == "THREAT_ACTOR_HANDLE" for t in types_resp.json()["data"])

    # Upload edge_cases_ambiguous.csv
    up = client.post(
        f"/api/v1/cases/{case_id}/evidence",
        files={"files": ("edge_cases_ambiguous.csv", _load_synth("edge_cases_ambiguous.csv"), "text/csv")},
        headers=headers,
    )
    assert up.status_code == 202
    ev_id = up.json()["data"]["accepted"][0]["evidence"]["id"]

    # Ambiguous headers stay PENDING_REVIEW / unconfirmed and NOT auto-approved
    mappings = client.get(f"/api/v1/cases/{case_id}/evidence/{ev_id}/mappings", headers=headers).json()["data"]
    by_name = {m["source_field_name"]: m for m in mappings}
    assert by_name["address"]["status"] == "PENDING_REVIEW"
    assert by_name["address"]["requires_confirmation"] is True
    assert by_name["address"]["canonical_field"] is None
    assert by_name["id"]["canonical_field"] is None
    assert by_name["x_analyst_bucket"]["status"] == "UNMAPPED"
    assert by_name["x_analyst_bucket"]["preserve_as_raw_attribute"] is True

    # Approve id -> ACCOUNT_ID, person -> PERSON_NAME, address -> EMAIL so entities are created cleanly
    patch = client.patch(
        f"/api/v1/cases/{case_id}/evidence/{ev_id}/mappings",
        json={
            "mappings": [
                {"mapping_id": by_name["id"]["id"], "action": "OVERRIDE", "canonical_field": "ACCOUNT_ID"},
                {"mapping_id": by_name["person"]["id"], "action": "OVERRIDE", "canonical_field": "PERSON_NAME"},
                {"mapping_id": by_name["address"]["id"], "action": "APPROVE", "canonical_field": "EMAIL"},
                {"mapping_id": by_name["device"]["id"], "action": "APPROVE", "canonical_field": "DEVICE_ID"},
            ],
            "remap": True,
        },
        headers=headers,
    )
    assert patch.status_code == 200

    # Two distinct accounts/emails sharing Rahul Sharma + 198.51.100.88 + DEV-SHARED-01 + Mumbai MUST NOT merge
    entities = client.get(f"/api/v1/cases/{case_id}/entities", headers=headers).json()["data"]
    emails = {e["canonical_value"]: e for e in entities if e["entity_type"] == "EMAIL"}
    accounts = {e["canonical_value"]: e for e in entities if e["entity_type"] == "ACCOUNT_ID"}
    assert "rahul.sharma.one@example.test" in emails
    assert "rahul.sharma.two@example.test" in emails
    assert "ACC-101" in accounts
    assert "ACC-202" in accounts
    assert accounts["ACC-101"]["id"] != accounts["ACC-202"]["id"]

    # Unsafe alias links MUST be rejected with 422 UNSAFE_ALIAS_LINK
    for bad_basis in ["SHARED_NAME", "SHARED_IP", "SHARED_DEVICE", "APPROXIMATE_LOCATION"]:
        bad_alias = client.post(
            f"/api/v1/cases/{case_id}/identity-aliases",
            json={
                "primary_entity_id": accounts["ACC-101"]["id"],
                "alias_entity_id": accounts["ACC-202"]["id"],
                "alias_type": "ACCOUNT_ID",
                "alias_value": "ACC-202",
                "link_basis": bad_basis,
                "explanation": "Unsafe auto merge attempt",
            },
            headers=headers,
        )
        assert bad_alias.status_code == 422, bad_basis
        assert bad_alias.json()["error"]["code"] == "UNSAFE_ALIAS_LINK", bad_basis

    # Valid investigative alias link succeeds and can be verified
    good_alias = client.post(
        f"/api/v1/cases/{case_id}/identity-aliases",
        json={
            "primary_entity_id": accounts["ACC-101"]["id"],
            "alias_entity_id": emails["rahul.sharma.one@example.test"]["id"],
            "alias_type": "EMAIL",
            "alias_value": "rahul.sharma.one@example.test",
            "link_basis": "KYC_VERIFICATION",
            "explanation": "Confirmed in bank KYC record",
            "confidence": 0.95,
        },
        headers=headers,
    )
    assert good_alias.status_code == 201
    alias_id = good_alias.json()["data"]["id"]
    verify_resp = client.patch(
        f"/api/v1/cases/{case_id}/identity-aliases/{alias_id}",
        json={"verification_status": "VERIFIED", "explanation": "Verified by investigator"},
        headers=headers,
    )
    assert verify_resp.status_code == 200
    assert verify_resp.json()["data"]["verification_status"] == "VERIFIED"

    detail = client.get(f"/api/v1/cases/{case_id}/entities/{accounts['ACC-101']['id']}", headers=headers).json()["data"]
    assert detail["aliases"]
    assert detail["events"]

    # Unified investigation events include null-timestamp rows when include_unknown_timestamps=true
    inv_events = client.get(f"/api/v1/cases/{case_id}/investigation-events?include_unknown_timestamps=true", headers=headers)
    assert inv_events.status_code == 200
    ev_items = inv_events.json()["data"]
    assert len(ev_items) == 4
    assert any(item["when"]["start_timestamp"] is None and item["when"]["timestamp_precision"] == "UNKNOWN" for item in ev_items)
    assert all({"who", "when", "where", "what", "how"}.issubset(item.keys()) for item in ev_items)

    # Legacy /events endpoint remains intact
    legacy_events = client.get(f"/api/v1/cases/{case_id}/events", headers=headers)
    assert legacy_events.status_code == 200


def test_phase1_idempotent_reprocessing_original_evidence_unchanged_and_benchmarks(phase1_client):
    client, session_factory = phase1_client
    headers = _auth_headers(client)
    case_id = _create_case(client, headers, "Idempotency & Benchmark Subsets")

    raw_bytes = _load_synth("cert_insider_threat_subset.csv")
    expected_sha = hashlib.sha256(raw_bytes).hexdigest()

    up = client.post(
        f"/api/v1/cases/{case_id}/evidence",
        files=[
            ("files", ("cert_insider_threat_subset.csv", raw_bytes, "text/csv")),
            ("files", ("lanl_auth_flows_subset.csv", _load_synth("lanl_auth_flows_subset.csv"), "text/csv")),
            ("files", ("paysim_transfers_subset.csv", _load_synth("paysim_transfers_subset.csv"), "text/csv")),
            ("files", ("unsw_nb15_flows_subset.csv", _load_synth("unsw_nb15_flows_subset.csv"), "text/csv")),
        ],
        headers=headers,
    )
    assert up.status_code == 202
    assert up.json()["data"]["counts"] == {"accepted": 4, "rejected": 0}

    cert_ev_id = up.json()["data"]["accepted"][0]["evidence"]["id"]
    # Confirm one mapping before reprocess so we verify confirmed mappings are preserved
    cert_mappings = client.get(f"/api/v1/cases/{case_id}/evidence/{cert_ev_id}/mappings", headers=headers).json()["data"]
    pc_map = next(m for m in cert_mappings if m["source_field_name"] == "pc")
    client.patch(
        f"/api/v1/cases/{case_id}/evidence/{cert_ev_id}/mappings/{pc_map['id']}",
        json={"action": "OVERRIDE", "canonical_field": "COMPUTER_ID"},
        headers=headers,
    )

    def _snapshot_counts() -> dict[str, int]:
        with session_factory() as db:
            return {
                "schemas": db.query(EvidenceSchema).filter_by(case_id=case_id).count(),
                "field_defs": db.query(FieldDefinition).filter_by(case_id=case_id).count(),
                "mappings": db.query(FieldMapping).filter_by(case_id=case_id).count(),
                "chunks": (
                    db.query(EvidenceChunk)
                    .join(Evidence, Evidence.id == EvidenceChunk.evidence_id)
                    .filter(Evidence.case_id == case_id)
                    .count()
                ),
                "entities": db.query(CanonicalEntity).filter_by(case_id=case_id).count(),
                "occurrences": db.query(EntityOccurrence).filter_by(case_id=case_id).count(),
                "attributes": db.query(EntityAttribute).filter_by(case_id=case_id).count(),
                "events": db.query(InvestigationEvent).filter_by(case_id=case_id).count(),
                "relationships": db.query(Relationship).filter_by(case_id=case_id).count(),
                "findings": db.query(Finding).filter_by(case_id=case_id).count(),
            }

    before_counts = _snapshot_counts()

    # Remap + Reprocess must be completely idempotent and preserve confirmed mapping
    remap_resp = client.post(f"/api/v1/cases/{case_id}/evidence/{cert_ev_id}/remap", json={}, headers=headers)
    assert remap_resp.status_code == 200
    assert _snapshot_counts() == before_counts

    reprocess_resp = client.post(
        f"/api/v1/cases/{case_id}/evidence/{cert_ev_id}/reprocess",
        json={"preserve_confirmed_mappings": True},
        headers=headers,
    )
    assert reprocess_resp.status_code == 202
    assert _snapshot_counts() == before_counts

    # Confirmed mapping stayed OVERRIDDEN & locked
    cert_mappings_after = client.get(f"/api/v1/cases/{case_id}/evidence/{cert_ev_id}/mappings", headers=headers).json()["data"]
    pc_after = next(m for m in cert_mappings_after if m["id"] == pc_map["id"])
    assert pc_after["status"] == "OVERRIDDEN"
    assert pc_after["canonical_field"] == "COMPUTER_ID"
    assert pc_after["is_locked"] is True

    # Original evidence file bytes & SHA-256 unchanged
    raw_download = client.get(f"/api/v1/cases/{case_id}/evidence/{cert_ev_id}/raw", headers=headers)
    assert raw_download.status_code == 200
    assert raw_download.content == raw_bytes
    assert hashlib.sha256(raw_download.content).hexdigest() == expected_sha

    # Preview endpoint works for CSV and OCR PNG
    preview_csv = client.get(f"/api/v1/cases/{case_id}/evidence/{cert_ev_id}/preview", headers=headers)
    assert preview_csv.status_code == 200
    assert preview_csv.json()["data"]["preview_type"] == "table"

    # Ground truth under data/ground_truth/phase1_synthetic/ stays completely isolated from ingestion/mapping/analysis
    gt_dir = REPO_ROOT / "data" / "ground_truth" / "phase1_synthetic"
    assert (gt_dir / "manifest.json").exists()
    # Even if ground truth contains a synthetic-only entity, it is never injected into case entities
    case_entities = client.get(f"/api/v1/cases/{case_id}/entities", headers=headers).json()["data"]
    assert not any(e["canonical_value"] == "vrao@enterprise.example" for e in case_entities)

    # Local OCR PNG upload via standard /evidence endpoint
    img = Image.new("RGB", (360, 100), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((20, 35), "TXN-OCR-555 alice@ocr.example", fill=(0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    ocr_up = client.post(
        f"/api/v1/cases/{case_id}/evidence",
        files={"files": ("ocr_note.png", buf.getvalue(), "image/png")},
        headers=headers,
    )
    assert ocr_up.status_code == 202
    ocr_ev_id = ocr_up.json()["data"]["accepted"][0]["evidence"]["id"]
    ocr_ev = client.get(f"/api/v1/cases/{case_id}/evidence/{ocr_ev_id}", headers=headers).json()["data"]
    assert ocr_ev["source_type"] == "IMAGE_OCR"
    ocr_preview = client.get(f"/api/v1/cases/{case_id}/evidence/{ocr_ev_id}/preview", headers=headers).json()["data"]
    assert ocr_preview["preview_type"] == "image"

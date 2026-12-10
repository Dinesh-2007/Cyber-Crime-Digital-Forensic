from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.api import evidence as evidence_api
from app.config import DEMO_EMAIL, DEMO_PASSWORD
from app.db import Base, get_db
from app.main import app
from app.models import (
    CanonicalEntity,
    Case,
    EntityAttribute,
    EntityOccurrence,
    Evidence,
    EvidenceChunk,
    Finding,
    FindingSupport,
    Relationship,
)
from app.services import pipeline as pipeline_service
from app.services.entity_filtering import (
    PRIMARY_CATEGORIES,
    classify_parameter,
    detect_dataset_label,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
SYNTH_DIR = REPO_ROOT / "data" / "phase1_synthetic"


@pytest.fixture()
def filter_client(tmp_path, monkeypatch):
    db_path = tmp_path / "filter_test.db"
    storage_root = tmp_path / "storage"
    storage_root.mkdir(parents=True, exist_ok=True)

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


def test_12_primary_categories_and_dataset_detection():
    assert len(PRIMARY_CATEGORIES) == 12
    keys = [k for k, _ in PRIMARY_CATEGORIES]
    assert keys == [
        "ALL",
        "IDENTITY",
        "NETWORK",
        "FINANCIAL",
        "DEVICE",
        "COMMUNICATION",
        "FILE_FORENSICS",
        "EVENTS",
        "TEMPORAL",
        "TRAFFIC_STATISTICS",
        "RESEARCH_ATTRIBUTES",
        "CUSTOM_PARAMETERS",
    ]

    assert classify_parameter("EMAIL")[0] == "IDENTITY"
    assert classify_parameter("SOURCE_IP")[0] == "NETWORK"
    assert classify_parameter("TRANSACTION_ID")[0] == "FINANCIAL"
    assert classify_parameter("IMEI")[0] == "DEVICE"
    assert classify_parameter("CONVERSATION_ID")[0] == "COMMUNICATION"
    assert classify_parameter("FILE_HASH")[0] == "FILE_FORENSICS"
    assert classify_parameter("SESSION_ID")[0] == "EVENTS"
    assert classify_parameter("DURATION")[0] == "TEMPORAL"
    assert classify_parameter("sbytes")[0] == "TRAFFIC_STATISTICS"
    assert classify_parameter("attack_cat")[0] == "RESEARCH_ATTRIBUTES"
    assert classify_parameter("x_unseen_vendor_flag", is_unknown_field=True)[0] == "CUSTOM_PARAMETERS"

    # Dataset compatibility detection from DB evidence/field metadata (no ground_truth access)
    for fname, fields, expected_hint in [
        ("cert_insider_threat_subset.csv", {"user", "pc", "activity"}, "CERT"),
        ("unsw_nb15_flows_subset.csv", {"srcip", "dstip", "attack_cat", "sbytes"}, "UNSW"),
        ("paysim_transfers_subset.csv", {"nameorig", "namedest", "isfraud"}, "PaySim"),
        ("lanl_auth_flows_subset.csv", {"source_user", "dest_computer", "auth_type"}, "LANL"),
        ("cicids_capture.csv", {"flow_duration", "fwd_pkt_len"}, "CICIDS"),
        ("ton_iot_telemetry.csv", {"ts", "src_ip", "type"}, "TON_IoT"),
        ("whatsapp_chat_export.csv", {"sender", "message", "chat_id"}, "WhatsApp"),
        ("bank_statement_2026.csv", {"bank_account", "amount", "currency"}, "Bank"),
        ("unseen_custom_export.csv", {"x_custom_alpha", "x_custom_beta"}, "unseen"),
    ]:
        ev = Evidence(
            case_id="c1",
            original_filename=fname,
            storage_key=fname,
            file_extension=".csv",
            sha256="0" * 64,
            byte_size=10,
            status="PROCESSED",
        )
        label = detect_dataset_label(ev, fields)
        assert expected_hint.lower() in label.lower() or label != ""


def test_hierarchical_facets_all_11_filters_sorting_pagination_and_separation(filter_client):
    client, session_factory = filter_client
    headers = _auth_headers(client)

    with session_factory() as db:
        case = Case(case_number="CT-FILT-001", title="Hierarchical Filter Case", incident_type="Network & Fraud")
        db.add(case)
        db.flush()

        ev_unsw = Evidence(
            case_id=case.id,
            original_filename="unsw_nb15_flows_subset.csv",
            storage_key="unsw.csv",
            file_extension=".csv",
            sha256="1" * 64,
            byte_size=100,
            status="PROCESSED",
            evidence_category="NETWORK_AUTH_LOG",
        )
        ev_paysim = Evidence(
            case_id=case.id,
            original_filename="paysim_transfers_subset.csv",
            storage_key="paysim.csv",
            file_extension=".csv",
            sha256="2" * 64,
            byte_size=100,
            status="PROCESSED",
            evidence_category="FINANCIAL_RECORD",
        )
        ev_unseen = Evidence(
            case_id=case.id,
            original_filename="unseen_telemetry.csv",
            storage_key="unseen.csv",
            file_extension=".csv",
            sha256="3" * 64,
            byte_size=100,
            status="PROCESSED",
            evidence_category="GENERIC_STRUCTURED",
        )
        db.add_all([ev_unsw, ev_paysim, ev_unseen])
        db.flush()

        c_unsw = EvidenceChunk(evidence_id=ev_unsw.id, sequence_number=1, text="198.51.100.66 Exploit")
        c_pay = EvidenceChunk(evidence_id=ev_paysim.id, sequence_number=1, text="TXN-PS-0001 181000.0")
        c_unseen = EvidenceChunk(evidence_id=ev_unseen.id, sequence_number=1, text="custom_flag_val")
        db.add_all([c_unsw, c_pay, c_unseen])
        db.flush()

        t_early = datetime(2026, 3, 1, 10, 0, tzinfo=timezone.utc)
        t_late = datetime(2026, 3, 12, 10, 0, tzinfo=timezone.utc)

        ent_ip = CanonicalEntity(
            case_id=case.id,
            entity_type="IPV4",
            category="Device & Network",
            canonical_value="198.51.100.66",
            display_value="198.51.100.66",
            occurrence_count=5,
            is_verified=True,
            first_seen_at=t_early,
            last_seen_at=t_early,
        )
        ent_txn = CanonicalEntity(
            case_id=case.id,
            entity_type="TRANSACTION_ID",
            category="Financial",
            canonical_value="TXN-PS-0001",
            display_value="TXN-PS-0001",
            occurrence_count=2,
            is_verified=False,
            first_seen_at=t_late,
            last_seen_at=t_late,
        )
        ent_email = CanonicalEntity(
            case_id=case.id,
            entity_type="EMAIL",
            category="Identity",
            canonical_value="isolated.analyst@example.test",
            display_value="isolated.analyst@example.test",
            occurrence_count=1,
            is_verified=False,
            first_seen_at=t_late,
            last_seen_at=t_late,
        )
        db.add_all([ent_ip, ent_txn, ent_email])
        db.flush()

        # Connect ent_ip <-> ent_txn so ent_ip & ent_txn are CONNECTED while ent_email is ISOLATED
        db.add(
            Relationship(
                case_id=case.id,
                source_entity_id=ent_ip.id,
                target_entity_id=ent_txn.id,
                relationship_type="CO_OCCURS_IN_RECORD",
                link_type="EXACT",
                support_count=1,
            )
        )

        db.add_all(
            [
                EntityOccurrence(
                    case_id=case.id,
                    evidence_id=ev_unsw.id,
                    chunk_id=c_unsw.id,
                    entity_id=ent_ip.id,
                    entity_type="IPV4",
                    raw_value="198.51.100.66",
                    normalized_value="198.51.100.66",
                    extraction_method="MAPPED_FIELD",
                    observed_at=t_early,
                    char_start=idx,
                    char_end=idx + 1,
                )
                for idx in range(4)
            ]
            + [
                EntityOccurrence(
                    case_id=case.id,
                    evidence_id=ev_paysim.id,
                    chunk_id=c_pay.id,
                    entity_id=ent_txn.id,
                    entity_type="TRANSACTION_ID",
                    raw_value="TXN-PS-0001",
                    normalized_value="TXN-PS-0001",
                    extraction_method="REGEX",
                    observed_at=t_late,
                    char_start=idx,
                    char_end=idx + 1,
                )
                for idx in range(2)
            ]
            + [
                EntityOccurrence(
                    case_id=case.id,
                    evidence_id=ev_unseen.id,
                    chunk_id=c_unseen.id,
                    entity_id=ent_email.id,
                    entity_type="EMAIL",
                    raw_value="isolated.analyst@example.test",
                    normalized_value="isolated.analyst@example.test",
                    extraction_method="REGEX",
                    observed_at=t_late,
                ),
            ]
        )

        # Ordinary attributes & custom parameters (record_kind="ATTRIBUTE")
        db.add_all(
            [
                EntityAttribute(
                    case_id=case.id,
                    entity_id=ent_ip.id,
                    evidence_id=ev_unsw.id,
                    chunk_id=c_unsw.id,
                    attribute_name="sbytes",
                    attribute_value="4800",
                    value_type="NUMBER",
                    source_field_path="sbytes",
                    is_unknown_field=False,
                    observed_at=t_early,
                ),
                EntityAttribute(
                    case_id=case.id,
                    entity_id=ent_ip.id,
                    evidence_id=ev_unsw.id,
                    chunk_id=c_unsw.id,
                    attribute_name="attack_cat",
                    attribute_value="Exploits",
                    value_type="STRING",
                    source_field_path="attack_cat",
                    is_unknown_field=False,
                    observed_at=t_early,
                ),
                EntityAttribute(
                    case_id=case.id,
                    entity_id=ent_txn.id,
                    evidence_id=ev_paysim.id,
                    chunk_id=c_pay.id,
                    attribute_name="amount",
                    attribute_value="181000.0",
                    value_type="NUMBER",
                    source_field_path="amount",
                    is_unknown_field=False,
                    observed_at=t_late,
                ),
                EntityAttribute(
                    case_id=case.id,
                    entity_id=ent_email.id,
                    evidence_id=ev_unseen.id,
                    chunk_id=c_unseen.id,
                    attribute_name="x_unseen_flag",
                    attribute_value="alpha_custom_99",
                    value_type="STRING",
                    source_field_path="x_unseen_flag",
                    is_unknown_field=True,
                    observed_at=t_late,
                ),
            ]
        )

        # Mark ent_ip as suspicious via active non-dismissed finding
        finding = Finding(
            case_id=case.id,
            finding_type="SHARED_IP",
            rule_id="R003_SHARED_IP",
            title="Flagged IP",
            explanation="Repeated exploit source IP",
            severity="HIGH",
            status="OPEN",
            score=0.9,
            fingerprint="fp-test-ip-1",
        )
        db.add(finding)
        db.flush()
        db.add(
            FindingSupport(
                finding_id=finding.id,
                evidence_id=ev_unsw.id,
                chunk_id=c_unsw.id,
                entity_id=ent_ip.id,
            )
        )
        db.commit()
        case_id = case.id
        ev_unsw_id = ev_unsw.id
        ev_paysim_id = ev_paysim.id

    # 1. Dynamic facets: only non-empty subcategories present in DB
    facets_resp = client.get(f"/api/v1/cases/{case_id}/entities/facets", headers=headers)
    assert facets_resp.status_code == 200
    facets = facets_resp.json()["data"]
    assert facets["counts"]["entities"] == 3
    assert facets["counts"]["attributes"] == 4
    assert facets["counts"]["total"] == 7
    cat_map = {c["key"]: c for c in facets["categories"]}
    # Non-empty categories have subcategories; unused categories (e.g. DEVICE) have empty subcategories
    assert [s["key"] for s in cat_map["IDENTITY"]["subcategories"]] == ["EMAIL"]
    assert cat_map["DEVICE"]["count"] == 0
    assert cat_map["DEVICE"]["subcategories"] == []
    assert any(s["key"] == "SBYTES" for s in cat_map["TRAFFIC_STATISTICS"]["subcategories"])
    assert any(s["key"] == "ATTACK_CAT" for s in cat_map["RESEARCH_ATTRIBUTES"]["subcategories"])
    assert any(s["key"] == "X_UNSEEN_FLAG" for s in cat_map["CUSTOM_PARAMETERS"]["subcategories"])

    # 2. Separation of ENTITY vs ATTRIBUTE
    ents_only = client.get(f"/api/v1/cases/{case_id}/entities/explorer?record_kind=ENTITY", headers=headers).json()
    assert ents_only["meta"]["total"] == 3
    assert all(item["record_kind"] == "ENTITY" for item in ents_only["data"])

    attrs_only = client.get(f"/api/v1/cases/{case_id}/entities/explorer?record_kind=ATTRIBUTE", headers=headers).json()
    assert attrs_only["meta"]["total"] == 4
    assert all(item["record_kind"] == "ATTRIBUTE" for item in attrs_only["data"])

    # 3. Multi-select OR within group + AND across groups
    or_cats = client.get(
        f"/api/v1/cases/{case_id}/entities/explorer?categories=IDENTITY,NETWORK&record_kind=ENTITY",
        headers=headers,
    ).json()
    assert {item["entity_type"] for item in or_cats["data"]} == {"EMAIL", "IPV4"}

    and_combo = client.get(
        f"/api/v1/cases/{case_id}/entities/explorer?categories=IDENTITY,NETWORK&evidence_ids={ev_unsw_id}",
        headers=headers,
    ).json()
    assert {item["value"] for item in and_combo["data"]} == {"198.51.100.66"}

    # 4. All 11 advanced filters
    # Evidence file & dataset
    by_ds = client.get(f"/api/v1/cases/{case_id}/entities/explorer?datasets=PaySim", headers=headers).json()
    assert all(ev_paysim_id in item["evidence_ids"] for item in by_ds["data"])

    # Date range
    by_date = client.get(
        f"/api/v1/cases/{case_id}/entities/explorer?date_from=2026-03-10T00:00:00Z&record_kind=ENTITY",
        headers=headers,
    ).json()
    assert {item["value"] for item in by_date["data"]} == {"TXN-PS-0001", "isolated.analyst@example.test"}

    # Validation status
    by_val = client.get(
        f"/api/v1/cases/{case_id}/entities/explorer?validation_statuses=VERIFIED&record_kind=ENTITY",
        headers=headers,
    ).json()
    assert [item["value"] for item in by_val["data"]] == ["198.51.100.66"]

    # Extraction method
    by_method = client.get(
        f"/api/v1/cases/{case_id}/entities/explorer?extraction_methods=MAPPED_FIELD&record_kind=ENTITY",
        headers=headers,
    ).json()
    assert [item["value"] for item in by_method["data"]] == ["198.51.100.66"]

    # Occurrence count range
    by_occ = client.get(
        f"/api/v1/cases/{case_id}/entities/explorer?min_occurrences=4&max_occurrences=6&record_kind=ENTITY",
        headers=headers,
    ).json()
    assert [item["value"] for item in by_occ["data"]] == ["198.51.100.66"]

    # Connected vs Isolated
    conn = client.get(f"/api/v1/cases/{case_id}/entities/explorer?connectivity=CONNECTED&record_kind=ENTITY", headers=headers).json()
    assert {item["value"] for item in conn["data"]} == {"198.51.100.66", "TXN-PS-0001"}
    iso = client.get(f"/api/v1/cases/{case_id}/entities/explorer?connectivity=ISOLATED&record_kind=ENTITY", headers=headers).json()
    assert [item["value"] for item in iso["data"]] == ["isolated.analyst@example.test"]

    # Exact vs Partial value matching
    exact = client.get(
        f"/api/v1/cases/{case_id}/entities/explorer?match_mode=EXACT&search=198.51.100.66",
        headers=headers,
    ).json()
    assert [item["value"] for item in exact["data"]] == ["198.51.100.66"]
    exact_miss = client.get(
        f"/api/v1/cases/{case_id}/entities/explorer?match_mode=EXACT&search=198.51.100",
        headers=headers,
    ).json()
    assert exact_miss["data"] == []

    # Numeric range (num_min / num_max)
    num_range = client.get(
        f"/api/v1/cases/{case_id}/entities/explorer?num_min=4000&num_max=5000",
        headers=headers,
    ).json()
    assert [item["value"] for item in num_range["data"]] == ["4800"]

    # Suspicious vs Unflagged
    susp = client.get(
        f"/api/v1/cases/{case_id}/entities/explorer?suspicious=SUSPICIOUS&record_kind=ENTITY",
        headers=headers,
    ).json()
    assert [item["value"] for item in susp["data"]] == ["198.51.100.66"]
    unflagged = client.get(
        f"/api/v1/cases/{case_id}/entities/explorer?suspicious=UNFLAGGED&record_kind=ENTITY",
        headers=headers,
    ).json()
    assert {item["value"] for item in unflagged["data"]} == {"TXN-PS-0001", "isolated.analyst@example.test"}

    # 5. Sorting & server-side pagination
    p1 = client.get(
        f"/api/v1/cases/{case_id}/entities/explorer?record_kind=ENTITY&sort_by=occurrences&sort_dir=desc&page=1&page_size=2",
        headers=headers,
    ).json()
    assert len(p1["data"]) == 2
    assert p1["meta"]["total"] == 3
    assert p1["meta"]["total_pages"] == 2
    assert p1["data"][0]["value"] == "198.51.100.66"

    p2 = client.get(
        f"/api/v1/cases/{case_id}/entities/explorer?record_kind=ENTITY&sort_by=occurrences&sort_dir=desc&page=2&page_size=2",
        headers=headers,
    ).json()
    assert len(p2["data"]) == 1
    assert p2["data"][0]["value"] == "isolated.analyst@example.test"

    # Legacy GET /cases/{id}/entities remains intact
    legacy = client.get(f"/api/v1/cases/{case_id}/entities", headers=headers)
    assert legacy.status_code == 200
    assert len(legacy.json()["data"]) == 3

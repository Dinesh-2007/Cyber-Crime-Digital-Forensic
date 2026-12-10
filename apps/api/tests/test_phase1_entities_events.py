from __future__ import annotations

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.db import Base
from app.models import CanonicalEntity, Case, EventParticipant, Evidence, EvidenceChunk, InvestigationEvent
from app.services.entity_registry import (
    BUILTIN_ENTITY_TYPES,
    ENTITY_CATEGORIES,
    can_auto_merge_entities,
    create_identity_alias,
    detect_duplicate_values,
    ensure_entity_types_seeded,
    list_entity_types,
    register_custom_entity_type,
    should_create_entity_for_field,
    upsert_canonical_entity,
    upsert_entity_attribute,
    validate_alias_link,
    verify_identity_alias,
)
from app.services.extraction import extract_from_mapped_record
from app.services.normalization import (
    normalize,
    normalize_coordinates,
    normalize_domain,
    normalize_file_hash,
    normalize_hostname,
    normalize_imei,
    normalize_imsi,
    normalize_mac_address,
    normalize_namespaced_id,
    normalize_phone,
    normalize_upi_id,
    parse_timestamp,
)
from app.services.unified_events import (
    build_investigation_event_from_record,
    persist_investigation_event,
)


def _make_db_session():
    engine = create_engine("sqlite://")

    @event.listens_for(engine, "connect")
    def _fk_on(conn, _record):
        cur = conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)()
    return engine, session


def test_expanded_entity_registry_categories_and_custom_type_registration():
    engine, db = _make_db_session()
    try:
        seeded = ensure_entity_types_seeded(db)
        assert len(seeded) == len(BUILTIN_ENTITY_TYPES)
        categories = {item.category for item in seeded.values()}
        assert {
            ENTITY_CATEGORIES["IDENTITY"],
            ENTITY_CATEGORIES["COMMUNICATION"],
            ENTITY_CATEGORIES["DEVICE_NETWORK"],
            ENTITY_CATEGORIES["FINANCIAL"],
            ENTITY_CATEGORIES["LOCATION"],
            ENTITY_CATEGORIES["DIGITAL_ARTIFACTS"],
        }.issubset(categories)

        custom = register_custom_entity_type(
            db,
            "crypto_wallet_addr",
            display_name="Crypto Wallet Address",
            category="Financial",
            description="Blockchain wallet identifier",
            default_canonical_field="CRYPTO_WALLET",
        )
        assert custom.code == "CRYPTO_WALLET_ADDR"
        assert custom.is_builtin is False
        all_types = list_entity_types(db)
        assert any(t.code == "CRYPTO_WALLET_ADDR" for t in all_types)
    finally:
        db.close()
        engine.dispose()


def test_phase1_normalizers_and_non_entity_event_property_filtering():
    assert normalize_phone("+91 98765 10001", default_region="IN") == "+919876510001"
    assert normalize_phone("+1 (415) 555-0199", default_region="IN") == "+14155550199"
    assert normalize_mac_address("aa-bb-cc-dd-ee-01") == "aa:bb:cc:dd:ee:01"
    assert normalize_imei("356938035643809") == "356938035643809"
    assert normalize_imsi("404451234567890") == "404451234567890"
    assert normalize_domain("Portal.Fraud.Example") == "portal.fraud.example"
    assert normalize_hostname("WKSTN-01.CORP.EXAMPLE") == "wkstn-01.corp.example"
    assert normalize_upi_id("Arjun.K@OKBANK") == "arjun.k@okbank"
    assert normalize_file_hash("A" * 64) == "a" * 64
    assert normalize_coordinates("19.0760000, 72.8777000") == "19.076000,72.877700"
    assert normalize_namespaced_id("ACCOUNT_ID", "ACC-101", namespace="BANK") == "bank:ACC-101"
    assert normalize("TRANSACTION_ID", "txn-p1-1001", from_mapped_field=True) == "TXN-P1-1001"

    parsed_ts = parse_timestamp("2026-03-06T12:05:00+05:30")
    assert parsed_ts is not None
    assert parsed_ts.utc_datetime.isoformat() == "2026-03-06T06:35:00+00:00"
    assert parse_timestamp("not-a-timestamp") is None

    # Amounts, timestamps, durations, statuses, message content stay event properties, NOT graph nodes
    for prop in ["AMOUNT", "TIMESTAMP", "START_TIMESTAMP", "END_TIMESTAMP", "DURATION", "STATUS", "MESSAGE_CONTENT"]:
        assert should_create_entity_for_field(prop) is False


def test_no_unsafe_auto_merge_and_verified_identity_aliases():
    # Strictly forbid merging on shared name, IP, device, or approximate location
    assert can_auto_merge_entities("PERSON", "SHARED_NAME", same_canonical_value=True) is False
    assert can_auto_merge_entities("PERSON", "SHARED_IP", same_canonical_value=False) is False
    assert can_auto_merge_entities("ACCOUNT_ID", "SHARED_DEVICE", same_canonical_value=False) is False
    assert can_auto_merge_entities("USER_ID", "APPROXIMATE_LOCATION", same_canonical_value=False) is False

    ok_bad, msg_bad = validate_alias_link("PERSON", "PERSON", "SHARED_IP")
    assert ok_bad is False
    assert "weak signal" in (msg_bad or "").lower()

    engine, db = _make_db_session()
    try:
        ensure_entity_types_seeded(db)
        case = Case(case_number="CT-P1-ALIAS", title="Alias Safety", incident_type="Test")
        db.add(case)
        db.flush()

        p1 = upsert_canonical_entity(db, case_id=case.id, entity_type="ACCOUNT_ID", canonical_value="ACC-101")
        p2 = upsert_canonical_entity(db, case_id=case.id, entity_type="ACCOUNT_ID", canonical_value="ACC-202")
        assert p1.id != p2.id

        with pytest.raises(ValueError):
            create_identity_alias(
                db,
                case_id=case.id,
                primary_entity_id=p1.id,
                alias_entity_id=p2.id,
                alias_type="ACCOUNT_ID",
                alias_value="ACC-202",
                link_basis="SHARED_DEVICE",
                explanation="Should fail",
            )

        alias = create_identity_alias(
            db,
            case_id=case.id,
            primary_entity_id=p1.id,
            alias_type="EMAIL",
            alias_value="rahul.sharma.one@example.test",
            link_basis="CONFIRMED_KYC_RECORD",
            explanation="Verified in KYC export row 1",
            verification_status="UNVERIFIED",
            confidence=0.92,
        )
        assert alias.verification_status == "UNVERIFIED"
        verified = verify_identity_alias(
            db,
            case_id=case.id,
            alias_id=alias.id,
            verification_status="VERIFIED",
            verified_by="investigator@cybertrace.ai",
        )
        assert verified.verification_status == "VERIFIED"
        assert verified.verified_at is not None

        # Duplicate detection helper flags duplicate rows without merging PERSON records
        dups = detect_duplicate_values(
            [
                {"id": "ACC-101", "person": "Rahul Sharma"},
                {"id": "ACC-101", "person": "Rahul Sharma"},
                {"id": "ACC-202", "person": "Rahul Sharma"},
            ]
        )
        assert len(dups) == 1
        assert dups[0]["record_indices"] == [0, 1]
    finally:
        db.close()
        engine.dispose()


def test_unified_investigation_event_who_when_where_what_how_and_idempotency():
    engine, db = _make_db_session()
    try:
        ensure_entity_types_seeded(db)
        case = Case(case_number="CT-P1-EVT", title="Unified Event Test", incident_type="CDR")
        db.add(case)
        db.flush()
        ev = Evidence(
            case_id=case.id,
            original_filename="cdr.csv",
            storage_key="cdr.csv",
            file_extension=".csv",
            sha256="a" * 64,
            byte_size=128,
            status="PROCESSED",
        )
        db.add(ev)
        db.flush()
        chunk = EvidenceChunk(evidence_id=ev.id, sequence_number=1, text="row 1", row_number=2)
        db.add(chunk)
        db.flush()

        record = {
            "call_start": "2026-02-01T10:00:00+05:30",
            "call_end": "2026-02-01T10:04:12+05:30",
            "calling_number": "+91 98765 10001",
            "called_number": "+91 98765 20002",
            "cell_tower_id": "TOWER-MUM-401",
            "tower_lat": "19.0760",
            "tower_lon": "72.8777",
            "platform": "VOLTE",
            "call_status": "ANSWERED",
            "amount": "0",
            "custom_switch_id": "SW-MUM-9",
            "ambiguous_col": "AMB-VAL",
        }
        mappings = [
            {"source_field": "call_start", "canonical_field": "START_TIMESTAMP", "status": "APPROVED"},
            {"source_field": "call_end", "canonical_field": "END_TIMESTAMP", "status": "APPROVED"},
            {"source_field": "calling_number", "canonical_field": "CALLER", "status": "APPROVED"},
            {"source_field": "called_number", "canonical_field": "RECEIVER", "status": "APPROVED"},
            {"source_field": "cell_tower_id", "canonical_field": "CELL_TOWER_ID", "status": "APPROVED"},
            {"source_field": "tower_lat", "canonical_field": "LATITUDE", "status": "APPROVED"},
            {"source_field": "tower_lon", "canonical_field": "LONGITUDE", "status": "APPROVED"},
            {"source_field": "platform", "canonical_field": "CHANNEL", "status": "APPROVED"},
            {"source_field": "call_status", "canonical_field": "STATUS", "status": "APPROVED"},
            {"source_field": "amount", "canonical_field": "AMOUNT", "status": "APPROVED"},
            {"source_field": "custom_switch_id", "canonical_field": None, "status": "UNMAPPED"},
            {
                "source_field": "ambiguous_col",
                "canonical_field": None,
                "suggested_canonical_field": "ACCOUNT_ID",
                "status": "PENDING_REVIEW",
                "is_ambiguous": True,
            },
        ]
        extracted = extract_from_mapped_record(record, mappings, chunk_text="cdr row", include_text_extraction=False)
        # Unconfirmed ambiguous column + unmapped custom column are preserved in unknown_attributes, not entities
        assert extracted.unknown_attributes["custom_switch_id"] == "SW-MUM-9"
        assert extracted.unknown_attributes["ambiguous_col"] == "AMB-VAL"
        # AMOUNT and STATUS are event properties, not entities
        assert not any(e.entity_type in {"AMOUNT", "STATUS"} for e in extracted.entities)

        entity_lookup: dict[tuple[str, str], str] = {}
        for cand in extracted.entities:
            ent = upsert_canonical_entity(db, case_id=case.id, entity_type=cand.entity_type, canonical_value=cand.canonical_value)
            entity_lookup[(cand.entity_type, cand.canonical_value)] = ent.id
            upsert_entity_attribute(
                db,
                case_id=case.id,
                entity_id=ent.id,
                attribute_name="custom_switch_id",
                attribute_value="SW-MUM-9",
                evidence_id=ev.id,
                chunk_id=chunk.id,
                is_unknown_field=True,
            )

        spec = build_investigation_event_from_record(
            record,
            mappings,
            evidence_id=ev.id,
            evidence_filename="cdr.csv",
            chunk_id=chunk.id,
            source_reference="row 2",
            chunk_text="cdr row",
            extraction_result=extracted,
            entity_id_lookup=entity_lookup,
            classification="DERIVED",
        )
        assert spec.actor is not None and spec.actor.canonical_value == "+919876510001"
        assert spec.target is not None and spec.target.canonical_value == "+919876520002"
        assert spec.duration_seconds == 252.0
        assert spec.latitude == pytest.approx(19.076)
        assert spec.longitude == pytest.approx(72.8777)
        assert spec.communication_channel == "volte"
        assert spec.status == "ANSWERED"
        assert spec.classification == "DERIVED"
        assert spec.verification_status == "AMBIGUOUS"

        # Persist twice with identical fingerprint -> idempotent (1 event, no duplicate participants)
        e1 = persist_investigation_event(db, case_id=case.id, evidence_id=ev.id, chunk_id=chunk.id, spec=spec, entity_id_lookup=entity_lookup)
        e2 = persist_investigation_event(db, case_id=case.id, evidence_id=ev.id, chunk_id=chunk.id, spec=spec, entity_id_lookup=entity_lookup)
        assert e1.id == e2.id
        assert db.query(InvestigationEvent).filter_by(case_id=case.id).count() == 1
        assert db.query(EventParticipant).filter_by(event_id=e1.id).count() == len(spec.participants)

        # Missing timestamp produces null start_timestamp and UNKNOWN precision (never fabricated)
        null_ts_spec = build_investigation_event_from_record(
            {"calling_number": "+91 98765 10001"},
            [{"source_field": "calling_number", "canonical_field": "CALLER", "status": "APPROVED"}],
            evidence_id=ev.id,
            evidence_filename="cdr.csv",
            chunk_id=chunk.id,
            classification="INFERRED",
        )
        assert null_ts_spec.start_timestamp is None
        assert null_ts_spec.timestamp_precision == "UNKNOWN"
        assert null_ts_spec.classification == "INFERRED"
        assert db.query(CanonicalEntity).filter_by(case_id=case.id).count() >= 2
    finally:
        db.close()
        engine.dispose()

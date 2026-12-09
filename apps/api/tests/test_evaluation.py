import json
from datetime import datetime, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db import Base
from app.models import (
    CanonicalEntity,
    Case,
    EntityOccurrence,
    Event,
    Evidence,
    EvidenceChunk,
    Relationship,
    Report,
    ReportFinding,
)
from app.services import evaluation


def test_evaluation_computes_entity_metrics_and_null_empty_denominators(tmp_path, monkeypatch):
    dataset = tmp_path / "CT-2026-EVAL"
    dataset.mkdir()
    payloads = {
        "entities": {
            "dataset_version": "test-v1",
            "items": [
                {"entity_type": "EMAIL", "canonical_value": "a@example.test"},
                {"entity_type": "IPV4", "canonical_value": "192.0.2.1"},
                {"entity_type": "URL", "canonical_value": "https://missing.example/"},
            ],
        },
        "relationships": {"dataset_version": "test-v1", "items": []},
        "events": {"dataset_version": "test-v1", "items": []},
        "retrieval_queries": {"dataset_version": "test-v1", "items": []},
    }
    for name, payload in payloads.items():
        (dataset / f"{name}.json").write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setattr(evaluation, "GROUND_TRUTH_ROOT", tmp_path)

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    case = Case(case_number="CT-2026-EVAL", title="Evaluation", incident_type="Test")
    session.add(case)
    session.flush()
    session.add_all(
        [
            CanonicalEntity(
                case_id=case.id, entity_type="EMAIL", canonical_value="a@example.test", display_value="a@example.test"
            ),
            CanonicalEntity(case_id=case.id, entity_type="IPV4", canonical_value="192.0.2.1", display_value="192.0.2.1"),
        ]
    )
    session.commit()

    result = evaluation.run_evaluation(session, case.id, case.case_number)
    assert result.entity_precision == 1
    assert round(result.entity_recall, 3) == 0.667
    assert round(result.entity_f1, 3) == 0.8
    assert result.relationship_accuracy is None
    assert result.timeline_ordering_accuracy is None
    assert result.evidence_retrieval_pct is None
    assert result.report_traceability_pct is None
    assert result.details["entities"]["true_positives"] == 2
    assert result.details["entities"]["false_negatives"] == 1
    session.close()
    engine.dispose()


def test_evaluation_computes_all_six_metrics_accurately(tmp_path, monkeypatch):
    dataset = tmp_path / "CT-2026-FULL"
    dataset.mkdir()
    payloads = {
        "entities": {
            "dataset_version": "full-v1",
            "items": [
                {"entity_type": "EMAIL", "canonical_value": "a@example.test"},
                {"entity_type": "IPV4", "canonical_value": "192.0.2.1"},
            ],
        },
        "relationships": {
            "dataset_version": "full-v1",
            "items": [
                {
                    "source_type": "EMAIL",
                    "source_value": "a@example.test",
                    "target_type": "IPV4",
                    "target_value": "192.0.2.1",
                    "relationship_type": "CO_OCCURS_IN_RECORD",
                }
            ],
        },
        "events": {
            "dataset_version": "full-v1",
            "items": [
                {"evidence_filename": "first.txt", "source_reference": "line 1"},
                {"evidence_filename": "second.txt", "source_reference": "line 1"},
            ],
        },
        "retrieval_queries": {
            "dataset_version": "full-v1",
            "items": [
                {"query": "a@example.test", "relevant_evidence_filenames": ["first.txt"]},
            ],
        },
    }
    for name, payload in payloads.items():
        (dataset / f"{name}.json").write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setattr(evaluation, "GROUND_TRUTH_ROOT", tmp_path)

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    case = Case(case_number="CT-2026-FULL", title="Full Evaluation", incident_type="Test")
    session.add(case)
    session.flush()

    ev1 = Evidence(
        case_id=case.id,
        original_filename="first.txt",
        storage_key="k1",
        file_extension=".txt",
        sha256="a" * 64,
        byte_size=50,
        status="PROCESSED",
        processing_ms=10,
    )
    ev2 = Evidence(
        case_id=case.id,
        original_filename="second.txt",
        storage_key="k2",
        file_extension=".txt",
        sha256="b" * 64,
        byte_size=50,
        status="PROCESSED",
        processing_ms=20,
    )
    session.add_all([ev1, ev2])
    session.flush()

    chunk1 = EvidenceChunk(evidence_id=ev1.id, sequence_number=1, text="a@example.test from 192.0.2.1", line_start=1, line_end=1)
    chunk2 = EvidenceChunk(evidence_id=ev2.id, sequence_number=1, text="later event", line_start=1, line_end=1)
    session.add_all([chunk1, chunk2])
    session.flush()

    e1 = CanonicalEntity(case_id=case.id, entity_type="EMAIL", canonical_value="a@example.test", display_value="a@example.test")
    e2 = CanonicalEntity(case_id=case.id, entity_type="IPV4", canonical_value="192.0.2.1", display_value="192.0.2.1")
    session.add_all([e1, e2])
    session.flush()

    session.add_all(
        [
            EntityOccurrence(
                case_id=case.id,
                evidence_id=ev1.id,
                chunk_id=chunk1.id,
                entity_id=e1.id,
                raw_value="a@example.test",
                normalized_value="a@example.test",
            ),
            EntityOccurrence(
                case_id=case.id,
                evidence_id=ev1.id,
                chunk_id=chunk1.id,
                entity_id=e2.id,
                raw_value="192.0.2.1",
                normalized_value="192.0.2.1",
            ),
            Relationship(
                case_id=case.id,
                source_entity_id=e1.id,
                target_entity_id=e2.id,
                relationship_type="CO_OCCURS_IN_RECORD",
                link_type="EXACT",
            ),
            Event(
                case_id=case.id,
                evidence_id=ev1.id,
                chunk_id=chunk1.id,
                title="First",
                event_time=datetime(2025, 3, 18, 9, 0, tzinfo=timezone.utc),
                source_reference="line 1",
            ),
            Event(
                case_id=case.id,
                evidence_id=ev2.id,
                chunk_id=chunk2.id,
                title="Second",
                event_time=datetime(2025, 3, 18, 10, 0, tzinfo=timezone.utc),
                source_reference="line 1",
            ),
        ]
    )
    report = Report(case_id=case.id, version=1, title="R1", summary="summary", payload={})
    session.add(report)
    session.flush()
    session.add_all(
        [
            ReportFinding(report_id=report.id, statement="Finding 1", evidence_reference_count=2),
            ReportFinding(report_id=report.id, statement="Finding 2", evidence_reference_count=0),
        ]
    )
    session.commit()

    result = evaluation.run_evaluation(session, case.id, case.case_number)
    assert result.ground_truth_version == "full-v1"
    assert result.entity_precision == 1.0
    assert result.entity_recall == 1.0
    assert result.entity_f1 == 1.0
    assert result.relationship_accuracy == 1.0
    assert result.timeline_ordering_accuracy == 1.0
    assert result.avg_processing_ms == 15.0
    assert result.evidence_retrieval_pct == 100.0
    assert result.report_traceability_pct == 50.0
    session.close()
    engine.dispose()

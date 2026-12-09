import json

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db import Base
from app.models import CanonicalEntity, Case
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

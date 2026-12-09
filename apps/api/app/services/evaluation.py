from __future__ import annotations

import json
from datetime import datetime, timezone
from itertools import combinations

from sqlalchemy.orm import Session

from app.config import GROUND_TRUTH_ROOT
from app.models import (
    CanonicalEntity,
    EntityOccurrence,
    EvaluationRun,
    Event,
    Evidence,
    Relationship,
    Report,
    ReportFinding,
)


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _pct(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator * 100, 2) if denominator else None


def _load_ground_truth(case_number: str) -> tuple[dict, str]:
    directory = GROUND_TRUTH_ROOT / case_number
    if not directory.is_dir():
        raise FileNotFoundError(f"No ground-truth dataset is configured for {case_number}.")
    loaded: dict[str, dict] = {}
    for name in ("entities", "relationships", "events", "retrieval_queries"):
        path = directory / f"{name}.json"
        if path.exists():
            loaded[name] = json.loads(path.read_text(encoding="utf-8"))
        else:
            loaded[name] = {"items": []}
    versions = [item.get("dataset_version") for item in loaded.values() if item.get("dataset_version")]
    return loaded, str(versions[0] if versions else "v1")


def run_evaluation(db: Session, case_id: str, case_number: str) -> EvaluationRun:
    ground_truth, version = _load_ground_truth(case_number)
    gt_entities = {
        (str(item.get("entity_type", "")).upper(), str(item.get("canonical_value", "")))
        for item in ground_truth["entities"].get("items", [])
    }
    predicted_entities = {
        (item.entity_type, item.canonical_value)
        for item in db.query(CanonicalEntity).filter(CanonicalEntity.case_id == case_id).all()
    }
    entity_tp = len(gt_entities & predicted_entities)
    entity_fp = len(predicted_entities - gt_entities)
    entity_fn = len(gt_entities - predicted_entities)
    entity_precision = entity_tp / (entity_tp + entity_fp) if entity_tp + entity_fp else None
    entity_recall = entity_tp / (entity_tp + entity_fn) if entity_tp + entity_fn else None
    entity_f1 = (
        2 * entity_precision * entity_recall / (entity_precision + entity_recall)
        if entity_precision is not None and entity_recall is not None and entity_precision + entity_recall
        else (0.0 if entity_precision is not None and entity_recall is not None else None)
    )

    predicted_relations: set[tuple[str, str, str, str, str]] = set()
    for relation in db.query(Relationship).filter(Relationship.case_id == case_id).all():
        source = db.get(CanonicalEntity, relation.source_entity_id)
        target = db.get(CanonicalEntity, relation.target_entity_id)
        if source and target:
            left = (source.entity_type, source.canonical_value)
            right = (target.entity_type, target.canonical_value)
            if left > right:
                left, right = right, left
            predicted_relations.add((left[0], left[1], relation.relationship_type, right[0], right[1]))
    gt_relations: set[tuple[str, str, str, str, str]] = set()
    for item in ground_truth["relationships"].get("items", []):
        left = (str(item.get("source_type", "")).upper(), str(item.get("source_value", "")))
        right = (str(item.get("target_type", "")).upper(), str(item.get("target_value", "")))
        if left > right:
            left, right = right, left
        gt_relations.add((left[0], left[1], str(item.get("relationship_type", "CO_OCCURS_IN_RECORD")), right[0], right[1]))
    relation_tp = len(gt_relations & predicted_relations)
    relationship_accuracy = relation_tp / len(gt_relations) if gt_relations else None
    relation_precision = relation_tp / len(predicted_relations) if predicted_relations else None

    expected_events = ground_truth["events"].get("items", [])
    stored_events = (
        db.query(Event, Evidence).join(Evidence, Event.evidence_id == Evidence.id).filter(Event.case_id == case_id).all()
    )
    predicted_event_index: dict[tuple[str, str], list[Event]] = {}
    for event, evidence in stored_events:
        predicted_event_index.setdefault((evidence.original_filename, event.source_reference), []).append(event)
    ordered_expected: list[tuple[int, object]] = []
    unmatched_events: list[str] = []
    for index, expected in enumerate(expected_events):
        key = (str(expected.get("evidence_filename", "")), str(expected.get("source_reference", "")))
        matches = predicted_event_index.get(key, [])
        if not matches:
            # If a dataset gives only a filename, use its earliest supported event.
            matches = [event for (filename, _), events in predicted_event_index.items() if filename == key[0] for event in events]
        if matches:
            ordered_expected.append((index, min(matches, key=lambda event: _utc(event.event_time))))
        else:
            unmatched_events.append(key[0])
    correct_pairs = comparable_pairs = 0
    for (left_index, left_event), (right_index, right_event) in combinations(ordered_expected, 2):
        left_time = _utc(left_event.event_time)
        right_time = _utc(right_event.event_time)
        if left_time == right_time:
            continue
        comparable_pairs += 1
        expected_left_before = left_index < right_index
        observed_left_before = left_time < right_time
        correct_pairs += int(expected_left_before == observed_left_before)
    timeline_accuracy = correct_pairs / comparable_pairs if comparable_pairs else None

    processing_values = [
        item.processing_ms
        for item in db.query(Evidence)
        .filter(Evidence.case_id == case_id, Evidence.processing_ms.is_not(None), Evidence.status.in_(["PROCESSED", "PARTIAL"]))
        .all()
    ]
    avg_processing = round(sum(processing_values) / len(processing_values), 2) if processing_values else None

    relevant_total = retrieved_total = 0
    # Use persisted occurrences/chunks through explicit queries; ground truth is consulted only in this function.
    from app.models import EvidenceChunk

    chunk_rows = (
        db.query(EvidenceChunk, Evidence)
        .join(Evidence, EvidenceChunk.evidence_id == Evidence.id)
        .filter(Evidence.case_id == case_id)
        .all()
    )
    occurrences_by_evidence: dict[str, list[EntityOccurrence]] = {}
    for occurrence in db.query(EntityOccurrence).filter(EntityOccurrence.case_id == case_id).all():
        occurrences_by_evidence.setdefault(occurrence.evidence_id, []).append(occurrence)
    for query in ground_truth["retrieval_queries"].get("items", []):
        text = str(query.get("query", "")).lower().strip()
        relevant_names = set(query.get("relevant_evidence_filenames", []))
        relevant_total += len(relevant_names)
        matches: set[str] = set()
        for chunk, evidence in chunk_rows:
            searchable = chunk.text.lower()
            if text and text in searchable:
                matches.add(evidence.original_filename)
                continue
            if text:
                for occurrence in occurrences_by_evidence.get(evidence.id, []):
                    entity = db.get(CanonicalEntity, occurrence.entity_id)
                    if entity and text in entity.canonical_value.lower():
                        matches.add(evidence.original_filename)
                        break
        retrieved_total += len(matches & relevant_names)
    retrieval_pct = _pct(retrieved_total, relevant_total)

    latest_report = db.query(Report).filter(Report.case_id == case_id).order_by(Report.version.desc()).first()
    traceability = None
    traceable_findings = total_report_findings = 0
    if latest_report:
        report_findings = db.query(ReportFinding).filter(ReportFinding.report_id == latest_report.id).all()
        total_report_findings = len(report_findings)
        traceable_findings = sum(1 for item in report_findings if item.evidence_reference_count > 0)
        traceability = _pct(traceable_findings, total_report_findings)

    details = {
        "entities": {
            "true_positives": entity_tp,
            "false_positives": entity_fp,
            "false_negatives": entity_fn,
            "precision_denominator": entity_tp + entity_fp,
            "recall_denominator": entity_tp + entity_fn,
        },
        "relationships": {
            "correct_expected": relation_tp,
            "expected_denominator": len(gt_relations),
            "predicted_count": len(predicted_relations),
            "precision": relation_precision,
        },
        "timeline": {
            "correct_pairs": correct_pairs,
            "comparable_pairs": comparable_pairs,
            "unmatched_ground_truth_events": unmatched_events,
        },
        "processing": {"total_processing_ms": sum(processing_values), "processed_files": len(processing_values)},
        "retrieval": {"relevant_retrieved": retrieved_total, "relevant_total": relevant_total},
        "report_traceability": {"traceable_findings": traceable_findings, "report_findings": total_report_findings},
        "methodology": {
            "relationship": "correct predicted expected edges / expected ground-truth edges",
            "timeline": "correctly ordered comparable ground-truth event pairs / all comparable pairs; ties ignored",
            "retrieval": "relevant evidence files returned by literal chunk/entity search / all relevant evidence files",
            "traceability": "report findings with at least one valid persisted evidence reference / report findings",
        },
    }
    result = EvaluationRun(
        case_id=case_id,
        ground_truth_version=version,
        entity_precision=entity_precision,
        entity_recall=entity_recall,
        entity_f1=entity_f1,
        relationship_accuracy=relationship_accuracy,
        timeline_ordering_accuracy=timeline_accuracy,
        avg_processing_ms=avg_processing,
        evidence_retrieval_pct=retrieval_pct,
        report_traceability_pct=traceability,
        details=details,
    )
    db.add(result)
    db.commit()
    db.refresh(result)
    return result

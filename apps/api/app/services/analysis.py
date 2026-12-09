from collections import defaultdict
from itertools import combinations

from sqlalchemy.orm import Session

from app.models import (
    CanonicalEntity,
    EntityOccurrence,
    Evidence,
    EvidenceChunk,
    Finding,
    FindingSupport,
    Relationship,
    RelationshipSupport,
    ReportFinding,
)


def _source_label(chunk: EvidenceChunk, evidence: Evidence) -> str:
    if chunk.page_number:
        return f"page {chunk.page_number}"
    if chunk.row_number:
        return f"row {chunk.row_number}"
    if chunk.line_start:
        return f"line {chunk.line_start}"
    return evidence.original_filename


def rebuild_case_analysis(db: Session, case_id: str) -> None:
    # Derived analysis is rebuilt from persisted occurrences/chunks after each completed file.
    prior_findings = db.query(Finding).filter(Finding.case_id == case_id).all()
    prior_states = {item.fingerprint: (item.status, item.created_at) for item in prior_findings}
    if prior_findings:
        ids = [item.id for item in prior_findings]
        db.query(ReportFinding).filter(ReportFinding.finding_id.in_(ids)).update(
            {ReportFinding.finding_id: None}, synchronize_session=False
        )
        db.query(FindingSupport).filter(FindingSupport.finding_id.in_(ids)).delete(synchronize_session=False)
        db.query(Finding).filter(Finding.id.in_(ids)).delete(synchronize_session=False)

    relationships = db.query(Relationship).filter(Relationship.case_id == case_id).all()
    if relationships:
        relation_ids = [item.id for item in relationships]
        db.query(RelationshipSupport).filter(RelationshipSupport.relationship_id.in_(relation_ids)).delete(
            synchronize_session=False
        )
        db.query(Relationship).filter(Relationship.id.in_(relation_ids)).delete(synchronize_session=False)
    db.flush()

    chunks = (
        db.query(EvidenceChunk, Evidence)
        .join(Evidence, EvidenceChunk.evidence_id == Evidence.id)
        .filter(Evidence.case_id == case_id)
        .order_by(Evidence.uploaded_at, EvidenceChunk.sequence_number)
        .all()
    )
    chunk_occurrences: dict[str, list[EntityOccurrence]] = defaultdict(list)
    all_occurrences: list[EntityOccurrence] = []
    for occurrence in db.query(EntityOccurrence).filter(EntityOccurrence.case_id == case_id).all():
        chunk_occurrences[occurrence.chunk_id].append(occurrence)
        all_occurrences.append(occurrence)

    # An exact edge exists only for identifiers co-located in a source chunk.
    relationships_by_key: dict[tuple[str, str], Relationship] = {}
    for chunk, evidence in chunks:
        occurrences = chunk_occurrences.get(chunk.id, [])
        by_entity = {item.entity_id: item for item in occurrences}
        for left_id, right_id in combinations(sorted(by_entity), 2):
            left = db.get(CanonicalEntity, left_id)
            right = db.get(CanonicalEntity, right_id)
            if not left or not right:
                continue
            relationship = relationships_by_key.get((left_id, right_id))
            if relationship is None:
                relationship = Relationship(
                    case_id=case_id,
                    source_entity_id=left_id,
                    target_entity_id=right_id,
                    relationship_type="CO_OCCURS_IN_RECORD",
                    link_type="EXACT",
                    confidence=None,
                    rule_id="R_EXACT_RECORD_CO_OCCURRENCE",
                    explanation=f"Both identifiers occur in a source record ({evidence.original_filename}, {_source_label(chunk, evidence)}).",
                )
                db.add(relationship)
                db.flush()
                relationships_by_key[(left_id, right_id)] = relationship
            db.add(
                RelationshipSupport(
                    relationship_id=relationship.id,
                    evidence_id=evidence.id,
                    chunk_id=chunk.id,
                    occurrence_id=by_entity[left_id].id,
                    reason=f"The source record contains {left.display_value} and {right.display_value}.",
                )
            )
    db.flush()

    entities_by_id = {item.id: item for item in db.query(CanonicalEntity).filter(CanonicalEntity.case_id == case_id).all()}

    def add_finding(
        rule_id: str,
        fingerprint: str,
        title: str,
        explanation: str,
        severity: str,
        supports: list[tuple[EntityOccurrence | None, str]],
    ) -> None:
        previous_status, previous_created_at = prior_states.get(fingerprint, ("NEW", None))
        finding = (
            Finding(
                case_id=case_id,
                finding_type=rule_id,
                rule_id=rule_id,
                fingerprint=fingerprint,
                title=title,
                explanation=explanation,
                severity=severity,
                status=previous_status,
                created_at=previous_created_at,
            )
            if previous_created_at
            else Finding(
                case_id=case_id,
                finding_type=rule_id,
                rule_id=rule_id,
                fingerprint=fingerprint,
                title=title,
                explanation=explanation,
                severity=severity,
                status=previous_status,
            )
        )
        db.add(finding)
        db.flush()
        seen: set[tuple[str, str | None]] = set()
        for occurrence, reason in supports:
            if not occurrence:
                continue
            key = (occurrence.evidence_id, occurrence.chunk_id)
            if key in seen:
                continue
            seen.add(key)
            db.add(
                FindingSupport(
                    finding_id=finding.id,
                    evidence_id=occurrence.evidence_id,
                    chunk_id=occurrence.chunk_id,
                    entity_id=occurrence.entity_id,
                    reason=reason,
                )
            )

    occurrences_by_entity: dict[str, list[EntityOccurrence]] = defaultdict(list)
    occurrences_by_chunk: dict[str, list[EntityOccurrence]] = defaultdict(list)
    for occurrence in all_occurrences:
        occurrences_by_entity[occurrence.entity_id].append(occurrence)
        occurrences_by_chunk[occurrence.chunk_id].append(occurrence)

    for entity_id, occurrences in occurrences_by_entity.items():
        entity = entities_by_id.get(entity_id)
        if not entity:
            continue
        source_ids = {item.evidence_id for item in occurrences}
        if len(source_ids) < 2:
            continue
        if entity.entity_type in {"EMAIL", "PHONE"}:
            add_finding(
                "R001_REUSED_CONTACT",
                f"R001:{entity_id}",
                "Contact identifier appears across evidence",
                f"The {entity.entity_type.lower()} {entity.display_value} appears in {len(source_ids)} distinct evidence files. This repeated appearance is a lead for review.",
                "MEDIUM",
                [(item, "Occurrence of the repeated contact identifier.") for item in occurrences],
            )
        elif entity.entity_type == "URL":
            add_finding(
                "R002_REUSED_URL",
                f"R002:{entity_id}",
                "URL appears across evidence sources",
                f"The URL {entity.display_value} appears in {len(source_ids)} distinct evidence files.",
                "HIGH",
                [(item, "Occurrence of the repeated URL.") for item in occurrences],
            )
        elif entity.entity_type == "TRANSACTION_ID":
            add_finding(
                "R006_TRANSACTION_REFERENCE_CROSS_SOURCE",
                f"R006:{entity_id}",
                "Transaction ID referenced across sources",
                f"Transaction ID {entity.display_value} appears in {len(source_ids)} distinct evidence files.",
                "HIGH",
                [(item, "Occurrence of the transaction identifier.") for item in occurrences],
            )

    # A shared IP is highlighted only when the same source record names another entity.
    for entity_id, occurrences in occurrences_by_entity.items():
        entity = entities_by_id.get(entity_id)
        if not entity or entity.entity_type not in {"IPV4", "IPV6"}:
            continue
        related: list[EntityOccurrence] = []
        for occurrence in occurrences:
            if any(item.entity_id != entity_id for item in occurrences_by_chunk[occurrence.chunk_id]):
                related.append(occurrence)
        if related:
            add_finding(
                "R003_SHARED_IP",
                f"R003:{entity_id}",
                "IP address co-occurs with case identifiers",
                f"The IP address {entity.display_value} occurs in source records that also contain other extracted identifiers. Review the cited records to assess the context.",
                "MEDIUM",
                [(item, "IP and another entity co-occur in this source record.") for item in related],
            )

    failed_login_chunks = [
        (chunk, evidence)
        for chunk, evidence in chunks
        if any(
            term in chunk.text.lower()
            for term in ("failed login", "login failed", "authentication failure", "incorrect password")
        )
    ]
    if len(failed_login_chunks) >= 3:
        previous_status, previous_created_at = prior_states.get("R005:case", ("NEW", None))
        finding = Finding(
            case_id=case_id,
            finding_type="R005_REPEATED_FAILED_LOGIN",
            rule_id="R005_REPEATED_FAILED_LOGIN",
            fingerprint="R005:case",
            title="Repeated failed-login indicators",
            explanation=f"{len(failed_login_chunks)} source records contain explicit failed-login wording. This rule does not determine who initiated the attempts.",
            severity="HIGH",
            status=previous_status,
            created_at=previous_created_at or None,
        )
        db.add(finding)
        db.flush()
        seen_r005: set[tuple[str, str, str | None]] = set()
        for chunk, evidence in failed_login_chunks:
            associated = occurrences_by_chunk.get(chunk.id, [])
            if associated:
                for occurrence in associated:
                    key = (evidence.id, chunk.id, occurrence.entity_id)
                    if key in seen_r005:
                        continue
                    seen_r005.add(key)
                    db.add(
                        FindingSupport(
                            finding_id=finding.id,
                            evidence_id=evidence.id,
                            chunk_id=chunk.id,
                            entity_id=occurrence.entity_id,
                            reason="Source text contains an explicit failed-login indicator.",
                        )
                    )
            else:
                key = (evidence.id, chunk.id, None)
                if key not in seen_r005:
                    seen_r005.add(key)
                    db.add(
                        FindingSupport(
                            finding_id=finding.id,
                            evidence_id=evidence.id,
                            chunk_id=chunk.id,
                            reason="Source text contains an explicit failed-login indicator.",
                        )
                    )

    db.flush()

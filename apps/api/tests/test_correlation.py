from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db import Base
from app.models import CanonicalEntity, Case, EntityOccurrence, Evidence, EvidenceChunk, Relationship, RelationshipSupport
from app.services.analysis import rebuild_case_analysis


def test_exact_edges_only_connect_entities_in_the_same_source_record():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    case = Case(case_number="CT-2026-TEST", title="Test", incident_type="Test")
    session.add(case)
    session.flush()
    evidence = Evidence(
        case_id=case.id,
        original_filename="source.csv",
        storage_key="x",
        file_extension=".csv",
        sha256="0" * 64,
        byte_size=10,
        status="PROCESSED",
    )
    session.add(evidence)
    session.flush()
    email = CanonicalEntity(
        case_id=case.id, entity_type="EMAIL", canonical_value="a@example.test", display_value="a@example.test"
    )
    txn = CanonicalEntity(case_id=case.id, entity_type="TRANSACTION_ID", canonical_value="TXN1001", display_value="TXN1001")
    unrelated = CanonicalEntity(case_id=case.id, entity_type="IPV4", canonical_value="192.0.2.1", display_value="192.0.2.1")
    session.add_all([email, txn, unrelated])
    session.flush()
    row_one = EvidenceChunk(evidence_id=evidence.id, sequence_number=1, text="a@example.test TXN1001", row_number=2)
    row_two = EvidenceChunk(evidence_id=evidence.id, sequence_number=2, text="192.0.2.1", row_number=3)
    session.add_all([row_one, row_two])
    session.flush()
    session.add_all(
        [
            EntityOccurrence(
                case_id=case.id,
                evidence_id=evidence.id,
                chunk_id=row_one.id,
                entity_id=email.id,
                raw_value="a@example.test",
                normalized_value="a@example.test",
            ),
            EntityOccurrence(
                case_id=case.id,
                evidence_id=evidence.id,
                chunk_id=row_one.id,
                entity_id=txn.id,
                raw_value="TXN1001",
                normalized_value="TXN1001",
            ),
            EntityOccurrence(
                case_id=case.id,
                evidence_id=evidence.id,
                chunk_id=row_two.id,
                entity_id=unrelated.id,
                raw_value="192.0.2.1",
                normalized_value="192.0.2.1",
            ),
        ]
    )
    session.flush()
    rebuild_case_analysis(session, case.id)
    relations = session.query(Relationship).filter(Relationship.case_id == case.id).all()
    assert len(relations) == 1
    assert {relations[0].source_entity_id, relations[0].target_entity_id} == {email.id, txn.id}
    assert session.query(RelationshipSupport).filter(RelationshipSupport.relationship_id == relations[0].id).count() == 1
    session.close()
    engine.dispose()


def test_repeated_co_occurrence_uses_one_edge_with_multiple_support_chunks():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    case = Case(case_number="CT-2026-TEST2", title="Test", incident_type="Test")
    session.add(case)
    session.flush()
    evidence = Evidence(
        case_id=case.id,
        original_filename="source.txt",
        storage_key="x",
        file_extension=".txt",
        sha256="1" * 64,
        byte_size=10,
        status="PROCESSED",
    )
    session.add(evidence)
    session.flush()
    entities = [
        CanonicalEntity(case_id=case.id, entity_type=kind, canonical_value=value, display_value=value)
        for kind, value in [("EMAIL", "a@example.test"), ("IPV4", "192.0.2.2")]
    ]
    session.add_all(entities)
    session.flush()
    for index in range(2):
        chunk = EvidenceChunk(evidence_id=evidence.id, sequence_number=index + 1, text="same record")
        session.add(chunk)
        session.flush()
        for entity in entities:
            session.add(
                EntityOccurrence(
                    case_id=case.id,
                    evidence_id=evidence.id,
                    chunk_id=chunk.id,
                    entity_id=entity.id,
                    raw_value=entity.canonical_value,
                    normalized_value=entity.canonical_value,
                )
            )
    session.flush()
    rebuild_case_analysis(session, case.id)
    relation = session.query(Relationship).filter(Relationship.case_id == case.id).one()
    assert session.query(RelationshipSupport).filter(RelationshipSupport.relationship_id == relation.id).count() == 2
    session.close()
    engine.dispose()

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.cases import get_case_or_404
from app.api.entities import serialize_relationship
from app.db import get_db
from app.models import CanonicalEntity, EntityOccurrence, Relationship
from app.security import require_user

router = APIRouter(prefix="/cases/{case_id}", tags=["relationship graph"], dependencies=[Depends(require_user)])


@router.get("/graph")
def graph_data(
    case_id: str,
    db: Session = Depends(get_db),
    entity_types: str | None = None,
    link_type: str = "ALL",
    evidence_id: str | None = None,
):
    get_case_or_404(db, case_id)
    import networkx as nx

    selected_types = {item.strip().upper() for item in entity_types.split(",")} if entity_types else set()
    entity_query = db.query(CanonicalEntity).filter(CanonicalEntity.case_id == case_id)
    if selected_types:
        entity_query = entity_query.filter(CanonicalEntity.entity_type.in_(selected_types))
    entity_rows = entity_query.order_by(CanonicalEntity.entity_type, CanonicalEntity.canonical_value).all()
    graph = nx.MultiGraph()
    nodes: list[dict] = []
    selected_ids = {entity.id for entity in entity_rows}
    for entity in entity_rows:
        occurrences = db.query(EntityOccurrence).filter(EntityOccurrence.entity_id == entity.id).all()
        evidence_count = len({item.evidence_id for item in occurrences})
        graph.add_node(entity.id, entity_type=entity.entity_type)
        nodes.append(
            {
                "id": entity.id,
                "entity_type": entity.entity_type,
                "canonical_value": entity.canonical_value,
                "display_value": entity.display_value,
                "occurrence_count": len(occurrences),
                "evidence_count": evidence_count,
                "first_seen_at": entity.first_seen_at,
                "last_seen_at": entity.last_seen_at,
                "risk_summary": "Investigative lead exists" if entity.occurrence_count > evidence_count else None,
            }
        )
    relation_query = db.query(Relationship).filter(Relationship.case_id == case_id)
    if link_type.upper() in {"EXACT", "INFERRED"}:
        relation_query = relation_query.filter(Relationship.link_type == link_type.upper())
    edges: list[dict] = []
    for relation in relation_query.order_by(Relationship.id).all():
        if relation.source_entity_id not in selected_ids or relation.target_entity_id not in selected_ids:
            continue
        dto = serialize_relationship(db, relation)
        if evidence_id and not any(item["evidence_id"] == evidence_id for item in dto["supports"]):
            continue
        graph.add_edge(relation.source_entity_id, relation.target_entity_id, key=relation.id)
        edges.append(dto)
    return {
        "data": {
            "nodes": nodes,
            "edges": edges,
            "stats": {
                "node_count": graph.number_of_nodes(),
                "edge_count": graph.number_of_edges(),
                "exact_count": sum(edge["link_type"] == "EXACT" for edge in edges),
                "inferred_count": sum(edge["link_type"] == "INFERRED" for edge in edges),
            },
        }
    }

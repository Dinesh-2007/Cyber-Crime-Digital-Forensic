from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.cases import get_case_or_404
from app.db import get_db
from app.models import AuditEvent, EvaluationRun
from app.schemas import EvaluationRequest
from app.security import require_investigator, require_user
from app.services.evaluation import run_evaluation

router = APIRouter(prefix="/cases/{case_id}", tags=["evaluation"], dependencies=[Depends(require_user)])


def serialize_evaluation(run: EvaluationRun) -> dict:
    return {
        "id": run.id,
        "case_id": run.case_id,
        "ground_truth_version": run.ground_truth_version,
        "entity_precision": run.entity_precision,
        "entity_recall": run.entity_recall,
        "entity_f1": run.entity_f1,
        "relationship_accuracy": run.relationship_accuracy,
        "timeline_ordering_accuracy": run.timeline_ordering_accuracy,
        "avg_processing_ms": run.avg_processing_ms,
        "evidence_retrieval_pct": run.evidence_retrieval_pct,
        "report_traceability_pct": run.report_traceability_pct,
        "details": run.details,
        "created_at": run.created_at,
    }


@router.post("/evaluations", status_code=201, dependencies=[Depends(require_investigator)])
def create_evaluation(
    case_id: str, body: EvaluationRequest, db: Session = Depends(get_db), user: dict = Depends(require_investigator)
):
    case = get_case_or_404(db, case_id)
    try:
        result = run_evaluation(db, case_id, case.case_number)
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail={"code": "GROUND_TRUTH_NOT_FOUND", "message": "No ground-truth dataset is configured for this case."},
        ) from exc
    db.add(
        AuditEvent(
            case_id=case_id,
            actor_id=user.get("sub"),
            action="EVALUATION_RUN",
            details={"evaluation_run_id": result.id, "ground_truth_version": result.ground_truth_version},
        )
    )
    db.commit()
    return {"data": serialize_evaluation(result)}


@router.get("/evaluations")
def list_evaluations(
    case_id: str, db: Session = Depends(get_db), page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100)
):
    get_case_or_404(db, case_id)
    query = db.query(EvaluationRun).filter(EvaluationRun.case_id == case_id)
    total = query.count()
    rows = (
        query.order_by(EvaluationRun.created_at.desc(), EvaluationRun.id.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {"data": [serialize_evaluation(item) for item in rows], "meta": {"page": page, "page_size": page_size, "total": total}}


@router.get("/evaluations/{evaluation_run_id}")
def get_evaluation(case_id: str, evaluation_run_id: str, db: Session = Depends(get_db)):
    get_case_or_404(db, case_id)
    result = db.query(EvaluationRun).filter(EvaluationRun.case_id == case_id, EvaluationRun.id == evaluation_run_id).first()
    if not result:
        raise HTTPException(
            status_code=404, detail={"code": "EVALUATION_NOT_FOUND", "message": "This evaluation run was not found."}
        )
    return {"data": serialize_evaluation(result)}

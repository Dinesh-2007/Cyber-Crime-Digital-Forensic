from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.cases import get_case_or_404
from app.api.entities import _pointer, serialize_relationship
from app.api.findings import serialize_finding
from app.db import get_db
from app.models import (
    AuditEvent,
    CanonicalEntity,
    EntityOccurrence,
    EvaluationRun,
    Event,
    Evidence,
    EvidenceChunk,
    Finding,
    ProcessingJob,
    Relationship,
    Report,
    ReportFinding,
)
from app.security import require_investigator, require_user
from app.services.pdf_report import render_report_pdf, report_pdf_filename
from app.services.risk_scoring import recalculate_case_risk

router = APIRouter(prefix="/cases/{case_id}", tags=["reports"], dependencies=[Depends(require_user)])


def serialize_report(report: Report) -> dict:
    return {
        "id": report.id,
        "case_id": report.case_id,
        "version": report.version,
        "title": report.title,
        "generated_at": report.generated_at,
        "generated_by": report.generated_by,
        "summary": report.summary,
        "status": report.status,
        "payload": report.payload,
    }


def _build_report_payload(db: Session, case) -> tuple[str, dict, list[dict]]:
    evidence_rows = db.query(Evidence).filter(Evidence.case_id == case.id).order_by(Evidence.uploaded_at).all()
    evidence_by_id = {item.id: item for item in evidence_rows}
    occurrences = db.query(EntityOccurrence).filter(EntityOccurrence.case_id == case.id).all()
    occurrence_by_entity: dict[str, list[EntityOccurrence]] = {}
    for occurrence in occurrences:
        occurrence_by_entity.setdefault(occurrence.entity_id, []).append(occurrence)
    entity_rows = (
        db.query(CanonicalEntity)
        .filter(CanonicalEntity.case_id == case.id)
        .order_by(CanonicalEntity.entity_type, CanonicalEntity.canonical_value)
        .all()
    )
    chunks = (
        {item.id: item for item in db.query(EvidenceChunk).filter(EvidenceChunk.evidence_id.in_(evidence_by_id.keys())).all()}
        if evidence_by_id
        else {}
    )
    entities = []
    for entity in entity_rows:
        refs = []
        for occurrence in occurrence_by_entity.get(entity.id, []):
            evidence = evidence_by_id.get(occurrence.evidence_id)
            chunk = chunks.get(occurrence.chunk_id)
            if evidence:
                refs.append(
                    {
                        "evidence_id": evidence.id,
                        "filename": evidence.original_filename,
                        "chunk_id": occurrence.chunk_id,
                        "source_reference": _pointer(chunk) if chunk else "source unavailable",
                        "raw_value": occurrence.raw_value,
                    }
                )
        entities.append(
            {
                "entity_id": entity.id,
                "entity_type": entity.entity_type,
                "canonical_value": entity.canonical_value,
                "occurrence_count": len(occurrence_by_entity.get(entity.id, [])),
                "evidence_references": refs,
            }
        )
    relationships = [
        serialize_relationship(db, relation)
        for relation in db.query(Relationship).filter(Relationship.case_id == case.id).order_by(Relationship.id).all()
    ]
    for rel in relationships:
        if rel.get("first_seen_at"):
            rel["first_seen_at"] = rel["first_seen_at"].isoformat()
        if rel.get("last_seen_at"):
            rel["last_seen_at"] = rel["last_seen_at"].isoformat()
    events = []
    for event in db.query(Event).filter(Event.case_id == case.id).order_by(Event.event_time, Event.id).all():
        evidence = evidence_by_id.get(event.evidence_id)
        events.append(
            {
                "event_id": event.id,
                "event_time": event.event_time.isoformat(),
                "event_type": event.event_type,
                "title": event.title,
                "description": event.description,
                "timestamp_source": event.timestamp_source,
                "timestamp_precision": event.timestamp_precision,
                "evidence_id": event.evidence_id,
                "evidence_filename": evidence.original_filename if evidence else "",
                "source_reference": event.source_reference,
            }
        )
    findings = [
        serialize_finding(db, finding)
        for finding in db.query(Finding)
        .filter(Finding.case_id == case.id)
        .order_by(Finding.severity.desc(), Finding.created_at)
        .all()
    ]
    for finding in findings:
        if finding.get("created_at"):
            finding["created_at"] = finding["created_at"].isoformat()
    latest_evaluation = (
        db.query(EvaluationRun).filter(EvaluationRun.case_id == case.id).order_by(EvaluationRun.created_at.desc()).first()
    )
    processing_jobs = db.query(ProcessingJob).filter(ProcessingJob.case_id == case.id).all()
    processing = {
        "total_files": len(evidence_rows),
        "processed_files": sum(item.status in {"PROCESSED", "PARTIAL"} for item in evidence_rows),
        "failed_files": sum(item.status == "FAILED" for item in evidence_rows),
        "queued_files": sum(item.status in {"QUEUED", "PROCESSING"} for item in evidence_rows),
        "total_job_attempts": sum(item.attempts for item in processing_jobs),
    }
    risk_result = recalculate_case_risk(db, case.id, use_gemini=False)
    risk_updated_iso = (
        risk_result["risk_updated_at"].isoformat() if risk_result.get("risk_updated_at") else None
    )
    risk_assessment = {
        "risk_score": risk_result["risk_score"],
        "risk_level": risk_result["risk_level"],
        "factors": risk_result["factors"],
        "virustotal_summary": risk_result["virustotal_summary"],
        "top_risk_evidence": sorted(risk_result["evidence_risks"], key=lambda x: -x["risk_score"])[:10],
        "top_risk_entities": risk_result["top_risk_entities"],
        "ai_advisory": risk_result["ai_advisory"],
        "risk_updated_at": risk_updated_iso,
    }
    payload = {
        "case": {
            "case_id": case.id,
            "case_number": case.case_number,
            "title": case.title,
            "description": case.description,
            "incident_type": case.incident_type,
            "priority": case.priority,
            "status": case.status,
            "risk_score": risk_result["risk_score"],
            "risk_level": risk_result["risk_level"],
            "occurred_at": case.occurred_at.isoformat() if case.occurred_at else None,
        },
        "risk_assessment": risk_assessment,
        "evidence_inventory": [
            {
                "evidence_id": item.id,
                "filename": item.original_filename,
                "file_extension": item.file_extension,
                "byte_size": item.byte_size,
                "sha256": item.sha256,
                "status": item.status,
                "processing_ms": item.processing_ms,
                "risk_score": int(item.risk_score or 0),
                "risk_level": item.risk_level or "LOW",
                "vt_status": item.vt_status or "NOT_CHECKED",
                "vt_malicious_count": int(item.vt_malicious_count or 0),
                "vt_suspicious_count": int(item.vt_suspicious_count or 0),
            }
            for item in evidence_rows
        ],
        "processing_summary": processing,
        "key_entities": entities,
        "exact_correlations": [item for item in relationships if item["link_type"] == "EXACT"],
        "inferred_correlations": [item for item in relationships if item["link_type"] == "INFERRED"],
        "timeline": events,
        "findings": findings,
        "methodology_and_limitations": [
            "Entity values are deterministically extracted and normalized; every occurrence preserves its source chunk and offsets.",
            "Exact relationships represent identifiers co-occurring in the same parsed source record.",
            "No inferred relationships are currently generated. Rule findings are investigative leads and do not establish guilt.",
            "PDF text extraction follows the file text layer; visual reading order can differ.",
        ],
        "evaluation": (
            {
                "evaluation_run_id": latest_evaluation.id,
                "ground_truth_version": latest_evaluation.ground_truth_version,
                "metrics": latest_evaluation.details,
            }
            if latest_evaluation
            else None
        ),
        "source_reference_appendix": [
            {"evidence_id": item.id, "filename": item.original_filename, "sha256": item.sha256} for item in evidence_rows
        ],
    }
    summary = (
        f"Snapshot of {case.case_number}: {len(evidence_rows)} evidence files, "
        f"{len(entity_rows)} canonical entities, {len(relationships)} supported exact relationships, "
        f"{len(events)} timestamped source records, and {len(findings)} rule findings."
    )
    return summary, payload, findings


@router.get("/reports")
def list_reports(case_id: str, db: Session = Depends(get_db)):
    get_case_or_404(db, case_id)
    items = db.query(Report).filter(Report.case_id == case_id).order_by(Report.version.desc()).all()
    return {"data": [serialize_report(item) for item in items], "meta": {"page": 1, "page_size": len(items), "total": len(items)}}


@router.post("/reports", status_code=201, dependencies=[Depends(require_investigator)])
def generate_report(case_id: str, db: Session = Depends(get_db), user: dict = Depends(require_investigator)):
    case = get_case_or_404(db, case_id)
    summary, payload, findings = _build_report_payload(db, case)
    latest_version = db.query(Report.version).filter(Report.case_id == case_id).order_by(Report.version.desc()).first()
    version = (latest_version[0] if latest_version else 0) + 1
    report = Report(
        case_id=case_id,
        version=version,
        title=f"Investigation Report — {case.case_number}",
        generated_by=user.get("sub", "Investigator"),
        summary=summary,
        payload=payload,
    )
    db.add(report)
    db.flush()
    valid_evidence_ids = {item["evidence_id"] for item in payload["source_reference_appendix"]}
    for finding in findings:
        finding_id = finding["id"]
        supporting_evidence_ids = {
            item["evidence_id"] for item in finding["supports"] if item["evidence_id"] in valid_evidence_ids
        }
        db.add(
            ReportFinding(
                report_id=report.id,
                finding_id=finding_id,
                statement=finding["title"] + ": " + finding["explanation"],
                evidence_reference_count=len(supporting_evidence_ids),
            )
        )
    db.add(
        AuditEvent(
            case_id=case_id,
            actor_id=user.get("sub"),
            action="REPORT_GENERATED",
            details={
                "report_id": report.id,
                "version": version,
                "finding_count": len(findings),
                "evidence_count": len(payload["evidence_inventory"]),
            },
        )
    )
    db.commit()
    db.refresh(report)
    return {"data": serialize_report(report)}


@router.get("/reports/{report_id}")
def get_report(case_id: str, report_id: str, db: Session = Depends(get_db)):
    get_case_or_404(db, case_id)
    report = db.query(Report).filter(Report.case_id == case_id, Report.id == report_id).first()
    if not report:
        raise HTTPException(status_code=404, detail={"code": "REPORT_NOT_FOUND", "message": "This report was not found."})
    return {"data": serialize_report(report)}


@router.get("/reports/{report_id}/download")
def download_report(case_id: str, report_id: str, db: Session = Depends(get_db)):
    get_case_or_404(db, case_id)
    report = db.query(Report).filter(Report.case_id == case_id, Report.id == report_id).first()
    if not report:
        raise HTTPException(status_code=404, detail={"code": "REPORT_NOT_FOUND", "message": "This report was not found."})
    serialized = serialize_report(report)
    pdf_bytes = render_report_pdf(serialized)
    filename = report_pdf_filename(report.title, report.version)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )

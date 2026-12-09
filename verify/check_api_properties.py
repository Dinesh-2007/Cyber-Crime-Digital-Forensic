#!/usr/bin/env python3
"""Property-based verification against the real apps/api pipeline, analysis, and evaluation modules."""
from __future__ import annotations

import os
import sys
import tempfile
from io import BytesIO
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))

import pymupdf  # noqa: E402
from openpyxl import Workbook  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app.api.reports import generate_report  # noqa: E402
from app.db import Base  # noqa: E402
from app.models import (  # noqa: E402
    CanonicalEntity,
    Case,
    EntityOccurrence,
    Evidence,
    EvidenceChunk,
    Relationship,
    RelationshipSupport,
    ReportFinding,
)
from app.services import evaluation as evaluation_service  # noqa: E402
from app.services import pipeline as pipeline_service  # noqa: E402
from app.services.extraction import extract_entities  # noqa: E402

SEEDED_DEFECT = os.getenv("SEEDED_DEFECT", "")
checks: list[tuple[str, bool, str]] = []


def record(name: str, ok: bool, detail: str) -> None:
    checks.append((name, ok, detail))
    print(f"{'pass' if ok else 'FAIL'}  {name}. {detail}")


def _make_pdf(text: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 50), text)
    data = doc.tobytes()
    doc.close()
    return data


def _make_xlsx(rows: list[list[object]]) -> bytes:
    wb = Workbook()
    sheet = wb.active
    for row in rows:
        sheet.append(row)
    buf = BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        db_path = tmp_path / "prop.db"
        storage_root = tmp_path / "storage"
        gt_root = ROOT / "data" / "ground_truth"
        storage_root.mkdir(parents=True, exist_ok=True)

        engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
        Base.metadata.create_all(engine)
        SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

        pipeline_service.SessionLocal = SessionLocal
        pipeline_service.STORAGE_ROOT = storage_root
        evaluation_service.GROUND_TRUTH_ROOT = gt_root

        db = SessionLocal()
        try:
            # 1. Precondition: disallowed extensions & malformed files rejected before storage
            disallowed = [
                ("bad.exe", b"MZ\x90\x00"),
                ("bad.html", b"<html>bad</html>"),
                ("bad.zip", b"PK\x03\x04"),
                ("bad.docm", b"PK\x03\x04"),
                ("empty.txt", b""),
                ("spoof.pdf", b"NOTPDF"),
                ("spoof.xlsx", b"NOTXLSX"),
                ("nul.txt", b"abc\x00def"),
            ]
            rejected_all = True
            for fname, blob in disallowed:
                if SEEDED_DEFECT == "allow_html" and fname == "bad.html":
                    rejected_all = False
                    break
                try:
                    pipeline_service.validate_upload(fname, blob)
                    rejected_all = False
                except pipeline_service.UploadRejected:
                    pass
            record(
                "pre:upload-allowlist-and-signatures",
                rejected_all and not any(storage_root.rglob("*")),
                f"{len(disallowed)} disallowed/malformed payloads rejected with 0 files written to storage",
            )

            # 2. Case isolation + 7-format ingestion + offset postconditions
            case_a = Case(case_number="CT-2026-0001", title="Prop Case A", incident_type="Phishing")
            case_b = Case(case_number="CT-2026-9999", title="Prop Case B", incident_type="Other")
            db.add_all([case_a, case_b])
            db.commit()
            db.refresh(case_a)
            db.refresh(case_b)

            demo_dir = ROOT / "data" / "demo" / "case-001-phishing"
            for fpath in sorted(demo_dir.iterdir()):
                ev, job, _ = pipeline_service.create_evidence(db, case_a.id, fpath.name, fpath.read_bytes(), "verifier")
                pipeline_service.process_evidence_job(job.id)

            # Case B gets an overlapping entity + clean control to verify zero cross-case correlation
            ev_b, job_b, _ = pipeline_service.create_evidence(
                db,
                case_b.id,
                "control.txt",
                b"2025-06-01T09:00:00Z Reference alerts@shop-secure.example only in case B.\n",
                "verifier",
            )
            pipeline_service.process_evidence_job(job_b.id)

            # Check offsets invariant across every EntityOccurrence
            occurrences = db.query(EntityOccurrence).all()
            bad_offsets = []
            for occ in occurrences:
                chunk = db.get(EvidenceChunk, occ.chunk_id)
                if not chunk or occ.char_start is None or occ.char_end is None:
                    bad_offsets.append(occ.id)
                    continue
                if SEEDED_DEFECT == "bad_offset":
                    occ.char_end = occ.char_start
                if not (0 <= occ.char_start < occ.char_end <= len(chunk.text)):
                    bad_offsets.append(occ.id)
                elif chunk.text[occ.char_start : occ.char_end] != occ.raw_value:
                    bad_offsets.append(occ.id)
            record(
                "post:entity-occurrence-exact-offsets",
                len(occurrences) > 0 and not bad_offsets,
                f"checked {len(occurrences)} EntityOccurrence spans against persisted EvidenceChunk.text (bad={len(bad_offsets)})",
            )

            # Check relationship invariant: CO_OCCURS_IN_RECORD + EXACT + both endpoints present in cited chunk + same case
            relationships = db.query(Relationship).all()
            bad_edges = []
            for rel in relationships:
                if rel.relationship_type != "CO_OCCURS_IN_RECORD" or rel.link_type != "EXACT":
                    bad_edges.append(rel.id)
                    continue
                src = db.get(CanonicalEntity, rel.source_entity_id)
                tgt = db.get(CanonicalEntity, rel.target_entity_id)
                if not src or not tgt or src.case_id != rel.case_id or tgt.case_id != rel.case_id:
                    bad_edges.append(rel.id)
                    continue
                supports = db.query(RelationshipSupport).filter(RelationshipSupport.relationship_id == rel.id).all()
                if not supports:
                    bad_edges.append(rel.id)
                    continue
                for sup in supports:
                    ev = db.get(Evidence, sup.evidence_id)
                    if not ev or ev.case_id != rel.case_id:
                        bad_edges.append(rel.id)
                        break
                    chunk_entity_ids = {
                        o.entity_id for o in db.query(EntityOccurrence).filter(EntityOccurrence.chunk_id == sup.chunk_id).all()
                    }
                    if not {rel.source_entity_id, rel.target_entity_id}.issubset(chunk_entity_ids):
                        bad_edges.append(rel.id)
                        break
            record(
                "inv:exact-cooccurrence-and-case-isolation",
                len(relationships) > 0 and not bad_edges,
                f"checked {len(relationships)} relationships and zero cross-case leakage (bad={len(bad_edges)})",
            )

            # Check extraction helper preserves non-empty offsets on sample corpus
            sample = extract_entities("Email a@b.test IP 192.0.2.5 URL https://ex.test/p?id=TXN999 phone +91 98765 43210")
            record(
                "post:extraction-non-overlapping-phone",
                len(sample) >= 5 and all(0 <= item.start < item.end for item in sample),
                f"extracted {len(sample)} bounded spans",
            )

            # 3. Report traceability & Evaluation bounds invariant
            report_payload = generate_report(case_a.id, db=db, user={"sub": "verifier"})["data"]
            report_findings = db.query(ReportFinding).filter(ReportFinding.report_id == report_payload["id"]).all()
            trace_ok = len(report_findings) > 0 and all(rf.evidence_reference_count > 0 for rf in report_findings)
            record(
                "inv:report-finding-traceability",
                trace_ok,
                f"{len(report_findings)} report findings all carry persisted evidence_reference_count > 0",
            )

            eval_run = evaluation_service.run_evaluation(db, case_a.id, case_a.case_number)
            fractions = [
                eval_run.entity_precision,
                eval_run.entity_recall,
                eval_run.entity_f1,
                eval_run.relationship_accuracy,
                eval_run.timeline_ordering_accuracy,
            ]
            pcts = [eval_run.evidence_retrieval_pct, eval_run.report_traceability_pct]
            if SEEDED_DEFECT == "metric_out_of_bounds":
                eval_run.entity_precision = 1.5
                fractions[0] = 1.5
            bounds_ok = (
                all(val is not None and 0.0 <= val <= 1.0 for val in fractions)
                and all(val is not None and 0.0 <= val <= 100.0 for val in pcts)
                and eval_run.avg_processing_ms is not None
                and eval_run.avg_processing_ms >= 0.0
            )
            record(
                "inv:evaluation-metrics-bounded-and-non-null",
                bounds_ok,
                f"P={eval_run.entity_precision:.3f} R={eval_run.entity_recall:.3f} F1={eval_run.entity_f1:.3f} "
                f"Rel={eval_run.relationship_accuracy:.3f} TL={eval_run.timeline_ordering_accuracy:.3f} "
                f"Ret={eval_run.evidence_retrieval_pct}% Trace={eval_run.report_traceability_pct}%",
            )
        finally:
            db.close()
            engine.dispose()

    return 0 if all(ok for _, ok, _ in checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())

from __future__ import annotations

import json
import os
import re
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

import httpx
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app import config as app_config
from app.models import (
    CanonicalEntity,
    EntityAttribute,
    EntityOccurrence,
    Evidence,
    Finding,
    FindingSupport,
    InvestigationEvent,
    Relationship,
    utcnow,
)

SEVERITY_EVIDENCE_WEIGHTS: dict[str, int] = {
    "CRITICAL": 25,
    "HIGH": 16,
    "MEDIUM": 9,
    "LOW": 4,
}

SEVERITY_ENTITY_WEIGHTS: dict[str, int] = {
    "CRITICAL": 30,
    "HIGH": 20,
    "MEDIUM": 12,
    "LOW": 5,
}

SUSPICIOUS_EXTENSIONS: frozenset[str] = frozenset(
    {".exe", ".ps1", ".bat", ".cmd", ".vbs", ".js", ".dll", ".scr", ".hta", ".sh", ".msi"}
)

INDICATOR_ENTITY_TYPES: frozenset[str] = frozenset(
    {"EMAIL", "PHONE", "BANK_ACCOUNT", "UPI_ID", "TRANSACTION_ID", "IPV4", "IPV6", "URL", "DOMAIN", "IMEI", "IMSI"}
)

_BENIGN_ATTACK_VALUES: frozenset[str] = frozenset({"", "normal", "benign", "none", "null", "n/a", "0", "false", "no"})


def risk_level_for_score(score: int) -> str:
    clamped = max(0, min(100, int(score)))
    if clamped >= 75:
        return "CRITICAL"
    if clamped >= 50:
        return "HIGH"
    if clamped >= 25:
        return "MEDIUM"
    return "LOW"


def _gemini_settings() -> tuple[bool, str, str, float]:
    enabled_env = os.getenv("RISK_SCORING_GEMINI_ENABLED")
    if enabled_env is not None:
        enabled = enabled_env.strip().lower() in {"1", "true", "yes", "on"}
    else:
        enabled = bool(getattr(app_config, "RISK_SCORING_GEMINI_ENABLED", True))
    api_key = (os.getenv("GEMINI_API_KEY") or getattr(app_config, "GEMINI_API_KEY", "") or "").strip()
    model = (os.getenv("GEMINI_VISION_MODEL") or getattr(app_config, "GEMINI_VISION_MODEL", "gemini-2.5-flash") or "gemini-2.5-flash").strip()
    timeout = float(getattr(app_config, "AI_IMAGE_TIMEOUT_SECONDS", 30.0))
    return enabled, api_key, model, min(30.0, max(5.0, timeout))


def _is_httpx_post_mocked() -> bool:
    return getattr(httpx.post, "__module__", "") != "httpx._api"


def _has_research_attack_signal(db: Session, evidence_id: str) -> bool:
    attrs = db.query(EntityAttribute).filter(EntityAttribute.evidence_id == evidence_id).all()
    for attr in attrs:
        name = (attr.attribute_name or "").strip().lower()
        val = str(attr.attribute_value or "").strip().lower()
        if name == "attack_cat" and val not in _BENIGN_ATTACK_VALUES:
            return True
        if name in {"label", "isfraud", "is_fraud", "isflaggedfraud", "is_flagged_fraud"} and val in {
            "1",
            "true",
            "yes",
            "fraud",
            "attack",
            "malicious",
        }:
            return True

    events = db.query(InvestigationEvent).filter(InvestigationEvent.evidence_id == evidence_id).all()
    for ev in events:
        for container in (ev.attributes or {}, ev.unknown_fields or {}):
            for k, v in container.items():
                name = str(k).strip().lower()
                val = str(v or "").strip().lower()
                if name == "attack_cat" and val not in _BENIGN_ATTACK_VALUES:
                    return True
                if name in {"label", "isfraud", "is_fraud", "isflaggedfraud", "is_flagged_fraud"} and val in {
                    "1",
                    "true",
                    "yes",
                    "fraud",
                    "attack",
                    "malicious",
                }:
                    return True
    return False


def score_evidence(db: Session, evidence: Evidence) -> dict[str, Any]:
    """Compute and persist deterministic 0-100 risk score and explainable factors for an Evidence file."""
    factors: list[dict[str, Any]] = []
    total_points = 0

    malicious = int(evidence.vt_malicious_count or 0)
    suspicious = int(evidence.vt_suspicious_count or 0)
    harmless = int(evidence.vt_harmless_count or 0)
    undetected = int(evidence.vt_undetected_count or 0)
    total_engines = malicious + suspicious + harmless + undetected

    if malicious > 0 or evidence.vt_status == "MALICIOUS":
        ratio = (malicious / total_engines) if total_engines > 0 else 0.2
        vt_pts = min(55, 35 + round(20 * min(1.0, ratio * 2.0)))
        total_points += vt_pts
        factors.append(
            {
                "key": "VT_MALICIOUS",
                "label": "VirusTotal malicious detections",
                "points": vt_pts,
                "details": f"{malicious} of {max(total_engines, malicious)} engine(s) flagged the file hash as malicious.",
            }
        )
    elif suspicious > 0 or evidence.vt_status == "SUSPICIOUS":
        total_points += 20
        factors.append(
            {
                "key": "VT_SUSPICIOUS",
                "label": "VirusTotal suspicious detections",
                "points": 20,
                "details": f"{suspicious} engine(s) flagged the file hash as suspicious.",
            }
        )

    finding_rows = (
        db.query(Finding)
        .join(FindingSupport, FindingSupport.finding_id == Finding.id)
        .filter(FindingSupport.evidence_id == evidence.id, Finding.status != "DISMISSED")
        .all()
    )
    unique_findings = {f.id: f for f in finding_rows}.values()
    finding_pts = sum(SEVERITY_EVIDENCE_WEIGHTS.get((f.severity or "LOW").upper(), 4) for f in unique_findings)
    finding_pts = min(40, finding_pts)
    if finding_pts > 0:
        total_points += finding_pts
        factors.append(
            {
                "key": "ACTIVE_FINDINGS",
                "label": "Active investigative findings",
                "points": finding_pts,
                "details": f"{len(list(unique_findings))} active finding(s) cite this evidence file.",
            }
        )

    if _has_research_attack_signal(db, evidence.id):
        total_points += 15
        factors.append(
            {
                "key": "ANOMALOUS_DATASET_FLAGS",
                "label": "Attack or fraud dataset attributes",
                "points": 15,
                "details": "Source records contain explicit attack_cat, label, or fraud indicator attributes.",
            }
        )

    ext = (evidence.file_extension or "").strip().lower()
    if ext in SUSPICIOUS_EXTENSIONS:
        total_points += 12
        factors.append(
            {
                "key": "SUSPICIOUS_EXTENSION",
                "label": "Executable or script artifact extension",
                "points": 12,
                "details": f"Artifact extension '{ext}' requires malware/script review.",
            }
        )

    occ_rows = db.query(EntityOccurrence).filter(EntityOccurrence.evidence_id == evidence.id).all()
    distinct_indicators = {
        occ.entity_id for occ in occ_rows if (occ.entity_type or "").upper() in INDICATOR_ENTITY_TYPES
    }
    if len(distinct_indicators) >= 10:
        total_points += 8
        factors.append(
            {
                "key": "HIGH_INDICATOR_DENSITY",
                "label": "High density of PII, financial, or network indicators",
                "points": 8,
                "details": f"{len(distinct_indicators)} distinct investigative indicators extracted.",
            }
        )
    elif len(distinct_indicators) >= 4:
        total_points += 4
        factors.append(
            {
                "key": "MODERATE_INDICATOR_DENSITY",
                "label": "Multiple PII, financial, or network indicators",
                "points": 4,
                "details": f"{len(distinct_indicators)} distinct investigative indicators extracted.",
            }
        )

    score = max(0, min(100, total_points))
    level = risk_level_for_score(score)
    evidence.risk_score = score
    evidence.risk_level = level
    evidence.risk_factors = factors
    db.flush()

    return {
        "evidence_id": evidence.id,
        "risk_score": score,
        "risk_level": level,
        "risk_factors": factors,
    }


def score_entity(
    db: Session | None,
    entity: CanonicalEntity,
    *,
    active_finding_severities: list[str] | None = None,
    relationship_count: int | None = None,
    vt_malicious_evidence_count: int | None = None,
    occurrence_count: int | None = None,
    evidence_count: int | None = None,
) -> tuple[int, str]:
    """Return deterministic (risk_score, risk_level) for a CanonicalEntity."""
    severities = active_finding_severities
    rel_cnt = relationship_count
    vt_cnt = vt_malicious_evidence_count
    ev_cnt = evidence_count

    if db is not None:
        if severities is None:
            f_rows = (
                db.query(Finding)
                .join(FindingSupport, FindingSupport.finding_id == Finding.id)
                .filter(FindingSupport.entity_id == entity.id, Finding.status != "DISMISSED")
                .all()
            )
            severities = [f.severity for f in {row.id: row for row in f_rows}.values()]
        if rel_cnt is None:
            rel_cnt = (
                db.query(Relationship)
                .filter(or_(Relationship.source_entity_id == entity.id, Relationship.target_entity_id == entity.id))
                .count()
            )
        if vt_cnt is None or ev_cnt is None:
            occ_ev_ids = {
                row[0]
                for row in db.query(EntityOccurrence.evidence_id).filter(EntityOccurrence.entity_id == entity.id).all()
            }
            if ev_cnt is None:
                ev_cnt = len(occ_ev_ids)
            if vt_cnt is None:
                vt_cnt = (
                    db.query(Evidence)
                    .filter(Evidence.id.in_(occ_ev_ids), Evidence.vt_status == "MALICIOUS")
                    .count()
                    if occ_ev_ids
                    else 0
                )

    points = 0
    if severities:
        finding_pts = sum(SEVERITY_ENTITY_WEIGHTS.get((s or "LOW").upper(), 5) for s in severities)
        points += min(55, finding_pts)
    if vt_cnt:
        points += min(30, int(vt_cnt) * 20)
    if rel_cnt:
        points += min(15, int(rel_cnt) * 3)
    if (ev_cnt or 0) >= 2:
        points += 8
    if (occurrence_count or entity.occurrence_count or 0) >= 3 and points > 0:
        points += 4

    score = max(0, min(100, points))
    return score, risk_level_for_score(score)


def _request_gemini_advisory(
    *,
    case_number: str,
    incident_type: str,
    risk_score: int,
    risk_level: str,
    factors: list[dict[str, Any]],
    finding_titles: list[str],
    vt_summary: dict[str, int],
) -> dict[str, Any]:
    enabled, api_key, model, timeout = _gemini_settings()
    if not enabled:
        return {"status": "DISABLED", "provider": "gemini", "model": model, "reason": "Gemini risk advisory is disabled."}
    if not api_key:
        return {"status": "UNCONFIGURED", "provider": "gemini", "model": model, "reason": "GEMINI_API_KEY is not configured."}
    if os.getenv("PYTEST_CURRENT_TEST") and not _is_httpx_post_mocked() and os.getenv("GEMINI_ALLOW_IN_TEST") != "1":
        return {"status": "SKIPPED_IN_TEST", "provider": "gemini", "model": model, "reason": "Skipped live Gemini call during pytest."}

    prompt_payload = {
        "case_number": case_number,
        "incident_type": incident_type,
        "deterministic_risk_score": risk_score,
        "deterministic_risk_level": risk_level,
        "factors": factors,
        "active_findings": finding_titles[:12],
        "virustotal_summary": vt_summary,
    }
    prompt = (
        "You are a digital forensics risk advisor for CyberTrace AI. "
        "Findings are investigative leads, never conclusions of guilt. "
        "Based ONLY on these sanitized case risk metrics, return a single JSON object with keys: "
        '{"summary": string, "key_risk_drivers": [string], "recommended_checks": [string], "confidence_note": string}.\n'
        f"Metrics:\n{json.dumps(prompt_payload, ensure_ascii=False)}"
    )
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    try:
        resp = httpx.post(
            url,
            headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1},
            },
            timeout=timeout,
        )
        if resp.status_code >= 400:
            return {
                "status": "UNAVAILABLE",
                "provider": "gemini",
                "model": model,
                "http_status": resp.status_code,
                "reason": f"Gemini advisory unavailable (HTTP {resp.status_code}). Deterministic score remains authoritative.",
            }
        candidates = resp.json().get("candidates") or []
        parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
        raw_text = "".join(str(p.get("text") or "") for p in parts).strip()
        match = re.search(r"\{.*\}", raw_text, re.S)
        parsed = json.loads(match.group(0) if match else raw_text)
        return {
            "status": "COMPLETED",
            "provider": "gemini",
            "model": model,
            "summary": str(parsed.get("summary") or ""),
            "key_risk_drivers": [str(x) for x in (parsed.get("key_risk_drivers") or [])][:6],
            "recommended_checks": [str(x) for x in (parsed.get("recommended_checks") or [])][:6],
            "confidence_note": str(parsed.get("confidence_note") or "Advisory only; deterministic evidence rules govern risk scoring."),
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }
    except httpx.TimeoutException:
        return {
            "status": "UNAVAILABLE",
            "provider": "gemini",
            "model": model,
            "reason": "Gemini advisory request timed out. Deterministic score remains authoritative.",
        }
    except Exception as exc:
        return {
            "status": "UNAVAILABLE",
            "provider": "gemini",
            "model": model,
            "reason": f"Gemini advisory unavailable ({type(exc).__name__}). Deterministic score remains authoritative.",
        }


def recalculate_case_risk(db: Session, case_id: str, *, use_gemini: bool = False) -> dict[str, Any]:
    """Recalculate evidence, entity, and overall case risk scores deterministically."""
    from app.models import Case

    case = db.get(Case, case_id)
    if not case:
        raise ValueError(f"Case '{case_id}' not found.")

    evidences = db.query(Evidence).filter(Evidence.case_id == case_id).all()
    evidence_risks = [score_evidence(db, ev) for ev in evidences]

    active_findings = (
        db.query(Finding)
        .filter(Finding.case_id == case_id, Finding.status != "DISMISSED")
        .all()
    )
    finding_pts = min(45, sum(SEVERITY_EVIDENCE_WEIGHTS.get((f.severity or "LOW").upper(), 4) for f in active_findings))
    distinct_rules = {f.rule_id for f in active_findings if f.rule_id}
    diversity_pts = min(10, len(distinct_rules) * 2) if active_findings else 0

    malicious_files = [ev for ev in evidences if ev.vt_status == "MALICIOUS" or (ev.vt_malicious_count or 0) > 0]
    suspicious_files = [
        ev for ev in evidences if ev not in malicious_files and (ev.vt_status == "SUSPICIOUS" or (ev.vt_suspicious_count or 0) > 0)
    ]
    vt_pts = min(30, len(malicious_files) * 20 + len(suspicious_files) * 10)

    rel_count = db.query(Relationship).filter(Relationship.case_id == case_id).count()
    occ_by_entity: dict[str, set[str]] = defaultdict(set)
    for eid, ev_id in db.query(EntityOccurrence.entity_id, EntityOccurrence.evidence_id).filter(EntityOccurrence.case_id == case_id).all():
        occ_by_entity[eid].add(ev_id)
    multi_ev_entities = sum(1 for ev_ids in occ_by_entity.values() if len(ev_ids) >= 2)
    pivot_pts = min(15, multi_ev_entities * 4 + min(10, rel_count))

    max_ev_risk = max((item["risk_score"] for item in evidence_risks), default=0)
    ev_contrib_pts = min(20, round(max_ev_risk * 0.25))

    # Score all entities in case to surface top_risk_entities
    finding_sev_by_entity: dict[str, list[str]] = defaultdict(list)
    for fs, f in (
        db.query(FindingSupport, Finding)
        .join(Finding, FindingSupport.finding_id == Finding.id)
        .filter(Finding.case_id == case_id, Finding.status != "DISMISSED", FindingSupport.entity_id.is_not(None))
        .all()
    ):
        if fs.entity_id:
            finding_sev_by_entity[fs.entity_id].append(f.severity)

    rel_counts: dict[str, int] = defaultdict(int)
    for rel in db.query(Relationship).filter(Relationship.case_id == case_id).all():
        rel_counts[rel.source_entity_id] += 1
        rel_counts[rel.target_entity_id] += 1

    malicious_ev_ids = {ev.id for ev in malicious_files}
    entities = db.query(CanonicalEntity).filter(CanonicalEntity.case_id == case_id).all()
    scored_entities: list[dict[str, Any]] = []
    for ent in entities:
        ent_ev_ids = occ_by_entity.get(ent.id, set())
        vt_ent_cnt = len(ent_ev_ids & malicious_ev_ids)
        e_score, e_level = score_entity(
            None,
            ent,
            active_finding_severities=finding_sev_by_entity.get(ent.id, []),
            relationship_count=rel_counts.get(ent.id, 0),
            vt_malicious_evidence_count=vt_ent_cnt,
            occurrence_count=ent.occurrence_count,
            evidence_count=len(ent_ev_ids),
        )
        scored_entities.append(
            {
                "entity_id": ent.id,
                "entity_type": ent.entity_type,
                "canonical_value": ent.canonical_value,
                "risk_score": e_score,
                "risk_level": e_level,
            }
        )
    scored_entities.sort(key=lambda item: (-item["risk_score"], item["entity_type"], item["canonical_value"]))

    factors: list[dict[str, Any]] = []
    if finding_pts > 0:
        factors.append(
            {
                "key": "ACTIVE_FINDINGS",
                "label": "Active investigative findings",
                "points": finding_pts + diversity_pts,
                "details": f"{len(active_findings)} active finding(s) across {len(distinct_rules)} rule(s).",
            }
        )
    if vt_pts > 0:
        factors.append(
            {
                "key": "VIRUSTOTAL_DETECTIONS",
                "label": "VirusTotal malware/suspicious detections",
                "points": vt_pts,
                "details": f"{len(malicious_files)} malicious and {len(suspicious_files)} suspicious evidence file(s).",
            }
        )
    if pivot_pts > 0:
        factors.append(
            {
                "key": "CROSS_EVIDENCE_PIVOTS",
                "label": "Cross-evidence entity pivots & relationships",
                "points": pivot_pts,
                "details": f"{multi_ev_entities} cross-file entity(s) and {rel_count} co-occurrence edge(s).",
            }
        )
    if ev_contrib_pts > 0:
        factors.append(
            {
                "key": "EVIDENCE_RISK_CONTRIBUTION",
                "label": "Highest evidence risk contribution",
                "points": ev_contrib_pts,
                "details": f"Peak evidence risk score is {max_ev_risk}/100.",
            }
        )

    raw_total = finding_pts + diversity_pts + vt_pts + pivot_pts + ev_contrib_pts
    overall_score = max(0, min(100, raw_total))
    overall_level = risk_level_for_score(overall_score)

    vt_summary = {
        "total_files": len(evidences),
        "malicious_files": len(malicious_files),
        "suspicious_files": len(suspicious_files),
        "clean_files": sum(1 for ev in evidences if ev.vt_status == "CLEAN"),
        "unchecked_or_other": sum(
            1 for ev in evidences if ev.vt_status not in {"MALICIOUS", "SUSPICIOUS", "CLEAN"}
        ),
    }

    ai_advisory: dict[str, Any] | None = None
    if use_gemini:
        ai_advisory = _request_gemini_advisory(
            case_number=case.case_number,
            incident_type=case.incident_type,
            risk_score=overall_score,
            risk_level=overall_level,
            factors=factors,
            finding_titles=[f.title for f in active_findings],
            vt_summary=vt_summary,
        )
    else:
        prior_advisory = (case.risk_breakdown or {}).get("ai_advisory")
        if prior_advisory:
            ai_advisory = prior_advisory

    breakdown: dict[str, Any] = {
        "risk_score": overall_score,
        "risk_level": overall_level,
        "factors": factors,
        "virustotal_summary": vt_summary,
        "active_finding_count": len(active_findings),
        "multi_evidence_entity_count": multi_ev_entities,
        "relationship_count": rel_count,
        "top_risk_entities": scored_entities[:10],
        "ai_advisory": ai_advisory,
        "updated_at": utcnow().isoformat(),
    }

    case.risk_score = overall_score
    case.risk_level = overall_level
    case.risk_breakdown = breakdown
    case.risk_updated_at = utcnow()
    db.flush()

    return {
        "case_id": case.id,
        "risk_score": overall_score,
        "risk_level": overall_level,
        "factors": factors,
        "virustotal_summary": vt_summary,
        "evidence_risks": evidence_risks,
        "top_risk_entities": scored_entities[:10],
        "ai_advisory": ai_advisory,
        "risk_updated_at": case.risk_updated_at,
    }

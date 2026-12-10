from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, event, inspect
from sqlalchemy.orm import sessionmaker

from app.api import evidence as evidence_api
from app.config import DEMO_EMAIL, DEMO_PASSWORD
from app.db import Base, get_db
from app.main import app
from app.models import Finding
from app.services import image_ai as image_ai_service
from app.services import pipeline as pipeline_service
from app.services import risk_scoring as risk_service
from app.services import virustotal as vt_service

API_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def risk_client(tmp_path, monkeypatch):
    db_path = tmp_path / "risk_vt_test.db"
    storage_root = tmp_path / "storage"
    storage_root.mkdir(parents=True, exist_ok=True)

    test_engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})

    @event.listens_for(test_engine, "connect")
    def _fk_on(conn, _record):
        cursor = conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(test_engine)
    test_session_local = sessionmaker(bind=test_engine, autoflush=False, expire_on_commit=False)

    monkeypatch.setattr(pipeline_service, "SessionLocal", test_session_local)
    monkeypatch.setattr(pipeline_service, "STORAGE_ROOT", storage_root)
    monkeypatch.setattr(evidence_api, "STORAGE_ROOT", storage_root)

    def _override_get_db():
        db = test_session_local()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as client:
        yield client, test_session_local
    app.dependency_overrides.clear()
    test_engine.dispose()


def _auth_headers(client: TestClient) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": DEMO_EMAIL, "password": DEMO_PASSWORD})
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['data']['access_token']}"}


def _fake_httpx_response(status_code: int, payload: dict) -> httpx.Response:
    return httpx.Response(
        status_code=status_code,
        json=payload,
        request=httpx.Request("GET", "https://example.test/mock"),
    )


def test_virustotal_hash_lookup_and_submit_scan_mocked(monkeypatch):
    monkeypatch.setenv("VIRUSTOTAL_API_KEY", "dummy-test-key-not-real")
    monkeypatch.setenv("VIRUSTOTAL_ENABLED", "true")
    monkeypatch.setenv("VIRUSTOTAL_ALLOW_IN_TEST", "1")

    # 1. 200 Malicious
    def _mock_malicious(*_args, **_kwargs):
        return _fake_httpx_response(
            200,
            {
                "data": {
                    "attributes": {
                        "last_analysis_stats": {"malicious": 5, "suspicious": 2, "harmless": 40, "undetected": 10, "timeout": 0},
                        "reputation": -45,
                        "meaningful_name": "dropper.exe",
                        "popular_threat_classification": {"suggested_threat_label": "trojan.generic"},
                        "last_analysis_results": {
                            "EngineA": {"category": "malicious", "result": "Trojan.Win32"},
                            "EngineB": {"category": "suspicious", "result": "Heur.Suspicious"},
                            "EngineC": {"category": "harmless", "result": None},
                        },
                    }
                }
            },
        )

    monkeypatch.setattr(vt_service.httpx, "get", _mock_malicious)
    res_mal = vt_service.check_file_hash("a" * 64, "dropper.txt")
    assert res_mal["vt_status"] == "MALICIOUS"
    assert res_mal["vt_malicious_count"] == 5
    assert res_mal["vt_suspicious_count"] == 2
    assert len(res_mal["vt_report"]["flagging_engines"]) == 2

    # 2. 200 Clean
    monkeypatch.setattr(
        vt_service.httpx,
        "get",
        lambda *_a, **_k: _fake_httpx_response(
            200,
            {
                "data": {
                    "attributes": {
                        "last_analysis_stats": {"malicious": 0, "suspicious": 0, "harmless": 55, "undetected": 5, "timeout": 0},
                        "last_analysis_results": {},
                    }
                }
            },
        ),
    )
    res_clean = vt_service.check_file_hash("b" * 64, "clean.txt")
    assert res_clean["vt_status"] == "CLEAN"
    assert res_clean["vt_harmless_count"] == 55

    # 3. 404 Not found
    monkeypatch.setattr(vt_service.httpx, "get", lambda *_a, **_k: _fake_httpx_response(404, {"error": {"code": "NotFoundError"}}))
    res_404 = vt_service.check_file_hash("c" * 64, "unknown.txt")
    assert res_404["vt_status"] == "NOT_FOUND_IN_VT"

    # 4. submit_file_for_scan -> POST /files + GET /analyses/{id}
    monkeypatch.setattr(
        vt_service.httpx,
        "post",
        lambda *_a, **_k: _fake_httpx_response(200, {"data": {"id": "analysis-123"}}),
    )
    monkeypatch.setattr(
        vt_service.httpx,
        "get",
        lambda *_a, **_k: _fake_httpx_response(
            200,
            {
                "data": {
                    "attributes": {
                        "status": "queued",
                        "stats": {"malicious": 0, "suspicious": 0, "harmless": 0, "undetected": 0},
                    }
                }
            },
        ),
    )
    res_scan = vt_service.submit_file_for_scan(b"hello sample", "sample.txt", "d" * 64)
    assert res_scan["vt_status"] == "SCAN_QUEUED"
    assert "virustotal.com/gui/file/" in res_scan["vt_link"]


def test_end_to_end_risk_virustotal_gemini_fallback_and_reports(risk_client, monkeypatch):
    client, session_factory = risk_client
    headers = _auth_headers(client)

    case_id = client.post(
        "/api/v1/cases",
        json={"title": "VT & Risk Case", "incident_type": "Malware & Fraud", "priority": "HIGH"},
        headers=headers,
    ).json()["data"]["id"]

    # First upload with VT 404 (NOT_FOUND_IN_VT)
    monkeypatch.setattr(
        pipeline_service,
        "check_file_hash",
        lambda sha256, _fname=None: {
            "vt_status": "NOT_FOUND_IN_VT",
            "vt_malicious_count": 0,
            "vt_suspicious_count": 0,
            "vt_harmless_count": 0,
            "vt_undetected_count": 0,
            "vt_link": f"https://www.virustotal.com/gui/file/{sha256}",
            "vt_report": {"vt_link": f"https://www.virustotal.com/gui/file/{sha256}"},
        },
    )
    up = client.post(
        f"/api/v1/cases/{case_id}/evidence",
        files={"files": ("suspicious.csv", b"timestamp,src_ip,attack_cat\n2026-03-01T10:00:00Z,198.51.100.66,Exploits\n", "text/csv")},
        headers=headers,
    )
    assert up.status_code == 202
    ev_id = up.json()["data"]["accepted"][0]["evidence"]["id"]

    ev_data = client.get(f"/api/v1/cases/{case_id}/evidence/{ev_id}", headers=headers).json()["data"]
    assert ev_data["vt_status"] == "NOT_FOUND_IN_VT"
    assert 0 <= ev_data["risk_score"] <= 100

    # Manual VT check with submit_if_missing=True -> returns MALICIOUS, creates VT_MALICIOUS_FILE finding & escalates risk
    monkeypatch.setattr(
        evidence_api,
        "check_file_hash",
        lambda sha256, _fname=None: {
            "vt_status": "NOT_FOUND_IN_VT",
            "vt_malicious_count": 0,
            "vt_suspicious_count": 0,
            "vt_harmless_count": 0,
            "vt_undetected_count": 0,
            "vt_link": f"https://www.virustotal.com/gui/file/{sha256}",
            "vt_report": {},
        },
    )
    monkeypatch.setattr(
        evidence_api,
        "submit_file_for_scan",
        lambda _bytes, _fname, sha256: {
            "vt_status": "MALICIOUS",
            "vt_malicious_count": 6,
            "vt_suspicious_count": 1,
            "vt_harmless_count": 40,
            "vt_undetected_count": 10,
            "vt_link": f"https://www.virustotal.com/gui/file/{sha256}",
            "vt_report": {
                "vt_link": f"https://www.virustotal.com/gui/file/{sha256}",
                "flagging_engines": [{"engine": "MockAV", "category": "malicious", "result": "Trojan.Test"}],
            },
        },
    )
    vt_resp = client.post(
        f"/api/v1/cases/{case_id}/evidence/{ev_id}/virustotal",
        json={"submit_if_missing": True},
        headers=headers,
    )
    assert vt_resp.status_code == 200
    vt_ev = vt_resp.json()["data"]
    assert vt_ev["vt_status"] == "MALICIOUS"
    assert vt_ev["vt_malicious_count"] == 6
    assert vt_ev["risk_score"] >= 50

    with session_factory() as db:
        vt_finding = db.query(Finding).filter_by(case_id=case_id, rule_id="VT_MALICIOUS_FILE").first()
        assert vt_finding is not None
        assert vt_finding.severity == "CRITICAL"

    # Entities include risk_score & risk_level
    ents = client.get(f"/api/v1/cases/{case_id}/entities", headers=headers).json()["data"]
    assert ents
    assert all("risk_score" in e and "risk_level" in e for e in ents)

    # Gemini 200 advisory JSON
    monkeypatch.setenv("GEMINI_API_KEY", "dummy-gemini-key")
    monkeypatch.setenv("RISK_SCORING_GEMINI_ENABLED", "true")
    monkeypatch.setenv("RISK_ALLOW_GEMINI_IN_TEST", "1")
    monkeypatch.setattr(
        risk_service.httpx,
        "post",
        lambda *_a, **_k: _fake_httpx_response(
            200,
            {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps(
                                        {
                                            "summary": "High-risk malware indicator detected.",
                                            "key_risk_drivers": ["VT 6 malicious engines"],
                                            "recommended_checks": ["Isolate host 198.51.100.66"],
                                            "confidence_note": "Deterministic evidence backed.",
                                        }
                                    )
                                }
                            ]
                        }
                    }
                ]
            },
        ),
    )
    recalc_ok = client.post(f"/api/v1/cases/{case_id}/risk/recalculate", json={"use_gemini": True}, headers=headers)
    assert recalc_ok.status_code == 200
    ok_data = recalc_ok.json()["data"]
    assert ok_data["risk_score"] >= 50
    assert ok_data["ai_advisory"]["status"] == "COMPLETED"
    assert "High-risk malware" in ok_data["ai_advisory"]["summary"]

    # Gemini 403 graceful fallback (does not fail or alter deterministic score)
    det_score = ok_data["risk_score"]
    monkeypatch.setattr(
        risk_service.httpx,
        "post",
        lambda *_a, **_k: _fake_httpx_response(403, {"error": {"code": 403, "message": "Billing disabled"}}),
    )
    recalc_403 = client.post(f"/api/v1/cases/{case_id}/risk/recalculate", json={"use_gemini": True}, headers=headers)
    assert recalc_403.status_code == 200
    fb_data = recalc_403.json()["data"]
    assert fb_data["risk_score"] == det_score
    assert fb_data["ai_advisory"]["status"] == "UNAVAILABLE"

    # GET /cases/{id}/risk & report JSON + PDF include risk_assessment
    risk_get = client.get(f"/api/v1/cases/{case_id}/risk", headers=headers)
    assert risk_get.status_code == 200
    assert risk_get.json()["data"]["case_risk"]["risk_score"] == det_score

    rep = client.post(f"/api/v1/cases/{case_id}/reports", headers=headers)
    assert rep.status_code == 201
    rep_id = rep.json()["data"]["id"]
    rep_dl = client.get(f"/api/v1/cases/{case_id}/reports/{rep_id}", headers=headers).json()["data"]
    assert rep_dl["payload"]["risk_assessment"]["risk_score"] == det_score

    pdf_dl = client.get(f"/api/v1/cases/{case_id}/reports/{rep_id}/download", headers=headers)
    assert pdf_dl.status_code == 200
    assert pdf_dl.content.startswith(b"%PDF-")


def test_image_ai_falls_back_to_ollama_on_gemini_403(monkeypatch):
    monkeypatch.setattr(image_ai_service, "AI_IMAGE_PROVIDER", "auto")
    monkeypatch.setattr(image_ai_service, "GEMINI_API_KEY", "dummy-gemini-key")
    monkeypatch.setattr(image_ai_service, "OPENAI_API_KEY", "")

    def _gemini_403(_b64: str):
        raise image_ai_service.ImageAIExtractionError("AI_GEMINI_FORBIDDEN", "Gemini 403 billing error")

    def _ollama_ok(_b64: str):
        return image_ai_service.ImageAIExtractionResult(
            provider="ollama",
            model="qwen-fallback",
            payload={"document_type": "note", "summary": "Fallback OK", "important_text": "TXN1", "text_blocks": [], "key_fields": {}, "identifiers": {}, "timestamps": []},
        )

    monkeypatch.setattr(image_ai_service, "_extract_with_gemini", _gemini_403)
    monkeypatch.setattr(image_ai_service, "_extract_with_ollama", _ollama_ok)

    buf = io.BytesIO()
    Image.new("RGB", (16, 16), (255, 255, 255)).save(buf, format="PNG")
    res = image_ai_service.extract_image_text_with_ai(buf.getvalue())
    assert res.provider == "ollama"
    assert res.model == "qwen-fallback"


def test_alembic_0003_fresh_db_upgrade_downgrade_upgrade(tmp_path):
    db_path = tmp_path / "alembic_0003.db"
    env = {"DATABASE_URL": f"sqlite:///{db_path}", "PATH": "/usr/bin:/bin"}
    alembic_bin = str(Path(sys.executable).parent / "alembic")

    subprocess.run([alembic_bin, "upgrade", "head"], cwd=API_ROOT, env=env, check=True)
    subprocess.run([alembic_bin, "downgrade", "0002_phase1_schema_entities_events"], cwd=API_ROOT, env=env, check=True)
    subprocess.run([alembic_bin, "upgrade", "head"], cwd=API_ROOT, env=env, check=True)

    eng = create_engine(f"sqlite:///{db_path}")
    insp = inspect(eng)
    case_cols = {c["name"] for c in insp.get_columns("cases")}
    ev_cols = {c["name"] for c in insp.get_columns("evidence")}
    assert {"risk_score", "risk_level", "risk_breakdown", "risk_updated_at"}.issubset(case_cols)
    assert {"risk_score", "risk_level", "risk_factors", "vt_status", "vt_malicious_count", "vt_report"}.issubset(ev_cols)
    eng.dispose()

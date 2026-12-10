from __future__ import annotations

import io
import json

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.api import evidence as evidence_api
from app.config import DEMO_EMAIL, DEMO_PASSWORD
from app.db import Base, get_db
from app.main import app
from app.services import pipeline as pipeline_service
from app.services.image_ai import ImageAIExtractionError, ImageAIExtractionResult


@pytest.fixture()
def isolated_image_client(tmp_path, monkeypatch):
    db_path = tmp_path / "image_test.db"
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
        yield client
    app.dependency_overrides.clear()
    test_engine.dispose()


def _auth_headers(client: TestClient) -> dict[str, str]:
    response = client.post("/api/v1/auth/login", json={"email": DEMO_EMAIL, "password": DEMO_PASSWORD})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['data']['access_token']}"}


def _make_image_bytes(fmt: str) -> bytes:
    img = Image.new("RGBA", (320, 120), color=(255, 255, 255, 255))
    buf = io.BytesIO()
    if fmt == "JPEG":
        img.convert("RGB").save(buf, format="JPEG")
    elif fmt == "BMP":
        img.convert("RGB").save(buf, format="BMP")
    elif fmt == "AVIF":
        img.convert("RGB").save(buf, format="AVIF")
    else:
        img.save(buf, format=fmt)
    return buf.getvalue()


def test_image_upload_supports_all_image_types_and_converts_to_json(isolated_image_client, monkeypatch):
    client = isolated_image_client
    headers = _auth_headers(client)

    case_id = client.post(
        "/api/v1/cases",
        json={"title": "Image Evidence Case", "incident_type": "Online Fraud", "priority": "HIGH"},
        headers=headers,
    ).json()["data"]["id"]

    limits_resp = client.get(f"/api/v1/cases/{case_id}/evidence/image-upload-limits", headers=headers)
    assert limits_resp.status_code == 200
    supported = limits_resp.json()["data"]["supported_image_extensions"]
    for ext in [".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tiff", ".ico", ".avif", ".svg"]:
        assert ext in supported

    def _fake_ai(_png_bytes: bytes) -> ImageAIExtractionResult:
        return ImageAIExtractionResult(
            provider="ollama",
            model="qwen-vision-test",
            payload={
                "document_type": "payment_receipt",
                "summary": "Payment screenshot showing transfer TXN551199.",
                "important_text": "2026-12-01T10:15:00Z From suspect@fraud.test to +91 98765 43210 TXN551199 via 203.0.113.88 https://pay.fraud.test/p",
                "text_blocks": [
                    "From: suspect@fraud.test",
                    "Phone: +91 98765 43210",
                    "Reference: TXN551199",
                ],
                "key_fields": {
                    "sender_email": "suspect@fraud.test",
                    "transaction_id": "TXN551199",
                    "ip_address": "203.0.113.88",
                    "timestamp": "2026-12-01T10:15:00Z",
                },
                "identifiers": {
                    "emails": ["suspect@fraud.test"],
                    "phones": ["+91 98765 43210"],
                    "ip_addresses": ["203.0.113.88"],
                    "urls": ["https://pay.fraud.test/p"],
                    "transaction_ids": ["TXN551199"],
                    "other_ids": [],
                },
                "timestamps": ["2026-12-01T10:15:00Z"],
            },
        )

    monkeypatch.setattr(pipeline_service, "extract_image_text_with_ai", _fake_ai)

    svg_bytes = b'<svg xmlns="http://www.w3.org/2000/svg" width="200" height="80"><text x="10" y="40">TXN551199</text></svg>'
    upload_files = [
        ("files", ("shot.png", _make_image_bytes("PNG"), "image/png")),
        ("files", ("photo.jpg", _make_image_bytes("JPEG"), "image/jpeg")),
        ("files", ("chat.webp", _make_image_bytes("WEBP"), "image/webp")),
        ("files", ("anim.gif", _make_image_bytes("GIF"), "image/gif")),
        ("files", ("scan.bmp", _make_image_bytes("BMP"), "image/bmp")),
        ("files", ("doc.tiff", _make_image_bytes("TIFF"), "image/tiff")),
        ("files", ("icon.ico", _make_image_bytes("ICO"), "image/x-icon")),
        ("files", ("modern.avif", _make_image_bytes("AVIF"), "image/avif")),
        ("files", ("diagram.svg", svg_bytes, "image/svg+xml")),
    ]
    upload_resp = client.post(f"/api/v1/cases/{case_id}/evidence/images", files=upload_files, headers=headers)
    assert upload_resp.status_code == 202
    assert upload_resp.json()["data"]["counts"] == {"accepted": 9, "rejected": 0}

    ev_list = client.get(f"/api/v1/cases/{case_id}/evidence", headers=headers).json()["data"]
    assert len(ev_list) == 9
    assert all(item["source_type"] == "IMAGE_AI" for item in ev_list)
    assert all(item["has_extracted_json"] is True for item in ev_list)
    assert all(item["status"] in {"PROCESSED", "PARTIAL"} for item in ev_list)

    first = ev_list[0]
    json_resp = client.get(f"/api/v1/cases/{case_id}/evidence/{first['id']}/extracted-json", headers=headers)
    assert json_resp.status_code == 200
    payload = json_resp.json()["data"]
    assert payload["filename"].endswith(".extracted.json")
    assert payload["content"]["schema_version"] == "cybertrace-image-json-v1"
    assert payload["content"]["ai_extraction"]["provider"] == "ollama"
    assert payload["content"]["key_fields"]["transaction_id"] == "TXN551199"

    dl_resp = client.get(f"/api/v1/cases/{case_id}/evidence/{first['id']}/extracted-json?download=1", headers=headers)
    assert dl_resp.status_code == 200
    assert dl_resp.headers["content-type"].startswith("application/json")
    assert "attachment;" in dl_resp.headers["content-disposition"]
    parsed_download = json.loads(dl_resp.content.decode("utf-8"))
    assert parsed_download["source_image"]["filename"] == first["original_filename"]

    entities = client.get(f"/api/v1/cases/{case_id}/entities", headers=headers).json()["data"]
    assert {"EMAIL", "PHONE", "IPV4", "URL", "TRANSACTION_ID"}.issubset({item["entity_type"] for item in entities})

    events = client.get(f"/api/v1/cases/{case_id}/events", headers=headers).json()["data"]
    assert events
    assert all(item["event_time"].startswith("2026-12-01T10:15:00") for item in events)


def test_image_upload_rejects_disallowed_and_spoofed_files_and_supports_retry(isolated_image_client, monkeypatch):
    client = isolated_image_client
    headers = _auth_headers(client)
    case_id = client.post(
        "/api/v1/cases",
        json={"title": "Image Validation Case", "incident_type": "Phishing", "priority": "MEDIUM"},
        headers=headers,
    ).json()["data"]["id"]

    for filename, data, expected_code in [
        ("malware.exe", b"MZ...", "EVIDENCE_UNSUPPORTED_IMAGE_TYPE"),
        ("page.html", b"<html>bad</html>", "EVIDENCE_UNSUPPORTED_IMAGE_TYPE"),
        ("notes.txt", b"hello", "EVIDENCE_UNSUPPORTED_IMAGE_TYPE"),
        ("empty.png", b"", "EVIDENCE_EMPTY"),
        ("spoofed.png", b"not actually a png", "EVIDENCE_SIGNATURE_MISMATCH"),
        ("spoofed.svg", b"<html>not svg</html>", "EVIDENCE_SIGNATURE_MISMATCH"),
    ]:
        res = client.post(
            f"/api/v1/cases/{case_id}/evidence/images",
            files={"files": (filename, data, "application/octet-stream")},
            headers=headers,
        )
        assert res.status_code in {400, 415}, filename
        assert res.json()["error"]["code"] == expected_code, filename

    def _fail_ai(_png_bytes: bytes) -> ImageAIExtractionResult:
        raise ImageAIExtractionError("AI_PROVIDER_UNAVAILABLE", "AI provider offline.")

    monkeypatch.setattr(pipeline_service, "extract_image_text_with_ai", _fail_ai)
    res = client.post(
        f"/api/v1/cases/{case_id}/evidence/images",
        files={"files": ("receipt.png", _make_image_bytes("PNG"), "image/png")},
        headers=headers,
    )
    assert res.status_code == 202
    ev_id = res.json()["data"]["accepted"][0]["evidence"]["id"]
    failed_ev = client.get(f"/api/v1/cases/{case_id}/evidence/{ev_id}", headers=headers).json()["data"]
    assert failed_ev["status"] == "FAILED"
    assert failed_ev["failure_code"] == "AI_PROVIDER_UNAVAILABLE"

    def _ok_ai(_png_bytes: bytes) -> ImageAIExtractionResult:
        return ImageAIExtractionResult(
            provider="ollama",
            model="qwen-vision-test",
            payload={
                "document_type": "receipt",
                "summary": "Recovered receipt",
                "important_text": "TXN998877",
                "text_blocks": ["TXN998877"],
                "key_fields": {"txn": "TXN998877"},
                "identifiers": {"emails": [], "phones": [], "ip_addresses": [], "urls": [], "transaction_ids": ["TXN998877"], "other_ids": []},
                "timestamps": [],
            },
        )

    monkeypatch.setattr(pipeline_service, "extract_image_text_with_ai", _ok_ai)
    retry_resp = client.post(f"/api/v1/cases/{case_id}/evidence/{ev_id}/retry", headers=headers)
    assert retry_resp.status_code == 202
    recovered = client.get(f"/api/v1/cases/{case_id}/evidence/{ev_id}", headers=headers).json()["data"]
    assert recovered["status"] in {"PROCESSED", "PARTIAL"}
    assert recovered["has_extracted_json"] is True

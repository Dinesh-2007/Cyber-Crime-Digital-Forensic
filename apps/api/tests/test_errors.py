from fastapi.testclient import TestClient

from app.main import app


def test_auth_error_uses_common_envelope():
    response = TestClient(app).post("/api/v1/auth/login", json={"email": "bad@example.test", "password": "wrong"})
    assert response.status_code == 401
    payload = response.json()
    assert payload["error"]["code"] == "INVALID_CREDENTIALS"
    assert payload["error"]["request_id"]
    assert "message" in payload["error"]

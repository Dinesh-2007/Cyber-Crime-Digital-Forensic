from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import DEMO_EMAIL, DEMO_PASSWORD, JWT_SECRET

bearer = HTTPBearer(auto_error=False)


def _encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode().rstrip("=")


def _decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def create_access_token(subject: str, role: str = "INVESTIGATOR", lifetime_seconds: int = 8 * 60 * 60) -> str:
    header = _encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    payload = _encode(
        json.dumps({"sub": subject, "role": role, "exp": int(time.time()) + lifetime_seconds}, separators=(",", ":")).encode()
    )
    signing_input = f"{header}.{payload}".encode()
    signature = _encode(hmac.new(JWT_SECRET.encode(), signing_input, hashlib.sha256).digest())
    return f"{header}.{payload}.{signature}"


def verify_credentials(email: str, password: str) -> bool:
    email_ok = hmac.compare_digest(email.strip().lower(), DEMO_EMAIL)
    password_ok = hmac.compare_digest(password, DEMO_PASSWORD)
    return email_ok and password_ok


def require_user(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> dict:
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail={"code": "AUTH_REQUIRED", "message": "Sign in to continue."})
    try:
        header, payload, supplied = credentials.credentials.split(".", 2)
        signing_input = f"{header}.{payload}".encode()
        expected = _encode(hmac.new(JWT_SECRET.encode(), signing_input, hashlib.sha256).digest())
        if not hmac.compare_digest(supplied, expected):
            raise ValueError("bad signature")
        claims = json.loads(_decode(payload))
        if int(claims.get("exp", 0)) <= int(time.time()):
            raise ValueError("expired")
        if claims.get("role") not in {"ADMIN", "INVESTIGATOR", "VIEWER"}:
            raise ValueError("invalid role")
        return claims
    except (ValueError, TypeError, json.JSONDecodeError):
        raise HTTPException(
            status_code=401, detail={"code": "SESSION_EXPIRED", "message": "Your session has expired. Sign in again."}
        ) from None


def require_investigator(user: dict = Depends(require_user)) -> dict:
    if user.get("role") not in {"ADMIN", "INVESTIGATOR"}:
        raise HTTPException(status_code=403, detail={"code": "ACCESS_DENIED", "message": "Investigator access is required."})
    return user

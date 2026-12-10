from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any

import httpx

from app import config as app_config

VT_BASE_URL = "https://www.virustotal.com/api/v3"
VT_MAX_UPLOAD_BYTES = 32 * 1024 * 1024  # 32 MiB standard VirusTotal upload limit


def _vt_settings() -> tuple[str, bool, float]:
    api_key = os.getenv("VIRUSTOTAL_API_KEY")
    if api_key is None:
        api_key = getattr(app_config, "VIRUSTOTAL_API_KEY", "")
    enabled_env = os.getenv("VIRUSTOTAL_ENABLED")
    if enabled_env is not None:
        enabled = enabled_env.strip().lower() in {"1", "true", "yes", "on"}
    else:
        enabled = bool(getattr(app_config, "VIRUSTOTAL_ENABLED", True))
    timeout_env = os.getenv("VIRUSTOTAL_TIMEOUT_SECONDS")
    if timeout_env is not None:
        try:
            timeout = float(timeout_env)
        except ValueError:
            timeout = 15.0
    else:
        timeout = float(getattr(app_config, "VIRUSTOTAL_TIMEOUT_SECONDS", 15.0))
    return (api_key or "").strip(), enabled, max(1.0, timeout)


def _is_httpx_mocked() -> bool:
    return getattr(httpx.get, "__module__", "") != "httpx._api" or getattr(httpx.post, "__module__", "") != "httpx._api"


def _should_skip_in_test(allow_in_test: bool) -> bool:
    if allow_in_test or os.getenv("VIRUSTOTAL_ALLOW_IN_TEST") == "1":
        return False
    if os.getenv("PYTEST_CURRENT_TEST") and not _is_httpx_mocked():
        return True
    return False


def _vt_gui_link(sha256: str) -> str:
    return f"https://www.virustotal.com/gui/file/{sha256.lower()}"


def _base_result(sha256: str, status: str, *, filename: str | None = None, error: str | None = None) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    report: dict[str, Any] = {
        "sha256": sha256.lower(),
        "filename": filename,
        "vt_link": _vt_gui_link(sha256),
        "checked_at": now.isoformat(),
    }
    if error:
        report["error"] = error
    return {
        "vt_status": status,
        "vt_malicious_count": 0,
        "vt_suspicious_count": 0,
        "vt_harmless_count": 0,
        "vt_undetected_count": 0,
        "vt_timeout_count": 0,
        "vt_link": _vt_gui_link(sha256),
        "vt_report": report,
        "checked_at": now,
    }


def _parse_analysis_attributes(sha256: str, attrs: dict[str, Any], *, filename: str | None = None) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    stats = attrs.get("last_analysis_stats") or attrs.get("stats") or {}
    malicious = int(stats.get("malicious") or 0)
    suspicious = int(stats.get("suspicious") or 0)
    harmless = int(stats.get("harmless") or 0)
    undetected = int(stats.get("undetected") or 0)
    timeout_cnt = int(stats.get("timeout") or 0)

    if malicious > 0:
        vt_status = "MALICIOUS"
    elif suspicious > 0:
        vt_status = "SUSPICIOUS"
    else:
        vt_status = "CLEAN"

    raw_results = attrs.get("last_analysis_results") or attrs.get("results") or {}
    flagging_engines: list[dict[str, Any]] = []
    if isinstance(raw_results, dict):
        for engine_name, details in raw_results.items():
            if not isinstance(details, dict):
                continue
            category = str(details.get("category") or "").lower()
            if category in {"malicious", "suspicious"}:
                flagging_engines.append(
                    {
                        "engine": str(details.get("engine_name") or engine_name),
                        "category": category,
                        "result": details.get("result"),
                        "method": details.get("method"),
                    }
                )
        flagging_engines.sort(key=lambda item: (0 if item["category"] == "malicious" else 1, item["engine"].lower()))
        flagging_engines = flagging_engines[:15]

    vt_link = _vt_gui_link(sha256)
    report: dict[str, Any] = {
        "sha256": sha256.lower(),
        "filename": filename,
        "vt_link": vt_link,
        "reputation": attrs.get("reputation"),
        "meaningful_name": attrs.get("meaningful_name"),
        "popular_threat_classification": attrs.get("popular_threat_classification"),
        "last_analysis_stats": {
            "malicious": malicious,
            "suspicious": suspicious,
            "harmless": harmless,
            "undetected": undetected,
            "timeout": timeout_cnt,
        },
        "flagging_engines": flagging_engines,
        "checked_at": now.isoformat(),
    }

    return {
        "vt_status": vt_status,
        "vt_malicious_count": malicious,
        "vt_suspicious_count": suspicious,
        "vt_harmless_count": harmless,
        "vt_undetected_count": undetected,
        "vt_timeout_count": timeout_cnt,
        "vt_link": vt_link,
        "vt_report": report,
        "checked_at": now,
    }


def check_file_hash(
    sha256: str,
    filename: str | None = None,
    *,
    allow_in_test: bool = False,
) -> dict[str, Any]:
    """Query VirusTotal v3 /files/{sha256} without ever raising on HTTP/network errors."""
    cleaned_hash = (sha256 or "").strip().lower()
    if not cleaned_hash:
        return _base_result("", "ERROR", filename=filename, error="Missing SHA-256 hash.")

    if _should_skip_in_test(allow_in_test):
        return _base_result(cleaned_hash, "SKIPPED_IN_TEST", filename=filename)

    api_key, enabled, timeout = _vt_settings()
    if not enabled:
        return _base_result(cleaned_hash, "DISABLED", filename=filename)
    if not api_key:
        return _base_result(cleaned_hash, "UNCONFIGURED", filename=filename, error="VIRUSTOTAL_API_KEY is not configured.")

    try:
        resp = httpx.get(
            f"{VT_BASE_URL}/files/{cleaned_hash}",
            headers={"x-apikey": api_key, "Accept": "application/json"},
            timeout=timeout,
        )
    except httpx.TimeoutException:
        return _base_result(cleaned_hash, "ERROR", filename=filename, error="VirusTotal hash lookup timed out.")
    except httpx.HTTPError as exc:
        return _base_result(cleaned_hash, "ERROR", filename=filename, error=f"VirusTotal request failed: {type(exc).__name__}.")
    except Exception as exc:
        return _base_result(cleaned_hash, "ERROR", filename=filename, error=f"VirusTotal lookup error: {type(exc).__name__}.")

    if resp.status_code == 200:
        try:
            body = resp.json()
            attrs = ((body.get("data") or {}).get("attributes")) or {}
            return _parse_analysis_attributes(cleaned_hash, attrs, filename=filename)
        except Exception as exc:
            return _base_result(
                cleaned_hash, "ERROR", filename=filename, error=f"Invalid VirusTotal response payload: {type(exc).__name__}."
            )
    if resp.status_code == 404:
        return _base_result(cleaned_hash, "NOT_FOUND_IN_VT", filename=filename)
    if resp.status_code == 429:
        return _base_result(cleaned_hash, "RATE_LIMITED", filename=filename, error="VirusTotal API rate limit exceeded.")
    if resp.status_code in {401, 403}:
        return _base_result(cleaned_hash, "ERROR", filename=filename, error=f"VirusTotal authentication failed (HTTP {resp.status_code}).")
    return _base_result(cleaned_hash, "ERROR", filename=filename, error=f"VirusTotal returned HTTP {resp.status_code}.")


def submit_file_for_scan(
    file_bytes: bytes,
    filename: str,
    sha256: str,
    *,
    allow_in_test: bool = False,
) -> dict[str, Any]:
    """Submit a file (<= 32 MiB) to VirusTotal v3 /files and poll /analyses/{id} once."""
    cleaned_hash = (sha256 or "").strip().lower()
    if _should_skip_in_test(allow_in_test):
        return _base_result(cleaned_hash, "SKIPPED_IN_TEST", filename=filename)

    api_key, enabled, timeout = _vt_settings()
    if not enabled:
        return _base_result(cleaned_hash, "DISABLED", filename=filename)
    if not api_key:
        return _base_result(cleaned_hash, "UNCONFIGURED", filename=filename, error="VIRUSTOTAL_API_KEY is not configured.")
    if len(file_bytes) > VT_MAX_UPLOAD_BYTES:
        return _base_result(
            cleaned_hash,
            "ERROR",
            filename=filename,
            error=f"File exceeds standard VirusTotal 32 MiB upload limit ({len(file_bytes)} bytes).",
        )

    try:
        resp = httpx.post(
            f"{VT_BASE_URL}/files",
            headers={"x-apikey": api_key, "Accept": "application/json"},
            files={"file": (filename, file_bytes, "application/octet-stream")},
            timeout=timeout,
        )
    except httpx.TimeoutException:
        return _base_result(cleaned_hash, "ERROR", filename=filename, error="VirusTotal file upload timed out.")
    except httpx.HTTPError as exc:
        return _base_result(cleaned_hash, "ERROR", filename=filename, error=f"VirusTotal upload failed: {type(exc).__name__}.")
    except Exception as exc:
        return _base_result(cleaned_hash, "ERROR", filename=filename, error=f"VirusTotal upload error: {type(exc).__name__}.")

    if resp.status_code == 429:
        return _base_result(cleaned_hash, "RATE_LIMITED", filename=filename, error="VirusTotal API rate limit exceeded.")
    if resp.status_code in {401, 403}:
        return _base_result(cleaned_hash, "ERROR", filename=filename, error=f"VirusTotal authentication failed (HTTP {resp.status_code}).")
    if resp.status_code not in {200, 201, 202}:
        return _base_result(cleaned_hash, "ERROR", filename=filename, error=f"VirusTotal upload returned HTTP {resp.status_code}.")

    try:
        analysis_id = str(((resp.json().get("data") or {}).get("id")) or "").strip()
    except Exception:
        analysis_id = ""

    if not analysis_id:
        queued = _base_result(cleaned_hash, "SCAN_QUEUED", filename=filename)
        queued["vt_report"]["analysis_status"] = "queued"
        return queued

    try:
        analysis_resp = httpx.get(
            f"{VT_BASE_URL}/analyses/{analysis_id}",
            headers={"x-apikey": api_key, "Accept": "application/json"},
            timeout=timeout,
        )
        if analysis_resp.status_code == 200:
            attrs = ((analysis_resp.json().get("data") or {}).get("attributes")) or {}
            status_val = str(attrs.get("status") or "").lower()
            if status_val == "completed":
                parsed = _parse_analysis_attributes(cleaned_hash, attrs, filename=filename)
                parsed["vt_report"]["analysis_id"] = analysis_id
                return parsed
    except Exception:
        pass

    queued = _base_result(cleaned_hash, "SCAN_QUEUED", filename=filename)
    queued["vt_report"]["analysis_id"] = analysis_id
    queued["vt_report"]["analysis_status"] = "queued"
    return queued

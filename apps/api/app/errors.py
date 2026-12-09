import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("cybertrace.api")


def _request_id(request: Request) -> str:
    return getattr(request.state, "request_id", str(uuid.uuid4()))


def _envelope(code: str, message: str, request_id: str, details: dict | list | None = None, retryable: bool = False) -> dict:
    return {
        "error": {"code": code, "message": message, "details": details or {}, "request_id": request_id, "retryable": retryable}
    }


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        detail = exc.detail
        if isinstance(detail, dict):
            code = str(detail.get("code", f"HTTP_{exc.status_code}"))
            message = str(detail.get("message", "The request could not be completed."))
            extra = detail.get("details", {})
        else:
            code = {
                401: "AUTH_REQUIRED",
                403: "ACCESS_DENIED",
                404: "NOT_FOUND",
                409: "CONFLICT",
                413: "PAYLOAD_TOO_LARGE",
                415: "UNSUPPORTED_MEDIA_TYPE",
            }.get(exc.status_code, f"HTTP_{exc.status_code}")
            message = str(detail) if isinstance(detail, str) else "The request could not be completed."
            extra = {}
        return JSONResponse(
            status_code=exc.status_code,
            content=_envelope(code, message, _request_id(request), extra, retryable=exc.status_code in {429, 500, 503}),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        errors = [
            {
                "field": ".".join(str(part) for part in issue.get("loc", []) if part != "body"),
                "message": issue.get("msg", "Invalid value"),
            }
            for issue in exc.errors()
        ]
        return JSONResponse(
            status_code=422, content=_envelope("VALIDATION_ERROR", "Review the highlighted fields.", _request_id(request), errors)
        )

    @app.exception_handler(Exception)
    async def unhandled_error(request: Request, exc: Exception):
        request_id = _request_id(request)
        logger.exception("Unhandled request failure request_id=%s", request_id)
        return JSONResponse(
            status_code=500,
            content=_envelope(
                "INTERNAL_ERROR",
                "Something went wrong. Retry the request or share the request ID with an administrator.",
                request_id,
                retryable=True,
            ),
        )

import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api import auth, cases, entities, evaluations, evidence, findings, general, graph, reports, search, timeline
from app.config import CORS_ORIGINS
from app.errors import install_error_handlers

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
app = FastAPI(
    title="CyberTrace AI",
    version="1.0.0",
    description="Evidence-backed cybercrime investigation and digital evidence correlation API",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
)


@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
    request.state.request_id = request_id
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response


install_error_handlers(app)
app.include_router(auth.router, prefix="/api/v1")
app.include_router(general.router, prefix="/api/v1")
app.include_router(cases.router, prefix="/api/v1")
app.include_router(evidence.router, prefix="/api/v1")
app.include_router(entities.router, prefix="/api/v1")
app.include_router(graph.router, prefix="/api/v1")
app.include_router(timeline.router, prefix="/api/v1")
app.include_router(findings.router, prefix="/api/v1")
app.include_router(reports.router, prefix="/api/v1")
app.include_router(search.router, prefix="/api/v1")
app.include_router(evaluations.router, prefix="/api/v1")


@app.get("/health/live", tags=["health"])
def live():
    return {"data": {"status": "live"}}


@app.get("/health/ready", tags=["health"])
def ready():
    from sqlalchemy import text

    from app.db import engine

    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    return {"data": {"status": "ready"}}

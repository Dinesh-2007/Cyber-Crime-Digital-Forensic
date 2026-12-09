# CyberTrace AI

Evidence-backed cybercrime investigation workspace. CyberTrace AI ingests supported evidence files, extracts normalized entities, preserves source-level provenance, builds deterministic relationships, reconstructs timestamped events, flags explainable investigative leads, and generates traceable reports.

## What is implemented

- Case creation, live dashboard metrics and evidence/entity breakdown charts, and case overview split-pane workspace.
- Collapsible workspace sidebar with case selector, live API readiness badge (`/api/v1/health/ready`), light/dark theme toggle, responsive mobile drawer, and `Ctrl+K` / `⌘K` global command search (`/api/v1/search`).
- Multi-file uploads with extension/size validation, SHA-256, per-file processing jobs, retries, and isolated storage.
- Parsers for TXT, LOG, CSV, JSON, XLSX, PDF, and EML.
- Deterministic extraction and normalization for email, phone, IPv4, IPv6, URL, and transaction IDs, with occurrence offsets and chunk references.
- Exact record co-occurrence relationships with evidence support, a Cytoscape graph with layout switching and PNG/JSON export, and an accessible relationship table.
- Timestamp extraction and a source-linked timeline.
- Deterministic findings with evidence references and review state.
- Versioned JSON report snapshots and evaluation metrics (entity P/R/F1, relationship accuracy, timeline ordering accuracy, average processing time/file, evidence retrieval %, and report traceability %) loaded only by the explicit evaluation workflow.
- FastAPI API (`/api/v1/health/live`, `/api/v1/health/ready`, `/api/v1/search`, case/evidence/analysis/report/evaluation routes), SQLAlchemy models, Alembic migration, SQLite local mode, PostgreSQL Docker mode, and a React/TypeScript frontend.

All demo evidence is synthetic. Findings are investigative leads and do not establish guilt. There is no generative AI or cross-case correlation.

## Architecture

`apps/api` contains the FastAPI service, SQLAlchemy persistence, parsers, extraction, correlation, timeline, findings, reporting, and evaluation. `apps/web` is a React/TypeScript/Vite client. Uploads are stored under `storage/` outside the frontend's public directory. The API stores source chunks, entity occurrences, relationships, events, and report snapshots in PostgreSQL or SQLite.

Evidence processing uses FastAPI background tasks and a fresh database session per job. This is suitable for a single-process hackathon/demo deployment; use a durable queue before running multiple API workers. Alembic owns schema creation. Ground truth is read only by the evaluation endpoint/seed workflow, never by ordinary processing.

## Prerequisites

- Python 3.12
- Node.js 20
- Docker Compose (optional, for PostgreSQL-backed setup)

## Local setup (SQLite)

```bash
cp .env.example .env
python -m venv .venv
source .venv/bin/activate
pip install -r apps/api/requirements.txt
cd apps/api
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

In another terminal:

```bash
cd apps/web
npm install
npm run dev
```

Open <http://localhost:5173>. Sign in with the local demo credentials configured in `.env` (`DEMO_EMAIL` / `DEMO_PASSWORD`). Without `DATABASE_URL`, the API stores SQLite data in the project root at `cybertrace.db`. The example `.env` uses a path relative to the API working directory shown above.

## Docker setup (PostgreSQL)

```bash
cp .env.example .env
docker compose up --build
```

Open <http://localhost:5173>. Compose runs PostgreSQL, applies Alembic migrations, then starts the API and web client. Stop with `docker compose down`; add `-v` only when you want to remove the database volume.

## Environment variables

| Name | Purpose | Default |
|---|---|---|
| `DATABASE_URL` | SQLAlchemy database URL | SQLite at the project root (`cybertrace.db`) |
| `JWT_SECRET` | HMAC key for demo sessions; replace for deployment | local development value |
| `DEMO_EMAIL` | Demo investigator login | `investigator@cybertrace.ai` |
| `DEMO_PASSWORD` | Demo investigator password | `CyberTrace-Demo-2026` |
| `CORS_ORIGINS` | Comma-separated allowed browser origins | `http://localhost:5173` |
| `STORAGE_ROOT` | Private evidence storage directory | `./storage` |
| `MAX_FILE_BYTES` | Per-file upload limit | 40 MiB |
| `MAX_FILES_PER_REQUEST` | Multi-upload limit | 10 |
| `MAX_REQUEST_BYTES` | Total upload limit | 100 MiB |

## Database and demo data

```bash
cd apps/api
alembic upgrade head
python ../../scripts/seed_demo.py
```

The seed creates three synthetic cases with TXT, CSV, JSON, XLSX, PDF, and EML examples and writes separate ground-truth JSON under `data/ground_truth/`. It is safe to run more than once; seeded cases are identified by their titles.

## Run the application

```bash
# API, from apps/api
uvicorn app.main:app --reload --port 8000

# Web, from apps/web
npm run dev
```

API docs are available at <http://localhost:8000/docs>.

## Tests and quality checks

```bash
# Backend
cd apps/api
pytest
ruff check app tests

# Frontend
cd apps/web
npm run lint
npm run build
npm run test:unit

# Browser tests (after adding Playwright browsers)
npm run e2e
```

## Evaluation

Seed the demo, open a case, then select **Evaluation** and run it. Evaluation compares stored predictions against the matching separate `data/ground_truth/<case_number>/` dataset. Unavailable denominators display as `N/A`; no placeholder metrics are generated.

Metrics include entity precision/recall/F1, relationship recall with the expected relationship denominator, pairwise timeline ordering, average processing time per completed file, evidence retrieval recall, and report traceability. The metric details include numerator/denominator and ground-truth version.

## Supported evidence types

`.txt`, `.log`, `.csv`, `.json`, `.xlsx`, `.pdf`, `.eml`. Macro-enabled documents, archives, executables, and HTML files are rejected. PDF reading-order limitations are surfaced as parser warnings. URLs found in evidence are never fetched.

## Security notes and limitations

- Uploads are extension-allowlisted, size-limited, stored under generated names outside the web root, hashed, and never executed.
- Demo authentication is one environment-configured investigator account. Use a proper identity provider, per-user authorization, audited key rotation, and a durable background queue before production use.
- The API uses a deterministic rule set and regex extraction. It is not a substitute for forensic validation or investigator review.
- Relationships are exact only when distinct identifiers co-occur in the same source chunk. No inferred relationships are currently emitted.
- The in-app report is downloadable as JSON; PDF report export and deletion are not implemented.
- Ground-truth labels are illustrative synthetic labels, not independent external benchmarks.

## Three-minute demo walkthrough

1. Sign in and open the seeded **Online Shopping Fraud** case.
2. Review the case evidence and processing states, then open **Entities** and inspect an entity's source occurrences.
3. Open **Graph**, select a supported edge, and follow its evidence reference.
4. Open **Timeline** and **Patterns** to inspect source-linked events and rule explanations.
5. Generate a versioned report and open **Evaluation** to compute metrics against the separate synthetic ground truth.
6. Create a new case and upload a supported evidence file to demonstrate the non-seeded workflow.

## API

All application routes use `/api/v1`. See `docs/api-contract.md`; OpenAPI is generated at `/openapi.json` by FastAPI.

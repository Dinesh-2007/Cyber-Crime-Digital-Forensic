# Architecture

## Runtime components

- **React + TypeScript + Vite** provides the investigator workspace and Cytoscape graph.
- **FastAPI** serves `/api/v1`, validates requests, enforces the configured demo session, and exposes OpenAPI.
- **SQLAlchemy 2** persists cases, evidence, processing jobs, parsed chunks, occurrences, entities, relationships, support, events, findings, report snapshots, audit events, and evaluation runs.
- **Alembic** owns the schema revision. PostgreSQL is used by Compose; SQLite is used by default for local development.
- **Private local storage** stores original evidence under generated UUID names outside the web root.

## Evidence provenance

The persisted trace chain is:

`Evidence → EvidenceChunk → EntityOccurrence → CanonicalEntity → Relationship → RelationshipSupport → Finding → Report`

Events link directly to the evidence and chunk that supplied the timestamp. Extraction keeps the original string and character offsets alongside normalized values. Canonical entities are unique only within a case and entity type.

## Processing and idempotency

An upload writes the original to a private generated path, computes SHA-256, creates an evidence row and job, and returns without waiting for parsing. FastAPI's background task opens its own SQLAlchemy session. Parser output is deterministic. A retry creates a new job and preserves earlier job attempts. Reprocessing replaces that evidence's derived chunks, occurrences, and events, recalculates canonical occurrence counts, and rebuilds case-level relationships and rule findings from remaining persisted source records.

The built-in task adapter runs in the API process. Use a durable queue and worker service before scaling to multiple API processes.

## Relationships and findings

The current graph emits an exact `CO_OCCURS_IN_RECORD` relationship only when two different canonical identifiers appear in the same parsed chunk. Each edge points to supporting chunks. An identifier appearing in multiple evidence files is visible through its evidence count and may trigger a rule finding; the graph does not invent a second identifier to connect those appearances. No inferred edge is emitted.

Current deterministic finding rules are `R001_REUSED_CONTACT`, `R002_REUSED_URL`, `R003_SHARED_IP`, `R005_REPEATED_FAILED_LOGIN`, and `R006_TRANSACTION_REFERENCE_CROSS_SOURCE`. Findings persist their rule ID, explanation, status, and source support.

## Ground truth boundary

Ordinary parsing, extraction, correlation, graph, report generation, and search do not load ground-truth files. The explicit evaluation service loads the matching `data/ground_truth/<case_number>/` dataset. Demo seed labels are authored separately from the source files and are only used by evaluation.

## API errors and request IDs

The middleware assigns or accepts `X-Request-ID`. API failures share an `error` envelope with code, message, details, request ID, and retryable flag. Unexpected errors are logged with the request ID; source content is not added to logs or error responses.

# API contract

API prefix: `/api/v1`. Application endpoints require a bearer token returned by `POST /auth/login`. Success responses contain `data`; list endpoints also contain `meta` pagination information. Failures use `{ "error": { "code", "message", "details", "request_id", "retryable" } }`.

## Routes

| Method | Route | Purpose |
|---|---|---|
| GET | `/health/live` | Liveness probe (no auth) |
| GET | `/health/ready` | Readiness probe with DB connectivity check (no auth) |
| POST | `/auth/login` | Create an investigator session |
| GET | `/auth/me` | Read current session identity |
| GET | `/dashboard` | Live case/evidence/processing summary |
| GET | `/search` | Global search across cases, entities, and parsed chunks |
| GET, POST | `/cases` | List or create cases |
| GET, PATCH | `/cases/{case_id}` | Read or update a case |
| GET | `/cases/{case_id}/summary` | Case overview aggregates |
| GET, POST | `/cases/{case_id}/evidence` | List evidence or accept multiple files |
| GET | `/cases/{case_id}/evidence/{evidence_id}` | Evidence metadata |
| GET | `/cases/{case_id}/evidence/{evidence_id}/content` | Safe parsed chunk preview |
| GET | `/cases/{case_id}/evidence/{evidence_id}/raw` | Download original evidence |
| POST | `/cases/{case_id}/evidence/{evidence_id}/retry` | Queue a new processing attempt |
| GET | `/cases/{case_id}/jobs` | Per-attempt job history |
| GET | `/cases/{case_id}/entities` | Search/filter canonical entities |
| GET | `/cases/{case_id}/entities/{entity_id}` | Entity detail |
| GET | `/cases/{case_id}/entities/{entity_id}/occurrences` | Source occurrences |
| GET | `/cases/{case_id}/graph` | NetworkX graph DTO, with link/type/evidence filters |
| GET | `/cases/{case_id}/relationships` | Supported relationship list |
| GET | `/cases/{case_id}/relationships/{relationship_id}` | Relationship supports |
| GET | `/cases/{case_id}/events` | Sorted timestamped source events |
| GET, PATCH | `/cases/{case_id}/findings` and `/{finding_id}` | Read or review rule findings |
| GET, POST | `/cases/{case_id}/reports` | List or generate report snapshots |
| GET | `/cases/{case_id}/reports/{report_id}` | Read saved report |
| GET | `/cases/{case_id}/search` | Search source chunks and entity values |
| GET, POST | `/cases/{case_id}/evaluations` | List or explicitly run ground-truth evaluation |
| GET | `/cases/{case_id}/evaluations/{evaluation_run_id}` | Read evaluation result |

Health endpoints `/api/v1/health/live` and `/api/v1/health/ready` (plus compatibility root aliases `/health/live` and `/health/ready`) do not require authentication. `/api/v1/health/ready` verifies database connectivity and returns HTTP `503` with the standard error envelope if unavailable. OpenAPI is available at `/openapi.json` and `/docs`.

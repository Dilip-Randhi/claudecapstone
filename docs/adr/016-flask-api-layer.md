# ADR-016: Flask for the HTTP API layer

- **Status:** Accepted (human decision 2026-12-22: port the API layer to Flask)
- **Date:** 2026-12-22
- **Owner role:** B

## Context

The Read API and command endpoints in `backend/api/` were built with FastAPI (ADR-006 only forbids FastAPI/Dagster imports in `src/posrecon`). The product requirement is a Python Flask backend behind a React frontend. About 30 endpoints, role gating (viewer, approver, admin), RFC 9457 problem+json, cursor pagination and a committed OpenAPI file depend on FastAPI features.

## Decision

Rewrite only `backend/api/` as a Flask application factory with blueprints. The `/api/v1` contract, JWT roles, problem+json bodies and SQL access stay identical; `src/posrecon` is not touched. Request validation uses Pydantic v2 models (already a dependency). The OpenAPI document is generated from the same route table (library to be confirmed when the port starts) and the drift test is kept. The server is served by waitress on Windows and gunicorn in containers.

## Alternatives considered (rejected)

- **Keep FastAPI** — no rewrite risk, but does not meet the stated Flask requirement.
- **Flask without a schema layer** — less code, but drops request validation and the OpenAPI drift check.

## Consequences

- Every route is rewritten; the 30 API tests move to `app.test_client()`.
- CLAUDE.md stack list and ADR-006 wording are updated; `fastapi`/`uvicorn` leave `pyproject.toml` once the port passes.
- Core boundary rule is unchanged: no Flask import in `src/posrecon` (ruff TID251 to be extended).

## Related

ADR-005, ADR-006, ADR-012; `docs/api-contract.md`.

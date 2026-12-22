"""OpenAPI 3.1 document generated from the route registry (``backend.api.routing.ROUTES``).

The document is committed as ``docs/openapi.json``; regenerate with ``python scripts/gen_openapi.py`` and the
drift test (``test_openapi_is_committed_and_has_no_drift``) keeps it honest.
"""

from __future__ import annotations

import re
from typing import Any

from backend.api.routing import ROUTES, RouteInfo

_PATH_ARG = re.compile(r"\{(\w+)\}")
_PROBLEM = {"$ref": "#/components/schemas/Problem"}
_PROBLEMS = {
    "401": "Missing or invalid token",
    "403": "Role not allowed",
    "404": "Not found",
    "422": "Validation failed",
    "503": "Service unavailable",
}


def _operation(r: RouteInfo, schemas: dict[str, Any]) -> dict[str, Any]:
    params: list[dict[str, Any]] = [
        {
            "name": name, "in": "path", "required": True,
            "schema": {"type": "integer" if name.endswith("_id") else "string"},
        }
        for name in _PATH_ARG.findall(r.path)
    ]  # fmt: skip
    for name, p in r.query.items():
        params.append(
            {"name": name, "in": "query", "required": p.required, "schema": p.adapter.json_schema()}
        )
    op: dict[str, Any] = {
        "summary": r.summary,
        "operationId": r.method.lower() + re.sub(r"\W+", "_", _PATH_ARG.sub(r"\1", r.path)),
        "parameters": params,
        "responses": {str(r.status): {"description": "Success"}},
    }
    if r.body is not None:
        schema = r.body.model_json_schema(ref_template="#/components/schemas/{model}")
        schemas.update(schema.pop("$defs", {}))
        schemas[r.body.__name__] = schema
        op["requestBody"] = {
            "required": True,
            "content": {"application/json": {"schema": {"$ref": f"#/components/schemas/{r.body.__name__}"}}},
        }  # fmt: skip
    if r.role:
        op["security"] = [{"bearerAuth": []}]
        op["x-required-role"] = r.role
    for code, text_ in _PROBLEMS.items():
        if (code in ("401", "403") and not r.role) or (code == "422" and not (r.query or r.body)):
            continue
        op["responses"][code] = {
            "description": text_, "content": {"application/problem+json": {"schema": _PROBLEM}}
        }  # fmt: skip
    return op


def build_openapi() -> dict[str, Any]:
    schemas: dict[str, Any] = {
        "Problem": {
            "type": "object",
            "title": "Problem",
            "description": "RFC 9457 problem+json",
            "required": ["type", "title", "status", "detail", "instance"],
            "properties": {
                "type": {"type": "string"},
                "title": {"type": "string"},
                "status": {"type": "integer"},
                "detail": {"type": "string"},
                "instance": {"type": "string"},
                "errors": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {"field": {"type": "string"}, "message": {"type": "string"}},
                    },
                },
            },
        }
    }
    paths: dict[str, dict[str, Any]] = {}
    for r in ROUTES:
        if r.documented:
            paths.setdefault(r.path, {})[r.method.lower()] = _operation(r, schemas)
    return {
        "openapi": "3.1.0",
        "info": {"title": "POS Feed Reconciliation API", "version": "1.0.0"},
        "paths": paths,
        "components": {
            "schemas": schemas,
            "securitySchemes": {
                "bearerAuth": {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"}
            },
        },
    }

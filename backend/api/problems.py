"""RFC 9457 problem+json (api-contract section 1)."""

from __future__ import annotations

import json
from typing import Any

from flask import Flask, Response, request
from pydantic import ValidationError
from werkzeug.exceptions import HTTPException

BASE = "https://posrecon.example/problems/"
TITLES = {
    "unauthorized": "Unauthorized",
    "forbidden": "Forbidden",
    "not-found": "Not found",
    "validation": "Validation failed",
    "conflict": "Conflict",
    "unavailable": "Service unavailable",
}
_BY_STATUS = {
    401: "unauthorized",
    403: "forbidden",
    404: "not-found",
    409: "conflict",
    422: "validation",
    503: "unavailable",
}


class Problem(Exception):
    def __init__(
        self, status: int, slug: str, detail: str, errors: list[dict[str, str]] | None = None
    ) -> None:
        super().__init__(detail)
        self.status, self.slug, self.detail, self.errors = status, slug, detail, errors


def _response(status: int, slug: str, detail: str, errors: Any = None) -> Response:
    body: dict[str, Any] = {
        "type": BASE + slug, "title": TITLES.get(slug, slug), "status": status, "detail": detail,
        "instance": request.path,
    }  # fmt: skip
    if errors:
        body["errors"] = errors
    return Response(json.dumps(body), status=status, mimetype="application/problem+json")


def validation_errors(exc: ValidationError) -> list[dict[str, str]]:
    """Pydantic errors as ``[{field, message}]`` (``field`` is the dotted path inside the body or query)."""
    return [
        {"field": ".".join(str(p) for p in e["loc"]), "message": str(e["msg"])}
        for e in exc.errors()
    ]


def install(app: Flask) -> None:
    @app.errorhandler(Problem)
    def _problem(exc: Problem) -> Response:
        return _response(exc.status, exc.slug, exc.detail, exc.errors)

    @app.errorhandler(ValidationError)
    def _invalid(exc: ValidationError) -> Response:
        return _response(422, "validation", "request validation failed", validation_errors(exc))

    @app.errorhandler(HTTPException)
    def _http(exc: HTTPException) -> Response:
        status = exc.code or 500
        return _response(status, _BY_STATUS.get(status, "unavailable"), exc.description or exc.name)

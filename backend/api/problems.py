"""RFC 9457 problem+json (api-contract section 1)."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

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


def _response(
    request: Request, status: int, slug: str, detail: str, errors: Any = None
) -> JSONResponse:
    body: dict[str, Any] = {
        "type": BASE + slug, "title": TITLES.get(slug, slug), "status": status, "detail": detail,
        "instance": request.url.path,
    }  # fmt: skip
    if errors:
        body["errors"] = errors
    return JSONResponse(body, status_code=status, media_type="application/problem+json")


def install(app: FastAPI) -> None:
    @app.exception_handler(Problem)
    async def _problem(request: Request, exc: Problem) -> JSONResponse:
        return _response(request, exc.status, exc.slug, exc.detail, exc.errors)

    @app.exception_handler(RequestValidationError)
    async def _invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [
            {"field": ".".join(str(p) for p in e["loc"][1:]), "message": str(e["msg"])}
            for e in exc.errors()
        ]
        return _response(request, 422, "validation", "request validation failed", errors)

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return _response(
            request,
            exc.status_code,
            _BY_STATUS.get(exc.status_code, "unavailable"),
            str(exc.detail),
        )

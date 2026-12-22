"""Route registry for the Flask API: one decorator wires auth (role), query and body validation and records
the metadata the OpenAPI document is generated from (``backend.api.openapi``).

A handler receives path arguments as keyword arguments, plus ``user`` (the authenticated user), ``q`` (the
validated query dict) and ``body`` (the validated request model) when it declares them.
"""

from __future__ import annotations

import inspect
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import wraps
from typing import Any

from flask import Blueprint, jsonify, request
from pydantic import BaseModel, TypeAdapter, ValidationError

from backend.api.problems import Problem
from backend.api.security import require

_MISSING: Any = object()
_PATH_ARG = re.compile(r"\{(\w+)\}")


class Param:
    """A query parameter: a type (validated by Pydantic), an optional default, and a flag when it is required."""

    def __init__(self, tp: Any, default: Any = _MISSING) -> None:
        self.adapter: TypeAdapter[Any] = TypeAdapter(tp)
        self.default = default

    @property
    def required(self) -> bool:
        return self.default is _MISSING


def parse_query(spec: dict[str, Param]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    errors: list[dict[str, str]] = []
    for name, p in spec.items():
        raw = request.args.get(name)
        if raw is None:
            if p.required:
                errors.append({"field": name, "message": "Field required"})
            else:
                out[name] = p.default
            continue
        try:
            out[name] = p.adapter.validate_python(raw)
        except ValidationError as exc:
            errors.append({"field": name, "message": str(exc.errors()[0]["msg"])})
    if errors:
        raise Problem(422, "validation", "request validation failed", errors)
    return out


def int_arg(name: str, value: str) -> int:
    """A path id must be an integer, else 422 like any other invalid input."""
    try:
        return int(value)
    except ValueError:
        raise Problem(
            422, "validation", "request validation failed",
            [{"field": name, "message": "Input should be a valid integer"}],
        ) from None  # fmt: skip


@dataclass(frozen=True)
class RouteInfo:
    method: str
    path: str
    role: str | None
    summary: str
    status: int
    query: dict[str, Param] = field(default_factory=dict)
    body: type[BaseModel] | None = None
    documented: bool = True


ROUTES: list[RouteInfo] = []


class Router:
    """A group of routes sharing a URL prefix and (unless overridden) a minimum role; ``role=None`` is public."""

    def __init__(self, name: str, prefix: str = "", role: str | None = None) -> None:
        self.blueprint = Blueprint(name, __name__, url_prefix=prefix or None)
        self.prefix, self.role = prefix, role

    def route(
        self,
        method: str,
        path: str,
        *,
        status: int = 200,
        summary: str | None = None,
        query: dict[str, Param] | None = None,
        body: type[BaseModel] | None = None,
        documented: bool = True,
    ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        def decorate(fn: Callable[..., Any]) -> Callable[..., Any]:
            wanted = inspect.signature(fn).parameters
            role = self.role
            spec = query or {}

            @wraps(fn)
            def view(**path_args: str) -> Any:
                kwargs: dict[str, Any] = dict(path_args)
                user = require(role) if role else None  # auth first: a 401/403 beats a 422
                if "user" in wanted:
                    kwargs["user"] = user
                if "q" in wanted:
                    kwargs["q"] = parse_query(spec)
                if body is not None and "body" in wanted:
                    kwargs["body"] = body.model_validate(request.get_json(silent=True))
                return jsonify(fn(**kwargs)), status

            ROUTES.append(
                RouteInfo(
                    method,
                    self.prefix + path,
                    role,
                    summary or fn.__name__.replace("_", " ").capitalize(),
                    status,
                    spec,
                    body,
                    documented,
                )
            )
            self.blueprint.add_url_rule(
                _PATH_ARG.sub(r"<\1>", path), endpoint=fn.__name__, view_func=view, methods=[method]
            )
            return fn

        return decorate

    def get(self, path: str, **kw: Any) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        return self.route("GET", path, **kw)

    def post(self, path: str, **kw: Any) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        return self.route("POST", path, **kw)

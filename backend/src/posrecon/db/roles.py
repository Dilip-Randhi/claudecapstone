"""Application-level database roles (replaces PostgreSQL GRANTs; ADR-005 amended).

SQLite has no users or GRANTs, so least privilege is enforced per connection with the SQLite *authorizer*
callback, which the engine consults for every statement that is prepared:

* ``PIPELINE``  sole writer of business data: landing/core/recon/publish/ops tables (+ its own temp tables).
* ``API``       may INSERT only ops_command, ops_explainer_cache, audit_user_action. Never business tables.
* ``READONLY``  no writes at all (BI / analysts); the connection is also opened ``mode=ro`` + ``query_only``.
* ``ADMIN``     migrations and master-data seeding only (DDL allowed).

Non-admin roles cannot run DDL, ATTACH a second database, or change integrity pragmas.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from enum import StrEnum

Authorizer = Callable[[int, str | None, str | None, str | None, str | None], int]


class DbRole(StrEnum):
    ADMIN = "admin"
    PIPELINE = "pipeline"
    API = "api"
    READONLY = "readonly"


PIPELINE_WRITE_PREFIXES = ("landing_", "core_", "recon_", "publish_", "ops_")
API_INSERT_TABLES = frozenset({"ops_command", "ops_explainer_cache", "audit_user_action"})
IMPLICIT_TABLES = frozenset({"sqlite_sequence"})  # maintained by AUTOINCREMENT inserts

_DDL = {
    sqlite3.SQLITE_CREATE_INDEX,
    sqlite3.SQLITE_CREATE_TABLE,
    sqlite3.SQLITE_CREATE_TRIGGER,
    sqlite3.SQLITE_CREATE_VIEW,
    sqlite3.SQLITE_DROP_INDEX,
    sqlite3.SQLITE_DROP_TABLE,
    sqlite3.SQLITE_DROP_TRIGGER,
    sqlite3.SQLITE_DROP_VIEW,
    sqlite3.SQLITE_ALTER_TABLE,
    sqlite3.SQLITE_CREATE_VTABLE,
    sqlite3.SQLITE_DROP_VTABLE,
    sqlite3.SQLITE_REINDEX,
}
_TEMP_DDL = {
    sqlite3.SQLITE_CREATE_TEMP_INDEX,
    sqlite3.SQLITE_CREATE_TEMP_TABLE,
    sqlite3.SQLITE_CREATE_TEMP_TRIGGER,
    sqlite3.SQLITE_CREATE_TEMP_VIEW,
    sqlite3.SQLITE_DROP_TEMP_INDEX,
    sqlite3.SQLITE_DROP_TEMP_TABLE,
    sqlite3.SQLITE_DROP_TEMP_TRIGGER,
    sqlite3.SQLITE_DROP_TEMP_VIEW,
}
_WRITES = {sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE}
_GUARDED_PRAGMAS = {
    "foreign_keys",
    "journal_mode",
    "query_only",
    "writable_schema",
    "synchronous",
    "trusted_schema",
}


def make_authorizer(role: DbRole) -> Authorizer:
    """Build the SQLite authorizer callback implementing ``role``."""
    ok, deny = sqlite3.SQLITE_OK, sqlite3.SQLITE_DENY

    def authorize(
        action: int, arg1: str | None, arg2: str | None, dbname: str | None, source: str | None
    ) -> int:
        if role is DbRole.ADMIN:
            return ok
        if action in _WRITES:
            table = arg1 or ""
            if table in IMPLICIT_TABLES:
                return ok
            if role is DbRole.READONLY:
                return deny
            if dbname == "temp":  # session temp tables (staging); not persisted
                return ok if role is DbRole.PIPELINE else deny
            if role is DbRole.PIPELINE:
                return ok if table.startswith(PIPELINE_WRITE_PREFIXES) else deny
            if role is DbRole.API:
                return (
                    ok if (action == sqlite3.SQLITE_INSERT and table in API_INSERT_TABLES) else deny
                )
            return deny
        if action in _DDL:
            return deny
        if action in _TEMP_DDL:
            return ok if role is DbRole.PIPELINE else deny
        if action in (sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH):
            return deny
        if (
            action == sqlite3.SQLITE_PRAGMA
            and arg2 is not None
            and (arg1 or "").lower() in _GUARDED_PRAGMAS
        ):
            return deny  # setting an integrity/durability pragma at run time
        return ok

    return authorize

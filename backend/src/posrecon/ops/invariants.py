"""Global invariants I1-I6 (plan 12.4), callable after every run and in CI.

Each ``check_I*`` function is read-only and returns the list of violations (empty = holds). ``check_all`` runs
all six. In Dagster (T14) they are blocking asset checks and a violation raises INVARIANT_BROKEN (T17).

I1 note: ``recon_check_result`` rows are written only when the rule results of a store-day CHANGE (ADR-013 item 4),
so a version published by a later run (for example PROVISIONAL -> FINAL by the finalise job) has no rows of its own
run. I1 therefore uses the check results of the latest run <= the publishing run, which is exactly the result set
the publication decision was based on. See docs/open-decisions.md OD-10.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import Connection, text

from posrecon.recon.quarantine import case_invariant_violations


@dataclass(frozen=True, slots=True)
class InvariantViolation:
    invariant: str  # "I1" .. "I6"
    store_id: str | None
    business_date: str | None
    detail: str

    def __str__(self) -> str:
        where = f" {self.store_id} {self.business_date}" if self.store_id else ""
        return f"{self.invariant}{where}: {self.detail}"


def _rows(conn: Connection, sql: str) -> list[tuple[object, ...]]:
    return [tuple(r) for r in conn.execute(text(sql))]


def check_i1(conn: Connection) -> list[InvariantViolation]:
    """I1: every current version is backed by passing results for all its tills, or is a RELEASED override."""
    rows = _rows(
        conn,
        """
        WITH cur AS (
            SELECT p.store_id, p.business_date, p.version, p.tills_reported, p.is_override,
                   p.override_case_id, p.published_run_id,
                   (SELECT max(c.run_id) FROM recon_check_result c WHERE c.store_id = p.store_id
                      AND c.business_date = p.business_date AND c.run_id <= p.published_run_id) AS basis_run
            FROM publish_store_day_sales p WHERE p.superseded_at IS NULL
        )
        SELECT cur.store_id, cur.business_date, cur.version, cur.tills_reported, cur.basis_run,
               (SELECT count(DISTINCT c.till_id) FROM recon_check_result c WHERE c.run_id = cur.basis_run
                  AND c.store_id = cur.store_id AND c.business_date = cur.business_date) AS tills_checked,
               (SELECT count(*) FROM recon_check_result c WHERE c.run_id = cur.basis_run
                  AND c.store_id = cur.store_id AND c.business_date = cur.business_date AND c.passed = 0)
                  AS failed
        FROM cur
        WHERE NOT (cur.is_override = 1 AND EXISTS (SELECT 1 FROM recon_quarantine_case q
                     WHERE q.case_id = cur.override_case_id AND q.status = 'RELEASED'))
        ORDER BY cur.store_id, cur.business_date
        """,
    )
    out = []
    for store, day, version, reported, basis, checked, failed in rows:
        if basis is None or failed != 0 or checked != reported:
            out.append(
                InvariantViolation(
                    "I1",
                    str(store),
                    str(day),
                    f"v{version}: tills_reported={reported}, tills_checked={checked}, "
                    f"failed_checks={failed}, check_run={basis}",
                )
            )
    return out


def check_i2(conn: Connection) -> list[InvariantViolation]:
    """I2: exactly one current version per published store-day; versions contiguous 1..n; current = n."""
    rows = _rows(
        conn,
        """
        SELECT store_id, business_date, count(*), min(version), max(version),
               sum(superseded_at IS NULL),
               max(CASE WHEN superseded_at IS NULL THEN version END)
        FROM publish_store_day_sales GROUP BY store_id, business_date ORDER BY 1, 2
        """,
    )
    out = []
    for store, day, n, vmin, vmax, current, current_version in rows:
        if vmin != 1 or vmax != n or current != 1 or current_version != vmax:
            out.append(
                InvariantViolation(
                    "I2",
                    str(store),
                    str(day),
                    f"versions={n} min={vmin} max={vmax} current_count={current} "
                    f"current_version={current_version}",
                )
            )
    pointer = _rows(
        conn,
        """
        SELECT s.store_id, s.business_date, s.current_version,
               (SELECT max(version) FROM publish_store_day_sales p
                 WHERE p.store_id = s.store_id AND p.business_date = s.business_date) AS latest
        FROM recon_store_day_state s
        WHERE s.current_version IS NOT latest ORDER BY 1, 2
        """,
    )
    out += [
        InvariantViolation("I2", str(s), str(d), f"state.current_version={c} but latest={latest}")
        for s, d, c, latest in pointer
    ]
    return out


def check_i3(conn: Connection) -> list[InvariantViolation]:
    """I3: per version, sum(lineage net) = net_sales and sum(line_rows) = line_count (and lineage exists)."""
    rows = _rows(
        conn,
        """
        SELECT p.store_id, p.business_date, p.version, p.net_sales_paise, p.line_count,
               coalesce(sum(l.net_paise), 0), coalesce(sum(l.line_rows), 0), count(l.file_id)
        FROM publish_store_day_sales p
        LEFT JOIN publish_figure_lineage l ON l.store_id = p.store_id
             AND l.business_date = p.business_date AND l.version = p.version
        GROUP BY p.store_id, p.business_date, p.version
        HAVING coalesce(sum(l.net_paise), 0) <> p.net_sales_paise
            OR coalesce(sum(l.line_rows), 0) <> p.line_count OR count(l.file_id) = 0
        ORDER BY 1, 2, 3
        """,
    )
    return [
        InvariantViolation(
            "I3",
            str(s),
            str(d),
            f"v{v}: net={net} lineage_net={lnet}, line_count={lines} lineage_lines={llines}, "
            f"files={files}",
        )
        for s, d, v, net, lines, lnet, llines, files in rows
    ]


def check_i4(conn: Connection) -> list[InvariantViolation]:
    """I4: every QUARANTINED store-day has exactly one OPEN case, and no other store-day has one."""
    out = []
    for text_ in case_invariant_violations(conn):
        store, day, *_ = text_.split(" ")
        out.append(InvariantViolation("I4", store, day, text_))
    return out


def check_i5(conn: Connection) -> list[InvariantViolation]:
    """I5: every change of net between consecutive versions has a restatement row."""
    rows = _rows(
        conn,
        """
        SELECT b.store_id, b.business_date, a.version, b.version, a.net_sales_paise, b.net_sales_paise
        FROM publish_store_day_sales a
        JOIN publish_store_day_sales b ON b.store_id = a.store_id AND b.business_date = a.business_date
             AND b.version = a.version + 1
        WHERE a.net_sales_paise <> b.net_sales_paise
          AND NOT EXISTS (SELECT 1 FROM publish_restatement r WHERE r.store_id = a.store_id
                AND r.business_date = a.business_date AND r.from_version = a.version
                AND r.to_version = b.version)
        ORDER BY 1, 2, 3
        """,
    )
    return [
        InvariantViolation("I5", str(s), str(d), f"v{a}->v{b} net {n1} -> {n2} has no restatement")
        for s, d, a, b, n1, n2 in rows
    ]


def check_i6(conn: Connection) -> list[InvariantViolation]:
    """I6: every source file is PARSED, PARSED_INCOMPLETE or REJECTED (nothing stuck in RECEIVED)."""
    rows = _rows(
        conn,
        "SELECT file_id, original_name FROM landing_source_file WHERE status NOT IN "
        "('PARSED', 'PARSED_INCOMPLETE', 'REJECTED') ORDER BY file_id",
    )
    return [
        InvariantViolation("I6", None, None, f"file {f} ({n}) stuck in RECEIVED") for f, n in rows
    ]


CHECKS = (check_i1, check_i2, check_i3, check_i4, check_i5, check_i6)


def check_all(conn: Connection) -> list[InvariantViolation]:
    """All of I1-I6; empty list = every invariant holds."""
    return [v for check in CHECKS for v in check(conn)]

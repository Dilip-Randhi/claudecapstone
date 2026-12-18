"""Alerts (plan 12.3, design 11.3): codes, severities, dedupe keys, ``ops_alert`` rows and the webhook (T17).

One condition alerts once: every alert has a ``dedupe_key`` (``TILL_OVERDUE:S012:2026-12-01``) and the insert is
``ON CONFLICT DO NOTHING``, so re-evaluations and replays never repeat it. Alerts are written inside the caller's
transaction (they commit or roll back with the evaluation / file that caused them). The webhook (Slack / Teams
incoming webhook, ``ALERT_WEBHOOK_URL``) is delivered only AFTER the commit through ``AlertSink.flush``; a delivery
failure is logged and never fails the pipeline. Warnings: W01 volume anomaly -> VOLUME_ANOMALY, W02 overdue tills ->
TILL_OVERDUE, W03 late data after FINAL -> RESTATED_FINAL. Alerts never influence a figure or a state.
"""

from __future__ import annotations

import json
import logging
import statistics
import urllib.request
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from sqlalchemy import Connection, Engine, text

from posrecon.db.engine import transaction
from posrecon.db.timeutil import to_db_ts

if TYPE_CHECKING:
    from posrecon.clock import Clock
    from posrecon.recon.evaluate import EvaluationOutcome

log = logging.getLogger(__name__)

WEBHOOK_TIMEOUT_SECONDS = 5
VOLUME_WEEKS = 4
VOLUME_MIN_SAMPLES = 2  # fewer same-weekday days in the history: no baseline, no W01
VOLUME_LOW_PCT, VOLUME_HIGH_PCT = 50, 150  # outside +-50% of the median


class AlertCode(StrEnum):
    FILE_REJECTED = "FILE_REJECTED"
    QUARANTINE_OPENED = "QUARANTINE_OPENED"
    RESTATED_FINAL = "RESTATED_FINAL"
    TILL_OVERDUE = "TILL_OVERDUE"
    FRESHNESS_BREACH = "FRESHNESS_BREACH"
    VOLUME_ANOMALY = "VOLUME_ANOMALY"
    RUN_FAILED = "RUN_FAILED"
    INVARIANT_BROKEN = "INVARIANT_BROKEN"


class AlertSeverity(StrEnum):
    INFO = "INFO"
    WARN = "WARN"
    HIGH = "HIGH"


class Warning_(StrEnum):
    """Store-day warnings (shown, never block)."""

    W01 = "W01"  # volume anomaly
    W02 = "W02"  # overdue tills
    W03 = "W03"  # late data after FINAL


WARNING_ALERT: dict[Warning_, AlertCode] = {
    Warning_.W01: AlertCode.VOLUME_ANOMALY,
    Warning_.W02: AlertCode.TILL_OVERDUE,
    Warning_.W03: AlertCode.RESTATED_FINAL,
}

DEFAULT_SEVERITY: dict[AlertCode, AlertSeverity] = {
    AlertCode.FILE_REJECTED: AlertSeverity.WARN,
    AlertCode.QUARANTINE_OPENED: AlertSeverity.WARN,
    AlertCode.RESTATED_FINAL: AlertSeverity.HIGH,
    AlertCode.TILL_OVERDUE: AlertSeverity.WARN,
    AlertCode.FRESHNESS_BREACH: AlertSeverity.WARN,
    AlertCode.VOLUME_ANOMALY: AlertSeverity.INFO,
    AlertCode.RUN_FAILED: AlertSeverity.HIGH,
    AlertCode.INVARIANT_BROKEN: AlertSeverity.HIGH,
}


@dataclass(frozen=True, slots=True)
class Alert:
    code: AlertCode
    severity: AlertSeverity
    message: str
    dedupe_key: str
    store_id: str | None = None
    business_date: str | None = None
    payload: dict[str, Any] = field(default_factory=dict)

    def webhook_body(self) -> dict[str, Any]:
        """Slack / Teams compatible: both read ``text``; the rest is for humans and tooling."""
        where = f" {self.store_id} {self.business_date}" if self.store_id else ""
        return {
            "text": f"[{self.severity.value}] {self.code.value}{where}: {self.message}",
            "code": self.code.value,
            "severity": self.severity.value,
            "dedupe_key": self.dedupe_key,
        }


class AlertSink:
    """Collects the alerts newly raised in a transaction; ``flush`` posts them after the commit."""

    def __init__(self, webhook_url: str = "") -> None:
        self.webhook_url = webhook_url
        self.pending: list[Alert] = []

    def flush(self) -> int:
        """Post pending alerts to the webhook. Returns the number delivered; never raises."""
        alerts, self.pending = self.pending, []
        if not self.webhook_url or not self.webhook_url.startswith(("https://", "http://")):
            return 0
        sent = 0
        for alert in alerts:
            if _post(self.webhook_url, alert.webhook_body()):
                sent += 1
        return sent


def _post(url: str, body: dict[str, Any]) -> bool:
    req = urllib.request.Request(  # noqa: S310  (scheme checked in AlertSink.flush)
        url,
        data=json.dumps(body, sort_keys=True).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=WEBHOOK_TIMEOUT_SECONDS) as resp:  # noqa: S310  # nosec B310
            return 200 <= int(resp.status) < 300
    except Exception as exc:  # delivery must never fail the pipeline; the alert row is the record
        log.warning("alert webhook failed: %s", type(exc).__name__)
        return False


_DEFAULT_SINK = AlertSink()


def default_sink() -> AlertSink:
    """Process-wide sink used by the pipeline hooks; call ``configure_webhook`` once at start-up."""
    return _DEFAULT_SINK


def configure_webhook(url: str) -> None:
    _DEFAULT_SINK.webhook_url = url


def flush_default() -> int:
    """Deliver alerts queued by committed transactions (call after commit, e.g. at the end of a run)."""
    return _DEFAULT_SINK.flush()


def dedupe_key(code: AlertCode, *parts: object) -> str:
    return ":".join([code.value, *(str(p) for p in parts)])


def raise_alert(
    conn: Connection, clock: Clock, alert: Alert, sink: AlertSink | None = None
) -> bool:
    """Insert the alert once per ``dedupe_key``. Returns True when it is new (and queues it on ``sink``)."""
    res = conn.execute(
        text(
            "INSERT INTO ops_alert (severity, code, store_id, business_date, message, payload, dedupe_key, "
            "created_at) VALUES (:sev, :code, :s, :d, :msg, :payload, :key, :now) "
            "ON CONFLICT (dedupe_key) DO NOTHING"
        ),
        {
            "sev": alert.severity.value,
            "code": alert.code.value,
            "s": alert.store_id,
            "d": alert.business_date,
            "msg": alert.message,
            "payload": json.dumps(alert.payload, sort_keys=True),
            "key": alert.dedupe_key,
            "now": to_db_ts(clock.now()),
        },
    )
    is_new = res.rowcount == 1
    if is_new and sink is not None:
        sink.pending.append(alert)
    return is_new


# --- builders ---------------------------------------------------------------------------------------------------


def file_rejected(file_id: int, sha256: str, name: str, reject_code: str | None) -> Alert:
    code = reject_code or "F??"
    return Alert(
        AlertCode.FILE_REJECTED,
        DEFAULT_SEVERITY[AlertCode.FILE_REJECTED],
        f"file {name!r} rejected ({code}); no rows loaded",
        dedupe_key(AlertCode.FILE_REJECTED, sha256),
        payload={"file_id": file_id, "reject_code": code, "sha256": sha256},
    )


def till_overdue(store_id: str, business_date: str, missing: tuple[str, ...]) -> Alert:
    return Alert(
        AlertCode.TILL_OVERDUE,
        DEFAULT_SEVERITY[AlertCode.TILL_OVERDUE],
        f"cutoff passed, tills missing: {', '.join(missing)}",
        dedupe_key(AlertCode.TILL_OVERDUE, store_id, business_date),
        store_id,
        business_date,
        {"warning": Warning_.W02.value, "missing_tills": list(missing)},
    )


def restated_final(
    store_id: str, business_date: str, from_version: int, to_version: int, delta_paise: int
) -> Alert:
    return Alert(
        AlertCode.RESTATED_FINAL,
        DEFAULT_SEVERITY[AlertCode.RESTATED_FINAL],
        f"FINAL figure restated v{from_version} -> v{to_version} (delta {delta_paise} paise)",
        dedupe_key(AlertCode.RESTATED_FINAL, store_id, business_date, to_version),
        store_id,
        business_date,
        {
            "warning": Warning_.W03.value,
            "from_version": from_version,
            "to_version": to_version,
            "delta_paise": delta_paise,
        },
    )


def quarantine_opened(
    store_id: str, business_date: str, case_id: int | None, was_final: bool
) -> Alert:
    sev = AlertSeverity.HIGH if was_final else DEFAULT_SEVERITY[AlertCode.QUARANTINE_OPENED]
    return Alert(
        AlertCode.QUARANTINE_OPENED,
        sev,
        "store-day quarantined" + (" (it was FINAL)" if was_final else ""),
        dedupe_key(AlertCode.QUARANTINE_OPENED, store_id, business_date, case_id),
        store_id,
        business_date,
        {"case_id": case_id, "was_final": was_final},
    )


def volume_anomaly(
    store_id: str, business_date: str, metric: str, actual: int, median: int
) -> Alert:
    return Alert(
        AlertCode.VOLUME_ANOMALY,
        DEFAULT_SEVERITY[AlertCode.VOLUME_ANOMALY],
        f"{metric} {actual} is outside +-50% of the same-weekday median {median}",
        dedupe_key(AlertCode.VOLUME_ANOMALY, store_id, business_date),
        store_id,
        business_date,
        {"warning": Warning_.W01.value, "metric": metric, "actual": actual, "median": median},
    )


def freshness_breach(store_id: str, business_date: str, published_by: str) -> Alert:
    return Alert(
        AlertCode.FRESHNESS_BREACH,
        DEFAULT_SEVERITY[AlertCode.FRESHNESS_BREACH],
        f"files arrived by 02:00 but nothing was published by {published_by}",
        dedupe_key(AlertCode.FRESHNESS_BREACH, store_id, business_date),
        store_id,
        business_date,
        {"published_by": published_by},
    )


def run_failed(run_id: int, error: str) -> Alert:
    return Alert(
        AlertCode.RUN_FAILED,
        DEFAULT_SEVERITY[AlertCode.RUN_FAILED],
        f"run {run_id} failed: {error[:200]}",
        dedupe_key(AlertCode.RUN_FAILED, run_id),
        payload={"run_id": run_id},
    )


def invariant_broken(
    invariant: str, store_id: str | None, business_date: str | None, detail: str
) -> Alert:
    return Alert(
        AlertCode.INVARIANT_BROKEN,
        DEFAULT_SEVERITY[AlertCode.INVARIANT_BROKEN],
        f"invariant {invariant} broken: {detail[:200]}",
        dedupe_key(AlertCode.INVARIANT_BROKEN, invariant, store_id or "-", business_date or "-"),
        store_id,
        business_date,
        {"invariant": invariant},
    )


def record_alerts(engine: Engine, clock: Clock, new: Iterable[Alert]) -> int:
    """Write alerts in their own transaction (pipeline role), then deliver the webhook. Returns new rows."""
    sink = default_sink()
    with transaction(engine) as conn:
        count = sum(raise_alert(conn, clock, a, sink) for a in new)
    flush_default()
    return count


# --- W01 volume anomaly ---------------------------------------------------------------------------------------


def _outside(actual: int, median: int) -> bool:
    """Exact integer test, no float: actual < 50% or > 150% of the median."""
    return actual * 100 < median * VOLUME_LOW_PCT or actual * 100 > median * VOLUME_HIGH_PCT


def check_volume(conn: Connection, store_id: str, business_date: str) -> Alert | None:
    """W01: net or transaction count outside +-50% of the median of the same weekday over the previous 4 weeks.

    The baseline is the current published version of the 4 earlier same-weekday days; with fewer than
    ``VOLUME_MIN_SAMPLES`` of them there is no baseline and no warning.
    """
    day = date.fromisoformat(business_date)
    history = [(day - timedelta(weeks=w)).isoformat() for w in range(1, VOLUME_WEEKS + 1)]
    params = {f"d{i}": d for i, d in enumerate(history)}
    marks = ", ".join(f":d{i}" for i in range(len(history)))
    base = conn.execute(
        text(
            "SELECT net_sales_paise, txn_count FROM publish_store_day_sales "  # nosec B608
            f"WHERE store_id = :s AND business_date IN ({marks}) AND superseded_at IS NULL"
        ),
        {"s": store_id, **params},
    ).all()
    cur = conn.execute(
        text(
            "SELECT net_sales_paise, txn_count FROM publish_store_day_sales "
            "WHERE store_id = :s AND business_date = :d AND superseded_at IS NULL"
        ),
        {"s": store_id, "d": business_date},
    ).first()
    if cur is None or len(base) < VOLUME_MIN_SAMPLES:
        return None
    for idx, metric in ((0, "net_sales_paise"), (1, "txn_count")):
        median = int(statistics.median_low(int(r[idx]) for r in base))
        if median > 0 and _outside(int(cur[idx]), median):
            return volume_anomaly(store_id, business_date, metric, int(cur[idx]), median)
    return None


# --- hook into the evaluation ----------------------------------------------------------------------------------


def on_decision(
    conn: Connection, clock: Clock, outcome: EvaluationOutcome, sink: AlertSink | None = None
) -> list[Alert]:
    """Raise the alerts a store-day evaluation implies (same transaction). Returns the NEW alerts only."""
    from posrecon.recon.codes import CaseChange, StoreDayStatus

    s, d = outcome.store_id, outcome.business_date
    candidates: list[Alert] = []
    if outcome.overdue is not None and outcome.overdue.overdue:
        candidates.append(till_overdue(s, d, outcome.overdue.missing_tills))
    pub = outcome.publication
    if pub is not None and pub.restated_final and pub.restatement is not None:
        r = pub.restatement
        candidates.append(restated_final(s, d, r.from_version, r.to_version, r.delta_paise))
    if outcome.case_change is CaseChange.OPENED:
        candidates.append(
            quarantine_opened(
                s, d, outcome.case_id, outcome.previous_status is StoreDayStatus.FINAL
            )
        )
    if pub is not None and pub.published and pub.restatement is None:
        anomaly = check_volume(conn, s, d)
        if anomaly is not None:
            candidates.append(anomaly)
    return [a for a in candidates if raise_alert(conn, clock, a, sink)]

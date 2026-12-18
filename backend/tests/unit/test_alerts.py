"""T17 alerts: dedupe, severities, webhook delivery after commit, W01 arithmetic."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

from posrecon.ops import alerts
from posrecon.ops.alerts import (
    Alert,
    AlertCode,
    AlertSeverity,
    AlertSink,
    Warning_,
    _outside,
    dedupe_key,
)


def test_dedupe_key_format() -> None:
    assert (
        dedupe_key(AlertCode.TILL_OVERDUE, "S012", "2026-12-01") == "TILL_OVERDUE:S012:2026-12-01"
    )


def test_every_code_has_default_severity_and_warnings_map_to_codes() -> None:
    assert set(alerts.DEFAULT_SEVERITY) == set(AlertCode)
    assert alerts.DEFAULT_SEVERITY[AlertCode.RESTATED_FINAL] is AlertSeverity.HIGH
    assert alerts.DEFAULT_SEVERITY[AlertCode.VOLUME_ANOMALY] is AlertSeverity.INFO
    assert set(alerts.WARNING_ALERT) == set(Warning_)


def test_builders_set_code_severity_and_key() -> None:
    a = alerts.till_overdue("S012", "2026-12-01", ("T03",))
    assert (a.code, a.severity) == (AlertCode.TILL_OVERDUE, AlertSeverity.WARN)
    assert a.dedupe_key == "TILL_OVERDUE:S012:2026-12-01" and a.payload["warning"] == "W02"
    r = alerts.restated_final("S012", "2026-12-01", 2, 3, 500)
    assert r.severity is AlertSeverity.HIGH and r.payload["warning"] == "W03"
    assert r.dedupe_key.endswith(":3")
    f = alerts.file_rejected(7, "ab" * 32, "x.txt", "F04")
    assert f.dedupe_key == f"FILE_REJECTED:{'ab' * 32}" and f.payload["reject_code"] == "F04"
    assert alerts.quarantine_opened("S012", "2026-12-01", 1, True).severity is AlertSeverity.HIGH
    assert alerts.quarantine_opened("S012", "2026-12-01", 1, False).severity is AlertSeverity.WARN


def test_volume_threshold_is_exact_integer_plus_minus_50_percent() -> None:
    assert not _outside(50, 100) and not _outside(150, 100)
    assert _outside(49, 100) and _outside(151, 100)


def test_flush_without_url_or_with_bad_scheme_delivers_nothing() -> None:
    alert = Alert(AlertCode.RUN_FAILED, AlertSeverity.HIGH, "m", "RUN_FAILED:1")
    for url in ("", "file:///etc/passwd", "ftp://x"):
        sink = AlertSink(url)
        sink.pending.append(alert)
        assert sink.flush() == 0 and sink.pending == []


def test_webhook_posts_json_and_failure_never_raises() -> None:
    got: list[dict[str, object]] = []

    class H(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            got.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(200)
            self.end_headers()

        def log_message(self, *a: object) -> None:
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    t = Thread(target=srv.serve_forever, daemon=True)
    t.start()
    alert = alerts.till_overdue("S012", "2026-12-01", ("T03",))
    sink = AlertSink(f"http://127.0.0.1:{srv.server_port}/hook")
    sink.pending.append(alert)
    assert sink.flush() == 1
    srv.shutdown()
    assert got[0]["code"] == "TILL_OVERDUE" and "TILL_OVERDUE" in str(got[0]["text"])
    sink2 = AlertSink(f"http://127.0.0.1:{srv.server_port}/hook")  # server is down now
    sink2.pending.append(alert)
    assert sink2.flush() == 0

"""Reconciliation rules R01-R08 (plan 9.4): pure functions over ``TillFacts``.

Every comparison is exact integer equality (zero tolerance, paise). ``expected`` is what the till declared (its
own Z trailer) and ``actual`` what the core data adds up to; for a rule with several components
(R02, R05, R06) ``expected``/``actual`` show the first FAILING component (the first component when all pass) and
``detail["components"]`` lists every one. Rules R02-R06 need a trailer: with none they are not evaluated (no
result row) because R01 already fails the till-day (ADR-013). Warnings W01-W03 are not evaluated here (T13/T17).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from posrecon.recon.codes import Rule
from posrecon.recon.facts import TillFacts, TrailerFigures

MAX_LISTED_TXNS = (
    20  # evidence lists at most this many unbalanced txn_no (the count is always exact)
)


@dataclass(frozen=True, slots=True)
class RuleResult:
    till_id: str
    rule: Rule
    passed: bool
    expected: int | None
    actual: int | None
    detail: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Component:
    name: str
    expected: int
    actual: int

    @property
    def ok(self) -> bool:
        return self.expected == self.actual


def _from_components(f: TillFacts, rule: Rule, comps: list[Component]) -> RuleResult:
    failing = next((c for c in comps if not c.ok), None)
    shown = failing or comps[0]
    return RuleResult(
        f.till_id,
        rule,
        failing is None,
        shown.expected,
        shown.actual,
        {
            "components": [
                {"name": c.name, "expected": c.expected, "actual": c.actual, "ok": c.ok}
                for c in comps
            ]
        },
    )


def r01(f: TillFacts) -> RuleResult:
    """Trailer present and valid: a Z record exists AND a complete file (CRC ok, record_count) was received."""
    ok = f.trailer is not None and f.complete_files >= 1
    return RuleResult(
        f.till_id,
        Rule.R01,
        ok,
        1,
        int(ok),
        {
            "trailer_present": f.trailer is not None,
            "complete_files": f.complete_files,
            "incomplete_files": f.incomplete_files,
        },
    )


def r02(f: TillFacts, t: TrailerFigures) -> RuleResult:
    return _from_components(
        f,
        Rule.R02,
        [
            Component(
                "net_equals_sales_minus_returns", t.net_paise, t.sales_paise - t.returns_paise
            ),
            Component("tenders_equal_net", t.net_paise, t.cash_paise + t.card_paise + t.upi_paise),
        ],
    )


def r03(f: TillFacts, t: TrailerFigures) -> RuleResult:
    return _from_components(f, Rule.R03, [Component("txn_count", t.txn_count, f.txn_count)])


def r04(f: TillFacts, t: TrailerFigures) -> RuleResult:
    return _from_components(f, Rule.R04, [Component("line_count", t.line_count, f.line_count)])


def r05(f: TillFacts, t: TrailerFigures) -> RuleResult:
    return _from_components(
        f,
        Rule.R05,
        [
            Component("net_sales", t.net_paise, f.net_paise),
            Component("sales", t.sales_paise, f.sales_paise),
            Component("returns", t.returns_paise, f.returns_paise),
        ],
    )


def r06(f: TillFacts, t: TrailerFigures) -> RuleResult:
    return _from_components(
        f,
        Rule.R06,
        [
            Component("cash", t.cash_paise, f.cash_paise),
            Component("card", t.card_paise, f.card_paise),
            Component("upi", t.upi_paise, f.upi_paise),
        ],
    )


def r07(f: TillFacts) -> RuleResult:
    """Every txn_no: sum of its lines (signed) equals the sum of its payments."""
    n = len(f.unbalanced)
    return RuleResult(
        f.till_id,
        Rule.R07,
        n == 0,
        0,
        n,
        {
            "unbalanced_txn_count": n,
            "unbalanced": [
                {
                    "txn_no": u.txn_no,
                    "line_sum_paise": u.line_sum_paise,
                    "payment_sum_paise": u.payment_sum_paise,
                }
                for u in f.unbalanced[:MAX_LISTED_TXNS]
            ],
        },
    )


def r08(f: TillFacts) -> RuleResult:
    return RuleResult(
        f.till_id,
        Rule.R08,
        f.open_conflicts == 0,
        0,
        f.open_conflicts,
        {"open_conflicts": f.open_conflicts},
    )


_TRAILER_RULES: tuple[Callable[[TillFacts, TrailerFigures], RuleResult], ...] = (
    r02,
    r03,
    r04,
    r05,
    r06,
)


def evaluate_till(f: TillFacts) -> list[RuleResult]:
    """All applicable rule results of one till-day, in rule order (R02-R06 only when a trailer exists)."""
    results = [r01(f)]
    if f.trailer is not None:
        results.extend(rule(f, f.trailer) for rule in _TRAILER_RULES)
    results.extend((r07(f), r08(f)))
    return results


def failed_rules(results: list[RuleResult]) -> list[Rule]:
    """Distinct failing rule codes, in rule order."""
    return sorted({r.rule for r in results if not r.passed})

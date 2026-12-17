"""Hypothesis properties of the rules (T10): never raise, zero tolerance, trailer-free rules."""

from __future__ import annotations

from dataclasses import replace

from hypothesis import given
from hypothesis import strategies as st

from posrecon.recon.codes import Rule
from posrecon.recon.facts import TillFacts, TrailerFigures, Unbalanced
from posrecon.recon.rules import evaluate_till, failed_rules

money = st.integers(min_value=-(10**12), max_value=10**12)
count = st.integers(min_value=0, max_value=10**6)


@st.composite
def trailers(draw: st.DrawFn) -> TrailerFigures:
    return TrailerFigures(*(draw(count) for _ in range(3)), *(draw(money) for _ in range(6)))


@st.composite
def facts(draw: st.DrawFn) -> TillFacts:
    trailer = draw(st.none() | trailers())
    unb = tuple(Unbalanced(i, draw(money), draw(money)) for i in range(draw(st.integers(0, 30))))
    return TillFacts(
        "T01", draw(count), draw(count), draw(money), draw(money), draw(money), draw(money),
        draw(money), draw(money), draw(count), draw(st.integers(0, 3)), draw(st.integers(0, 3)),
        trailer, unb,
    )  # fmt: skip


@given(facts())
def test_rules_never_raise_and_always_report_r01_r07_r08(f: TillFacts) -> None:
    rules = [r.rule for r in evaluate_till(f)]
    assert {Rule.R01, Rule.R07, Rule.R08} <= set(rules)
    assert (Rule.R02 in rules) == (f.trailer is not None)


@given(trailers())
def test_matching_trailer_passes_and_one_paisa_off_fails(t: TrailerFigures) -> None:
    net = t.net_paise
    f = TillFacts(
        "T01", t.line_count, t.txn_count, net, t.sales_paise, t.returns_paise,
        t.cash_paise, t.card_paise, t.upi_paise, 0, 1, 0, t, (),
    )  # fmt: skip
    r03_to_r06 = {Rule.R03, Rule.R04, Rule.R05, Rule.R06}
    assert not set(failed_rules(evaluate_till(f))) & r03_to_r06
    off = replace(f, net_paise=f.net_paise + 1)
    assert Rule.R05 in failed_rules(evaluate_till(off))
    off = replace(f, cash_paise=f.cash_paise - 1)
    assert Rule.R06 in failed_rules(evaluate_till(off))

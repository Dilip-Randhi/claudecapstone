"""T10: rules R01-R08 as pure functions; boundary cases; zero tolerance (S05, S06, S14, S15, S16 logic)."""

from __future__ import annotations

from dataclasses import replace

from posrecon.recon.codes import TRAILER_RULES, Rule
from posrecon.recon.facts import TillFacts, TrailerFigures, Unbalanced
from posrecon.recon.rules import MAX_LISTED_TXNS, evaluate_till, failed_rules

TRAILER = TrailerFigures(
    record_count=9,
    txn_count=2,
    line_count=3,
    sales_paise=1000,
    returns_paise=200,
    net_paise=800,
    cash_paise=300,
    card_paise=200,
    upi_paise=300,
)


def clean() -> TillFacts:
    return TillFacts(
        till_id="T01",
        line_count=3,
        txn_count=2,
        net_paise=800,
        sales_paise=1000,
        returns_paise=200,
        cash_paise=300,
        card_paise=200,
        upi_paise=300,
        open_conflicts=0,
        complete_files=1,
        incomplete_files=0,
        trailer=TRAILER,
    )


def failed(f: TillFacts) -> list[Rule]:
    return failed_rules(evaluate_till(f))


def with_trailer(**changes: int) -> TillFacts:
    return replace(clean(), trailer=replace(TRAILER, **changes))


def test_clean_till_passes_every_rule() -> None:
    results = evaluate_till(clean())
    assert [r.rule for r in results] == list(Rule)
    assert all(r.passed for r in results)


def test_s06_no_trailer_fails_r01_only_and_skips_trailer_rules() -> None:
    f = replace(clean(), trailer=None, complete_files=0, incomplete_files=1)
    results = evaluate_till(f)
    assert failed_rules(results) == [Rule.R01]
    assert not {r.rule for r in results} & TRAILER_RULES


def test_r01_trailer_from_incomplete_file_only_fails() -> None:
    f = replace(clean(), complete_files=0, incomplete_files=1)
    assert failed(f) == [Rule.R01]


def test_r01_passes_when_a_complete_file_exists_even_if_an_incomplete_one_too() -> None:
    assert failed(replace(clean(), incomplete_files=1)) == []


def test_r02_net_not_sales_minus_returns() -> None:
    f = with_trailer(net_paise=801, cash_paise=301)
    results = {r.rule: r for r in evaluate_till(f)}
    assert not results[Rule.R02].passed
    assert (results[Rule.R02].expected, results[Rule.R02].actual) == (801, 800)


def test_s15_tenders_not_equal_net_fails_r02() -> None:
    f = with_trailer(cash_paise=301)
    results = {r.rule: r for r in evaluate_till(f)}
    r02 = results[Rule.R02]
    assert not r02.passed and (r02.expected, r02.actual) == (800, 801)
    assert [c["name"] for c in r02.detail["components"] if not c["ok"]] == ["tenders_equal_net"]
    assert Rule.R06 in failed(f)  # the payments also disagree with the tampered cash figure


def test_r03_txn_count_off_by_one() -> None:
    assert failed(replace(clean(), txn_count=1)) == [Rule.R03]
    assert failed(replace(clean(), txn_count=3)) == [Rule.R03]


def test_r04_line_count_off_by_one() -> None:
    assert failed(replace(clean(), line_count=2)) == [Rule.R04]


def test_s14_net_different_from_lines_fails_r05_not_r02() -> None:
    f = with_trailer(
        net_paise=900, sales_paise=1100, cash_paise=400
    )  # self-consistent, but lines say 800/1000
    res = failed(f)
    assert res == [
        Rule.R05,
        Rule.R06,
    ]  # no R02: the trailer is self-consistent; payments differ too


def test_r05_one_paisa_difference_fails() -> None:
    assert failed(replace(clean(), net_paise=799, sales_paise=999)) == [Rule.R05]
    assert failed(replace(clean(), returns_paise=201, net_paise=799)) == [Rule.R05]


def test_r06_each_tender_is_compared_exactly() -> None:
    for field in ("cash_paise", "card_paise", "upi_paise"):
        f = replace(clean(), **{field: getattr(clean(), field) + 1})
        assert failed(f) == [Rule.R06], field


def test_s16_unbalanced_transaction_fails_r07_with_exact_count() -> None:
    unb = tuple(Unbalanced(i, 100, 99) for i in range(1, MAX_LISTED_TXNS + 6))
    r07 = next(r for r in evaluate_till(replace(clean(), unbalanced=unb)) if r.rule is Rule.R07)
    assert not r07.passed and r07.actual == len(unb) and r07.expected == 0
    assert len(r07.detail["unbalanced"]) == MAX_LISTED_TXNS  # evidence capped, count exact


def test_r08_open_conflict_fails() -> None:
    f = replace(clean(), open_conflicts=2)
    r08 = next(r for r in evaluate_till(f) if r.rule is Rule.R08)
    assert failed(f) == [Rule.R08] and r08.actual == 2


def test_zero_transaction_till_with_valid_zero_trailer_passes() -> None:
    zero = TrailerFigures(2, 0, 0, 0, 0, 0, 0, 0, 0)
    f = TillFacts("T02", 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, zero)
    assert failed(f) == []  # S20: counts towards completeness, net 0


def test_negative_amounts_compare_exactly() -> None:
    t = replace(
        TRAILER,
        sales_paise=0,
        returns_paise=500,
        net_paise=-500,
        cash_paise=-500,
        card_paise=0,
        upi_paise=0,
    )
    f = replace(
        clean(),
        trailer=t,
        sales_paise=0,
        returns_paise=500,
        net_paise=-500,
        cash_paise=-500,
        card_paise=0,
        upi_paise=0,
    )
    assert failed(f) == []

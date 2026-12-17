"""Deterministic per-reason-code explanation templates (ADR-010).

Used when the API is unavailable, slow, over budget, returns invalid JSON, or fails grounding.
Every number in the output is copied from the evidence (counts as integers, money through
``posrecon.money.format_rupees``), so the output passes the grounding guard by construction.

Priority when several reason codes apply (the first match decides ``likely_cause``; the rest are
still listed in the evidence points):
    R08 (or any conflict diff) > R01 > R02 > R03/R04 > R05/R06 > R07 > OTHER
Rationale: a conflict blocks publication outright (ADR-003); a truncated file or inconsistent
trailer makes every other rule unreliable; count mismatches are the next most likely root cause.
"""

from __future__ import annotations

from dataclasses import dataclass

from posrecon.explainer.schemas import (
    Confidence,
    Evidence,
    Explanation,
    FailingRule,
    LikelyCause,
    RuleCode,
)
from posrecon.money import format_rupees

PRIORITY: tuple[RuleCode, ...] = (
    RuleCode.R08,
    RuleCode.R01,
    RuleCode.R02,
    RuleCode.R03,
    RuleCode.R04,
    RuleCode.R05,
    RuleCode.R06,
    RuleCode.R07,
)
CAUSE_BY_RULE: dict[RuleCode, LikelyCause] = {
    RuleCode.R01: LikelyCause.TRUNCATED_UPLOAD,
    RuleCode.R02: LikelyCause.TRAILER_INCONSISTENT,
    RuleCode.R03: LikelyCause.MISSING_ROWS,
    RuleCode.R04: LikelyCause.MISSING_ROWS,
    RuleCode.R05: LikelyCause.VALUE_CORRUPTION,
    RuleCode.R06: LikelyCause.VALUE_CORRUPTION,
    RuleCode.R07: LikelyCause.UNBALANCED_TXN,
    RuleCode.R08: LikelyCause.CONFLICTING_RESEND,
}
_MONEY_RULES = frozenset({RuleCode.R02, RuleCode.R05, RuleCode.R06, RuleCode.R07})


@dataclass(frozen=True)
class _Template:
    what: str
    action: str
    resolves: str


_TEMPLATES: dict[LikelyCause, _Template] = {
    LikelyCause.TRUNCATED_UPLOAD: _Template(
        "the till file looks cut short, so its trailer is missing or incomplete",
        "Ask the store to resend the complete till file.",
        "a complete till file with a valid trailer arrives.",
    ),
    LikelyCause.MISSING_ROWS: _Template(
        "rows are missing or extra compared with the trailer counts",
        "Check the rejected rows and ask the store to resend the till file.",
        "a corrected till file arrives and the counts match the trailer.",
    ),
    LikelyCause.CONFLICTING_RESEND: _Template(
        "a resent file carries different content for lines already stored",
        "Compare the old and new values, then accept the incoming file or keep the existing one.",
        "the conflict is resolved by an approver.",
    ),
    LikelyCause.TRAILER_INCONSISTENT: _Template(
        "the trailer does not add up internally",
        "Ask the store to regenerate the Z-report and resend the till file.",
        "a corrected trailer arrives.",
    ),
    LikelyCause.VALUE_CORRUPTION: _Template(
        "line or tender totals differ from the trailer",
        "Inspect the affected lines and tenders, then ask for a corrected till file.",
        "a corrected till file arrives and totals match the trailer.",
    ),
    LikelyCause.UNBALANCED_TXN: _Template(
        "a transaction has lines that do not equal its payments",
        "Look for a partial transaction and ask the store to resend the till file.",
        "the missing lines or payments arrive.",
    ),
    LikelyCause.OTHER: _Template(
        "the cause cannot be determined from the evidence alone",
        "Review the evidence and the lineage for this store-day.",
        "new data arrives that satisfies all rules.",
    ),
}


def _rules_present(evidence: Evidence) -> set[RuleCode]:
    present: set[RuleCode] = {f.rule for f in evidence.failing_rules}
    for code in evidence.reason_codes:
        try:
            present.add(RuleCode(code))
        except ValueError:
            continue
    if evidence.conflict_diffs:
        present.add(RuleCode.R08)
    return present


def choose_cause(evidence: Evidence) -> LikelyCause:
    present = _rules_present(evidence)
    for rule in PRIORITY:
        if rule in present:
            return CAUSE_BY_RULE[rule]
    return LikelyCause.OTHER


def _fmt(rule: RuleCode, value: int) -> str:
    return format_rupees(value) if rule in _MONEY_RULES else str(value)


def _rule_point(failure: FailingRule) -> str:
    return (
        f"Till {failure.till_id} failed {failure.rule.value}: expected "
        f"{_fmt(failure.rule, failure.expected)}, actual {_fmt(failure.rule, failure.actual)}."
    )


def fallback_explanation(evidence: Evidence) -> Explanation:
    cause = choose_cause(evidence)
    template = _TEMPLATES[cause]
    summary = (
        f"Store {evidence.store_id} on {evidence.business_date} is quarantined: {template.what}."
    )
    points = [_rule_point(f) for f in evidence.failing_rules[:5]]
    if evidence.conflict_diffs:
        diff = evidence.conflict_diffs[0]
        points.append(f"Conflict on {diff.field}: old {diff.old}, new {diff.new}.")
    if evidence.rejected_row_codes:
        points.append(f"Rejected row codes: {', '.join(evidence.rejected_row_codes)}.")
    for file_fact in evidence.files[:2]:
        if file_fact.reject_code:
            points.append(f"File {file_fact.file_id} rejected with {file_fact.reject_code}.")
    if not points:
        points.append("Reason codes: " + ", ".join(evidence.reason_codes) + ".")
    return Explanation(
        summary=summary,
        likely_cause=cause,
        evidence_points=points[:8],
        recommended_action=template.action,
        auto_resolves_if="This case auto-resolves when " + template.resolves,
        confidence=Confidence.MEDIUM if cause is not LikelyCause.OTHER else Confidence.LOW,
    )

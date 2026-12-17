"""Rule, status and transition-reason codes of the reconciliation gate (plan 9.4, 10; ADR-007).

Every code added here needs a scenario in ``eval/scenarios/`` (CLAUDE.md non-negotiable 4). The rule codes are
exactly the ones stored in ``recon_check_result.rule_code`` and ``recon_quarantine_case.reason_codes``.
"""

from __future__ import annotations

from enum import StrEnum


class Rule(StrEnum):
    """Publication-gate rules, evaluated per received till against the till's own Z trailer."""

    R01 = "R01"  # trailer present and valid (a Z record from a complete file)
    R02 = "R02"  # trailer self-consistent: net = sales - returns and cash + card + upi = net
    R03 = "R03"  # transaction count: distinct txn_no in core = trailer txn_count
    R04 = "R04"  # line count: lines in core = trailer line_count
    R05 = "R05"  # net sales: sum of lines, sale lines and return lines equal the trailer figures
    R06 = "R06"  # tender totals: payments by tender = trailer cash / card / upi
    R07 = "R07"  # transaction balance: per txn_no, sum of lines = sum of payments
    R08 = "R08"  # no open key conflicts for the till-day


RULE_TITLES: dict[Rule, str] = {
    Rule.R01: "Trailer present and valid",
    Rule.R02: "Trailer self-consistent",
    Rule.R03: "Transaction count",
    Rule.R04: "Line count",
    Rule.R05: "Net sales",
    Rule.R06: "Tender totals",
    Rule.R07: "Transaction balance",
    Rule.R08: "No open conflicts",
}

# Rules that compare core data with trailer figures: not evaluable while no trailer exists (R01 fails then).
TRAILER_RULES: frozenset[Rule] = frozenset({Rule.R02, Rule.R03, Rule.R04, Rule.R05, Rule.R06})


class StoreDayStatus(StrEnum):
    """States of a store-day (ADR-007). Values equal ``recon_store_day_state.status``."""

    AWAITING = "AWAITING"
    PROVISIONAL = "PROVISIONAL"
    FINAL = "FINAL"
    QUARANTINED = "QUARANTINED"


class TransitionReason(StrEnum):
    """Why a state changed; stored in ``recon_state_transition.reason`` (optionally followed by detail)."""

    FIRST_EVALUATION = "FIRST_EVALUATION"  # no file yet, row created in AWAITING
    RULES_PASSED = "RULES_PASSED"  # files received and every rule passes
    RULES_FAILED = "RULES_FAILED"  # at least one rule failed: detail lists the rule codes
    DATA_COMPLETED = (
        "DATA_COMPLETED"  # quarantine case auto-resolved because new data passes every rule
    )
    FINALISED = "FINALISED"  # all expected tills reconciled and clock past finalise_after


class CaseStatus(StrEnum):
    OPEN = "OPEN"
    AUTO_RESOLVED = "AUTO_RESOLVED"
    RELEASED = "RELEASED"  # written by T15, never by this package


class CaseChange(StrEnum):
    """What ``sync_case`` did to the quarantine case of a store-day."""

    OPENED = "OPENED"
    UPDATED = "UPDATED"  # evidence changed while the case stayed open
    UNCHANGED = "UNCHANGED"
    RESOLVED = "RESOLVED"
    NONE = "NONE"


class RestatementReason(StrEnum):
    """Why a published figure changed; equals the CHECK list of ``publish_restatement.reason_code``."""

    LATE_FILE = (
        "LATE_FILE"  # new data (a late till file, ...) changed the figures of a published day
    )
    RESEND_COMPLETION = (
        "RESEND_COMPLETION"  # a quarantined day with a version was completed by data
    )
    RELEASE = "RELEASE"  # an approver release (T15; scenario S25)
    BACKFILL = "BACKFILL"  # a backfill run republished different figures (T16; scenario S23)


class Severity(StrEnum):
    """Severity of a restatement (``publish_restatement.severity``): HIGH when a FINAL figure changed."""

    INFO = "INFO"
    HIGH = "HIGH"


SYSTEM_ACTOR = "system"

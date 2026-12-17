"""Pydantic models for explainer input (Evidence) and output (Explanation, ExplainResult).

Evidence is built by our code from queried facts. It contains only ids, enums-by-pattern and
integers: there is deliberately NO free-text field, so nothing a till file says can reach the
model as an instruction (ADR-010, prompt-injection surface).
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, field_validator

ADVISORY_LABEL = "AI explanation \u00b7 advisory"
MAX_SUMMARY_WORDS = 60

# Identifiers: short, no spaces, no punctuation that could carry a sentence.
ID_PATTERN = r"^[A-Za-z0-9_\-]{1,40}$"
CODE_PATTERN = r"^[A-Z][0-9]{2}$"  # R01, W02, F03, E04
STATUS_PATTERN = r"^[A-Z_]{1,32}$"
FIELD_PATTERN = r"^[a-z_]{1,40}$"
KEY_PATTERN = r"^[A-Za-z0-9_\-|:]{1,120}$"
DATE_PATTERN = r"^\d{4}-\d{2}-\d{2}$"
TS_PATTERN = r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})?$"
NAME_PATTERN_RE = r"^[A-Za-z0-9_.*#\-]{1,64}$"

IdStr = Annotated[StrictStr, Field(pattern=ID_PATTERN)]
CodeStr = Annotated[StrictStr, Field(pattern=CODE_PATTERN)]


class RuleCode(StrEnum):
    R01 = "R01"
    R02 = "R02"
    R03 = "R03"
    R04 = "R04"
    R05 = "R05"
    R06 = "R06"
    R07 = "R07"
    R08 = "R08"


class LikelyCause(StrEnum):
    TRUNCATED_UPLOAD = "TRUNCATED_UPLOAD"
    MISSING_ROWS = "MISSING_ROWS"
    CONFLICTING_RESEND = "CONFLICTING_RESEND"
    TRAILER_INCONSISTENT = "TRAILER_INCONSISTENT"
    VALUE_CORRUPTION = "VALUE_CORRUPTION"
    UNBALANCED_TXN = "UNBALANCED_TXN"
    OTHER = "OTHER"


class Source(StrEnum):
    QUICK = "QUICK"
    DEEP = "DEEP"
    FALLBACK = "FALLBACK"


class Confidence(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class FailingRule(_Strict):
    till_id: IdStr
    rule: RuleCode
    expected: StrictInt
    actual: StrictInt


class TillSummary(_Strict):
    till_id: IdStr
    status: Annotated[StrictStr, Field(pattern=STATUS_PATTERN)]
    line_count: StrictInt
    txn_count: StrictInt
    failed_rules: list[RuleCode] = Field(default_factory=list)


class FileFact(_Strict):
    file_id: IdStr
    arrived_at: Annotated[StrictStr, Field(pattern=TS_PATTERN)]
    status: Annotated[StrictStr, Field(pattern=STATUS_PATTERN)]
    reject_code: Annotated[StrictStr, Field(pattern=CODE_PATTERN)] | None = None
    # Constrained token only; it is stored in evidence but NEVER forwarded to the model.
    name_pattern: Annotated[StrictStr, Field(pattern=NAME_PATTERN_RE)] | None = None


class ConflictDiff(_Strict):
    key: Annotated[StrictStr, Field(pattern=KEY_PATTERN)]
    field: Annotated[StrictStr, Field(pattern=FIELD_PATTERN)]
    old: StrictInt | None
    new: StrictInt | None


class Evidence(_Strict):
    case_id: StrictInt
    store_id: IdStr
    business_date: Annotated[StrictStr, Field(pattern=DATE_PATTERN)]
    reason_codes: list[CodeStr]
    failing_rules: list[FailingRule] = Field(default_factory=list)
    per_till_summary: list[TillSummary] = Field(default_factory=list)
    files: list[FileFact] = Field(default_factory=list)
    rejected_row_codes: list[CodeStr] = Field(default_factory=list)
    conflict_diffs: list[ConflictDiff] = Field(default_factory=list)


class Explanation(_Strict):
    summary: str
    likely_cause: LikelyCause
    evidence_points: list[str] = Field(max_length=8)
    recommended_action: str
    auto_resolves_if: str
    confidence: Confidence

    @field_validator("summary")
    @classmethod
    def _summary_short(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("summary must not be empty")
        if len(value.split()) > MAX_SUMMARY_WORDS:
            raise ValueError(f"summary exceeds {MAX_SUMMARY_WORDS} words")
        return value

    def text_fields(self) -> list[str]:
        """Every free-text field that grounding must check."""
        return [
            self.summary,
            *self.evidence_points,
            self.recommended_action,
            self.auto_resolves_if,
        ]


class ExplainResult(_Strict):
    explanation: Explanation
    source: Source
    model: str
    cached: bool
    input_tokens: StrictInt = 0
    output_tokens: StrictInt = 0
    cost_micro_usd: StrictInt = 0
    latency_ms: StrictInt = 0
    advisory_label: Literal["AI explanation \u00b7 advisory"] = "AI explanation \u00b7 advisory"

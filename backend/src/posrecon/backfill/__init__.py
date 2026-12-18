"""Targeted backfill REPUBLISH / REINGEST with checkpoints and resume (T16, design 10).

``create_backfill`` writes the ``ops_backfill`` row and one ``ops_backfill_checkpoint`` per date. ``run_backfill`` walks
the dates that are not DONE in ascending order; each date is ONE transaction (all its store-days, then its checkpoint
DONE), so a crash leaves only whole dates done and a restart resumes at the first non-DONE date. Unchanged data gives
zero new versions (``figures_hash``); a changed figure is a restatement with reason BACKFILL (run mode BACKFILL).
Dates run sequentially: SQLite serialises writers (ADR-005), so the N = 4 parallelism of the plan buys nothing here
and is not implemented.
"""

from __future__ import annotations

from posrecon.backfill.run import (
    BackfillError,
    BackfillInterrupted,
    BackfillResult,
    create_backfill,
    date_range,
    run_backfill,
)

__all__ = [
    "BackfillError",
    "BackfillInterrupted",
    "BackfillResult",
    "create_backfill",
    "date_range",
    "run_backfill",
]

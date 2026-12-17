# Scenario format (T09)

Scenarios live in `eval/scenarios/Sxx_<slug>.yaml` (S01-S25, plan 15.2). The runner (`python -m eval.runner`,
`make scenarios`) gives each scenario a fresh SQLite database (Alembic head), an incoming and an archive
directory and a `ManualClock`, then drives the real `ingest_incoming` (parse, archive, merge) and checks the
expectations. Ground truth is computed in memory with the generator's Python API (`simulate_till_day`,
`compute_totals`); nothing is read from a ground-truth directory.

## Result states

| State | Meaning |
|---|---|
| PASS | every assertion, including everything the plan asks for, was evaluated and held |
| PENDING | every assertion the current code can prove held, but the plan outcome also needs components that do not exist yet; the YAML lists them under `pending` with the blocking task IDs |
| FAIL | an assertion failed, the fixture crashed or is invalid. Always fails the gate |

Gate: exit 0 only if 25 valid scenario files exist and none FAILS. `--strict` also fails on PENDING.
`--only Sxx` (repeatable) runs a subset, `--dir` points at another directory (used by tests). Output ends with
`scenarios: N pass, M pending, K fail`. PENDING is never counted as PASS. Pending assertions are never
evaluated and never stubbed to true; as T10-T16 land, move the item from `pending` to `expect` with a real check.

## Schema

```yaml
id: S11                      # must equal the file prefix
title: "..."
plan_ref: "15.2 S11"
seed: 42                     # generator seed (integer)
clock: {start: "2026-12-02T00:05:00+05:30"}
master:                      # reference data; tills are ids or {id, active_from, active_to}
  - {id: S012, opened_on: "2026-01-01", tills: [T01, T02, {id: T03, active_to: "2026-11-30"}]}
files:                       # logical file id -> spec; exactly one of gen / empty
  d1_t01: {gen: {store: S012, till: T01, date: "2026-12-01"}}
  zero:   {empty: {store: S012, till: T01, date: "2026-12-01"}}     # valid zero-transaction till-day
  other:  {gen: {...}, name: POS_S012_T01_20261201_02.psv, transforms: [...]}
steps:                       # executed in order
  - id: first                # optional, unique
    at: "2026-12-02T00:05:00+05:30"   # optional: set the clock before the step (clock +1 s before ingest)
    drop: [d1_t01, {file: d1_t01, as: renamed.psv}]    # files written to incoming, then one ingest run
    replay_archive: true     # alternative/addition: re-drop every previously delivered file, original bytes
    action: {kind: finalise} # executable kinds: finalise, record_till_closure, remove_till_closure (T13);
                             # backfill / release (T15, T16) are not executable yet: the scenario must declare pending items
    expect: {...}            # assertions evaluated after this step
expect: {...}                # assertions evaluated after the last step
pending:                     # outcomes that need later tasks; at least one item per unexecutable action
  - requires: [T10, T11]
    assertion: "store-day QUARANTINED with reason R08"
```

### `gen` / `empty` files

`gen` builds the till-day with the generator (seed from the scenario) so the ground truth `Totals` is known.
`name` overrides the file name. `transforms` are applied to the rendered records in order; every changed record is
re-sealed with a valid CRC (record fields are indexed from 0 = record type, before the CRC field):

| op | fields | effect |
|---|---|---|
| `header` | `set: {idx: value}`, `drop_last: true` | change header fields (e.g. 5 = file_seq, 6 = generated_at), optionally drop the last field |
| `amend` | `record` (L/P/Z), `nth` (1-based, default 1), `where: {idx: value}`, `set` / `add: {idx: value}` | change fields of the nth matching record |
| `drop_record` | `record`, `nth`, `where` | remove a record (e.g. Z for a clean truncation) |
| `duplicate_record` | `record`, `nth`, `where`, `set` / `add` | insert a modified copy right after the original and recount Z |
| `recount_z` | | set Z.record_count to the record count |
| `truncate_midrow` | `line` (1-based) | keep the lines before `line`, cut that line in half, no trailing newline |

### Assertions (`expect`, per step or at the end)

| key | meaning |
|---|---|
| `results` | list of `{file, status, reject_code, is_replay, affected_count}` for files dropped in this step (only the given keys are compared) |
| `counts` | `{table: n}` exact row counts (any table) |
| `core_matches_truth` | list of file ids: core lines, distinct transactions, net, tender sums and the trailer of that till-day equal ground truth exactly (integer paise) |
| `fingerprint` | `{unchanged_since: step}` or `{changed_since: step}` on `db_fingerprint` (sha256 over core, recon, publish tables) |
| `sql` | list of `{why, query, rows}`: read-only query on the database, exact row equality. `${file.field[+-N]}` in `query` or a whole row value is replaced by a ground-truth integer (`txn_count`, `line_count`, `record_count`, `net`, `cash`, ...) |
| `invariants` | `holds`: global invariants I1-I6 (`posrecon.ops.invariants.check_all`) have no violation |
| `as_of` | list of `{at, versions: [[store, date, version, status], ...]}`: `figures_as_of(at)` returns exactly those versions (`[]` = nothing published) |
| `order_independent` | (end only) the scenario is re-run with its steps in reverse order on a fresh database; the core business content (no file/run ids or load times) must be identical |

The fingerprint covers `recon_*` and `publish_*` tables too, so fingerprint assertions become stronger
automatically when T10-T13 write to those tables.

Actions (T13): `finalise` runs one recorded FINALISE run; `record_till_closure` / `remove_till_closure` take
`store`, `till`, `date` (and `reason`) and write master data with the admin engine. The clock is advanced one second
before an action, as before an ingest.

## Status after T09 (updated after T12/T13: S01, S04, S07, S08, S13, S20 now PASS; S09, S10 PENDING only on T17)

See the table in `docs/implementation-status.md`. S02, S03, S21 and S22 are PASS. The other 21 scenarios are
PENDING because the plan outcome (R01-R08 results, QUARANTINED / PROVISIONAL / FINAL, versions and
restatements, alerts, backfill, release) needs T10-T17; their provable core-level assertions (what was
loaded, conflicts recorded, rejects) already run.

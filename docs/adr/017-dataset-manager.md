# ADR-017: Dataset manager and single-command startup

- **Status:** Accepted (human decisions 2026-12-22: keep the snapshot cache and wrap it; `python run.py` launcher)
- **Date:** 2026-12-22
- **Owner role:** C

## Context

`python -m eval.demo` builds a synthetic dataset by running the real ingest, reconcile and publish code inside the eval harness (about 31 minutes for 90 days), caches a SQLite snapshot, then serves it. Generation, serving and the UI are tangled in one module, the module is named for its original purpose, and generation cannot be triggered on its own.

## Decision

1. A dataset manager module owns generation. A dataset is identified by (profile, days, faults, seed, end date) and lives in `data/datasets/<key>/` with a manifest (parameters, build time, code version, row counts). Existing datasets are reused and never overwritten without an explicit `--rebuild`.
2. Independent CLI: `generate`, `regenerate`, `list`, `use`. `--days` and `--faults` are preserved.
3. `python run.py` loads `.env`, ensures the active dataset exists (building it if not), copies it to a working database, starts the Flask API and the Vite frontend as separate child processes, and stops both on Ctrl+C.
4. Stakeholder framing is documented: files are synthetic, faults are injected by harness transforms, ingestion, reconciliation and publication are the real code, and the generator's expected-value files are read only by `eval/`.

## Alternatives considered (rejected)

- **Move fault injection into the generator and drop files into `data/incoming`** — most faithful ingestion path, but a larger change; offered as a later phase.
- **make start / Docker Compose** — awkward on Windows or never run end to end.

## Consequences

- `eval/demo.py` is split and renamed; `data/demo`, the `demo` generator profile, the `demo` login and `DEMO_*` variables get neutral names (rename list to be confirmed with the human).

## Related

ADR-005, ADR-006; `docs/runbook.md`.

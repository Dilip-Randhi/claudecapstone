# Business Requirements Document — POS Feed Reconciliation Pipeline

Source: Final plan v1.0 §1–§6, §22.2–22.3 (C5i Capstone Brief 18). Synthetic data only; no real customer, C5i or client data anywhere in the system.

Design: [design.md](design.md) · Decisions: [adr/](adr/) · Tasks: [task-plan.md](task-plan.md) · Open items: [open-decisions.md](open-decisions.md)

## 1. Executive summary

Every night, each till in every store sends head office a file of the day's sales. Some files arrive late, some arrive twice, and some arrive cut short. Today finance spots the damage only when the sales report disagrees with the cash count, and someone patches the figures by hand. So the next morning's trading decisions run on numbers that will change by the afternoon, and nobody can say which numbers are safe.

We will build an incremental, idempotent ingestion and reconciliation pipeline that never publishes a figure it cannot prove, and labels every figure it does publish with how trustworthy it is:

- **Duplicates do nothing.** Every file and every transaction line has an identity. Replaying a file, once or a hundred times, changes no business figure.
- **Late data is welcomed, not dropped.** A file arriving days late restates exactly the store-days it belongs to. Every restatement is logged with old value, new value and the file that caused it.
- **Truncation and corruption are caught.** Each till file ends with the till's own declared totals (the Z-report trailer). A store-day is published only if its loaded lines reconcile exactly to those totals. Otherwise it is quarantined with a reason, and every other store still publishes.
- **Every published figure is labelled PROVISIONAL or FINAL**, is versioned, and can be traced to the exact source files and line numbers behind it.
- **Targeted backfill:** reprocess any date range, with checkpoints, without reloading history.
- **Fault injection and a chaos scorecard** prove each behaviour. They also act as a CI gate that blocks a merge if any behaviour regresses.

On top of the brief we add: a map-first operations UI showing every store coloured by its state, with drill-down to tills, files and lines; a head-office dashboard; a Claude-powered quarantine explainer that writes a plain-English diagnosis of a quarantined store-day but never changes a number; as-of queries ("what did the report say at 9 AM on Tuesday?"); human release with a recorded reason; and alerts.

The four store-day states: **AWAITING**, **PROVISIONAL**, **FINAL**, **QUARANTINED**.

## 2. Business context

### 2.1 How store sales reach head office today

A retail chain has many stores, each with several tills (checkout counters). Each till's point-of-sale (POS) software records every sale and return. At the end of the business day the till closes and produces a Z report: its own summary of the day (how many transactions, total sales, total returns, and how much was paid by cash, card and UPI). Overnight, each till sends head office a file with every transaction plus that summary.

Head office combines the files into the daily sales report. Merchandisers, buyers and store operations use it the next morning to decide replenishment, markdowns, promotions and staffing. Finance uses it to check that sales recorded at the till match the cash and card money actually banked.

Context: 40 stores (e.g. S012 with tills T01..T04, S047 with T01..T05), 160 tills; files arrive in a head-office landing folder overnight, late, twice or cut short.

### 2.2 What goes wrong

| Failure | How it happens in real life | What it does to the report today |
|---|---|---|
| Late file | Store network or router down, till left on overnight, upload job failed and retried the next day. | Monday's figure is published without that till, so it looks low. When the file finally arrives it is either ignored or added by hand, often to the wrong day. |
| File sent twice | Upload retried after a timeout, store staff re-sent "to be safe", file re-exported with a new timestamp. | Sales are double-counted and the store looks like it had a record day. Replenishment orders too much stock. |
| File cut short | Connection dropped mid-upload, disk full, export crashed. | Only part of the day's sales are counted. Nothing in the report says the figure is incomplete. |
| Conflicting resend | Store corrects a mistake and re-sends. The same transactions now carry different values. | Whichever file loaded last silently wins, with no record of what changed. |
| Missing file | A till never sends anything for a day. | Indistinguishable from "the till sold nothing". |

### 2.3 Who carries the pain, and what the status quo costs

- **Finance / sales audit:** spends hours each morning finding and patching mismatches between the sales report and cash counts. The patches are manual, undocumented and hard to audit.
- **Trading and merchandising:** makes replenishment, markdown and promotion decisions at 9 AM on figures that change by the afternoon. A double-counted store triggers over-ordering; a truncated store looks like it is failing.
- **Store operations:** chases stores about "missing sales" that were really late files.
- **Leadership and audit:** cannot answer "which numbers were final when we made that decision?" or "who changed this figure, and why?".

The real cost is not one wrong number. Nobody can tell which numbers are safe, so every number is treated with suspicion and checked by hand. The system's job is to make trust visible and provable.

### 2.4 Why this matters to C5i

This is the classic shape of a data-modernisation engagement in retail and consumer goods: a business-critical daily feed has grown fragile, people compensate by hand, and the client needs it engineered into something reliable, auditable and operable. The same patterns (idempotent incremental loads, late-data restatement, reconciliation as a publication gate, quarantine, targeted backfill, lineage) apply to e-commerce order feeds, distributor sell-out data, loyalty transactions, store inventory snapshots and finance close processes. A working, evidenced proof of concept is a reusable accelerator C5i can take to clients.

### 2.5 Glossary

| Term | Meaning in this project |
|---|---|
| Till / POS | A checkout counter and its point-of-sale software. Each till produces one file per business day. |
| Business date | The trading day a sale belongs to, taken from the file header. A sale at 0040 after a late close still belongs to the previous business date. |
| Till file | Our synthetic, real-format file: a header H, sale/return lines L, payment lines P, and a trailer Z. |
| Z-report / trailer | The till's own declared totals for the day: counts, sales, returns, net, and the split by tender. This is the independent "till total" the brief tells us to reconcile against. |
| Store-day | One store on one business date. The unit we reconcile, publish, quarantine and restate. |
| Reconcile | Prove that the lines we loaded add up exactly to what the till declared. |
| Quarantine | Hold a store-day back from publication with a reason code and evidence, instead of publishing a wrong figure. |
| Provisional / Final | Published but may still change / complete, reconciled and past the finalisation cutoff. |
| Restatement | A published figure changing because new data arrived. Always logged. |
| Idempotent | Doing it twice has the same effect as doing it once. |
| Backfill | Reprocessing a chosen past date range, for example after fixing a bug. |
| Lineage | The trail from a published number back to the files and lines that produced it. |
| Paise | 1/100 of a rupee. All money is stored as whole paise in integer columns. |

## 3. The brief decoded

### 3.1 Brief 18, requirement by requirement

| Brief says | Plain meaning | Where we meet it |
|---|---|---|
| Incremental pipeline over synthetic till files | Each run processes only new files, never the whole history. | §9.1 file sensor and registry; FR01 |
| Deduplicate on transaction identity | The same sale must never count twice. | §9.2 composite key, [ADR-002](adr/002-line-identity.md); FR03 |
| Accept late data and restate affected days | A late file updates the day it belongs to and is never dropped. | §10; FR07 |
| Every load idempotent: a replayed file changes nothing | Load once or a hundred times, same result. | §9.2–9.3 three layers of idempotency; FR02 |
| Reconcile each store-day against its till totals as an invariant | Loaded lines must equal the till's own declared totals. | §9.4 rules R01–R08, [ADR-001](adr/001-trailer-record.md); FR05 |
| Quarantine a failing store-day instead of publishing it | Hold back the bad store-day; everything else still publishes. | §9.5, §10; FR06 |
| Mark published figures provisional or final | Every number says how settled it is. | §10 state machine, [ADR-007](adr/007-store-day-state-machine.md); FR08 |
| Backfill a chosen date range without full reload | Reprocess 1–15 March only, safely and resumably. | §11; FR10 |
| Inject duplicate, late, truncated files and report handling | Prove each behaviour with deliberate faults. | §15 fault injector and chaos scorecard; FR13 |
| Lineage from any published figure back to its source file | Click a number and see the files and lines behind it. | §12; FR11 |

### 3.2 Success metrics we are judged on

| Metric (from brief) | How we measure it (precise definitions in design §15.3) | Target |
|---|---|---|
| Reconciliation pass rate, with failing store-days quarantined | Share of evaluated store-days that pass all rules, plus proof that 100% of failing ones were quarantined and no clean one was. | Quarantine recall 100%, false quarantine 0% |
| Duplicate-transaction rate after replay | Replay the full file archive (and random subsets), then compare published transaction counts with ground truth. | 0 |
| Late-data restatement correctness | Share of restated store-days whose new figure equals the ground truth for the tills delivered. | 100% |
| Backfill time for a stated range | Wall-clock time to republish 30 days × 40 stores, and to re-ingest the same range. | ≤ 2 min / ≤ 10 min (initial) |
| Freshness against target | Time from a store-day's last file arrival to its publication, and share of store-days published by the 0600 IST morning cutoff. | p95 ≤ 10 min; ≥ 99% by 0600 |

### 3.3 What "done" means for every capstone (program rules)

The program applies these rules to every brief. The rubric is scored individually for each team member.

| Rubric criterion | Weight | Evidence this plan produces |
|---|---|---|
| Functionality | 25% | Runs end to end live from a clean clone (`make demo`); map, drill-down, quarantine, restatement, backfill, lineage all demonstrated (§23). |
| Engineering & delivery discipline | 20% | BRD, design, ADRs and task plan in the repo; CLAUDE.md, skills, hooks; review log; security scans; non-prod deploy with demonstrated rollback (§16–19). |
| Evaluation & evidence | 20% | Ground-truth scenario suite and chaos scorecard versus a naive baseline; CI gate that blocks a merge (demonstrated); review log with defects caught (§15). |
| Relevance to C5i | 10% | Retail data-modernisation pattern reusable across clients (§2.4); finance-grade auditability. |
| Subject matter understanding | 15% | 12 ADRs with alternatives rejected (§14); each member owns and defends an area (§21); Q&A prep (§23.3). |
| Presentation quality | 10% | 5–6 slide deck plus live demo script and recorded fallback (§23). OPEN: verify "5–6" against PDF p.6 (extraction dropped the dash). |

**Pre-pitch deliverables** (submitted before the panel; anything not submitted cannot be claimed): repository that runs from a clean clone with README and architecture diagram; specification pack (BRD with testable acceptance criteria, solution design, decision records, sequenced task plan); agent engineering record (instruction files, skills, hooks, CI gates, review log); evaluation report with baseline and evaluation set; security evidence; deployment evidence (non-prod, health checks, demonstrated rollback, runbook); 15-minute deck and one-page summary; live demo with recorded fallback. Checklist: plan Appendix C.

## 4. Scope

### 4.1 Core (required by the brief)

Synthetic till-file generator; incremental ingestion with file registry; composite-key deduplication; idempotent loads; late-data restatement; reconciliation rules as a publication gate; quarantine; provisional/final status; targeted backfill with checkpoints; lineage to source file and line; fault injection with a handling report; and the program's engineering, evaluation, security and deployment requirements.

### 4.2 Additions we agreed (beyond the brief)

| Addition | Why it is worth it | Priority |
|---|---|---|
| Store-day state machine with audited transitions | Makes the logic explicit and defensible, and drives map colours and alerts. | Must |
| Two-level rejection (file vs store-day) | An unreadable or unknown file never touches the data. A reconciliation failure holds back one store-day only. | Must |
| Conflict = quarantine (never last-writer-wins) | A corrupted resend can never silently overwrite good data. | Must |
| Versioned publication + as-of queries | "What did the 9 AM report say?" can be answered exactly. Restatements are fully auditable. | Must |
| Chaos scorecard + ground-truth evaluator | Turns every brief metric into a number, and it is our CI gate. | Must |
| Map-first UI + head-office dashboard | Status at a glance by store; drill to till, file, line and lineage. | Must |
| Human release with recorded reason | Human-in-the-loop for cases data alone cannot resolve; auditors look for this. | Must |
| Claude quarantine explainer | Shortens the time finance needs to understand a case. Shows safe, bounded AI use. | Should |
| Alerts via webhook | Quarantine, overdue till, restated final figure, freshness breach, run failure. | Should |
| Volume anomaly warning | A store-day far from its usual weekday level is flagged (warning only, never blocks). | Should |
| Three-way reconciliation (card settlement) | Separates a data problem from a money problem. Realistic, but needs another mock source. | Stretch |
| MCP lineage tool for analysts | "Where did S012's Monday figure come from?" answered conversationally. | Stretch |

### 4.3 Out of scope (deliberately)

- Real POS integration, streaming ingestion (Kafka etc.) and real-time figures. Daily reconciliation is a batch problem.
- Delta Lake / Iceberg time travel. Versioned publication in the database (originally PostgreSQL, now SQLite per ADR-005) already provides history.
- Fraud or shrinkage detection, and cash-count reconciliation (beyond the stretch goal).
- Enterprise SSO. Local JWT authentication with roles is enough.
- Production deployment. We deploy to non-production only, as the program requires.

## 5. Functional requirements and acceptance criteria

Each acceptance criterion (AC) is testable and maps to a scenario in the evaluation suite (design §15.2). "Truth" means the generator's ground-truth record, which the pipeline never reads.

### FR01 — Ingest new till files incrementally from the incoming folder
Scenarios: S01
- AC1: a file dropped into `/data/incoming` is registered in `landing.source_file` within 60 s.
- AC2: already-processed files are never re-parsed.
- AC3: every arrival is logged in `landing.file_receipt`.

### FR02 — Loads are idempotent
Scenarios: S02, S03, S04, S22
- AC1: a byte-identical replay changes no row in core, recon or publish schemas (DB fingerprint identical).
- AC2: a re-export with the same records but a new header timestamp creates no new published version.
- AC3: replaying the entire archive leaves every published figure and version unchanged.

### FR03 — Deduplicate on transaction-line identity
Scenarios: S02, S22
- AC1: identity is `(store_id, till_id, business_date, txn_no, line_no)`.
- AC2: a multi-item basket keeps all its lines.
- AC3: duplicate-transaction rate after replay = 0.

### FR04 — Reject unusable files without touching data
Scenarios: S17, S18, S19
- AC1: files failing F01–F09 are marked REJECTED with a reason code, no rows load, and a WARN alert is raised.
- AC2: the reject is visible on the till in the UI.

### FR05 — Reconcile each till-day and store-day against till-declared totals
Scenarios: S01, S14, S15, S16
- AC1: rules R01–R08 (design §9.4) run for every received till of every affected store-day.
- AC2: all results are stored in `recon.check_result` with expected and actual values.
- AC3: money comparisons are exact (zero tolerance, integer paise).

### FR06 — Quarantine failing store-days instead of publishing
Scenarios: S05, S06, S11, S12, S14
- AC1: any failing rule sets the store-day to QUARANTINED, opens exactly one case with reason codes and evidence, and publishes no new figure.
- AC2: other store-days in the same run still publish.
- AC3: if an earlier version was published, it stays visible and is flagged `under_review`.

### FR07 — Accept late data and restate only the affected store-days
Scenarios: S08, S09, S13
- AC1: a late file re-evaluates only the store-days in its rows.
- AC2: the new version equals truth for the delivered tills.
- AC3: a `publish.restatement` row records old net, new net, delta, reason and trigger file.
- AC4: other days and stores are untouched.

### FR08 — Label figures PROVISIONAL or FINAL
Scenarios: S09, S10
- AC1: FINAL only when all expected tills have reconciled AND now ≥ `finalise_after` (default D+2 0600 IST; see OD-4).
- AC2: late data after FINAL creates a new FINAL version and a HIGH restatement + alert, or quarantines with `under_review`.

### FR09 — Detect missing tills
Scenarios: S10
- AC1: tills_reported vs tills_expected shown per store-day.
- AC2: at the cutoff, a store-day still missing tills is flagged `overdue` with a WARN alert and stays PROVISIONAL.

### FR10 — Targeted backfill of a date range
Scenarios: S23, S24
- AC1: `posrecon backfill --from --to [--stores] --mode REPUBLISH|REINGEST` touches only those store-days.
- AC2: an interrupted backfill resumes from the first non-DONE date.
- AC3: backfill over unchanged data creates zero new versions.
- AC4: run time recorded.

### FR11 — Lineage from any published figure to source
Scenarios: (none listed in plan; evaluation metric "Lineage completeness", invariant I3)
- AC1: every published version lists its contributing files with per-file line counts and net amount, summing exactly to the published net.
- AC2: every contributing line resolves to (file, line number).
- AC3: lineage of superseded versions remains exact.

### FR12 — Human release of quarantined store-days
Scenarios: S25
- AC1: an approver can choose ACCEPT_INCOMING, KEEP_EXISTING or OVERRIDE_PUBLISH with a note of at least 20 characters.
- AC2: the action is audited, re-evaluation runs, and overrides are badged in UI and API.

### FR13 — Fault injection and handling report
Scenarios: chaos
- AC1: `make chaos SEED=42` injects the fault mix (design §15.1) and produces a scorecard (expected vs actual handling per fault).
- AC2: the same seed gives the same result.

### FR14 — Operations UI
Scenarios: demo
- AC1: map of stores coloured by state for a chosen date.
- AC2: drill-down store → till → files → lines → lineage.
- AC3: quarantine queue with evidence, explainer and release.
- AC4: head-office dashboard (design §13).

### FR15 — Quarantine explainer (Claude)
Scenarios: S05, S11, S14
- AC1: returns a structured explanation from evidence only.
- AC2: every number in it must appear in the evidence, otherwise a deterministic fallback is shown.
- AC3: responses are cached per evidence hash.
- AC4: it never writes to business tables.

### FR16 — Alerts
Scenarios: S09, S10
- AC1: alert codes in design §12.3 are raised once per condition (dedupe key) and sent to the webhook if one is configured.

### FR17 — As-of reporting
Scenarios: S08
- AC1: `GET /api/v1/sales?date=D&as_of=T` returns exactly the figures that were current at time T.

### Traceability summary

| FR | Scenarios | ADRs |
|---|---|---|
| FR01 | S01 | [006](adr/006-dagster-thin-orchestrator.md) |
| FR02 | S02 S03 S04 S22 | [002](adr/002-line-identity.md), [008](adr/008-versioned-publication.md) |
| FR03 | S02 S22 | [002](adr/002-line-identity.md) |
| FR04 | S17 S18 S19 | [001](adr/001-trailer-record.md), [009](adr/009-load-valid-rows-of-incomplete-files.md) |
| FR05 | S01 S14 S15 S16 | [001](adr/001-trailer-record.md), [004](adr/004-money-paise.md) |
| FR06 | S05 S06 S11 S12 S14 | [003](adr/003-conflict-quarantine.md), [007](adr/007-store-day-state-machine.md), [009](adr/009-load-valid-rows-of-incomplete-files.md) |
| FR07 | S08 S09 S13 | [008](adr/008-versioned-publication.md), [011](adr/011-restate-affected-store-days.md) |
| FR08 | S09 S10 | [007](adr/007-store-day-state-machine.md) |
| FR09 | S10 | [007](adr/007-store-day-state-machine.md) |
| FR10 | S23 S24 | [006](adr/006-dagster-thin-orchestrator.md), [011](adr/011-restate-affected-store-days.md) |
| FR11 | (invariant I3) | [008](adr/008-versioned-publication.md) |
| FR12 | S25 | [003](adr/003-conflict-quarantine.md) |
| FR13 | chaos | — |
| FR14 | demo | [012](adr/012-map-first-ui.md) |
| FR15 | S05 S11 S14 | [010](adr/010-claude-explainer-boundaries.md) |
| FR16 | S09 S10 | — |
| FR17 | S08 | [008](adr/008-versioned-publication.md) |

## 6. Non-functional requirements

| Area | Requirement |
|---|---|
| Correctness | Zero wrong published figures on the evaluation suite: no published figure differs from truth for its delivered tills, unless it is an explicit override. This is our own top-line guarantee. |
| Freshness | p95 of (last file arrival → publication) ≤ 10 min. ≥ 99% of store-days whose files arrived by 0200 IST are published by 0600 IST. |
| Throughput | Ingest a full night (160 files, 50k lines) in ≤ 5 min on the non-prod VM. |
| API latency | p95 ≤ 300 ms for map and store-day endpoints at 20 concurrent users. |
| Reproducibility | Clean clone → `python run.py` → working system in ≤ 10 min. Same seed gives identical data and identical scorecard. |
| Auditability | Every state transition, restatement, release and override is stored with actor, time and reason. Published versions are never updated in place except for setting `superseded_at`. |
| Security | Scans clear or risk-accepted. Secrets only in a secrets manager or untracked env. Least-privilege DB roles. The Claude API key is never in agent context (design §16). |
| Operability | `/healthz` and `/readyz`, structured JSON logs, run metrics, runbook, rollback in ≤ 5 min. |

Note: the "≤"/"≥" symbols above were dropped by PDF text extraction and restored from context (consistent with §15.3 gates). Throughput "50k lines" is quoted as extracted. OPEN: verify against PDF p.9.

## 7. Known limitations (stated before the panel asks)

- The till's own totals are trusted as the reference. If a till declares wrong totals and the lines agree with them, we cannot detect it. That needs an external source: card settlement or cash count (stretch / future).
- Legitimate corrections need a human ([ADR-003](adr/003-conflict-quarantine.md)). We accept that cost for safety and measure the case volume.
- Synthetic data only. Real POS exports will need a per-vendor adapter onto our canonical format.
- Single region and single timezone (IST) assumed. Multi-timezone business dates are future scope.
- Local JWT auth; one non-prod VM; no HA. The explainer can be wrong. It is advisory and grounded, but not authoritative.

## 8. What the system deliberately refuses to do

- Publish a figure that has not reconciled, except as a badged, audited human override.
- Silently overwrite data, or let the latest file win.
- Guess or project a missing till's sales.
- Let the AI explainer change, approve or publish anything.
- Mark a day FINAL while an expected till is missing.

## 9. Open decisions

Unresolved items from plan §21.3 (team size/names, cloud and secrets manager, alert channel, finalisation lag, Claude API key owner and spend limit) are tracked, with status OPEN, in [open-decisions.md](open-decisions.md) (OD-1 … OD-7). Do not resolve them without human confirmation.

-- =====================================================================================================
-- POS Feed Reconciliation Pipeline: SQLite schema, Alembic revision 0001.
-- Hand translation of plan Appendix A (PostgreSQL 16 reference: docs/reference/schema.sql). ADR-005 (amended).
-- Translation rules (full table in docs/design.md section 8.6 and docs/reference/postgres-to-sqlite.md):
--   * PostgreSQL schemas become table-name prefixes: ref_ landing_ core_ recon_ publish_ ops_ audit_.
--   * Money is INTEGER paise (SQLite INTEGER is a 64-bit signed int = BIGINT). Never REAL for money.
--   * timestamptz -> TEXT, UTC ISO-8601 ending in 'Z' (e.g. 2026-12-01T10:03:11.123456Z). The application
--     ALWAYS supplies timestamps from posrecon.clock.Clock: there is deliberately NO now()/CURRENT_TIMESTAMP default.
--   * date -> TEXT 'YYYY-MM-DD'; boolean -> INTEGER 0/1; jsonb -> TEXT with json_valid(); text[] -> JSON array text.
--   * enums / regex checks become CHECK constraints (IN lists / GLOB). char(64) hashes: CHECK (length(x) = 64).
--   * IDENTITY -> INTEGER PRIMARY KEY AUTOINCREMENT (ids are never reused).
--   * Monthly partitions have no SQLite equivalent: large tables use composite PKs (WITHOUT ROWID) and
--     business_date indexes so backfill and re-ingest stay scoped to the dates they touch.
--   * Roles/GRANTs have no SQLite equivalent: least privilege is enforced in the application
--     (posrecon.db.roles: SQLite authorizer per role) and tested.
--   * Functions ref.expected_tills / publish.store_day_as_of become parameterised queries in
--     posrecon.db.queries (SQLite views cannot take parameters).
--   * Added (strengthening, not weakening): append-only triggers on publish and audit tables (NFR
--     "published versions are never updated in place except superseded_at"); strict RELEASED-note check.
-- Statements are separated by a ';' at end of line followed by a blank/comment/CREATE line (see migration 0001).
-- =====================================================================================================

-- ---------------------------------------------------------------- ref
CREATE TABLE ref_store (
    store_id      TEXT PRIMARY KEY CHECK (length(store_id) = 4 AND store_id GLOB 'S[0-9][0-9][0-9]'),
    store_name    TEXT NOT NULL,
    city          TEXT NOT NULL,
    region        TEXT NOT NULL,
    latitude      REAL NOT NULL,
    longitude     REAL NOT NULL,
    timezone      TEXT NOT NULL DEFAULT 'Asia/Kolkata',
    opened_on     TEXT NOT NULL CHECK (date(opened_on) IS opened_on),
    closed_on     TEXT CHECK (closed_on IS NULL OR date(closed_on) IS closed_on)
);

CREATE TABLE ref_till (
    store_id      TEXT NOT NULL REFERENCES ref_store (store_id),
    till_id       TEXT NOT NULL CHECK (length(till_id) = 3 AND till_id GLOB 'T[0-9][0-9]'),
    active_from   TEXT NOT NULL CHECK (date(active_from) IS active_from),
    active_to     TEXT CHECK (active_to IS NULL OR date(active_to) IS active_to),
    PRIMARY KEY (store_id, till_id)
);

CREATE TABLE ref_store_closure (
    store_id      TEXT NOT NULL REFERENCES ref_store (store_id),
    business_date TEXT NOT NULL CHECK (date(business_date) IS business_date),
    reason        TEXT NOT NULL,
    PRIMARY KEY (store_id, business_date)
);

CREATE TABLE ref_till_closure (
    store_id      TEXT NOT NULL,
    till_id       TEXT NOT NULL,
    business_date TEXT NOT NULL CHECK (date(business_date) IS business_date),
    reason        TEXT NOT NULL,
    PRIMARY KEY (store_id, till_id, business_date),
    FOREIGN KEY (store_id, till_id) REFERENCES ref_till (store_id, till_id)
);

-- ---------------------------------------------------------------- landing
CREATE TABLE landing_source_file (
    file_id             INTEGER PRIMARY KEY AUTOINCREMENT,
    sha256              TEXT NOT NULL UNIQUE CHECK (length(sha256) = 64),
    original_name       TEXT NOT NULL,
    stored_path         TEXT NOT NULL,
    size_bytes          INTEGER NOT NULL CHECK (size_bytes >= 0),
    first_received_at   TEXT NOT NULL CHECK (datetime(first_received_at) IS NOT NULL),
    store_id            TEXT,
    till_id             TEXT,
    business_date       TEXT CHECK (business_date IS NULL OR date(business_date) IS business_date),
    file_seq            INTEGER,
    format_version      TEXT,
    status              TEXT NOT NULL DEFAULT 'RECEIVED'
                        CHECK (status IN ('RECEIVED', 'PARSED', 'PARSED_INCOMPLETE', 'REJECTED')),
    has_valid_trailer   INTEGER CHECK (has_valid_trailer IS NULL OR has_valid_trailer IN (0, 1)),
    record_rows         INTEGER,
    malformed_rows      INTEGER,
    reject_code         TEXT,
    reject_detail       TEXT,
    parsed_at           TEXT CHECK (parsed_at IS NULL OR datetime(parsed_at) IS NOT NULL),
    parsed_run_id       INTEGER
);

CREATE INDEX source_file_store_day_ix ON landing_source_file (store_id, business_date);

CREATE TABLE landing_file_receipt (
    receipt_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id        INTEGER NOT NULL REFERENCES landing_source_file (file_id),
    received_name  TEXT NOT NULL,
    received_at    TEXT NOT NULL CHECK (datetime(received_at) IS NOT NULL),
    is_replay      INTEGER NOT NULL CHECK (is_replay IN (0, 1)),
    run_id         INTEGER
);

CREATE INDEX file_receipt_file_ix ON landing_file_receipt (file_id);

CREATE TABLE landing_rejected_row (
    file_id         INTEGER NOT NULL REFERENCES landing_source_file (file_id),
    source_line_no  INTEGER NOT NULL,
    error_code      TEXT NOT NULL,
    raw_excerpt     TEXT NOT NULL CHECK (length(raw_excerpt) <= 200),
    PRIMARY KEY (file_id, source_line_no)
);

-- ---------------------------------------------------------------- core
-- Identity of a line = (store_id, till_id, business_date, txn_no, line_no)  (ADR-002).
CREATE TABLE core_txn_line (
    store_id           TEXT    NOT NULL,
    till_id            TEXT    NOT NULL,
    business_date      TEXT    NOT NULL CHECK (date(business_date) IS business_date),
    txn_no             INTEGER NOT NULL CHECK (txn_no > 0),
    line_no            INTEGER NOT NULL CHECK (line_no > 0 AND line_no <= 32767),
    txn_ts             TEXT    NOT NULL CHECK (datetime(txn_ts) IS NOT NULL),
    txn_type           TEXT    NOT NULL CHECK (txn_type IN ('SALE', 'RETURN')),
    sku                TEXT    NOT NULL,
    qty                INTEGER NOT NULL CHECK (qty > 0),
    unit_price_paise   INTEGER NOT NULL CHECK (unit_price_paise >= 0),
    discount_paise     INTEGER NOT NULL DEFAULT 0 CHECK (discount_paise >= 0),
    line_amount_paise  INTEGER NOT NULL,
    content_hash       TEXT    NOT NULL CHECK (length(content_hash) = 64),
    source_file_id     INTEGER NOT NULL REFERENCES landing_source_file (file_id),
    source_line_no     INTEGER NOT NULL,
    loaded_run_id      INTEGER NOT NULL,
    loaded_at          TEXT    NOT NULL CHECK (datetime(loaded_at) IS NOT NULL),
    PRIMARY KEY (store_id, till_id, business_date, txn_no, line_no),
    CHECK (line_amount_paise =
           (CASE WHEN txn_type = 'RETURN' THEN -1 ELSE 1 END)
           * (qty * unit_price_paise - discount_paise))
) WITHOUT ROWID;

CREATE INDEX txn_line_source_ix ON core_txn_line (source_file_id);
CREATE INDEX txn_line_date_ix ON core_txn_line (business_date, store_id);

CREATE TABLE core_txn_payment (
    store_id        TEXT    NOT NULL,
    till_id         TEXT    NOT NULL,
    business_date   TEXT    NOT NULL CHECK (date(business_date) IS business_date),
    txn_no          INTEGER NOT NULL,
    tender_seq      INTEGER NOT NULL CHECK (tender_seq > 0 AND tender_seq <= 32767),
    tender_type     TEXT    NOT NULL CHECK (tender_type IN ('CASH', 'CARD', 'UPI')),
    amount_paise    INTEGER NOT NULL,
    content_hash    TEXT    NOT NULL CHECK (length(content_hash) = 64),
    source_file_id  INTEGER NOT NULL REFERENCES landing_source_file (file_id),
    source_line_no  INTEGER NOT NULL,
    loaded_run_id   INTEGER NOT NULL,
    PRIMARY KEY (store_id, till_id, business_date, txn_no, tender_seq)
) WITHOUT ROWID;

CREATE INDEX txn_payment_source_ix ON core_txn_payment (source_file_id);
CREATE INDEX txn_payment_date_ix ON core_txn_payment (business_date, store_id);

-- The till's own declared totals (Z record). Independent of the lines (ADR-001).
-- NO arithmetic CHECKs on purpose: an internally inconsistent trailer must load and then FAIL rule R02.
CREATE TABLE core_till_trailer (
    store_id           TEXT    NOT NULL,
    till_id            TEXT    NOT NULL,
    business_date      TEXT    NOT NULL CHECK (date(business_date) IS business_date),
    record_count       INTEGER NOT NULL,
    txn_count          INTEGER NOT NULL,
    line_count         INTEGER NOT NULL,
    sales_paise        INTEGER NOT NULL,
    returns_paise      INTEGER NOT NULL,
    discount_paise     INTEGER NOT NULL,
    net_sales_paise    INTEGER NOT NULL,
    cash_paise         INTEGER NOT NULL,
    card_paise         INTEGER NOT NULL,
    upi_paise          INTEGER NOT NULL,
    content_hash       TEXT    NOT NULL CHECK (length(content_hash) = 64),
    source_file_id     INTEGER NOT NULL REFERENCES landing_source_file (file_id),
    source_line_no     INTEGER NOT NULL,
    loaded_run_id      INTEGER NOT NULL,
    PRIMARY KEY (store_id, till_id, business_date)
) WITHOUT ROWID;

-- Same key, different content. Never overwritten silently (ADR-003).
CREATE TABLE core_key_conflict (
    conflict_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    entity            TEXT    NOT NULL CHECK (entity IN ('LINE', 'PAYMENT', 'TRAILER')),
    store_id          TEXT    NOT NULL,
    till_id           TEXT    NOT NULL,
    business_date     TEXT    NOT NULL CHECK (date(business_date) IS business_date),
    natural_key       TEXT    NOT NULL,
    existing_hash     TEXT    CHECK (existing_hash IS NULL OR length(existing_hash) = 64),
    existing_file_id  INTEGER REFERENCES landing_source_file (file_id),
    incoming_hash     TEXT    NOT NULL CHECK (length(incoming_hash) = 64),
    incoming_file_id  INTEGER NOT NULL REFERENCES landing_source_file (file_id),
    incoming_row      TEXT    NOT NULL CHECK (json_valid(incoming_row)),
    detected_run_id   INTEGER NOT NULL,
    detected_at       TEXT    NOT NULL CHECK (datetime(detected_at) IS NOT NULL),
    resolution        TEXT    NOT NULL DEFAULT 'OPEN'
                      CHECK (resolution IN ('OPEN', 'KEPT_EXISTING', 'ACCEPTED_INCOMING')),
    resolved_case_id  INTEGER,
    UNIQUE (entity, store_id, till_id, business_date, natural_key, incoming_hash)
);

CREATE INDEX key_conflict_day_ix ON core_key_conflict (store_id, business_date, resolution);

-- Rows replaced through an approved ACCEPT_INCOMING release keep their history so lineage of older
-- published versions stays exact. (PostgreSQL LIKE copied columns only, so no PK/CHECKs here either.)
CREATE TABLE core_txn_line_history (
    store_id             TEXT    NOT NULL,
    till_id              TEXT    NOT NULL,
    business_date        TEXT    NOT NULL,
    txn_no               INTEGER NOT NULL,
    line_no              INTEGER NOT NULL,
    txn_ts               TEXT    NOT NULL,
    txn_type             TEXT    NOT NULL,
    sku                  TEXT    NOT NULL,
    qty                  INTEGER NOT NULL,
    unit_price_paise     INTEGER NOT NULL,
    discount_paise       INTEGER NOT NULL,
    line_amount_paise    INTEGER NOT NULL,
    content_hash         TEXT    NOT NULL,
    source_file_id       INTEGER NOT NULL,
    source_line_no       INTEGER NOT NULL,
    loaded_run_id        INTEGER NOT NULL,
    loaded_at            TEXT    NOT NULL,
    superseded_at        TEXT    NOT NULL CHECK (datetime(superseded_at) IS NOT NULL),
    superseded_by_file   INTEGER NOT NULL,
    superseded_case_id   INTEGER NOT NULL
);

CREATE INDEX txn_line_history_key_ix
    ON core_txn_line_history (store_id, till_id, business_date, txn_no, line_no);

-- ---------------------------------------------------------------- recon
CREATE TABLE recon_store_day_state (
    store_id            TEXT    NOT NULL REFERENCES ref_store (store_id),
    business_date       TEXT    NOT NULL CHECK (date(business_date) IS business_date),
    status              TEXT    NOT NULL DEFAULT 'AWAITING'
                        CHECK (status IN ('AWAITING', 'PROVISIONAL', 'FINAL', 'QUARANTINED')),
    tills_expected      INTEGER NOT NULL,
    tills_received      INTEGER NOT NULL DEFAULT 0,
    tills_reconciled    INTEGER NOT NULL DEFAULT 0,
    current_version     INTEGER,
    finalise_after      TEXT    NOT NULL CHECK (datetime(finalise_after) IS NOT NULL),
    overdue             INTEGER NOT NULL DEFAULT 0 CHECK (overdue IN (0, 1)),
    under_review        INTEGER NOT NULL DEFAULT 0 CHECK (under_review IN (0, 1)),
    last_evaluated_run  INTEGER,
    last_changed_at     TEXT    NOT NULL CHECK (datetime(last_changed_at) IS NOT NULL),
    PRIMARY KEY (store_id, business_date)
) WITHOUT ROWID;

CREATE INDEX store_day_state_status_ix ON recon_store_day_state (business_date, status);

CREATE TABLE recon_check_result (
    run_id          INTEGER NOT NULL,
    store_id        TEXT    NOT NULL,
    till_id         TEXT    NOT NULL,
    business_date   TEXT    NOT NULL CHECK (date(business_date) IS business_date),
    rule_code       TEXT    NOT NULL,
    passed          INTEGER NOT NULL CHECK (passed IN (0, 1)),
    expected_value  INTEGER,
    actual_value    INTEGER,
    detail          TEXT    CHECK (detail IS NULL OR json_valid(detail)),
    PRIMARY KEY (run_id, store_id, till_id, business_date, rule_code)
) WITHOUT ROWID;

CREATE INDEX check_result_day_ix ON recon_check_result (store_id, business_date);

CREATE TABLE recon_state_transition (
    transition_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    store_id        TEXT    NOT NULL,
    business_date   TEXT    NOT NULL CHECK (date(business_date) IS business_date),
    from_status     TEXT    CHECK (from_status IS NULL OR from_status IN ('AWAITING', 'PROVISIONAL', 'FINAL', 'QUARANTINED')),
    to_status       TEXT    NOT NULL CHECK (to_status IN ('AWAITING', 'PROVISIONAL', 'FINAL', 'QUARANTINED')),
    run_id          INTEGER,
    actor           TEXT    NOT NULL,
    reason          TEXT    NOT NULL,
    at              TEXT    NOT NULL CHECK (datetime(at) IS NOT NULL)
);

CREATE INDEX state_transition_day_ix ON recon_state_transition (store_id, business_date);

CREATE TABLE recon_quarantine_case (
    case_id            INTEGER PRIMARY KEY AUTOINCREMENT,
    store_id           TEXT    NOT NULL,
    business_date      TEXT    NOT NULL CHECK (date(business_date) IS business_date),
    reason_codes       TEXT    NOT NULL CHECK (CASE WHEN json_valid(reason_codes) THEN json_type(reason_codes) = 'array' ELSE 0 END),
    evidence           TEXT    NOT NULL CHECK (json_valid(evidence)),
    evidence_hash      TEXT    NOT NULL CHECK (length(evidence_hash) = 64),
    status             TEXT    NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'AUTO_RESOLVED', 'RELEASED')),
    opened_run_id      INTEGER NOT NULL,
    opened_at          TEXT    NOT NULL CHECK (datetime(opened_at) IS NOT NULL),
    resolution_action  TEXT    CHECK (resolution_action IS NULL OR resolution_action IN
                       ('DATA_COMPLETED', 'ACCEPT_INCOMING', 'KEEP_EXISTING', 'OVERRIDE_PUBLISH')),
    resolved_by        TEXT,
    resolved_at        TEXT    CHECK (resolved_at IS NULL OR datetime(resolved_at) IS NOT NULL),
    resolution_note    TEXT,
    CHECK (status = 'OPEN' OR (resolution_action IS NOT NULL AND resolved_at IS NOT NULL)),
    -- Stricter than PostgreSQL's NULL-permissive form: a RELEASED case MUST have approver and a >= 20 char note (FR12).
    CHECK (status <> 'RELEASED'
           OR (resolved_by IS NOT NULL AND resolution_note IS NOT NULL AND length(resolution_note) >= 20))
);

CREATE UNIQUE INDEX one_open_case_per_store_day
    ON recon_quarantine_case (store_id, business_date) WHERE status = 'OPEN';

-- ---------------------------------------------------------------- publish
-- Append-only versions. A new version is written only when figures OR status change (ADR-008).
CREATE TABLE publish_store_day_sales (
    store_id           TEXT    NOT NULL,
    business_date      TEXT    NOT NULL CHECK (date(business_date) IS business_date),
    version            INTEGER NOT NULL CHECK (version > 0),
    status             TEXT    NOT NULL CHECK (status IN ('PROVISIONAL', 'FINAL')),
    sales_paise        INTEGER NOT NULL,
    returns_paise      INTEGER NOT NULL,
    discount_paise     INTEGER NOT NULL,
    net_sales_paise    INTEGER NOT NULL,
    cash_paise         INTEGER NOT NULL,
    card_paise         INTEGER NOT NULL,
    upi_paise          INTEGER NOT NULL,
    txn_count          INTEGER NOT NULL,
    line_count         INTEGER NOT NULL,
    tills_expected     INTEGER NOT NULL,
    tills_reported     INTEGER NOT NULL,
    is_override        INTEGER NOT NULL DEFAULT 0 CHECK (is_override IN (0, 1)),
    override_case_id   INTEGER,
    figures_hash       TEXT    NOT NULL CHECK (length(figures_hash) = 64),
    published_run_id   INTEGER NOT NULL,
    published_at       TEXT    NOT NULL CHECK (datetime(published_at) IS NOT NULL),
    superseded_at      TEXT    CHECK (superseded_at IS NULL OR datetime(superseded_at) IS NOT NULL),
    PRIMARY KEY (store_id, business_date, version),
    CHECK (net_sales_paise = sales_paise - returns_paise),
    CHECK (cash_paise + card_paise + upi_paise = net_sales_paise),
    CHECK (is_override = 0 OR override_case_id IS NOT NULL)
) WITHOUT ROWID;

CREATE UNIQUE INDEX store_day_sales_one_current
    ON publish_store_day_sales (store_id, business_date) WHERE superseded_at IS NULL;

CREATE INDEX store_day_sales_pub_ix ON publish_store_day_sales (published_at);

CREATE VIEW publish_v_store_day_current AS
SELECT p.store_id, p.business_date, p.version, p.status, p.sales_paise, p.returns_paise, p.discount_paise,
       p.net_sales_paise, p.cash_paise, p.card_paise, p.upi_paise, p.txn_count, p.line_count,
       p.tills_expected, p.tills_reported, p.is_override, p.override_case_id, p.figures_hash,
       p.published_run_id, p.published_at, p.superseded_at,
       s.status AS pipeline_status, s.under_review, s.overdue
FROM publish_store_day_sales p
JOIN recon_store_day_state s ON s.store_id = p.store_id AND s.business_date = p.business_date
WHERE p.superseded_at IS NULL;

CREATE TABLE publish_restatement (
    restatement_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    store_id          TEXT    NOT NULL,
    business_date     TEXT    NOT NULL CHECK (date(business_date) IS business_date),
    from_version      INTEGER NOT NULL,
    to_version        INTEGER NOT NULL,
    old_net_paise     INTEGER NOT NULL,
    new_net_paise     INTEGER NOT NULL,
    delta_paise       INTEGER GENERATED ALWAYS AS (new_net_paise - old_net_paise) STORED,
    old_status        TEXT    NOT NULL,
    new_status        TEXT    NOT NULL,
    was_final         INTEGER NOT NULL CHECK (was_final IN (0, 1)),
    severity          TEXT    NOT NULL CHECK (severity IN ('INFO', 'HIGH')),
    reason_code       TEXT    NOT NULL CHECK (reason_code IN ('LATE_FILE', 'RESEND_COMPLETION', 'RELEASE', 'BACKFILL')),
    trigger_file_id   INTEGER REFERENCES landing_source_file (file_id),
    run_id            INTEGER NOT NULL,
    at                TEXT    NOT NULL CHECK (datetime(at) IS NOT NULL),
    CHECK (severity = 'HIGH' OR was_final = 0)
);

CREATE INDEX restatement_day_ix ON publish_restatement (store_id, business_date);
CREATE INDEX restatement_at_ix ON publish_restatement (at);

-- Published figure -> source files (per version). Line level via core_*.source_file_id.
CREATE TABLE publish_figure_lineage (
    store_id          TEXT    NOT NULL,
    business_date     TEXT    NOT NULL,
    version           INTEGER NOT NULL,
    file_id           INTEGER NOT NULL REFERENCES landing_source_file (file_id),
    till_id           TEXT    NOT NULL,
    line_rows         INTEGER NOT NULL,
    payment_rows      INTEGER NOT NULL,
    net_paise         INTEGER NOT NULL,
    PRIMARY KEY (store_id, business_date, version, file_id),
    FOREIGN KEY (store_id, business_date, version)
        REFERENCES publish_store_day_sales (store_id, business_date, version)
) WITHOUT ROWID;

-- ---------------------------------------------------------------- ops
CREATE TABLE ops_pipeline_run (
    run_id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    mode                   TEXT    NOT NULL CHECK (mode IN ('INCREMENTAL', 'BACKFILL', 'REPLAY', 'FINALISE', 'RELEASE')),
    params                 TEXT    NOT NULL DEFAULT '{}' CHECK (json_valid(params)),
    code_version           TEXT    NOT NULL,
    started_at             TEXT    NOT NULL CHECK (datetime(started_at) IS NOT NULL),
    finished_at            TEXT    CHECK (finished_at IS NULL OR datetime(finished_at) IS NOT NULL),
    status                 TEXT    NOT NULL DEFAULT 'RUNNING' CHECK (status IN ('RUNNING', 'SUCCEEDED', 'FAILED')),
    files_seen             INTEGER NOT NULL DEFAULT 0,
    files_new              INTEGER NOT NULL DEFAULT 0,
    files_replayed         INTEGER NOT NULL DEFAULT 0,
    files_rejected         INTEGER NOT NULL DEFAULT 0,
    store_days_evaluated   INTEGER NOT NULL DEFAULT 0,
    store_days_published   INTEGER NOT NULL DEFAULT 0,
    store_days_quarantined INTEGER NOT NULL DEFAULT 0,
    error                  TEXT
);

-- Commands from the API (release, backfill). The pipeline is the only writer of business tables.
CREATE TABLE ops_command (
    command_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    command_type   TEXT    NOT NULL CHECK (command_type IN ('RELEASE', 'BACKFILL')),
    payload        TEXT    NOT NULL CHECK (json_valid(payload)),
    requested_by   TEXT    NOT NULL,
    requested_at   TEXT    NOT NULL CHECK (datetime(requested_at) IS NOT NULL),
    status         TEXT    NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'RUNNING', 'DONE', 'FAILED')),
    run_id         INTEGER REFERENCES ops_pipeline_run (run_id),
    error          TEXT
);

CREATE INDEX command_status_ix ON ops_command (status, command_id);

CREATE TABLE ops_backfill (
    backfill_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    from_date      TEXT    NOT NULL CHECK (date(from_date) IS from_date),
    to_date        TEXT    NOT NULL CHECK (date(to_date) IS to_date),
    store_ids      TEXT    CHECK (store_ids IS NULL OR CASE WHEN json_valid(store_ids) THEN json_type(store_ids) = 'array' ELSE 0 END),
    mode           TEXT    NOT NULL CHECK (mode IN ('REPUBLISH', 'REINGEST')),
    requested_by   TEXT    NOT NULL,
    created_at     TEXT    NOT NULL CHECK (datetime(created_at) IS NOT NULL),
    status         TEXT    NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'RUNNING', 'DONE', 'FAILED')),
    CHECK (to_date >= from_date)
);

CREATE TABLE ops_backfill_checkpoint (
    backfill_id    INTEGER NOT NULL REFERENCES ops_backfill (backfill_id),
    business_date  TEXT    NOT NULL CHECK (date(business_date) IS business_date),
    status         TEXT    NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'DONE', 'FAILED')),
    run_id         INTEGER,
    started_at     TEXT    CHECK (started_at IS NULL OR datetime(started_at) IS NOT NULL),
    finished_at    TEXT    CHECK (finished_at IS NULL OR datetime(finished_at) IS NOT NULL),
    PRIMARY KEY (backfill_id, business_date)
) WITHOUT ROWID;

CREATE TABLE ops_alert (
    alert_id         INTEGER PRIMARY KEY AUTOINCREMENT,
    severity         TEXT    NOT NULL CHECK (severity IN ('INFO', 'WARN', 'HIGH')),
    code             TEXT    NOT NULL,
    store_id         TEXT,
    business_date    TEXT    CHECK (business_date IS NULL OR date(business_date) IS business_date),
    message          TEXT    NOT NULL,
    payload          TEXT    NOT NULL DEFAULT '{}' CHECK (json_valid(payload)),
    dedupe_key       TEXT    NOT NULL UNIQUE,
    created_at       TEXT    NOT NULL CHECK (datetime(created_at) IS NOT NULL),
    acknowledged_by  TEXT,
    acknowledged_at  TEXT    CHECK (acknowledged_at IS NULL OR datetime(acknowledged_at) IS NOT NULL)
);

-- cost is stored as integer micro-USD (1 USD = 1,000,000) so no floating point ever represents money.
CREATE TABLE ops_explainer_cache (
    case_id          INTEGER NOT NULL REFERENCES recon_quarantine_case (case_id),
    evidence_hash    TEXT    NOT NULL CHECK (length(evidence_hash) = 64),
    prompt_version   TEXT    NOT NULL,
    model            TEXT    NOT NULL,
    depth            TEXT    NOT NULL CHECK (depth IN ('QUICK', 'DEEP', 'FALLBACK')),
    response         TEXT    NOT NULL CHECK (json_valid(response)),
    input_tokens     INTEGER,
    output_tokens    INTEGER,
    cost_micro_usd   INTEGER CHECK (cost_micro_usd IS NULL OR cost_micro_usd >= 0),
    latency_ms       INTEGER,
    created_at       TEXT    NOT NULL CHECK (datetime(created_at) IS NOT NULL),
    PRIMARY KEY (case_id, evidence_hash, prompt_version, model)
) WITHOUT ROWID;

-- Freshness: first receipt of any file for a store-day -> first publication.
CREATE VIEW ops_v_store_day_freshness AS
SELECT f.store_id, f.business_date,
       min(f.first_received_at) AS first_file_at,
       (SELECT min(p.published_at) FROM publish_store_day_sales p
         WHERE p.store_id = f.store_id AND p.business_date = f.business_date) AS first_published_at
FROM landing_source_file f
WHERE f.store_id IS NOT NULL
GROUP BY f.store_id, f.business_date;

-- ---------------------------------------------------------------- audit
CREATE TABLE audit_user_action (
    action_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    actor       TEXT NOT NULL,
    role        TEXT NOT NULL,
    action      TEXT NOT NULL,
    target      TEXT NOT NULL,
    payload     TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(payload)),
    at          TEXT NOT NULL CHECK (datetime(at) IS NOT NULL)
);

-- ---------------------------------------------------------------- append-only guards (added for SQLite)
-- publish_store_day_sales: only superseded_at may change, once, from NULL. No deletes.
CREATE TRIGGER publish_sales_no_update
BEFORE UPDATE OF store_id, business_date, version, status, sales_paise, returns_paise, discount_paise,
    net_sales_paise, cash_paise, card_paise, upi_paise, txn_count, line_count, tills_expected, tills_reported,
    is_override, override_case_id, figures_hash, published_run_id, published_at
ON publish_store_day_sales
BEGIN
    SELECT RAISE(ABORT, 'publish_store_day_sales is append-only: only superseded_at may be set');
END;

CREATE TRIGGER publish_sales_supersede_once
BEFORE UPDATE OF superseded_at ON publish_store_day_sales
WHEN OLD.superseded_at IS NOT NULL
BEGIN
    SELECT RAISE(ABORT, 'publish_store_day_sales.superseded_at is already set');
END;

CREATE TRIGGER publish_sales_no_delete
BEFORE DELETE ON publish_store_day_sales
BEGIN
    SELECT RAISE(ABORT, 'publish_store_day_sales is append-only: rows cannot be deleted');
END;

CREATE TRIGGER publish_restatement_no_update
BEFORE UPDATE ON publish_restatement
BEGIN
    SELECT RAISE(ABORT, 'publish_restatement is append-only');
END;

CREATE TRIGGER publish_restatement_no_delete
BEFORE DELETE ON publish_restatement
BEGIN
    SELECT RAISE(ABORT, 'publish_restatement is append-only');
END;

CREATE TRIGGER publish_lineage_no_update
BEFORE UPDATE ON publish_figure_lineage
BEGIN
    SELECT RAISE(ABORT, 'publish_figure_lineage is append-only');
END;

CREATE TRIGGER publish_lineage_no_delete
BEFORE DELETE ON publish_figure_lineage
BEGIN
    SELECT RAISE(ABORT, 'publish_figure_lineage is append-only');
END;

CREATE TRIGGER audit_action_no_update
BEFORE UPDATE ON audit_user_action
BEGIN
    SELECT RAISE(ABORT, 'audit_user_action is append-only');
END;

CREATE TRIGGER audit_action_no_delete
BEFORE DELETE ON audit_user_action
BEGIN
    SELECT RAISE(ABORT, 'audit_user_action is append-only');
END;

CREATE TRIGGER state_transition_no_update
BEFORE UPDATE ON recon_state_transition
BEGIN
    SELECT RAISE(ABORT, 'recon_state_transition is append-only');
END;

CREATE TRIGGER state_transition_no_delete
BEFORE DELETE ON recon_state_transition
BEGIN
    SELECT RAISE(ABORT, 'recon_state_transition is append-only');
END;

-- Reference schema extracted verbatim from 'POS Feed Reconciliation Pipeline - Plan.pdf' Appendix A (plan v1.0).
-- Reference only. Alembic revision 0001 (T03) must reproduce it exactly. Do not apply by hand.
-- =====================================================================
-- POS Feed Reconciliation Pipeline : PostgreSQL 16 reference schema
-- Money is ALWAYS integer paise (BIGINT). Never float, never numeric(x,2).
-- =====================================================================
CREATE SCHEMA ref;      -- master data: stores, tills, closures
CREATE SCHEMA landing;  -- every file received, raw facts about it (bronze)
CREATE SCHEMA core;     -- deduplicated transaction lines/payments/trailers (silver)
CREATE SCHEMA recon;    -- reconciliation results, store-day state, quarantine
CREATE SCHEMA publish;  -- versioned published figures, restatements, lineage (gold)
CREATE SCHEMA ops;      -- runs, backfills, commands, alerts, explainer cache
CREATE SCHEMA audit;    -- human actions
-- ---------------------------------------------------------------- ref
CREATE TABLE ref.store (
    store_id      text PRIMARY KEY CHECK (store_id ~ '^S[0-9]{3}$'),
    store_name    text NOT NULL,
    city          text NOT NULL,
    region        text NOT NULL,
    latitude      numeric(9,6) NOT NULL,
    longitude     numeric(9,6) NOT NULL,
    timezone      text NOT NULL DEFAULT 'Asia/Kolkata',
    opened_on     date NOT NULL,
    closed_on     date
);
CREATE TABLE ref.till (
    store_id      text NOT NULL REFERENCES ref.store,
    till_id       text NOT NULL CHECK (till_id ~ '^T[0-9]{2}$'),
    active_from   date NOT NULL,
    active_to     date,
    PRIMARY KEY (store_id, till_id)
);
CREATE TABLE ref.store_closure (
    store_id      text NOT NULL REFERENCES ref.store,
    business_date date NOT NULL,
    reason        text NOT NULL,
    PRIMARY KEY (store_id, business_date)
);
CREATE TABLE ref.till_closure (
    store_id      text NOT NULL,
    till_id       text NOT NULL,
    business_date date NOT NULL,
    reason        text NOT NULL,
    PRIMARY KEY (store_id, till_id, business_date),
    FOREIGN KEY (store_id, till_id) REFERENCES ref.till
);
-- Tills that are expected to send a file for a store-day.
CREATE FUNCTION ref.expected_tills(p_store text, p_date date)
RETURNS TABLE (till_id text) LANGUAGE sql STABLE AS $$
    SELECT t.till_id
    FROM ref.till t
    WHERE t.store_id = p_store
      AND t.active_from <= p_date
      AND (t.active_to IS NULL OR t.active_to >= p_date)
      AND NOT EXISTS (SELECT 1 FROM ref.store_closure c
                      WHERE c.store_id = p_store AND c.business_date = p_date)
      AND NOT EXISTS (SELECT 1 FROM ref.till_closure c
                      WHERE c.store_id = p_store AND c.till_id = t.till_id
                        AND c.business_date = p_date)
$$;
-- ---------------------------------------------------------------- landing
CREATE TYPE landing.file_status AS ENUM
    ('RECEIVED', 'PARSED', 'PARSED_INCOMPLETE', 'REJECTED');
CREATE TABLE landing.source_file (
    file_id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    sha256              char(64) NOT NULL UNIQUE,          -- byte-identical replay detection
    original_name       text NOT NULL,
    stored_path         text NOT NULL,                     -- immutable archive location
    size_bytes          bigint NOT NULL CHECK (size_bytes >= 0),
    first_received_at   timestamptz NOT NULL,
    -- from the H (header) record; NULL when the header could not be read
    store_id            text,
    till_id             text,
    business_date       date,
    file_seq            int,
    format_version      text,
    status              landing.file_status NOT NULL DEFAULT 'RECEIVED',
    has_valid_trailer   boolean,
    record_rows         int,
    malformed_rows      int,
    reject_code         text,
    reject_detail       text,
    parsed_at           timestamptz,
    parsed_run_id       bigint
);
CREATE INDEX source_file_store_day_ix ON landing.source_file (store_id, business_date);
-- Every arrival, including byte-identical replays (operational log, not business data).
CREATE TABLE landing.file_receipt (
    receipt_id     bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    file_id        bigint NOT NULL REFERENCES landing.source_file,
    received_name  text NOT NULL,
    received_at    timestamptz NOT NULL,
    is_replay      boolean NOT NULL,
    run_id         bigint
);
-- Rows that failed parsing or row validation (incl. CRC failure on a cut-off last row).
CREATE TABLE landing.rejected_row (
    file_id         bigint NOT NULL REFERENCES landing.source_file,
    source_line_no  int    NOT NULL,
    error_code      text   NOT NULL,
    raw_excerpt     text   NOT NULL,          -- first 200 chars only
    PRIMARY KEY (file_id, source_line_no)
);
-- ---------------------------------------------------------------- core
-- One row per sold/returned item. Identity = composite key (ADR-002).
CREATE TABLE core.txn_line (
    store_id           text     NOT NULL,
    till_id            text     NOT NULL,
    business_date      date     NOT NULL,
    txn_no             int      NOT NULL CHECK (txn_no > 0),
    line_no            smallint NOT NULL CHECK (line_no > 0),
    txn_ts             timestamptz NOT NULL,
    txn_type           text     NOT NULL CHECK (txn_type IN ('SALE', 'RETURN')),
    sku                text     NOT NULL,
    qty                int      NOT NULL CHECK (qty > 0),
    unit_price_paise   bigint   NOT NULL CHECK (unit_price_paise >= 0),
    discount_paise     bigint   NOT NULL DEFAULT 0 CHECK (discount_paise >= 0),
    line_amount_paise  bigint   NOT NULL,     -- signed: negative for RETURN
    content_hash       char(64) NOT NULL,     -- sha256 of normalised business fields
    source_file_id     bigint   NOT NULL REFERENCES landing.source_file,
    source_line_no     int      NOT NULL,
    loaded_run_id      bigint   NOT NULL,
    loaded_at          timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (store_id, till_id, business_date, txn_no, line_no),
    CHECK (line_amount_paise =
           (CASE WHEN txn_type = 'RETURN' THEN -1 ELSE 1 END)
           * (qty * unit_price_paise - discount_paise))
) PARTITION BY RANGE (business_date);
CREATE TABLE core.txn_line_default PARTITION OF core.txn_line DEFAULT;
-- Monthly partitions are created by migration helper, e.g.:
CREATE TABLE core.txn_line_2026_12 PARTITION OF core.txn_line
    FOR VALUES FROM ('2026-12-01') TO ('2027-01-01');
CREATE INDEX txn_line_source_ix ON core.txn_line (source_file_id);
CREATE TABLE core.txn_payment (
    store_id        text     NOT NULL,
    till_id         text     NOT NULL,
    business_date   date     NOT NULL,
    txn_no          int      NOT NULL,
    tender_seq      smallint NOT NULL CHECK (tender_seq > 0),
    tender_type     text     NOT NULL CHECK (tender_type IN ('CASH', 'CARD', 'UPI')),
    amount_paise    bigint   NOT NULL,        -- signed: negative for refunds
    content_hash    char(64) NOT NULL,
    source_file_id  bigint   NOT NULL REFERENCES landing.source_file,
    source_line_no  int      NOT NULL,
    loaded_run_id   bigint   NOT NULL,
    PRIMARY KEY (store_id, till_id, business_date, txn_no, tender_seq)
) PARTITION BY RANGE (business_date);
CREATE TABLE core.txn_payment_default PARTITION OF core.txn_payment DEFAULT;
-- The till's own declared totals (Z record). Independent of the lines (ADR-001).
-- No CHECKs on purpose: an internally inconsistent trailer must load and then FAIL rule R02.
CREATE TABLE core.till_trailer (
    store_id           text   NOT NULL,
    till_id            text   NOT NULL,
    business_date      date   NOT NULL,
    record_count       int    NOT NULL,
    txn_count          int    NOT NULL,
    line_count         int    NOT NULL,
    sales_paise        bigint NOT NULL,
    returns_paise      bigint NOT NULL,
    discount_paise     bigint NOT NULL,
    net_sales_paise    bigint NOT NULL,
    cash_paise         bigint NOT NULL,
    card_paise         bigint NOT NULL,
    upi_paise          bigint NOT NULL,
    content_hash       char(64) NOT NULL,
    source_file_id     bigint NOT NULL REFERENCES landing.source_file,
    source_line_no     int    NOT NULL,
    loaded_run_id      bigint NOT NULL,
    PRIMARY KEY (store_id, till_id, business_date)
);
-- Same key, different content. Never overwritten silently (ADR-003).
CREATE TABLE core.key_conflict (
    conflict_id       bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    entity            text   NOT NULL CHECK (entity IN ('LINE', 'PAYMENT', 'TRAILER')),
    store_id          text   NOT NULL,
    till_id           text   NOT NULL,
    business_date     date   NOT NULL,
    natural_key       text   NOT NULL,           -- e.g. 'txn=1042|line=3'
    existing_hash     char(64),                  -- NULL for intra-file conflicts
    existing_file_id  bigint REFERENCES landing.source_file,
    incoming_hash     char(64) NOT NULL,
    incoming_file_id  bigint NOT NULL REFERENCES landing.source_file,
    incoming_row      jsonb  NOT NULL,
    detected_run_id   bigint NOT NULL,
    detected_at       timestamptz NOT NULL DEFAULT now(),
    resolution        text   NOT NULL DEFAULT 'OPEN'
                      CHECK (resolution IN ('OPEN', 'KEPT_EXISTING', 'ACCEPTED_INCOMING')),
    resolved_case_id  bigint,
    UNIQUE (entity, store_id, till_id, business_date, natural_key, incoming_hash)
);
-- Rows replaced through an approved ACCEPT_INCOMING release keep their history
-- so lineage of older published versions stays exact.
CREATE TABLE core.txn_line_history (
    LIKE core.txn_line,
    superseded_at        timestamptz NOT NULL,
    superseded_by_file   bigint NOT NULL,
    superseded_case_id   bigint NOT NULL
);
-- ---------------------------------------------------------------- recon
CREATE TYPE recon.store_day_status AS ENUM
    ('AWAITING', 'PROVISIONAL', 'FINAL', 'QUARANTINED');
CREATE TABLE recon.store_day_state (
    store_id            text NOT NULL REFERENCES ref.store,
    business_date       date NOT NULL,
    status              recon.store_day_status NOT NULL DEFAULT 'AWAITING',
    tills_expected      smallint NOT NULL,
    tills_received      smallint NOT NULL DEFAULT 0,
    tills_reconciled    smallint NOT NULL DEFAULT 0,
    current_version     int,                         -- latest published version, if any
    finalise_after      timestamptz NOT NULL,        -- e.g. D+2 06:00 IST (configurable)
    overdue             boolean NOT NULL DEFAULT false,
    under_review        boolean NOT NULL DEFAULT false, -- published version exists but day is quarantined
    last_evaluated_run  bigint,
    last_changed_at     timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (store_id, business_date)
);
CREATE INDEX store_day_state_status_ix ON recon.store_day_state (business_date, status);
-- Result of every rule for every till-day on every evaluation (history kept).
CREATE TABLE recon.check_result (
    run_id          bigint NOT NULL,
    store_id        text   NOT NULL,
    till_id         text   NOT NULL,
    business_date   date   NOT NULL,
    rule_code       text   NOT NULL,       -- R01..R08, see section 9.4
    passed          boolean NOT NULL,
    expected_value  bigint,
    actual_value    bigint,
    detail          jsonb,
    PRIMARY KEY (run_id, store_id, till_id, business_date, rule_code)
);
CREATE TABLE recon.state_transition (
    transition_id   bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    store_id        text NOT NULL,
    business_date   date NOT NULL,
    from_status     recon.store_day_status,
    to_status       recon.store_day_status NOT NULL,
    run_id          bigint,
    actor           text NOT NULL,          -- 'pipeline' or user id
    reason          text NOT NULL,
    at              timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE recon.quarantine_case (
    case_id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    store_id           text NOT NULL,
    business_date      date NOT NULL,
    reason_codes       text[] NOT NULL,
    evidence           jsonb  NOT NULL,     -- structured facts; input to the explainer
    evidence_hash      char(64) NOT NULL,
    status             text NOT NULL DEFAULT 'OPEN'
                       CHECK (status IN ('OPEN', 'AUTO_RESOLVED', 'RELEASED')),
    opened_run_id      bigint NOT NULL,
    opened_at          timestamptz NOT NULL DEFAULT now(),
    resolution_action  text CHECK (resolution_action IN
                       ('DATA_COMPLETED', 'ACCEPT_INCOMING', 'KEEP_EXISTING', 'OVERRIDE_PUBLISH')),
    resolved_by        text,
    resolved_at        timestamptz,
    resolution_note    text,
    CHECK (status = 'OPEN' OR (resolution_action IS NOT NULL AND resolved_at IS NOT NULL)),
    CHECK (status <> 'RELEASED' OR (resolved_by IS NOT NULL AND length(resolution_note) >= 20))
);
CREATE UNIQUE INDEX one_open_case_per_store_day
    ON recon.quarantine_case (store_id, business_date) WHERE status = 'OPEN';
-- ---------------------------------------------------------------- publish
-- Append-only versions. A new version is written only when figures OR status change.
CREATE TABLE publish.store_day_sales (
    store_id           text   NOT NULL,
    business_date      date   NOT NULL,
    version            int    NOT NULL CHECK (version > 0),
    status             text   NOT NULL CHECK (status IN ('PROVISIONAL', 'FINAL')),
    sales_paise        bigint NOT NULL,
    returns_paise      bigint NOT NULL,
    discount_paise     bigint NOT NULL,
    net_sales_paise    bigint NOT NULL,
    cash_paise         bigint NOT NULL,
    card_paise         bigint NOT NULL,
    upi_paise          bigint NOT NULL,
    txn_count          int    NOT NULL,
    line_count         int    NOT NULL,
    tills_expected     smallint NOT NULL,
    tills_reported     smallint NOT NULL,
    is_override        boolean NOT NULL DEFAULT false,
    override_case_id   bigint,
    figures_hash       char(64) NOT NULL,   -- hash of figures+status: skip no-op republish
    published_run_id   bigint NOT NULL,
    published_at       timestamptz NOT NULL,
    superseded_at      timestamptz,         -- NULL = current version
    PRIMARY KEY (store_id, business_date, version),
    CHECK (net_sales_paise = sales_paise - returns_paise),
    CHECK (cash_paise + card_paise + upi_paise = net_sales_paise),
    CHECK (NOT is_override OR override_case_id IS NOT NULL)
);
CREATE UNIQUE INDEX store_day_sales_one_current
    ON publish.store_day_sales (store_id, business_date) WHERE superseded_at IS NULL;
CREATE VIEW publish.v_store_day_current AS
SELECT p.*, s.status AS pipeline_status, s.under_review, s.overdue
FROM publish.store_day_sales p
JOIN recon.store_day_state s USING (store_id, business_date)
WHERE p.superseded_at IS NULL;
-- "What did the report say at time X?"  (as-of query)
CREATE FUNCTION publish.store_day_as_of(p_as_of timestamptz)
RETURNS SETOF publish.store_day_sales LANGUAGE sql STABLE AS $$
    SELECT * FROM publish.store_day_sales
    WHERE published_at <= p_as_of
      AND (superseded_at IS NULL OR superseded_at > p_as_of)
$$;
CREATE TABLE publish.restatement (
    restatement_id    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    store_id          text NOT NULL,
    business_date     date NOT NULL,
    from_version      int  NOT NULL,
    to_version        int  NOT NULL,
    old_net_paise     bigint NOT NULL,
    new_net_paise     bigint NOT NULL,
    delta_paise       bigint GENERATED ALWAYS AS (new_net_paise - old_net_paise) STORED,
    old_status        text NOT NULL,
    new_status        text NOT NULL,
    was_final         boolean NOT NULL,
    severity          text NOT NULL CHECK (severity IN ('INFO', 'HIGH')),
    reason_code       text NOT NULL CHECK (reason_code IN
                      ('LATE_FILE', 'RESEND_COMPLETION', 'RELEASE', 'BACKFILL')),
    trigger_file_id   bigint REFERENCES landing.source_file,
    run_id            bigint NOT NULL,
    at                timestamptz NOT NULL DEFAULT now(),
    CHECK (severity = 'HIGH' OR NOT was_final)
);
-- Published figure -> source files (per version). Line level via core.*.source_file_id.
CREATE TABLE publish.figure_lineage (
    store_id          text   NOT NULL,
    business_date     date   NOT NULL,
    version           int    NOT NULL,
    file_id           bigint NOT NULL REFERENCES landing.source_file,
    till_id           text   NOT NULL,
    line_rows         int    NOT NULL,
    payment_rows      int    NOT NULL,
    net_paise         bigint NOT NULL,
    PRIMARY KEY (store_id, business_date, version, file_id),
    FOREIGN KEY (store_id, business_date, version) REFERENCES publish.store_day_sales
);
-- ---------------------------------------------------------------- ops
CREATE TABLE ops.pipeline_run (
    run_id                 bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    mode                   text NOT NULL CHECK (mode IN
                           ('INCREMENTAL', 'BACKFILL', 'REPLAY', 'FINALISE', 'RELEASE')),
    params                 jsonb NOT NULL DEFAULT '{}',
    code_version           text NOT NULL,       -- git SHA of the running image
    started_at             timestamptz NOT NULL DEFAULT now(),
    finished_at            timestamptz,
    status                 text NOT NULL DEFAULT 'RUNNING'
                           CHECK (status IN ('RUNNING', 'SUCCEEDED', 'FAILED')),
    files_seen             int NOT NULL DEFAULT 0,
    files_new              int NOT NULL DEFAULT 0,
    files_replayed         int NOT NULL DEFAULT 0,
    files_rejected         int NOT NULL DEFAULT 0,
    store_days_evaluated   int NOT NULL DEFAULT 0,
    store_days_published   int NOT NULL DEFAULT 0,
    store_days_quarantined int NOT NULL DEFAULT 0,
    error                  text
);
-- Commands from the API (release, backfill). The pipeline is the only writer of business tables.
CREATE TABLE ops.command (
    command_id     bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    command_type   text NOT NULL CHECK (command_type IN ('RELEASE', 'BACKFILL')),
    payload        jsonb NOT NULL,
    requested_by   text NOT NULL,
    requested_at   timestamptz NOT NULL DEFAULT now(),
    status         text NOT NULL DEFAULT 'PENDING'
                   CHECK (status IN ('PENDING', 'RUNNING', 'DONE', 'FAILED')),
    run_id         bigint REFERENCES ops.pipeline_run,
    error          text
);
CREATE TABLE ops.backfill (
    backfill_id    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    from_date      date NOT NULL,
    to_date        date NOT NULL CHECK (to_date >= from_date),
    store_ids      text[],                -- NULL = all stores
    mode           text NOT NULL CHECK (mode IN ('REPUBLISH', 'REINGEST')),
    requested_by   text NOT NULL,
    created_at     timestamptz NOT NULL DEFAULT now(),
    status         text NOT NULL DEFAULT 'PENDING'
                   CHECK (status IN ('PENDING', 'RUNNING', 'DONE', 'FAILED'))
);
CREATE TABLE ops.backfill_checkpoint (
    backfill_id    bigint NOT NULL REFERENCES ops.backfill,
    business_date  date   NOT NULL,
    status         text   NOT NULL DEFAULT 'PENDING'
                   CHECK (status IN ('PENDING', 'DONE', 'FAILED')),
    run_id         bigint,
    started_at     timestamptz,
    finished_at    timestamptz,
    PRIMARY KEY (backfill_id, business_date)
);
CREATE TABLE ops.alert (
    alert_id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    severity         text NOT NULL CHECK (severity IN ('INFO', 'WARN', 'HIGH')),
    code             text NOT NULL,
    store_id         text,
    business_date    date,
    message          text NOT NULL,
    payload          jsonb NOT NULL DEFAULT '{}',
    dedupe_key       text NOT NULL UNIQUE,   -- same condition never alerts twice
    created_at       timestamptz NOT NULL DEFAULT now(),
    acknowledged_by  text,
    acknowledged_at  timestamptz
);
CREATE TABLE ops.explainer_cache (
    case_id          bigint NOT NULL REFERENCES recon.quarantine_case,
    evidence_hash    char(64) NOT NULL,
    prompt_version   text NOT NULL,
    model            text NOT NULL,
    depth            text NOT NULL CHECK (depth IN ('QUICK', 'DEEP', 'FALLBACK')),
    response         jsonb NOT NULL,
    input_tokens     int,
    output_tokens    int,
    cost_usd         numeric(10,6),
    latency_ms       int,
    created_at       timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (case_id, evidence_hash, prompt_version, model)
);
-- Freshness: first receipt of any file for a store-day -> first publication.
CREATE VIEW ops.v_store_day_freshness AS
SELECT f.store_id, f.business_date,
       min(f.first_received_at)                               AS first_file_at,
       (SELECT min(p.published_at) FROM publish.store_day_sales p
         WHERE p.store_id = f.store_id AND p.business_date = f.business_date) AS first_published_at
FROM landing.source_file f
WHERE f.store_id IS NOT NULL
GROUP BY f.store_id, f.business_date;
-- ---------------------------------------------------------------- audit
CREATE TABLE audit.user_action (
    action_id   bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    actor       text NOT NULL,
    role        text NOT NULL,
    action      text NOT NULL,
    target      text NOT NULL,
    payload     jsonb NOT NULL DEFAULT '{}',
    at          timestamptz NOT NULL DEFAULT now()
);
-- ---------------------------------------------------------------- roles (least privilege)
CREATE ROLE posrecon_pipeline NOLOGIN;   -- the only writer of landing/core/recon/publish
CREATE ROLE posrecon_api      NOLOGIN;   -- reads everything; writes only commands, cache, audit
CREATE ROLE posrecon_readonly NOLOGIN;   -- BI / analysts
GRANT USAGE ON SCHEMA ref, landing, core, recon, publish, ops, audit
      TO posrecon_pipeline, posrecon_api, posrecon_readonly;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA landing, core, recon, publish, ops
      TO posrecon_pipeline;
GRANT SELECT ON ALL TABLES IN SCHEMA ref, landing, core, recon, publish, ops, audit
      TO posrecon_api, posrecon_readonly, posrecon_pipeline;
GRANT INSERT ON ops.command, ops.explainer_cache, audit.user_action TO posrecon_api;
REVOKE SELECT ON ops.explainer_cache FROM posrecon_readonly;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA landing, core, recon, publish, ops, audit TO posrecon_pipeline;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA ops, audit TO posrecon_api;

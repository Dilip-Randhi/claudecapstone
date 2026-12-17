-- Merge SQL for ONE parsed file, SQLite translation of plan Appendix B (reference: docs/reference/merge.sql).
-- Runs inside ONE transaction (BEGIN IMMEDIATE) after staging; the caller binds :file_id, :run_id and :now
-- (:now comes from posrecon.clock.Clock, never from SQL). stg_line is a session TEMP table holding the file's valid
-- L rows (CRC and row validation already passed) with content_hash.
--
-- Differences from PostgreSQL, all behaviour-preserving (see docs/reference/postgres-to-sqlite.md):
--   * SQLite does not allow INSERT inside a WITH clause, so the CTE chain becomes sequential statements;
--     the application unions the RETURNING sets of the three statements into the affected store-day set.
--   * DISTINCT ON (...) becomes GROUP BY key with min(source_line_no) (SQLite takes the bare columns from the row
--     holding the minimum), i.e. the first occurrence in file order, as in the original ORDER BY.
--   * to_jsonb(s) becomes json_object(...); INSERT ... SELECT ... ON CONFLICT needs a WHERE clause (parser rule).
--   * RETURNING reports only rows actually inserted (ON CONFLICT DO NOTHING rows are not returned), as in PG.

-- name: intra_file_conflicts
-- Same key twice in one file with different content: record every distinct version; load neither.
INSERT INTO core_key_conflict (entity, store_id, till_id, business_date, natural_key,
                               incoming_hash, incoming_file_id, incoming_row, detected_run_id, detected_at)
SELECT 'LINE', s.store_id, s.till_id, s.business_date,
       'txn=' || s.txn_no || '|line=' || s.line_no,
       s.content_hash, :file_id,
       json_object('store_id', s.store_id, 'till_id', s.till_id, 'business_date', s.business_date,
                   'txn_no', s.txn_no, 'line_no', s.line_no, 'txn_ts', s.txn_ts, 'txn_type', s.txn_type,
                   'sku', s.sku, 'qty', s.qty, 'unit_price_paise', s.unit_price_paise,
                   'discount_paise', s.discount_paise, 'line_amount_paise', s.line_amount_paise,
                   'content_hash', s.content_hash, 'source_line_no', s.source_line_no),
       :run_id, :now
FROM stg_line s
WHERE (s.store_id, s.till_id, s.business_date, s.txn_no, s.line_no) IN (
      SELECT store_id, till_id, business_date, txn_no, line_no
      FROM stg_line GROUP BY 1, 2, 3, 4, 5
      HAVING count(DISTINCT content_hash) > 1)
GROUP BY s.store_id, s.till_id, s.business_date, s.txn_no, s.line_no, s.content_hash
ON CONFLICT (entity, store_id, till_id, business_date, natural_key, incoming_hash) DO NOTHING
RETURNING store_id, business_date;

-- name: existing_conflicts
-- Same key as an already-loaded row but different content: record, do NOT overwrite (ADR-003).
INSERT INTO core_key_conflict (entity, store_id, till_id, business_date, natural_key,
                               existing_hash, existing_file_id, incoming_hash, incoming_file_id,
                               incoming_row, detected_run_id, detected_at)
SELECT 'LINE', s.store_id, s.till_id, s.business_date,
       'txn=' || s.txn_no || '|line=' || s.line_no,
       c.content_hash, c.source_file_id, s.content_hash, :file_id,
       json_object('store_id', s.store_id, 'till_id', s.till_id, 'business_date', s.business_date,
                   'txn_no', s.txn_no, 'line_no', s.line_no, 'txn_ts', s.txn_ts, 'txn_type', s.txn_type,
                   'sku', s.sku, 'qty', s.qty, 'unit_price_paise', s.unit_price_paise,
                   'discount_paise', s.discount_paise, 'line_amount_paise', s.line_amount_paise,
                   'content_hash', s.content_hash, 'source_line_no', min(s.source_line_no)),
       :run_id, :now
FROM stg_line s
JOIN core_txn_line c ON c.store_id = s.store_id AND c.till_id = s.till_id
                    AND c.business_date = s.business_date AND c.txn_no = s.txn_no AND c.line_no = s.line_no
WHERE c.content_hash <> s.content_hash
GROUP BY s.store_id, s.till_id, s.business_date, s.txn_no, s.line_no, s.content_hash
ON CONFLICT (entity, store_id, till_id, business_date, natural_key, incoming_hash) DO NOTHING
RETURNING store_id, business_date;

-- name: new_lines
-- Insert only genuinely new keys (exactly one distinct content per key in this file). SAME rows are a no-op.
INSERT INTO core_txn_line (store_id, till_id, business_date, txn_no, line_no, txn_ts, txn_type, sku, qty,
                           unit_price_paise, discount_paise, line_amount_paise, content_hash,
                           source_file_id, source_line_no, loaded_run_id, loaded_at)
SELECT s.store_id, s.till_id, s.business_date, s.txn_no, s.line_no, s.txn_ts, s.txn_type, s.sku, s.qty,
       s.unit_price_paise, s.discount_paise, s.line_amount_paise, s.content_hash,
       :file_id, min(s.source_line_no), :run_id, :now
FROM stg_line s
WHERE NOT EXISTS (SELECT 1 FROM stg_line d
                  WHERE d.store_id = s.store_id AND d.till_id = s.till_id AND d.business_date = s.business_date
                    AND d.txn_no = s.txn_no AND d.line_no = s.line_no
                    AND d.content_hash <> s.content_hash)
GROUP BY s.store_id, s.till_id, s.business_date, s.txn_no, s.line_no
ON CONFLICT (store_id, till_id, business_date, txn_no, line_no) DO NOTHING
RETURNING store_id, business_date;

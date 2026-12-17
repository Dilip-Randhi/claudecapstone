-- Reference merge SQL extracted verbatim from plan Appendix B (plan v1.0). Bind params :file_id, :run_id are bound by the app (T08).
-- Load one parsed file into core, inside ONE transaction. :file_id and :run_id are bound by the app.
-- stg_line holds the file's valid L rows (CRC and row validation already passed) with content_hash.
-- 1. Intra-file conflicts: same key twice in one file with different content.
INSERT INTO core.key_conflict (entity, store_id, till_id, business_date, natural_key,
                               incoming_hash, incoming_file_id, incoming_row, detected_run_id)
SELECT 'LINE', s.store_id, s.till_id, s.business_date,
       'txn=' || s.txn_no || '|line=' || s.line_no,
       s.content_hash, :file_id, to_jsonb(s), :run_id
FROM stg_line s
WHERE (s.store_id, s.till_id, s.business_date, s.txn_no, s.line_no) IN (
      SELECT store_id, till_id, business_date, txn_no, line_no
      FROM stg_line GROUP BY 1, 2, 3, 4, 5
      HAVING count(DISTINCT content_hash) > 1)
ON CONFLICT (entity, store_id, till_id, business_date, natural_key, incoming_hash) DO NOTHING
RETURNING store_id, business_date;   -- the app adds these store-days to the affected set
-- 2. Conflicts against already-loaded rows: same key, different content -> record, do NOT overwrite.
WITH new_conflicts AS (
    INSERT INTO core.key_conflict (entity, store_id, till_id, business_date, natural_key,
                                   existing_hash, existing_file_id, incoming_hash,
                                   incoming_file_id, incoming_row, detected_run_id)
    SELECT DISTINCT ON (s.store_id, s.till_id, s.business_date, s.txn_no, s.line_no, s.content_hash)
           'LINE', s.store_id, s.till_id, s.business_date,
           'txn=' || s.txn_no || '|line=' || s.line_no,
           c.content_hash, c.source_file_id, s.content_hash, :file_id, to_jsonb(s), :run_id
    FROM stg_line s
    JOIN core.txn_line c USING (store_id, till_id, business_date, txn_no, line_no)
    WHERE c.content_hash <> s.content_hash
    ON CONFLICT (entity, store_id, till_id, business_date, natural_key, incoming_hash) DO NOTHING
    RETURNING store_id, business_date
),
-- 3. Insert only genuinely new keys (exactly one distinct content per key in this file).
inserted AS (
    INSERT INTO core.txn_line (store_id, till_id, business_date, txn_no, line_no, txn_ts,
                               txn_type, sku, qty, unit_price_paise, discount_paise,
                               line_amount_paise, content_hash, source_file_id,
                               source_line_no, loaded_run_id)
    SELECT DISTINCT ON (store_id, till_id, business_date, txn_no, line_no)
           store_id, till_id, business_date, txn_no, line_no, txn_ts, txn_type, sku, qty,
           unit_price_paise, discount_paise, line_amount_paise, content_hash, :file_id,
           source_line_no, :run_id
    FROM stg_line s
    WHERE NOT EXISTS (SELECT 1 FROM stg_line d
                      WHERE (d.store_id, d.till_id, d.business_date, d.txn_no, d.line_no)
                          = (s.store_id, s.till_id, s.business_date, s.txn_no, s.line_no)
                        AND d.content_hash <> s.content_hash)
    ORDER BY store_id, till_id, business_date, txn_no, line_no, source_line_no
    ON CONFLICT (store_id, till_id, business_date, txn_no, line_no) DO NOTHING  -- SAME rows: no-op
    RETURNING store_id, business_date
)
-- 4. Store-days whose inputs actually changed. Empty result => the file changed nothing.
SELECT DISTINCT store_id, business_date FROM inserted
UNION
SELECT DISTINCT store_id, business_date FROM new_conflicts;

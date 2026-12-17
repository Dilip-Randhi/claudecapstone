-- Set-based, parameterised statements of the publication step (plan 9.5, ADR-008). Named statements loaded by
-- posrecon.publish.publish. :store = store_id, :d = business_date, :tills = JSON array of till ids (the
-- reconciled tills). Money is integer paise; a RETURN line has a negative line_amount, so returns are positive here.

-- name: figures
WITH t AS (SELECT value AS till_id FROM json_each(:tills)),
ln AS (
    SELECT count(*) AS line_count,
           coalesce(sum(CASE WHEN txn_type = 'SALE' THEN line_amount_paise END), 0) AS sales_paise,
           -coalesce(sum(CASE WHEN txn_type = 'RETURN' THEN line_amount_paise END), 0) AS returns_paise,
           coalesce(sum(discount_paise), 0) AS discount_paise,
           coalesce(sum(line_amount_paise), 0) AS net_sales_paise
    FROM core_txn_line
    WHERE store_id = :store AND business_date = :d AND till_id IN (SELECT till_id FROM t)
),
tx AS (
    SELECT count(*) AS txn_count FROM (
        SELECT DISTINCT till_id, txn_no FROM core_txn_line
        WHERE store_id = :store AND business_date = :d AND till_id IN (SELECT till_id FROM t))
),
pay AS (
    SELECT coalesce(sum(CASE WHEN tender_type = 'CASH' THEN amount_paise END), 0) AS cash_paise,
           coalesce(sum(CASE WHEN tender_type = 'CARD' THEN amount_paise END), 0) AS card_paise,
           coalesce(sum(CASE WHEN tender_type = 'UPI' THEN amount_paise END), 0) AS upi_paise
    FROM core_txn_payment
    WHERE store_id = :store AND business_date = :d AND till_id IN (SELECT till_id FROM t)
)
SELECT ln.sales_paise, ln.returns_paise, ln.discount_paise, ln.net_sales_paise,
       pay.cash_paise, pay.card_paise, pay.upi_paise, tx.txn_count, ln.line_count
FROM ln, tx, pay;

-- name: current_version
SELECT version, status, figures_hash, sales_paise, returns_paise, discount_paise, net_sales_paise,
       cash_paise, card_paise, upi_paise, txn_count, line_count
FROM publish_store_day_sales
WHERE store_id = :store AND business_date = :d AND superseded_at IS NULL;

-- name: supersede
UPDATE publish_store_day_sales SET superseded_at = :now
WHERE store_id = :store AND business_date = :d AND version = :version AND superseded_at IS NULL;

-- name: insert_version
INSERT INTO publish_store_day_sales (store_id, business_date, version, status, sales_paise, returns_paise,
    discount_paise, net_sales_paise, cash_paise, card_paise, upi_paise, txn_count, line_count,
    tills_expected, tills_reported, is_override, override_case_id, figures_hash, published_run_id,
    published_at)
VALUES (:store, :d, :version, :status, :sales_paise, :returns_paise, :discount_paise, :net_sales_paise,
    :cash_paise, :card_paise, :upi_paise, :txn_count, :line_count, :tills_expected, :tills_reported,
    0, NULL, :figures_hash, :run_id, :now);

-- name: insert_lineage
-- One row per contributing source file (lines, payments or the trailer of a reconciled till).
INSERT INTO publish_figure_lineage (store_id, business_date, version, file_id, till_id, line_rows,
                                    payment_rows, net_paise)
WITH t AS (SELECT value AS till_id FROM json_each(:tills)),
ln AS (
    SELECT source_file_id AS file_id, till_id, count(*) AS line_rows, sum(line_amount_paise) AS net_paise
    FROM core_txn_line
    WHERE store_id = :store AND business_date = :d AND till_id IN (SELECT till_id FROM t)
    GROUP BY source_file_id, till_id
),
pay AS (
    SELECT source_file_id AS file_id, till_id, count(*) AS payment_rows
    FROM core_txn_payment
    WHERE store_id = :store AND business_date = :d AND till_id IN (SELECT till_id FROM t)
    GROUP BY source_file_id, till_id
),
tr AS (
    SELECT source_file_id AS file_id, till_id FROM core_till_trailer
    WHERE store_id = :store AND business_date = :d AND till_id IN (SELECT till_id FROM t)
),
files AS (
    SELECT file_id, till_id FROM ln UNION SELECT file_id, till_id FROM pay
    UNION SELECT file_id, till_id FROM tr
)
SELECT :store, :d, :version, f.file_id, f.till_id, coalesce(ln.line_rows, 0),
       coalesce(pay.payment_rows, 0), coalesce(ln.net_paise, 0)
FROM files f
LEFT JOIN ln ON ln.file_id = f.file_id AND ln.till_id = f.till_id
LEFT JOIN pay ON pay.file_id = f.file_id AND pay.till_id = f.till_id;

-- name: trigger_file
-- The latest-arriving file that contributes to the new version but not to the previous one.
SELECT max(n.file_id) FROM publish_figure_lineage n
WHERE n.store_id = :store AND n.business_date = :d AND n.version = :version
  AND n.file_id NOT IN (SELECT o.file_id FROM publish_figure_lineage o
                        WHERE o.store_id = :store AND o.business_date = :d AND o.version = :prev);

-- name: insert_restatement
INSERT INTO publish_restatement (store_id, business_date, from_version, to_version, old_net_paise,
    new_net_paise, old_status, new_status, was_final, severity, reason_code, trigger_file_id, run_id, at)
VALUES (:store, :d, :from_version, :to_version, :old_net, :new_net, :old_status, :new_status, :was_final,
    :severity, :reason, :trigger_file, :run_id, :now)
RETURNING restatement_id;

-- name: set_current_pointer
UPDATE recon_store_day_state SET current_version = :version
WHERE store_id = :store AND business_date = :d AND current_version IS NOT :version;

-- name: run_mode
SELECT mode FROM ops_pipeline_run WHERE run_id = :run_id;

-- name: as_of
-- What was published (and not yet superseded) at the as_of instant, optionally for one store and/or business date.
SELECT * FROM publish_store_day_sales
WHERE published_at <= :as_of
  AND (superseded_at IS NULL OR superseded_at > :as_of)
  AND (:store IS NULL OR store_id = :store)
  AND (:d IS NULL OR business_date = :d)
ORDER BY store_id, business_date;

-- name: history
SELECT * FROM publish_store_day_sales
WHERE store_id = :store AND business_date = :d
ORDER BY version;

-- name: lineage_of
SELECT file_id, till_id, line_rows, payment_rows, net_paise FROM publish_figure_lineage
WHERE store_id = :store AND business_date = :d AND version = :version
ORDER BY till_id, file_id;

-- name: lines_of_file
-- Every core line a source file contributed (file -> line number), the last hop of the lineage.
SELECT till_id, txn_no, line_no, source_line_no, line_amount_paise FROM core_txn_line
WHERE store_id = :store AND business_date = :d AND source_file_id = :file_id
ORDER BY source_line_no;

-- name: restatements
SELECT * FROM publish_restatement
WHERE (:store IS NULL OR store_id = :store) AND (:d IS NULL OR business_date = :d)
ORDER BY restatement_id;

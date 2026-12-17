-- Set-based, parameterised queries that gather the FACTS the rules compare (plan 9.4). Named statements,
-- loaded by posrecon.recon.facts. :store = store_id, :d = business_date (YYYY-MM-DD). Read-only.
-- Money is integer paise; line_amount of a RETURN line is negative (sum of returns is therefore <= 0).

-- name: till_facts
WITH tills AS (
    SELECT till_id FROM core_txn_line WHERE store_id = :store AND business_date = :d
    UNION SELECT till_id FROM core_txn_payment WHERE store_id = :store AND business_date = :d
    UNION SELECT till_id FROM core_till_trailer WHERE store_id = :store AND business_date = :d
    UNION SELECT till_id FROM core_key_conflict WHERE store_id = :store AND business_date = :d
    UNION SELECT till_id FROM landing_source_file
          WHERE store_id = :store AND business_date = :d AND till_id IS NOT NULL
            AND status IN ('PARSED', 'PARSED_INCOMPLETE')
),
ln AS (
    SELECT till_id,
           count(*) AS line_count,
           count(DISTINCT txn_no) AS txn_count,
           sum(line_amount_paise) AS net_paise,
           sum(CASE WHEN txn_type = 'SALE' THEN line_amount_paise ELSE 0 END) AS sales_paise,
           sum(CASE WHEN txn_type = 'RETURN' THEN line_amount_paise ELSE 0 END) AS returns_signed_paise
    FROM core_txn_line WHERE store_id = :store AND business_date = :d GROUP BY till_id
),
pay AS (
    SELECT till_id,
           sum(CASE WHEN tender_type = 'CASH' THEN amount_paise ELSE 0 END) AS cash_paise,
           sum(CASE WHEN tender_type = 'CARD' THEN amount_paise ELSE 0 END) AS card_paise,
           sum(CASE WHEN tender_type = 'UPI' THEN amount_paise ELSE 0 END) AS upi_paise
    FROM core_txn_payment WHERE store_id = :store AND business_date = :d GROUP BY till_id
),
cf AS (
    SELECT till_id, count(*) AS open_conflicts FROM core_key_conflict
    WHERE store_id = :store AND business_date = :d AND resolution = 'OPEN' GROUP BY till_id
),
fl AS (
    SELECT till_id,
           sum(CASE WHEN status = 'PARSED' THEN 1 ELSE 0 END) AS complete_files,
           sum(CASE WHEN status = 'PARSED_INCOMPLETE' THEN 1 ELSE 0 END) AS incomplete_files
    FROM landing_source_file
    WHERE store_id = :store AND business_date = :d AND till_id IS NOT NULL GROUP BY till_id
)
SELECT t.till_id,
       coalesce(ln.line_count, 0) AS line_count,
       coalesce(ln.txn_count, 0) AS txn_count,
       coalesce(ln.net_paise, 0) AS net_paise,
       coalesce(ln.sales_paise, 0) AS sales_paise,
       -coalesce(ln.returns_signed_paise, 0) AS returns_paise,
       coalesce(pay.cash_paise, 0) AS cash_paise,
       coalesce(pay.card_paise, 0) AS card_paise,
       coalesce(pay.upi_paise, 0) AS upi_paise,
       coalesce(cf.open_conflicts, 0) AS open_conflicts,
       coalesce(fl.complete_files, 0) AS complete_files,
       coalesce(fl.incomplete_files, 0) AS incomplete_files,
       tr.till_id IS NOT NULL AS has_trailer,
       tr.record_count AS tr_record_count, tr.txn_count AS tr_txn_count, tr.line_count AS tr_line_count,
       tr.sales_paise AS tr_sales_paise, tr.returns_paise AS tr_returns_paise,
       tr.net_sales_paise AS tr_net_paise, tr.cash_paise AS tr_cash_paise,
       tr.card_paise AS tr_card_paise, tr.upi_paise AS tr_upi_paise
FROM tills t
LEFT JOIN ln ON ln.till_id = t.till_id
LEFT JOIN pay ON pay.till_id = t.till_id
LEFT JOIN cf ON cf.till_id = t.till_id
LEFT JOIN fl ON fl.till_id = t.till_id
LEFT JOIN core_till_trailer tr
       ON tr.store_id = :store AND tr.business_date = :d AND tr.till_id = t.till_id
ORDER BY t.till_id;

-- name: unbalanced_txns
WITH l AS (
    SELECT till_id, txn_no, sum(line_amount_paise) AS amt FROM core_txn_line
    WHERE store_id = :store AND business_date = :d GROUP BY till_id, txn_no
),
p AS (
    SELECT till_id, txn_no, sum(amount_paise) AS amt FROM core_txn_payment
    WHERE store_id = :store AND business_date = :d GROUP BY till_id, txn_no
),
k AS (
    SELECT till_id, txn_no FROM l UNION SELECT till_id, txn_no FROM p
)
SELECT k.till_id, k.txn_no, coalesce(l.amt, 0) AS line_sum_paise, coalesce(p.amt, 0) AS payment_sum_paise
FROM k
LEFT JOIN l ON l.till_id = k.till_id AND l.txn_no = k.txn_no
LEFT JOIN p ON p.till_id = k.till_id AND p.txn_no = k.txn_no
WHERE coalesce(l.amt, 0) <> coalesce(p.amt, 0)
ORDER BY k.till_id, k.txn_no;

-- name: day_files
SELECT till_id, file_id, status, has_valid_trailer, record_rows, malformed_rows, reject_code,
       first_received_at
FROM landing_source_file
WHERE store_id = :store AND business_date = :d AND till_id IS NOT NULL
ORDER BY till_id, file_id;

-- name: day_rejected_rows
SELECT f.till_id, r.error_code, count(*) AS rows
FROM landing_rejected_row r JOIN landing_source_file f ON f.file_id = r.file_id
WHERE f.store_id = :store AND f.business_date = :d AND f.till_id IS NOT NULL
GROUP BY f.till_id, r.error_code
ORDER BY f.till_id, r.error_code;

-- name: open_conflicts
SELECT conflict_id, till_id, entity, natural_key, existing_hash, incoming_hash, existing_file_id,
       incoming_file_id
FROM core_key_conflict
WHERE store_id = :store AND business_date = :d AND resolution = 'OPEN'
ORDER BY conflict_id;

# ADR-001: Till totals arrive as a Z trailer record in each till file, with a CRC on every record

Source: Final plan v1.0 §14 (ADR 001), §8.1, §8.2, §9.4.

- **Status:** Accepted (agreed in Final plan v1.0, 11 Dec 2026)
- **Date:** 2026-12-11
- **Owner role:** A (till file format) / B (parser)

## Context

The brief requires reconciliation against independent till totals. Each till file is `POS_<store>_<till>_<YYYYMMDD>_<seq>.psv`, UTF-8, pipe-delimited, with record types H (header), L (item line), P (payment) and Z (trailer, exactly one, last). The last field of every record is a CRC32 (8 lowercase hex) of the record text before the final pipe. The Z record carries the till's declared record_count, txn_count, line_count, sales, returns, discount, net_sales, and cash/card/upi totals (all integer paise).

## Decision

Till totals arrive as a Z trailer record in each till file, with a CRC on every record.

This gives an independent figure to reconcile against (the brief's "till totals"), arriving atomically with the lines it describes. Truncation shows up as a missing trailer, and a cut-off value as a CRC failure.

## Alternatives considered (rejected)

- **Comparing totals with themselves** — circular; not independent.
- **A separate Z-report file** — two files can arrive independently, adding a pairing problem.

## Consequences

- A file whose Z record is missing, fails CRC, or whose record_count differs from the physical record count is `PARSED_INCOMPLETE`; the till-day cannot pass rule R01 until a complete file arrives (see [ADR-009](009-load-valid-rows-of-incomplete-files.md)).
- Row-level CRC failure is error E01; header CRC failure is F03.
- Known limitation: a till that declares wrong totals consistently with its lines is not detected (§22.2).

## Related

FR04, FR05; rules R01, R02; codes F03, E01; scenarios S05, S06, S14, S15, S18; ADR-009.

## Links

Plan §8.1 (format), §8.2 (validation codes), §9.4 (rules), §23.3 (circularity Q&A).

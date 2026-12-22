// Deterministic stand-in for the data-engineering endpoints (tests and VITE_USE_MOCKS only).
import type { Range } from "../../types/api";
import type { IngestionApi, IngestionFile, IngestionSummary, QualitySummary, RuleMatrix } from "../../types/ingestion";

const DAYS = ["2026-12-01", "2026-12-02", "2026-12-03"];
const range = (q: { from?: string; to?: string; store?: string }): Range => ({ from: q.from ?? DAYS[0] ?? "", to: q.to ?? DAYS[2] ?? "", store: q.store ?? null });
const d = (value: number, previous: number | null, pct: number | null = null) => ({
  value,
  previous,
  delta: previous === null ? null : value - previous,
  delta_pct10: pct,
});

const FILES: IngestionFile[] = [
  { file_id: 9, original_name: "POS_S003_T01_20261202_01.psv", store_id: "S003", till_id: "T01", business_date: "2026-12-02", status: "REJECTED", reject_code: "F03", reject_title: "Header invalid (fields or CRC)", reject_detail: "header CRC mismatch", received_at: "2026-12-03T00:10:00Z", size_bytes: 1200, record_rows: null, malformed_rows: null, has_valid_trailer: null, late: false, receipts: 1, replays: 0, row_errors: 0 },
  { file_id: 8, original_name: "POS_S001_T02_20261202_01.psv", store_id: "S001", till_id: "T02", business_date: "2026-12-02", status: "PARSED_INCOMPLETE", reject_code: null, reject_title: null, reject_detail: null, received_at: "2026-12-03T00:05:00Z", size_bytes: 20400, record_rows: 410, malformed_rows: 1, has_valid_trailer: 0, late: false, receipts: 1, replays: 0, row_errors: 1 },
  { file_id: 7, original_name: "POS_S001_T01_20261201_01.psv", store_id: "S001", till_id: "T01", business_date: "2026-12-01", status: "PARSED", reject_code: null, reject_title: null, reject_detail: null, received_at: "2026-12-02T00:05:00Z", size_bytes: 31000, record_rows: 520, malformed_rows: 0, has_valid_trailer: 1, late: true, receipts: 2, replays: 1, row_errors: 0 },
];

export const mockIngestion: IngestionApi = {
  async getIngestionSummary(q): Promise<IngestionSummary> {
    return {
      range: range(q),
      previous_range: { from: "2026-11-28", to: "2026-11-30" },
      kpis: { files: d(144, 140, 28), accepted: d(140, 139, 7), replays: d(6, 4, 500), rejected: d(1, 0), truncated: d(3, 1, 2000), late: d(5, 7, -286), row_errors: d(2, 2, 0) },
      clean_pct10: 972,
      clean_previous_pct10: 985,
      on_time_pct10: 965,
      bytes: 4200000,
      last_received_at: "2026-12-03T00:10:00Z",
      daily: DAYS.map((date, i) => ({ date, files: 48, accepted: 46 - i, truncated: i, rejected: 1, late: i, replays: 2 })),
      rejects_by_reason: [
        { code: "F03", title: "Header invalid (fields or CRC)", count: 1 },
        { code: "F04", title: "Unknown store or till", count: 0 },
      ],
      row_errors_by_code: [
        { code: "E01", title: "CRC mismatch (typical of a cut-off last row)", count: 1 },
        { code: "E03", title: "Bad value: type, enum or sign", count: 1 },
      ],
    };
  },
  async listIngestionFiles(q): Promise<{ range: Range; total: number; items: IngestionFile[]; next_offset: number | null }> {
    const items = FILES.filter((f) => (!q.status || f.status === q.status) && (!q.reason || f.reject_code === q.reason) && (q.flag !== "late" || f.late) && (q.flag !== "replayed" || f.replays > 0) && (!q.store || f.store_id === q.store));
    return { range: range(q), total: items.length, items, next_offset: null };
  },
  async listRowErrors(q) {
    const items = [
      { file_id: 8, line_no: 411, code: "E01", title: "CRC mismatch (typical of a cut-off last row)", excerpt: "L|S001|T02|2026-12-02|88|1|2026-12-02T1", original_name: "POS_S001_T02_20261202_01.psv", store_id: "S001", till_id: "T02", business_date: "2026-12-02" },
    ].filter((r) => !q.code || r.code === q.code);
    return { range: range(q), total: items.length, items, next_offset: null };
  },
  async getQualitySummary(q): Promise<QualitySummary> {
    const titles = ["Trailer present and valid", "Trailer self-consistent", "Transaction count", "Line count", "Net sales", "Tender totals", "Transaction balance", "No open conflicts"];
    return {
      range: range(q),
      health: d(983, 990),
      rule_pass: d(990, 995),
      freshness: d(980, 980),
      dimensions: (["complete", "consistent", "valid", "timely", "unique", "integrity"] as const).map((key, i) => ({ key, ...d(1000 - i * 5, 1000) })),
      open_anomalies: { ...d(2, 1, 1000), by_severity: { HIGH: 1, MEDIUM: 1, LOW: 0 } },
      rules: titles.map((title, i) => ({ rule: `R0${i + 1}`, title, severity: i === 0 || i === 2 || i === 3 ? "MEDIUM" : "HIGH", evaluated: 100, violations: i === 7 ? 3 : 0, pass_rate_pct10: i === 7 ? 970 : 1000 })),
      rule_pass_daily: DAYS.map((date) => ({ date, pass_rate_pct10: 990 })),
      last_run: { run_id: 6, mode: "FINALISE", status: "SUCCEEDED", started_at: "2026-12-03T01:00:00Z", finished_at: "2026-12-03T01:00:02Z", files_seen: 0, files_new: 0, files_replayed: 0, files_rejected: 0, store_days_published: 11, store_days_quarantined: 1 },
      last_file_received_at: "2026-12-03T00:10:00Z",
    };
  },
  async getRuleMatrix(q, by): Promise<RuleMatrix> {
    const rules = Array.from({ length: 8 }, (_, i) => ({ rule: `R0${i + 1}`, title: `Rule ${i + 1}` }));
    const keys = by === "day" ? DAYS : ["S001", "S003"];
    return {
      range: range(q),
      by,
      rules,
      items: keys.map((key, n) => ({
        key,
        label: by === "day" ? key : `${key} ${key === "S001" ? "Connaught Place" : "Banjara Hills"}`,
        cells: Object.fromEntries(rules.map((r, i) => [r.rule, { evaluated: 12, violations: i === 7 && n === 1 ? 3 : 0 }])),
      })),
    };
  },
};

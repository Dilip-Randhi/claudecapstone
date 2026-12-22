// Deterministic stand-in for the quality and finance endpoints (tests and VITE_USE_MOCKS only).
import type {
  AnomaliesResponse,
  Api,
  DatesResponse,
  DimensionName,
  FinanceOverview,
  PipelineHealth,
  QualityOverview,
  QualityProfile,
  QualityRules,
  QualityScores,
  QualityTrends,
  Range,
  StoreScore,
} from "../../types/api";
import { formatPaise } from "../../utils/format";

const D1 = "2026-12-01";
const D2 = "2026-12-02";
const D3 = "2026-12-03";
const DAYS = [D1, D2, D3];
const DIMS: DimensionName[] = ["complete", "consistent", "valid", "timely", "unique", "integrity"];
const range = (q: { from?: string; to?: string; store?: string }): Range => ({ from: q.from ?? D1, to: q.to ?? D3, store: q.store ?? null });

const dates: DatesResponse = {
  min: D1,
  max: D3,
  dates: DAYS.map((date) => ({ date, store_days: 12, published: 11, quarantined: 1, awaiting: 0 })),
};

function score(id: string, name: string, health: number): StoreScore {
  const base = { store_id: id, store_name: name, health_pct10: health } as StoreScore;
  for (const d of DIMS) (base as Record<string, number | string>)[`${d}_pct10`] = 1000 - (health < 1000 ? 5 : 0);
  return base;
}

const money = (paise: number) => ({ paise, text: formatPaise(paise) });

export const mockQuality: Pick<
  Api,
  "getDates" | "getQualityOverview" | "getQualityProfile" | "getQualityScores" | "getQualityRules" | "getQualityTrends" | "getAnomalies" | "getPipelineHealth" | "getFinance"
> = {
  async getDates() {
    return dates;
  },
  async getQualityOverview(q): Promise<QualityOverview> {
    return {
      range: range(q),
      health_score_pct10: 983,
      dimensions_pct10: { complete: 1000, consistent: 990, valid: 999, timely: 980, unique: 950, integrity: 980 },
      store_days: { total: 36, final: 20, provisional: 15, quarantined: 1 },
      raw_files: 144,
      raw_records: 56000,
      open_anomalies: 2,
      critical_issues: 1,
      rule_coverage_pct10: 1000,
      active_rules: 8,
      freshness_pct10: 980,
      run_success_pct10: 1000,
      runs_total: 6,
      excluded_store_days: 1,
    };
  },
  async getQualityProfile(q): Promise<QualityProfile> {
    return {
      range: range(q),
      files: { files: 144, parsed: 140, truncated: 3, rejected: 1, records: 56000, malformed: 2, late: 5, late_pct10: 35, truncated_pct10: 21 },
      receipts: { n: 150, replays: 6, replay_pct10: 40 },
      rows: { records: 56000, malformed: 2, rejected_by_code: [{ code: "E03", n: 2 }], rejected_total: 2 },
      completeness_pct10: 999,
      fields: [
        { field: "net_sales", type: "money", count: 144, min: "₹10,000.00", max: "₹90,000.00", mean: "₹50,000.00" },
        { field: "transactions", type: "count", count: 144, min: 10, max: 90, mean: 50 },
      ],
      raw_vs_published: { raw_files: 144, raw_records: 56000, till_reported_lines: 52000, published_lines: 50000, published_net_paise: 720000000, published_net: formatPaise(720000000) },
    };
  },
  async getQualityScores(q): Promise<QualityScores> {
    const items = [score("S001", "Connaught Place", 1000), score("S003", "Banjara Hills", 960)];
    const overall = { health_pct10: 983 } as QualityScores["overall"];
    for (const d of DIMS) (overall as Record<string, number>)[`${d}_pct10`] = 983;
    return { range: range(q), items, overall };
  },
  async getQualityRules(q): Promise<QualityRules> {
    const titles = ["Trailer present and valid", "Trailer self-consistent", "Transaction count", "Line count", "Net sales", "Tender totals", "Transaction balance", "No open conflicts"];
    return {
      range: range(q),
      items: titles.map((title, i) => ({
        rule: `R0${i + 1}`,
        title,
        severity: i === 0 || i === 2 || i === 3 ? "MEDIUM" : "HIGH",
        evaluated: 100,
        passed: i === 7 ? 97 : 100,
        violations: i === 7 ? 3 : 0,
        pass_rate_pct10: i === 7 ? 970 : 1000,
        last_run_id: 6,
        last_run_at: "2026-12-03T01:00:00Z",
      })),
    };
  },
  async getQualityTrends(q, grain): Promise<QualityTrends> {
    return {
      range: range(q),
      grain,
      items: DAYS.map((bucket, i) => ({
        bucket,
        store_days: 12,
        published: 11,
        quarantined: 1,
        files: 48,
        late_files: i,
        rules_passed: 380,
        rules_total: 384,
        net_sales_paise: 240000000 + i * 1000000,
        net_sales: formatPaise(240000000 + i * 1000000),
        rule_pass_rate_pct10: 990,
        on_time_pct10: 980,
      })),
    };
  },
  async getAnomalies(q): Promise<AnomaliesResponse> {
    const items: AnomaliesResponse["items"] = [
      { id: "Q-00002", kind: "FINANCIAL_MISMATCH", store_id: "S003", business_date: D2, severity: "HIGH", status: "OPEN", reasons: ["R06", "R07"], case_id: 2, detected_at: "2026-12-03T00:05:00Z" },
      { id: "Q-00001", kind: "DUPLICATE_CONFLICT", store_id: "S001", business_date: D1, severity: "HIGH", status: "RESOLVED", reasons: ["R08"], case_id: 1, detected_at: "2026-12-02T00:05:00Z" },
      { id: "F-00009", kind: "REJECTED_FILE", store_id: null, business_date: null, severity: "LOW", status: "RESOLVED", reasons: ["F03"], case_id: null, detected_at: "2026-12-02T00:10:00Z" },
    ];
    const rows = items.filter((i) => (!q.status || i.status === q.status) && (!q.kind || i.kind === q.kind));
    return { range: range(q), counts: { total: rows.length, open: rows.filter((r) => r.status === "OPEN").length, critical: 1 }, items: rows, next_offset: null };
  },
  async getPipelineHealth(q): Promise<PipelineHealth> {
    return {
      range: range(q),
      source: { name: "POS till files", files: 144, last_file_received_at: "2026-12-03T00:05:00Z" },
      runs: { n: 6, ok: 6, failed: 0, files_seen: 150, files_new: 144, files_replayed: 6, files_rejected: 1, success_pct10: 1000, by_mode: [{ mode: "INCREMENTAL", n: 3 }, { mode: "FINALISE", n: 3 }] },
      arrivals: { files: 144, late: 5, on_time: 139, on_time_pct10: 965 },
      recent_runs: [{ run_id: 6, mode: "FINALISE", status: "SUCCEEDED", started_at: "2026-12-03T01:00:00Z", finished_at: "2026-12-03T01:00:02Z", files_seen: 0, files_new: 0, files_replayed: 0, files_rejected: 0, store_days_published: 11, store_days_quarantined: 1 }],
    };
  },
  async getFinance(q, grain): Promise<FinanceOverview> {
    const net = money(720000000);
    const part = (p: number) => ({ paise: p, text: formatPaise(p) });
    const cash = part(240000000);
    const card = part(240000000);
    const upi = part(240000000);
    return {
      range: range(q),
      grain,
      totals: {
        sales_paise: 730000000, sales: formatPaise(730000000), returns_paise: 10000000, returns: formatPaise(10000000),
        net_sales_paise: net.paise, net_sales: net.text, cash_paise: cash.paise, cash: cash.text, card_paise: card.paise, card: card.text, upi_paise: upi.paise, upi: upi.text,
        provisional_days: 15, final_days: 20,
      },
      trend: DAYS.map((bucket, i) => ({ bucket, net_sales_paise: 240000000 + i * 1000000, net_sales: formatPaise(240000000 + i * 1000000), cash_paise: 80000000, card_paise: 80000000, upi_paise: 80000000 })),
      ranking: [{ store_id: "S001", store_name: "Connaught Place", net_sales_paise: 400000000, net_sales: formatPaise(400000000) }],
      excluded: { store_days: 1, items: [{ store_id: "S003", business_date: D2, under_review: 1 }] },
      restatements: 2,
    };
  },
};

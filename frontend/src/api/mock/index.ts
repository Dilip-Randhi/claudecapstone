import { ApiError } from "../client";
import type {
  Alert,
  Api,
  Backfill,
  ChaosScorecard,
  DailySales,
  PipelineRun,
  Restatement,
  Role,
  StoreDay,
  User,
} from "../../types/api";
import { formatPaise } from "../../utils/format";
import {
  ALL_CASE_IDS,
  CASES,
  DATES,
  LATEST,
  MOCK_NOW,
  STORES,
  getMockCase,
  getMockStoreDay,
  getMockTill,
  mockFileRows,
  mockStoreNodes,
} from "./data";
import { mockIngestion } from "./ingestion";
import { mockFinance } from "./finance";
import { mockQuality } from "./quality";

const PAGE = 20;
const notFound = (what: string): ApiError =>
  new ApiError({ type: "not-found", title: "Not found", status: 404, detail: `${what} not found` });

function allDays(date: string): StoreDay[] {
  return STORES.map((s) => getMockStoreDay(s.store_id, date)).filter((d): d is StoreDay => d !== undefined);
}

/** The version of a store-day that was current at `asOf` (or now when absent). */
function versionAt(day: StoreDay, asOf: string | undefined) {
  if (!asOf) return day.current;
  const t = Date.parse(asOf);
  return day.versions.find((v) => Date.parse(v.published_at) <= t && (!v.superseded_at || Date.parse(v.superseded_at) > t)) ?? null;
}

function tokenUser(): User {
  const raw = sessionStorage.getItem("posrecon.token") ?? "";
  const [, username, role] = raw.split(".");
  if (!username || !role) {
    throw new ApiError({ type: "unauthorized", title: "Unauthorized", status: 401, detail: "Not signed in" });
  }
  return { username, role: role as Role };
}

function sumDay(date: string, region: string | undefined, asOf: string | undefined) {
  let prov = 0;
  let fin = 0;
  let held = 0;
  let nFinal = 0;
  let nProv = 0;
  let nQ = 0;
  let nA = 0;
  const regions = new Map<string, { prov: number; fin: number; held: number }>();
  STORES.forEach((s) => {
    if (region && s.region !== region) return;
    const day = getMockStoreDay(s.store_id, date);
    if (!day) return;
    const v = versionAt(day, asOf);
    const r = regions.get(s.region) ?? { prov: 0, fin: 0, held: 0 };
    if (v) {
      if (v.status === "FINAL") {
        fin += v.net_sales_paise;
        r.fin += v.net_sales_paise;
        nFinal++;
      } else {
        prov += v.net_sales_paise;
        r.prov += v.net_sales_paise;
        nProv++;
      }
    }
    if (day.status === "QUARANTINED") {
      held++;
      r.held++;
      nQ++;
    } else if (day.status === "AWAITING" || !v) {
      held++;
      r.held++;
      nA++;
    }
    regions.set(s.region, r);
  });
  return { prov, fin, held, nFinal, nProv, nQ, nA, regions };
}

export const mockApi: Api = {
  ...mockFinance,
  ...mockQuality,
  ...mockIngestion,
  async login(username, password) {
    if (!username || !password) {
      throw new ApiError({ type: "unauthorized", title: "Unauthorized", status: 401, detail: "Invalid credentials" });
    }
    const role: Role = username.includes("viewer") ? "viewer" : username.includes("approver") ? "approver" : "admin";
    return { access_token: `mock.${username}.${role}`, token_type: "bearer", expires_in: 3600, user: { username, role } };
  },
  async me() {
    return tokenUser();
  },
  async listStores(date) {
    const d = date ?? LATEST;
    if (!DATES.includes(d)) throw notFound(`business date ${d}`);
    return { date: d, items: mockStoreNodes(d) };
  },
  async getStoreDay(store, date) {
    const d = getMockStoreDay(store, date);
    if (!d) throw notFound(`store-day ${store}/${date}`);
    return d;
  },
  async getTill(store, date, till) {
    const t = getMockTill(store, date, till);
    if (!t) throw notFound(`till ${store}/${date}/${till}`);
    return t;
  },
  async getFile(id) {
    for (const s of STORES) {
      for (const date of DATES) {
        const sd = getMockStoreDay(s.store_id, date);
        for (const t of sd?.tills ?? []) {
          const till = getMockTill(s.store_id, date, t.till_id);
          const f = till?.files.find((x) => x.file_id === id);
          if (f && till) {
            return {
              file_id: id,
              sha256: id.toString(16).padStart(8, "0").repeat(8),
              original_name: f.original_name,
              size_bytes: 20_000 + id,
              store_id: s.store_id,
              till_id: t.till_id,
              business_date: date,
              file_seq: f.file_seq,
              format_version: "1",
              status: f.status,
              has_valid_trailer: f.has_valid_trailer,
              record_rows: f.record_rows,
              malformed_rows: f.status === "PARSED_INCOMPLETE" ? 1 : 0,
              reject_code: f.reject_code,
              reject_detail: f.reject_detail,
              first_received_at: f.first_received_at,
              parsed_at: f.received_at,
              receipts: [{ received_name: f.original_name, received_at: f.received_at, is_replay: f.is_replay }],
              rejected_rows: f.status === "PARSED_INCOMPLETE" ? [{ source_line_no: 17, error_code: "E03", raw_excerpt: "L|3|1|SKU-00??|x|..." }] : [],
            };
          }
        }
      }
    }
    throw notFound(`file ${id}`);
  },
  async getFileRows(id, cursor) {
    const all = mockFileRows(id);
    const start = cursor ? Number(cursor) : 0;
    const items = all.slice(start, start + PAGE);
    const next = start + PAGE < all.length ? String(start + PAGE) : null;
    return { items, next_cursor: next };
  },
  async getLineage(store, date, version) {
    const day = getMockStoreDay(store, date);
    if (!day) throw notFound(`store-day ${store}/${date}`);
    const v = version ? day.versions.find((x) => x.version === version) : day.current;
    if (!v) throw notFound("published version");
    // A version's files are those tills that had reported when it was published: the first `tills_reported`.
    const files = [];
    let total = 0;
    for (const t of day.tills.slice(0, v.tills_reported)) {
      const detail = getMockTill(store, date, t.till_id);
      const f = detail?.files[0];
      if (!detail || !f) continue;
      const net = (detail.trailer?.net_sales_paise ?? 0) + (v.version === 3 && t.till_id === "T01" ? 125_000 : 0);
      total += net;
      files.push({ file_id: f.file_id, till_id: t.till_id, original_name: f.original_name, line_rows: detail.loaded.line_count, payment_rows: detail.loaded.txn_count, net_paise: net, net: formatPaise(net) });
    }
    // Keep invariant I3 for the mock: the displayed version net equals the sum of its files.
    return {
      store_id: store,
      business_date: date,
      version: v.version,
      status: v.status,
      net_sales_paise: v.net_sales_paise,
      net_sales: v.net_sales,
      figures_hash: v.figures_hash,
      versions_available: day.versions.map((x) => x.version),
      files,
      files_total_net_paise: total,
    };
  },
  async getSales({ date, as_of, region }) {
    const d = date ?? LATEST;
    const s = sumDay(d, region, as_of);
    return {
      date: d,
      as_of: as_of ?? null,
      region: region ?? null,
      totals: {
        provisional_paise: s.prov,
        provisional: formatPaise(s.prov),
        final_paise: s.fin,
        final: formatPaise(s.fin),
        net_published_paise: s.prov + s.fin,
        net_published: formatPaise(s.prov + s.fin),
        held_back_store_days: s.held,
        stores_final: s.nFinal,
        stores_provisional: s.nProv,
        stores_quarantined: s.nQ,
        stores_awaiting: s.nA,
      },
      regions: [...s.regions.entries()].map(([r, v]) => ({
        region: r,
        provisional_paise: v.prov,
        provisional: formatPaise(v.prov),
        final_paise: v.fin,
        final: formatPaise(v.fin),
        held_back_store_days: v.held,
      })),
    };
  },
  async getDailySales(from, to) {
    const items: DailySales[] = DATES.filter((d) => d >= from && d <= to).map((date) => {
      const s = sumDay(date, undefined, undefined);
      return { date, final_paise: s.fin, final: formatPaise(s.fin), provisional_paise: s.prov, provisional: formatPaise(s.prov) };
    });
    return { items };
  },
  async listRestatements({ since, severity, cursor }) {
    const all: Restatement[] = DATES.flatMap((d) => allDays(d).flatMap((x) => x.restatements))
      .filter((r) => (!since || r.at >= since) && (!severity || r.severity === severity))
      .sort((a, b) => (a.at < b.at ? 1 : a.at > b.at ? -1 : b.restatement_id - a.restatement_id));
    const start = cursor ? Number(cursor) : 0;
    return { items: all.slice(start, start + PAGE), next_cursor: start + PAGE < all.length ? String(start + PAGE) : null };
  },
  async getMetrics(date) {
    const d = date ?? LATEST;
    const s = sumDay(d, undefined, undefined);
    const since = new Date(Date.parse(MOCK_NOW) - 24 * 3600 * 1000).toISOString().replace(".000", "");
    const rs = DATES.flatMap((x) => allDays(x).flatMap((y) => y.restatements)).filter((r) => r.at >= since);
    return {
      date: d,
      chain_net_published_paise: s.prov + s.fin,
      chain_net_published: formatPaise(s.prov + s.fin),
      store_days_final: s.nFinal,
      store_days_provisional: s.nProv,
      store_days_quarantined: s.nQ,
      store_days_awaiting: s.nA,
      held_back: s.held,
      open_cases: ALL_CASE_IDS.filter((id) => CASES[id]?.status === "OPEN").length,
      restatements_24h: rs.length,
      restatements_final_24h: rs.filter((r) => r.was_final).length,
      freshness: { deadline_local: "06:00", store_days_with_files_by_0200: 11, published_by_0600: 10, breaches: 1, last_run_finished_at: "2026-12-02T00:40:00Z" },
    };
  },
  async listQuarantine(q) {
    const status = q.status ?? "OPEN";
    let cases = ALL_CASE_IDS.map((id) => getMockCase(id)).filter((c) => c !== undefined);
    const openCount = cases.filter((c) => c.status === "OPEN").length;
    cases = cases.filter(
      (c) =>
        c.status === status &&
        (!q.reason || c.reason_codes.includes(q.reason)) &&
        (!q.store || c.store_id === q.store) &&
        (q.min_age_hours === undefined || c.age_hours >= q.min_age_hours),
    );
    return {
      items: cases.map((c) => ({ case_id: c.case_id, store_id: c.store_id, store_name: c.store_name, business_date: c.business_date, status: c.status, reason_codes: c.reason_codes, opened_at: c.opened_at, age_hours: c.age_hours })),
      next_cursor: null,
      open_count: openCount,
    };
  },
  async getCase(id) {
    const c = getMockCase(id);
    if (!c) throw notFound(`case ${id}`);
    return c;
  },
  async explain(id, depth) {
    const c = getMockCase(id);
    if (!c) throw notFound(`case ${id}`);
    const rule = c.reason_codes[0] ?? "R04";
    const fail = c.evidence.failing_rules[0];
    const base = { case_id: id, cached: false, generated_at: MOCK_NOW, advisory: "AI explanation · advisory" };
    if (id === 3) {
      return { ...base, summary: "Automatic explanation unavailable. Rule R05 failed on till T02: loaded net sales differ from the trailer.", likely_cause: "VALUE_CORRUPTION", evidence_points: [`R05 expected ${fail?.expected_value ?? "?"} paise, actual ${fail?.actual_value ?? "?"} paise`], recommended_action: "Request a corrected file from the store.", auto_resolves_if: "A corrected T02 file arrives", confidence: "low", source: "FALLBACK", model: null };
    }
    const cause = rule === "R08" ? "CONFLICTING_RESEND" : rule === "R04" ? "TRUNCATED_UPLOAD" : "OTHER";
    return {
      ...base,
      summary: rule === "R08" ? "A resent T02 file contains a line that differs from the line already loaded; the store-day is held until a human chooses." : "The T02 file ended before its trailer: fewer lines loaded than the till declared.",
      likely_cause: cause,
      evidence_points: [`${rule} expected ${fail?.expected_value ?? "?"}, actual ${fail?.actual_value ?? "?"}`, "File status PARSED_INCOMPLETE or conflict recorded"],
      recommended_action: rule === "R08" ? "Compare old and new values, then accept or keep." : "Ask the store to re-send the T02 file.",
      auto_resolves_if: rule === "R08" ? "Not automatic: needs a release decision" : "A complete T02 file arrives",
      confidence: depth === "deep" ? "high" : "medium",
      source: depth === "deep" ? "DEEP" : "QUICK",
      model: depth === "deep" ? "claude-sonnet-5-5" : "claude-haiku-5-5",
    };
  },
  async release(id, action, note) {
    const user = tokenUser();
    if (user.role === "viewer") {
      throw new ApiError({ type: "forbidden", title: "Forbidden", status: 403, detail: "Approver role required" });
    }
    if (note.trim().length < 20) {
      throw new ApiError({ type: "validation", title: "Validation failed", status: 422, detail: "note must be at least 20 characters" });
    }
    return { command_id: 100 + id, case_id: id, action, status: "PENDING" };
  },
  async listBackfills() {
    const b = BACKFILLS.map((x) => ({ ...x, checkpoints: undefined }));
    return { items: b, next_cursor: null };
  },
  async getBackfill(id) {
    const b = BACKFILLS.find((x) => x.backfill_id === id);
    if (!b) throw notFound(`backfill ${id}`);
    return b;
  },
  async createBackfill(req) {
    const user = tokenUser();
    if (user.role !== "admin") {
      throw new ApiError({ type: "forbidden", title: "Forbidden", status: 403, detail: "Admin role required" });
    }
    if (req.to_date < req.from_date) {
      throw new ApiError({ type: "validation", title: "Validation failed", status: 422, detail: "to_date must not be before from_date" });
    }
    return { backfill_id: 99, ...req, requested_by: user.username, created_at: MOCK_NOW, status: "PENDING", progress: { done: 0, failed: 0, total: 1 } };
  },
  async listRuns() {
    return { items: RUNS, next_cursor: null };
  },
  async listAlerts() {
    return { items: ALERTS, next_cursor: null };
  },
  async getChaos() {
    return CHAOS;
  },
};

const BACKFILLS: Backfill[] = [
  {
    backfill_id: 3, from_date: "2026-11-20", to_date: "2026-11-23", store_ids: null, mode: "REPUBLISH", requested_by: "admin", created_at: "2026-12-01T10:00:00Z", status: "RUNNING",
    checkpoints: [
      { business_date: "2026-11-20", status: "DONE", run_id: 20, started_at: "2026-12-01T10:01:00Z", finished_at: "2026-12-01T10:02:00Z" },
      { business_date: "2026-11-21", status: "DONE", run_id: 21, started_at: "2026-12-01T10:02:00Z", finished_at: "2026-12-01T10:03:00Z" },
      { business_date: "2026-11-22", status: "PENDING", run_id: null, started_at: null, finished_at: null },
      { business_date: "2026-11-23", status: "PENDING", run_id: null, started_at: null, finished_at: null },
    ],
    progress: { done: 2, failed: 0, total: 4 },
  },
  {
    backfill_id: 2, from_date: "2026-11-10", to_date: "2026-11-11", store_ids: ["S001", "S002"], mode: "REINGEST", requested_by: "admin", created_at: "2026-11-30T10:00:00Z", status: "DONE",
    checkpoints: [
      { business_date: "2026-11-10", status: "DONE", run_id: 15, started_at: "2026-11-30T10:01:00Z", finished_at: "2026-11-30T10:02:00Z" },
      { business_date: "2026-11-11", status: "DONE", run_id: 16, started_at: "2026-11-30T10:02:00Z", finished_at: "2026-11-30T10:03:00Z" },
    ],
    progress: { done: 2, failed: 0, total: 2 },
  },
];
const RUNS: PipelineRun[] = [
  { run_id: 24, mode: "INCREMENTAL", status: "SUCCEEDED", code_version: "b6f3bd5", started_at: "2026-12-02T00:30:00Z", finished_at: "2026-12-02T00:31:10Z", duration_seconds: 70, files_seen: 160, files_new: 150, files_replayed: 8, files_rejected: 2, store_days_evaluated: 12, store_days_published: 10, store_days_quarantined: 1, error: null },
  { run_id: 23, mode: "BACKFILL", status: "RUNNING", code_version: "b6f3bd5", started_at: "2026-12-02T00:00:00Z", finished_at: null, duration_seconds: null, files_seen: 0, files_new: 0, files_replayed: 0, files_rejected: 0, store_days_evaluated: 3, store_days_published: 0, store_days_quarantined: 0, error: null },
  { run_id: 22, mode: "INCREMENTAL", status: "FAILED", code_version: "b6f3bd5", started_at: "2026-12-01T00:30:00Z", finished_at: "2026-12-01T00:30:20Z", duration_seconds: 20, files_seen: 12, files_new: 0, files_replayed: 0, files_rejected: 0, store_days_evaluated: 0, store_days_published: 0, store_days_quarantined: 0, error: "database is locked" },
  { run_id: 21, mode: "FINALISE", status: "SUCCEEDED", code_version: "b6f3bd5", started_at: "2026-11-30T00:40:00Z", finished_at: "2026-11-30T00:41:00Z", duration_seconds: 60, files_seen: 0, files_new: 0, files_replayed: 0, files_rejected: 0, store_days_evaluated: 12, store_days_published: 12, store_days_quarantined: 0, error: null },
];
const ALERTS: Alert[] = [
  { alert_id: 6, severity: "WARN", code: "QUARANTINE_OPENED", store_id: "S003", business_date: "2026-12-01", message: "Store-day quarantined: R04", created_at: "2026-12-02T01:30:00Z", acknowledged_by: null, acknowledged_at: null },
  { alert_id: 5, severity: "WARN", code: "TILL_OVERDUE", store_id: "S007", business_date: "2026-12-01", message: "Cutoff passed with tills missing", created_at: "2026-12-02T00:30:00Z", acknowledged_by: null, acknowledged_at: null },
  { alert_id: 4, severity: "HIGH", code: "RESTATED_FINAL", store_id: "S005", business_date: "2026-11-27", message: "A FINAL figure changed", created_at: "2026-12-01T02:00:00Z", acknowledged_by: "viewer1", acknowledged_at: "2026-12-01T08:00:00Z" },
  { alert_id: 3, severity: "HIGH", code: "RUN_FAILED", store_id: null, business_date: null, message: "Run 22 failed: database is locked", created_at: "2026-12-01T00:31:00Z", acknowledged_by: null, acknowledged_at: null },
];
const CHAOS: ChaosScorecard = {
  seed: 42,
  generated_at: "2026-12-01T12:00:00Z",
  faults_injected: 120,
  faults_handled_correctly: 120,
  handling_rate_pct: "100.0",
  invariants_passed: 6,
  invariants_total: 6,
  by_fault: [
    { fault: "DUPLICATE_FILE", injected: 20, handled: 20, expected: "Replay ignored", actual: "Replay ignored" },
    { fault: "TRUNCATED_FILE", injected: 15, handled: 15, expected: "Quarantine R01/R04", actual: "Quarantine R01/R04" },
    { fault: "LATE_FILE", injected: 25, handled: 25, expected: "Restatement", actual: "Restatement" },
  ],
  baseline_naive: { wrong_published_store_days: 14 },
};

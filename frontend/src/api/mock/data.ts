// Deterministic mock data: 12 stores x 14 days. No Math.random, no Date.now: the same input gives the same output.
import type {
  CaseDetail,
  CaseSummary,
  PublishedVersion,
  Restatement,
  RuleResult,
  StoreDay,
  StoreDayStatus,
  StoreNode,
  TillDetail,
  TillFile,
  TillSummary,
  TrailerFigures,
  Transition,
} from "../../types/api";
import { formatPaise } from "../../utils/format";

export const MOCK_NOW = "2026-12-02T06:00:00Z";
export const DATES: string[] = Array.from({ length: 14 }, (_, i) => {
  const d = new Date(Date.UTC(2026, 10, 18 + i));
  return d.toISOString().slice(0, 10);
});
export const LATEST = DATES[13] as string;

function hashStr(s: string): number {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}
/** mulberry32 seeded PRNG. */
export function rng(seed: string): () => number {
  let a = hashStr(seed);
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
const randInt = (r: () => number, lo: number, hi: number): number => lo + Math.floor(r() * (hi - lo + 1));

interface StoreMaster {
  store_id: string;
  store_name: string;
  city: string;
  region: string;
  latitude: number;
  longitude: number;
}
export const STORES: StoreMaster[] = [
  ["Indiranagar", "Bengaluru", "South", 12.97, 77.59],
  ["T Nagar", "Chennai", "South", 13.08, 80.27],
  ["Banjara Hills", "Hyderabad", "South", 17.39, 78.49],
  ["MG Road", "Kochi", "South", 9.93, 76.27],
  ["Andheri", "Mumbai", "West", 19.07, 72.88],
  ["Koregaon Park", "Pune", "West", 18.52, 73.86],
  ["CG Road", "Ahmedabad", "West", 23.02, 72.57],
  ["Connaught Place", "Delhi", "North", 28.61, 77.21],
  ["MI Road", "Jaipur", "North", 26.91, 75.79],
  ["Hazratganj", "Lucknow", "North", 26.85, 80.95],
  ["Park Street", "Kolkata", "East", 22.57, 88.36],
  ["Saheed Nagar", "Bhubaneswar", "East", 20.3, 85.82],
].map(([store_name, city, region, latitude, longitude], i) => ({
  store_id: `S${String(i + 1).padStart(3, "0")}`,
  store_name: store_name as string,
  city: city as string,
  region: region as string,
  latitude: latitude as number,
  longitude: longitude as number,
}));

export const RULES: { code: string; name: string; money: boolean }[] = [
  { code: "R01", name: "Trailer present and valid", money: false },
  { code: "R02", name: "Trailer self-consistent", money: true },
  { code: "R03", name: "Transaction count", money: false },
  { code: "R04", name: "Line count", money: false },
  { code: "R05", name: "Net sales", money: true },
  { code: "R06", name: "Tender totals", money: true },
  { code: "R07", name: "Transaction balance", money: false },
  { code: "R08", name: "No open conflicts", money: false },
];

const iso = (date: string, time: string): string => `${date}T${time}Z`;
function nextDay(date: string): string {
  const d = new Date(`${date}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + 1);
  return d.toISOString().slice(0, 10);
}

// Scripted exceptions (store index 0-based, date index 0-13).
interface Scripted {
  status: StoreDayStatus;
  reasons: string[];
  caseId?: number;
  underReview?: boolean;
  override?: boolean;
  restatedAfterFinal?: boolean;
}
const SCRIPT: Record<string, Scripted> = {
  "2:13": { status: "QUARANTINED", reasons: ["R04"], caseId: 1, underReview: true },
  "6:12": { status: "QUARANTINED", reasons: ["R08"], caseId: 2, underReview: true },
  "10:10": { status: "QUARANTINED", reasons: ["R05"], caseId: 3, underReview: true },
  "8:8": { status: "FINAL", reasons: [], caseId: 4, override: true },
  "4:9": { status: "FINAL", reasons: [], restatedAfterFinal: true },
  "6:13": { status: "AWAITING", reasons: [] },
  "9:13": { status: "AWAITING", reasons: [] },
};

function scriptedOrDefault(si: number, di: number): Scripted {
  const s = SCRIPT[`${si}:${di}`];
  if (s) return s;
  if (di <= 11) return { status: "FINAL", reasons: [] };
  return { status: "PROVISIONAL", reasons: [] };
}

export interface TillBuild {
  till_id: string;
  file_id: number;
  net: number;
  txns: number;
  lines: number;
  received: boolean;
}
function buildTills(si: number, di: number, status: StoreDayStatus): TillBuild[] {
  const expected = si % 2 === 0 ? 3 : 4;
  const r = rng(`tills|${si}|${di}`);
  const base = 900_000 + (si % 5) * 250_000; // paise per till
  const weekday = 0.8 + ((di + 3) % 7) * 0.06;
  const tills: TillBuild[] = [];
  for (let t = 0; t < expected; t++) {
    const net = Math.round(base * weekday) + randInt(r, 0, 300_000);
    const txns = randInt(r, 60, 120);
    const lines = txns * 2 + randInt(r, 0, 20);
    let received = true;
    if (status === "AWAITING") received = false;
    if (status === "PROVISIONAL" && t === expected - 1 && (si + di) % 2 === 0) received = false;
    tills.push({
      till_id: `T${String(t + 1).padStart(2, "0")}`,
      file_id: 10_000 + si * 1000 + di * 10 + t,
      net,
      txns,
      lines,
      received,
    });
  }
  return tills;
}

export function paiseFields(net: number, seedKey: string) {
  const r = rng(seedKey);
  const returns = Math.round(net * (0.015 + r() * 0.01));
  const discount = Math.round(net * 0.01);
  const cash = Math.round(net * 0.3);
  const card = Math.round(net * 0.4);
  const upi = net - cash - card;
  return { net, sales: net + returns, returns, discount, cash, card, upi };
}

function version(
  si: number,
  di: number,
  date: string,
  v: number,
  status: "PROVISIONAL" | "FINAL",
  tills: TillBuild[],
  publishedAt: string,
  supersededAt: string | null,
  extra: { override?: boolean; caseId?: number } = {},
): PublishedVersion {
  const got = tills.filter((t) => t.received);
  const net = got.reduce((a, t) => a + t.net, 0);
  const f = paiseFields(net, `ver|${si}|${di}|${v}`);
  return {
    version: v,
    status,
    is_override: extra.override ?? false,
    override_case_id: extra.override ? (extra.caseId ?? null) : null,
    sales_paise: f.sales,
    sales: formatPaise(f.sales),
    returns_paise: f.returns,
    returns: formatPaise(f.returns),
    discount_paise: f.discount,
    discount: formatPaise(f.discount),
    net_sales_paise: f.net,
    net_sales: formatPaise(f.net),
    cash_paise: f.cash,
    cash: formatPaise(f.cash),
    card_paise: f.card,
    card: formatPaise(f.card),
    upi_paise: f.upi,
    upi: formatPaise(f.upi),
    txn_count: got.reduce((a, t) => a + t.txns, 0),
    line_count: got.reduce((a, t) => a + t.lines, 0),
    tills_expected: tills.length,
    tills_reported: got.length,
    figures_hash: hashStr(`${si}${date}${v}`).toString(16).padStart(8, "0").repeat(8),
    published_at: publishedAt,
    superseded_at: supersededAt,
    published_run_id: 10 + di * 2 + v,
  };
}

function caseSummary(id: number): CaseSummary {
  const c = CASES[id];
  if (!c) throw new Error(`mock case ${id} missing`);
  return {
    case_id: c.case_id,
    store_id: c.store_id,
    store_name: c.store_name,
    business_date: c.business_date,
    status: c.status,
    reason_codes: c.reason_codes,
    opened_at: c.opened_at,
    age_hours: c.age_hours,
  };
}

const cache = new Map<string, StoreDay>();

export function getMockStoreDay(storeId: string, date: string): StoreDay | undefined {
  const key = `${storeId}|${date}`;
  const hit = cache.get(key);
  if (hit) return hit;
  const si = STORES.findIndex((s) => s.store_id === storeId);
  const di = DATES.indexOf(date);
  const store = STORES[si];
  if (!store || di < 0) return undefined;
  const sc = scriptedOrDefault(si, di);
  const tills = buildTills(si, di, sc.status);
  const received = tills.filter((t) => t.received);
  const dayEnd = nextDay(date);
  const versions: PublishedVersion[] = [];
  const restatements: Restatement[] = [];
  const transitions: Transition[] = [];

  const v1At = iso(dayEnd, "01:10:00");
  if (sc.status === "AWAITING") {
    /* nothing published yet */
  } else if (sc.status === "FINAL" || (sc.status === "QUARANTINED" && sc.reasons[0] === "R05")) {
    // v1 provisional (one till late), v2 provisional complete, v3 FINAL (optionally restated again)
    const partial = tills.map((t, i) => ({ ...t, received: i < tills.length - 1 }));
    const finalAt = iso(nextDay(dayEnd), "00:40:00");
    versions.push(version(si, di, date, 1, "PROVISIONAL", partial, v1At, finalAt));
    versions.push(
      version(si, di, date, 2, "FINAL", tills, finalAt, sc.restatedAfterFinal ? iso(nextDay(finalAt.slice(0, 10)), "02:00:00") : null, {
        override: sc.override,
        caseId: sc.caseId,
      }),
    );
    restatements.push({
      restatement_id: 1000 + si * 20 + di,
      store_id: storeId,
      business_date: date,
      from_version: 1,
      to_version: 2,
      old_net_paise: versions[0]?.net_sales_paise ?? 0,
      old_net: versions[0]?.net_sales ?? "",
      new_net_paise: versions[1]?.net_sales_paise ?? 0,
      new_net: versions[1]?.net_sales ?? "",
      delta_paise: (versions[1]?.net_sales_paise ?? 0) - (versions[0]?.net_sales_paise ?? 0),
      delta: formatPaise((versions[1]?.net_sales_paise ?? 0) - (versions[0]?.net_sales_paise ?? 0)),
      old_status: "PROVISIONAL",
      new_status: "FINAL",
      was_final: false,
      severity: "INFO",
      reason_code: "LATE_FILE",
      trigger_file_id: tills[tills.length - 1]?.file_id ?? null,
      run_id: 12 + di,
      at: finalAt,
    });
    if (sc.restatedAfterFinal) {
      const v2 = versions[1];
      const nets = tills.map((t, i) => (i === 0 ? { ...t, net: t.net + 125_000 } : t));
      const v3 = version(si, di, date, 3, "FINAL", nets, iso(nextDay(nextDay(finalAt.slice(0, 10))), "02:00:00"), null);
      if (v2) {
        restatements.push({
          restatement_id: 2000 + si,
          store_id: storeId,
          business_date: date,
          from_version: 2,
          to_version: 3,
          old_net_paise: v2.net_sales_paise,
          old_net: v2.net_sales,
          new_net_paise: v3.net_sales_paise,
          new_net: v3.net_sales,
          delta_paise: v3.net_sales_paise - v2.net_sales_paise,
          delta: formatPaise(v3.net_sales_paise - v2.net_sales_paise),
          old_status: "FINAL",
          new_status: "FINAL",
          was_final: true,
          severity: "HIGH",
          reason_code: "RESEND_COMPLETION",
          trigger_file_id: tills[0]?.file_id ?? null,
          run_id: 40,
          at: v3.published_at,
        });
      }
      versions.push(v3);
    }
  } else if (sc.status === "QUARANTINED") {
    versions.push(version(si, di, date, 1, "PROVISIONAL", tills, v1At, null));
  } else {
    versions.push(version(si, di, date, 1, "PROVISIONAL", tills, v1At, null));
  }
  versions.reverse();
  const current = sc.status === "AWAITING" ? null : (versions.find((v) => v.superseded_at === null) ?? versions[0] ?? null);

  transitions.push({ from_status: null, to_status: "AWAITING", actor: "pipeline", reason: "store-day opened", at: iso(date, "18:00:00") });
  if (sc.status !== "AWAITING") {
    transitions.push({ from_status: "AWAITING", to_status: "PROVISIONAL", actor: "pipeline", reason: "first till reconciled", at: v1At });
  }
  if (sc.status === "FINAL") {
    transitions.push({ from_status: "PROVISIONAL", to_status: "FINAL", actor: "pipeline", reason: "all tills reported, cutoff passed", at: current?.published_at ?? v1At });
  }
  if (sc.status === "QUARANTINED") {
    transitions.push({ from_status: "PROVISIONAL", to_status: "QUARANTINED", actor: "pipeline", reason: `${sc.reasons.join(", ")} failed`, at: CASES[sc.caseId ?? 0]?.opened_at ?? v1At });
  }

  const tillSummaries: TillSummary[] = tills.map((t) => {
    const failing = sc.status === "QUARANTINED" && t.till_id === "T02" ? sc.reasons : [];
    const loaded = failing.includes("R04") ? t.net - 80_000 : t.net;
    return {
      till_id: t.till_id,
      received: t.received,
      reconciled: t.received && failing.length === 0,
      files: t.received ? (si === 3 && di === 12 && t.till_id === "T01" ? 2 : 1) : 0,
      rules_failed: failing,
      trailer_net_sales_paise: t.received ? t.net : null,
      trailer_net_sales: t.received ? formatPaise(t.net) : null,
      loaded_net_sales_paise: t.received ? loaded : null,
      loaded_net_sales: t.received ? formatPaise(loaded) : null,
    };
  });

  const day: StoreDay = {
    store_id: storeId,
    store_name: store.store_name,
    business_date: date,
    status: sc.status,
    overdue: sc.status === "AWAITING" || (sc.status === "PROVISIONAL" && received.length < tills.length && di === 13 && si % 3 === 0),
    under_review: sc.underReview ?? false,
    tills_expected: tills.length,
    tills_received: received.length,
    tills_reconciled: tillSummaries.filter((t) => t.reconciled).length,
    finalise_after: iso(nextDay(nextDay(date)), "00:30:00"),
    current,
    tills: tillSummaries,
    versions,
    restatements: restatements.slice().reverse(),
    open_case: sc.caseId && CASES[sc.caseId]?.status === "OPEN" ? caseSummary(sc.caseId) : null,
    transitions,
    last_published_notice: sc.underReview && current ? `Last published version ${current.version} (${current.status}) is under review` : null,
  };
  cache.set(key, day);
  return day;
}

export function mockStoreNodes(date: string): StoreNode[] {
  return STORES.map((s) => {
    const sd = getMockStoreDay(s.store_id, date);
    if (!sd) throw new Error("mock store-day missing");
    return {
      store_id: s.store_id,
      store_name: s.store_name,
      city: s.city,
      region: s.region,
      latitude: s.latitude,
      longitude: s.longitude,
      status: sd.status,
      reasons: sd.open_case ? sd.open_case.reason_codes : [],
      overdue: sd.overdue,
      under_review: sd.under_review,
      is_override: sd.current?.is_override ?? false,
      net_sales_paise: sd.current?.net_sales_paise ?? null,
      net_sales: sd.current?.net_sales ?? null,
      collected_paise: sd.current ? sd.current.cash_paise + sd.current.card_paise + sd.current.upi_paise : null,
      collected: sd.current ? formatPaise(sd.current.cash_paise + sd.current.card_paise + sd.current.upi_paise) : null,
      cash_paise: sd.current?.cash_paise ?? null,
      cash: sd.current?.cash ?? null,
      card_paise: sd.current?.card_paise ?? null,
      card: sd.current?.card ?? null,
      upi_paise: sd.current?.upi_paise ?? null,
      upi: sd.current?.upi ?? null,
      txn_count: sd.current?.txn_count ?? null,
      tills_expected: sd.tills_expected,
      tills_reported: sd.tills_received,
      current_version: sd.current?.version ?? null,
      restated_after_final: sd.restatements.some((r) => r.severity === "HIGH"),
      open_case_id: sd.open_case?.case_id ?? null,
    };
  });
}

function figures(net: number, loaded: boolean, seed: string, txns: number, lines: number): TrailerFigures {
  const f = paiseFields(net, seed);
  void loaded;
  return {
    txn_count: txns,
    line_count: lines,
    sales_paise: f.sales,
    sales: formatPaise(f.sales),
    returns_paise: f.returns,
    returns: formatPaise(f.returns),
    net_sales_paise: f.net,
    net_sales: formatPaise(f.net),
    cash_paise: f.cash,
    cash: formatPaise(f.cash),
    card_paise: f.card,
    card: formatPaise(f.card),
    upi_paise: f.upi,
    upi: formatPaise(f.upi),
  };
}

export function getMockTill(storeId: string, date: string, tillId: string): TillDetail | undefined {
  const sd = getMockStoreDay(storeId, date);
  const si = STORES.findIndex((s) => s.store_id === storeId);
  const di = DATES.indexOf(date);
  if (!sd) return undefined;
  const tills = buildTills(si, di, sd.status);
  const t = tills.find((x) => x.till_id === tillId);
  const summary = sd.tills.find((x) => x.till_id === tillId);
  if (!t || !summary) return undefined;
  const failing = summary.rules_failed;
  const loadedNet = summary.loaded_net_sales_paise ?? 0;
  const loadedLines = failing.includes("R04") ? t.lines - 20 : t.lines;
  const trailer = t.received ? figures(t.net, false, `tr|${si}|${di}|${t.till_id}`, t.txns, t.lines) : null;
  const loaded = figures(t.received ? loadedNet : 0, true, `ld|${si}|${di}|${t.till_id}`, t.received ? t.txns : 0, t.received ? loadedLines : 0);
  const rules: RuleResult[] = RULES.map((r) => {
    const failed = failing.includes(r.code);
    let expected: number | null = null;
    let actual: number | null = null;
    if (r.code === "R03") [expected, actual] = [t.txns, t.txns];
    if (r.code === "R04") [expected, actual] = [t.lines, loadedLines];
    if (r.code === "R05") [expected, actual] = [t.net, loadedNet];
    if (r.code === "R06") [expected, actual] = [t.net, t.net];
    if (!t.received) {
      return { rule_code: r.code, name: r.name, passed: false, expected_value: null, actual_value: null, is_money: r.money, detail: { skipped: "till not received" } };
    }
    return { rule_code: r.code, name: r.name, passed: !failed, expected_value: expected, actual_value: actual, is_money: r.money, detail: {} };
  });
  const files: TillFile[] = [];
  if (t.received) {
    const truncated = failing.includes("R04");
    files.push({
      file_id: t.file_id,
      original_name: `${storeId}_${t.till_id}_${date.replaceAll("-", "")}_001.till`,
      status: truncated ? "PARSED_INCOMPLETE" : "PARSED",
      first_received_at: iso(nextDay(date), "00:20:00"),
      received_at: iso(nextDay(date), "00:20:00"),
      is_replay: false,
      file_seq: 1,
      record_rows: truncated ? loadedLines + 20 : t.lines + 1,
      malformed_rows: 0,
      has_valid_trailer: !truncated,
      reject_code: null,
      reject_detail: null,
    });
    if (summary.files > 1) {
      files.push({ ...(files[0] as TillFile), is_replay: true, received_at: iso(nextDay(date), "03:05:00") });
    }
    if (si === 5 && di === 12 && t.till_id === "T01") {
      files.push({
        file_id: t.file_id + 5000,
        original_name: `${storeId}_${t.till_id}_${date.replaceAll("-", "")}_002.till`,
        status: "REJECTED",
        first_received_at: iso(nextDay(date), "02:00:00"),
        received_at: iso(nextDay(date), "02:00:00"),
        is_replay: false,
        file_seq: 2,
        record_rows: null,
        malformed_rows: null,
        has_valid_trailer: null,
        reject_code: "F03",
        reject_detail: "Header CRC mismatch",
      });
    }
  }
  return {
    store_id: storeId,
    till_id: tillId,
    business_date: date,
    files,
    trailer,
    loaded,
    rules,
    rows_file_id: files[0]?.file_id ?? null,
  };
}

/** Rows of a mock file: 15 transactions x (2 lines + 1 payment) + trailer. */
export function mockFileRows(fileId: number): import("../../types/api").FileRow[] {
  const r = rng(`rows|${fileId}`);
  const rows: import("../../types/api").FileRow[] = [];
  let line = 2; // line 1 is the header
  for (let txn = 1; txn <= 15; txn++) {
    let txnTotal = 0;
    for (let l = 1; l <= 2; l++) {
      const qty = randInt(r, 1, 4);
      const price = randInt(r, 99, 2999) * 100;
      const disc = r() < 0.2 ? 5000 : 0;
      const amt = qty * price - disc;
      txnTotal += amt;
      rows.push({
        source_line_no: line++,
        record_type: "L",
        txn_no: txn,
        line_no: l,
        txn_ts: iso("2026-12-01", `${String(9 + (txn % 10)).padStart(2, "0")}:${String(txn * 3).padStart(2, "0")}:00`),
        txn_type: "SALE",
        sku: `SKU-${String(randInt(r, 1, 400)).padStart(4, "0")}`,
        qty,
        unit_price_paise: price,
        unit_price: formatPaise(price),
        discount_paise: disc,
        discount: formatPaise(disc),
        line_amount_paise: amt,
        line_amount: formatPaise(amt),
        tender: null,
        amount_paise: null,
        amount: null,
        raw: `L|${txn}|${l}|SKU|${qty}|${price}|${disc}|${amt}`,
      });
    }
    rows.push({
      source_line_no: line++,
      record_type: "P",
      txn_no: txn,
      line_no: null,
      txn_ts: null,
      txn_type: null,
      sku: null,
      qty: null,
      unit_price_paise: null,
      unit_price: null,
      discount_paise: null,
      discount: null,
      line_amount_paise: null,
      line_amount: null,
      tender: (["CASH", "CARD", "UPI"] as const)[txn % 3] ?? "CASH",
      amount_paise: txnTotal,
      amount: formatPaise(txnTotal),
      raw: `P|${txn}|${["CASH", "CARD", "UPI"][txn % 3]}|${txnTotal}`,
    });
  }
  return rows;
}

// Cases ----------------------------------------------------------------------------------------
type CaseSeed = Omit<CaseDetail, "evidence" | "last_published" | "available_actions" | "explanation">;
export const CASES: Record<number, CaseSeed> = {
  1: { case_id: 1, store_id: "S003", store_name: "Banjara Hills", business_date: "2026-12-01", status: "OPEN", reason_codes: ["R04"], opened_at: "2026-12-02T01:30:00Z", age_hours: 4, resolution_action: null, resolved_by: null, resolved_at: null, resolution_note: null },
  2: { case_id: 2, store_id: "S007", store_name: "CG Road", business_date: "2026-11-30", status: "OPEN", reason_codes: ["R08"], opened_at: "2026-12-01T02:10:00Z", age_hours: 28, resolution_action: null, resolved_by: null, resolved_at: null, resolution_note: null },
  3: { case_id: 3, store_id: "S011", store_name: "Park Street", business_date: "2026-11-28", status: "OPEN", reason_codes: ["R05"], opened_at: "2026-11-30T01:45:00Z", age_hours: 52, resolution_action: null, resolved_by: null, resolved_at: null, resolution_note: null },
  4: { case_id: 4, store_id: "S009", store_name: "MI Road", business_date: "2026-11-26", status: "RELEASED", reason_codes: ["R07"], opened_at: "2026-11-28T01:50:00Z", age_hours: 76, resolution_action: "OVERRIDE_PUBLISH", resolved_by: "approver1", resolved_at: "2026-11-28T09:30:00Z", resolution_note: "Finance verified the lines externally against the till slips." },
};

export function getMockCase(id: number): CaseDetail | undefined {
  const c = CASES[id];
  if (!c) return undefined;
  const sd = getMockStoreDay(c.store_id, c.business_date);
  const open = c.status === "OPEN";
  const rule = c.reason_codes[0] ?? "R04";
  const meta = RULES.find((r) => r.code === rule);
  const till = getMockTill(c.store_id, c.business_date, "T02");
  const failing = till?.rules.find((r) => r.rule_code === rule);
  const fileId = till?.files[0]?.file_id ?? 0;
  const evidence: CaseDetail["evidence"] = {
    failing_rules: [{ till_id: "T02", rule_code: rule, name: meta?.name ?? rule, expected_value: failing?.expected_value ?? 560, actual_value: failing?.actual_value ?? 540, is_money: meta?.money ?? false }],
    tills: (sd?.tills ?? []).map((t) => ({ till_id: t.till_id, files: t.files, status: t.reconciled ? "RECONCILED" : t.received ? "FAILED" : "MISSING" })),
    files: (till?.files ?? []).map((f) => ({ file_id: f.file_id, till_id: "T02", status: f.status, received_at: f.received_at, reject_code: f.reject_code })),
    rejected_rows: rule === "R04" ? [{ file_id: fileId, source_line_no: 17, error_code: "E03" }] : [],
    conflicts: rule === "R08" ? [{ key: "T02/1/3", field: "line_amount_paise", old_value: "99800", new_value: "89800", existing_file_id: fileId, incoming_file_id: fileId + 7 }] : [],
  };
  const actions: CaseDetail["available_actions"] = !open ? [] : rule === "R08" ? ["ACCEPT_INCOMING", "KEEP_EXISTING"] : ["OVERRIDE_PUBLISH"];
  return { ...c, evidence, last_published: sd?.current ?? null, available_actions: actions, explanation: null };
}
export const ALL_CASE_IDS = Object.keys(CASES).map(Number);

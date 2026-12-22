// Deterministic stand-in for the Finance endpoints (tests and VITE_USE_MOCKS only). It mirrors what the real API
// computes server-side; the UI itself never does this arithmetic.
import type { PublishedVersion, StoreDay, StoreDayStatus } from "../../types/api";
import type {
  AsOfChange,
  AsOfTotals,
  DeltaDirection,
  FinanceApi,
  FinanceDashboard,
  FinanceQuery,
  FinanceRestatementRow,
  FinGrain,
  HeatRow,
  MoneyDelta,
  RestatementSummary,
  SeriesPoint,
  Share,
} from "../../types/finance";
import { formatPaise } from "../../utils/format";
import { DATES, LATEST, STORES, getMockStoreDay } from "./data";

const ratio10 = (num: number, den: number): number | null => {
  if (den <= 0) return null;
  const q = Math.floor((Math.abs(num) * 1000 + Math.floor(den / 2)) / den);
  return num < 0 ? -q : q;
};
const pct = (p: number | null, signed = false): string | null => {
  if (p === null) return null;
  const sign = signed && p > 0 ? "+" : p < 0 ? "-" : "";
  const a = Math.abs(p);
  return `${sign}${Math.trunc(a / 10)}.${a % 10}%`;
};
const share = (part: number, whole: number): Share => {
  const p = ratio10(part, whole);
  return { pct10: p, label: pct(p) };
};
const basket = (net: number, txn: number): number | null => (txn <= 0 ? null : Math.floor((net * 2 + txn) / (2 * txn)));
const fm = (n: number | null): string | null => (n === null ? null : formatPaise(n));

function delta(cur: number | null, prev: number | null, upIsGood: boolean | null = true) {
  if (cur === null || prev === null) {
    return { delta_pct10: null, delta_label: null, direction: null as DeltaDirection | null, good: null as boolean | null, d: null as number | null };
  }
  const d = cur - prev;
  const p10 = ratio10(d, prev);
  const direction: DeltaDirection = d > 0 ? "up" : d < 0 ? "down" : "flat";
  const good = direction === "flat" || upIsGood === null ? null : (direction === "up") === upIsGood;
  return { delta_pct10: p10, delta_label: p10 !== null ? pct(p10, true) : d ? "new" : "0.0%", direction, good, d };
}
function moneyDelta(cur: number | null, prev: number | null, upIsGood: boolean | null = true): MoneyDelta {
  const x = delta(cur, prev, upIsGood);
  return { prev_paise: prev, prev: fm(prev), delta_paise: x.d, delta: fm(x.d), delta_pct10: x.delta_pct10, delta_label: x.delta_label, direction: x.direction, good: x.good };
}

const addDays = (iso: string, n: number): string => new Date(Date.parse(`${iso}T00:00:00Z`) + n * 86_400_000).toISOString().slice(0, 10);
const diffDays = (a: string, b: string): number => Math.round((Date.parse(`${b}T00:00:00Z`) - Date.parse(`${a}T00:00:00Z`)) / 86_400_000);
const weekOf = (iso: string): string => {
  const dow = (new Date(`${iso}T00:00:00Z`).getUTCDay() + 6) % 7;
  return addDays(iso, -dow);
};

interface Row {
  store_id: string;
  store_name: string;
  region: string;
  date: string;
  day: StoreDay;
  v: PublishedVersion | null;
}
function rows(a: string, b: string, q: FinanceQuery): Row[] {
  const out: Row[] = [];
  for (const s of STORES) {
    if (q.store && s.store_id !== q.store) continue;
    if (q.region && s.region !== q.region) continue;
    for (const date of DATES) {
      if (date < a || date > b) continue;
      const day = getMockStoreDay(s.store_id, date);
      if (!day) continue;
      out.push({ store_id: s.store_id, store_name: s.store_name, region: s.region, date, day, v: day.current });
    }
  }
  return out;
}
const clean = (r: Row): r is Row & { v: PublishedVersion } => r.v !== null && (r.day.status === "FINAL" || r.day.status === "PROVISIONAL");

function agg(rs: Row[]) {
  const c = rs.filter(clean);
  const sum = (f: (v: PublishedVersion) => number) => c.reduce((t, r) => t + f(r.v), 0);
  return {
    sales: sum((v) => v.sales_paise),
    returns: sum((v) => v.returns_paise),
    net: sum((v) => v.net_sales_paise),
    cash: sum((v) => v.cash_paise),
    card: sum((v) => v.card_paise),
    upi: sum((v) => v.upi_paise),
    txn: sum((v) => v.txn_count),
    n: c.length,
    fin: c.filter((r) => r.v.status === "FINAL").length,
    prov: c.filter((r) => r.v.status === "PROVISIONAL").length,
    finPaise: c.filter((r) => r.v.status === "FINAL").reduce((t, r) => t + r.v.net_sales_paise, 0),
    provPaise: c.filter((r) => r.v.status === "PROVISIONAL").reduce((t, r) => t + r.v.net_sales_paise, 0),
  };
}

function series(rs: Row[], grain: FinGrain): SeriesPoint[] {
  const buckets = new Map<string, Row[]>();
  for (const r of rs.filter(clean)) {
    const k = grain === "week" ? weekOf(r.date) : r.date;
    buckets.set(k, [...(buckets.get(k) ?? []), r]);
  }
  return [...buckets.entries()]
    .sort(([x], [y]) => (x < y ? -1 : 1))
    .map(([bucket, list]) => {
      const a = agg(list);
      const b = basket(a.net, a.txn);
      return {
        bucket,
        sales_paise: a.sales, sales: formatPaise(a.sales),
        returns_paise: a.returns, returns: formatPaise(a.returns),
        net_sales_paise: a.net, net_sales: formatPaise(a.net),
        cash_paise: a.cash, cash: formatPaise(a.cash),
        card_paise: a.card, card: formatPaise(a.card),
        upi_paise: a.upi, upi: formatPaise(a.upi),
        txn_count: a.txn, store_days: a.n, final_days: a.fin, provisional_days: a.prov,
        final_paise: a.finPaise, final: formatPaise(a.finPaise),
        provisional_paise: a.provPaise, provisional: formatPaise(a.provPaise),
        avg_basket_paise: b, avg_basket: fm(b),
        return_rate_pct10: ratio10(a.returns, a.sales),
      };
    });
}

function restatementSummary(rs: Row[]): RestatementSummary {
  const all = rs.flatMap((r) => r.day.restatements);
  const impact = all.reduce((t, x) => t + x.delta_paise, 0);
  return {
    count: all.length,
    net_impact_paise: impact,
    net_impact: formatPaise(impact),
    decreases: all.filter((x) => x.delta_paise < 0).length,
    increases: all.filter((x) => x.delta_paise > 0).length,
    high_count: all.filter((x) => x.severity === "HIGH").length,
    final_days_changed: new Set(all.filter((x) => x.was_final).map((x) => `${x.store_id}${x.business_date}`)).size,
  };
}

function bounds(q: FinanceQuery): [string, string] {
  return [q.from ?? (DATES[0] as string), q.to ?? LATEST];
}

export const mockFinance: FinanceApi = {
  async getFinanceDashboard(q, grain) {
    const [a, b] = bounds(q);
    const n = diffDays(a, b) + 1;
    const pa = addDays(a, -n);
    const pb = addDays(a, -1);
    const cur = rows(a, b, q);
    const prevRows = rows(pa, pb, q);
    const c = agg(cur);
    const p = agg(prevRows);
    const hasPrev = p.n > 0;
    const pv = <T,>(x: T): T | null => (hasPrev ? x : null);
    const daily = series(cur, "day");
    const trend = grain === "day" ? daily : series(cur, "week");
    const spark = (key: keyof SeriesPoint, text: keyof SeriesPoint | null) => daily.map((s) => ({ bucket: s.bucket, value: s[key] as number | null, text: text ? (s[text] as string | null) : String(s[key]) }));
    const heldRows = cur.filter((r) => r.day.status === "QUARANTINED");
    const states = (s: StoreDayStatus) => cur.filter((r) => r.day.status === s).length;
    const total = cur.length;
    const heldPaise = heldRows.reduce((t, r) => t + (r.v?.net_sales_paise ?? 0), 0);
    const rate = ratio10(c.returns, c.sales);
    const prevRate = hasPrev ? ratio10(p.returns, p.sales) : null;
    const rd = delta(rate, prevRate, false);
    const bk = basket(c.net, c.txn);
    const pbk = hasPrev ? basket(p.net, p.txn) : null;
    const td = delta(c.txn, pv(p.txn));
    const rest = restatementSummary(cur);
    const restPrev = restatementSummary(prevRows);
    const rdl = delta(rest.count, hasPrev ? restPrev.count : null, false);

    const byStore = (rs: Row[]) => {
      const m = new Map<string, { row: Row; net: number; txn: number; fin: number; days: number; cash: number; card: number; upi: number }>();
      for (const r of rs.filter(clean)) {
        const e = m.get(r.store_id) ?? { row: r, net: 0, txn: 0, fin: 0, days: 0, cash: 0, card: 0, upi: 0 };
        e.net += r.v.net_sales_paise;
        e.txn += r.v.txn_count;
        e.days += 1;
        e.fin += r.v.status === "FINAL" ? 1 : 0;
        e.cash += r.v.cash_paise;
        e.card += r.v.card_paise;
        e.upi += r.v.upi_paise;
        m.set(r.store_id, e);
      }
      return m;
    };
    const cs = byStore(cur);
    const ps = byStore(prevRows);
    const ranking = [...cs.values()]
      .sort((x, y) => y.net - x.net || (x.row.store_id < y.row.store_id ? -1 : 1))
      .map((e) => {
        const bs = basket(e.net, e.txn);
        return {
          store_id: e.row.store_id, store_name: e.row.store_name, region: e.row.region,
          net_sales_paise: e.net, net_sales: formatPaise(e.net), txn_count: e.txn, store_days: e.days, final_days: e.fin,
          cash_paise: e.cash, card_paise: e.card, upi_paise: e.upi,
          share: share(e.net, c.net), avg_basket_paise: bs, avg_basket: fm(bs),
          ...moneyDelta(e.net, hasPrev ? (ps.get(e.row.store_id)?.net ?? null) : null),
        };
      });
    // The region comparison ignores the region cross-filter (the other regions stay visible).
    const allCs = q.region ? byStore(rows(a, b, { ...q, region: undefined })) : cs;
    const allPs = q.region ? byStore(rows(pa, pb, { ...q, region: undefined })) : ps;
    const allNet = [...allCs.values()].reduce((t, e) => t + e.net, 0);
    const regionNet = new Map<string, { net: number; txn: number; stores: number }>();
    for (const e of allCs.values()) {
      const g = regionNet.get(e.row.region) ?? { net: 0, txn: 0, stores: 0 };
      g.net += e.net;
      g.txn += e.txn;
      g.stores += 1;
      regionNet.set(e.row.region, g);
    }
    const prevRegion = new Map<string, number>();
    for (const e of allPs.values()) prevRegion.set(e.row.region, (prevRegion.get(e.row.region) ?? 0) + e.net);
    const regions = [...regionNet.entries()]
      .sort(([ra, x], [rb, y]) => y.net - x.net || (ra < rb ? -1 : 1))
      .map(([region, g]) => {
        const bs = basket(g.net, g.txn);
        return { region, net_sales_paise: g.net, net_sales: formatPaise(g.net), txn_count: g.txn, stores: g.stores, share: share(g.net, allNet), avg_basket_paise: bs, avg_basket: fm(bs), ...moneyDelta(g.net, hasPrev ? (prevRegion.get(region) ?? null) : null) };
      });
    const dates = [...new Set(cur.map((r) => r.date))].sort();
    const heatStores = STORES.filter((s) => (!q.store || s.store_id === q.store) && (!q.region || s.region === q.region));
    const heat: HeatRow[] = heatStores.map((s) => ({
      store_id: s.store_id, store_name: s.store_name, region: s.region,
      cells: dates.map((date) => {
        const r = cur.find((x) => x.store_id === s.store_id && x.date === date);
        return { date, status: r?.day.status ?? "AWAITING", under_review: r?.day.under_review ?? false, net_sales_paise: r?.v?.net_sales_paise ?? null, net_sales: r?.v?.net_sales ?? null };
      }),
    }));

    return {
      range: { from: a, to: b, store: q.store ?? null, region: q.region ?? null },
      previous: { from: pa, to: pb, has_data: hasPrev },
      grain,
      regions_available: [...new Set(STORES.map((s) => s.region))].sort(),
      kpis: {
        net_sales: { value_paise: c.net, value: formatPaise(c.net), ...moneyDelta(c.net, pv(p.net)), spark: spark("net_sales_paise", "net_sales") },
        gross_sales: { value_paise: c.sales, value: formatPaise(c.sales), ...moneyDelta(c.sales, pv(p.sales)), spark: spark("sales_paise", "sales") },
        returns: {
          value_paise: c.returns, value: formatPaise(c.returns), ...moneyDelta(c.returns, pv(p.returns), false), spark: spark("returns_paise", "returns"),
          rate: { pct10: rate, label: pct(rate), prev: prevRate, delta: rd.d, delta_pct10: rd.delta_pct10, delta_label: rd.delta_label, direction: rd.direction, good: rd.good },
        },
        transactions: { value: c.txn, prev: pv(p.txn), delta: td.d, delta_pct10: td.delta_pct10, delta_label: td.delta_label, direction: td.direction, good: td.good, spark: spark("txn_count", null) },
        avg_basket: { value_paise: bk, value: fm(bk), ...moneyDelta(bk, pbk), spark: spark("avg_basket_paise", "avg_basket") },
        collected: {
          total_paise: c.net, total: formatPaise(c.net),
          cash_paise: c.cash, cash: formatPaise(c.cash), card_paise: c.card, card: formatPaise(c.card), upi_paise: c.upi, upi: formatPaise(c.upi),
          cash_share: share(c.cash, c.net), card_share: share(c.card, c.net), upi_share: share(c.upi, c.net),
          change: moneyDelta(c.net, pv(p.net)),
        },
        trust: {
          final_days: states("FINAL"), provisional_days: states("PROVISIONAL"), held_back_days: states("QUARANTINED"), awaiting_days: states("AWAITING"), total_days: total,
          held_back_paise: heldPaise, held_back: formatPaise(heldPaise),
          final_share: share(states("FINAL"), total), provisional_share: share(states("PROVISIONAL"), total), held_back_share: share(states("QUARANTINED"), total), awaiting_share: share(states("AWAITING"), total),
        },
        restatements: { ...rest, prev: hasPrev ? restPrev.count : null, delta: rdl.d, delta_pct10: rdl.delta_pct10, delta_label: rdl.delta_label, direction: rdl.direction, good: rdl.good },
      },
      trend,
      daily,
      ranking,
      regions,
      heatmap: { dates, stores: heat },
    } satisfies FinanceDashboard;
  },

  async getFinanceRestatements(q) {
    const [a, b] = bounds(q);
    const rs = rows(a, b, q);
    const items: FinanceRestatementRow[] = rs
      .flatMap((r) => r.day.restatements.map((x) => ({ ...x, store_name: r.store_name })))
      .filter((x) => !q.severity || x.severity === q.severity)
      .sort((x, y) => y.restatement_id - x.restatement_id)
      .slice(0, 200);
    return { range: { from: a, to: b, store: q.store ?? null, region: q.region ?? null }, severity: q.severity ?? null, summary: restatementSummary(rs), items };
  },

  async getFinanceAsOf(q) {
    const [a, b] = bounds(q);
    const t = Date.parse(q.as_of);
    const rs = rows(a, b, q);
    const totals = (pick: (r: Row) => { status: StoreDayStatus; net: number }): AsOfTotals => {
      let fin = 0, prov = 0, nf = 0, np = 0, held = 0;
      for (const r of rs) {
        const { status, net } = pick(r);
        if (status === "FINAL") { fin += net; nf++; } else if (status === "PROVISIONAL") { prov += net; np++; } else if (status === "QUARANTINED") held++;
      }
      return { final_paise: fin, final: formatPaise(fin), provisional_paise: prov, provisional: formatPaise(prov), net_published_paise: fin + prov, net_published: formatPaise(fin + prov), final_days: nf, provisional_days: np, held_back_days: held };
    };
    const then = (r: Row) => {
      const v = r.day.versions.find((x) => Date.parse(x.published_at) <= t && (!x.superseded_at || Date.parse(x.superseded_at) > t));
      return { status: (v ? v.status : "AWAITING") as StoreDayStatus, net: v?.net_sales_paise ?? 0 };
    };
    const now = (r: Row) => ({ status: r.day.status, net: r.v?.net_sales_paise ?? 0 });
    const T = totals(then);
    const N = totals(now);
    const changed: AsOfChange[] = rs
      .map((r) => ({ r, a: then(r), b: now(r) }))
      .filter(({ a: x, b: y }) => x.status !== y.status || x.net !== y.net)
      .map(({ r, a: x, b: y }) => ({
        store_id: r.store_id, store_name: r.store_name, business_date: r.date, then_status: x.status, now_status: y.status,
        then_net_paise: x.net, then_net: formatPaise(x.net), now_net_paise: y.net, now_net: formatPaise(y.net), delta_paise: y.net - x.net, delta: formatPaise(y.net - x.net),
      }))
      .sort((x, y) => Math.abs(y.delta_paise) - Math.abs(x.delta_paise));
    return {
      as_of: q.as_of, range: { from: a, to: b, store: q.store ?? null, region: q.region ?? null }, then: T, now: N,
      difference: { net_published_paise: N.net_published_paise - T.net_published_paise, net_published: formatPaise(N.net_published_paise - T.net_published_paise), final_days: N.final_days - T.final_days, provisional_days: N.provisional_days - T.provisional_days, held_back_days: N.held_back_days - T.held_back_days },
      store_days: rs.length, changed_count: changed.length, changed: changed.slice(0, 50),
    };
  },
};

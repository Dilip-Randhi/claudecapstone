// Types for the Finance area endpoints (/finance/dashboard, /finance/restatements, /finance/as-of).
// Every ratio, delta and share is computed by the API; the UI only displays them.
import type { Restatement, StoreDayStatus } from "./api";

export type FinGrain = "day" | "week";
export type DeltaDirection = "up" | "down" | "flat";

/** Change versus the preceding period of equal length. All fields are null when that period has no data. */
export interface DeltaFields {
  delta_pct10: number | null;
  delta_label: string | null;
  direction: DeltaDirection | null;
  /** True when the direction is favourable for the business (returns going down is good); null = neutral. */
  good: boolean | null;
}
export interface MoneyDelta extends DeltaFields {
  prev_paise: number | null;
  prev: string | null;
  delta_paise: number | null;
  delta: string | null;
}
export interface CountDelta extends DeltaFields {
  prev: number | null;
  delta: number | null;
}
export interface SparkPoint {
  bucket: string;
  value: number | null;
  /** Display text for the value (formatted rupees or a count). */
  text: string | null;
}
export interface Share {
  pct10: number | null;
  label: string | null;
}

export interface MoneyKpi extends MoneyDelta {
  value_paise: number | null;
  value: string | null;
  spark: SparkPoint[];
}
export interface ReturnsKpi extends MoneyKpi {
  rate: Share & CountDelta;
}
export interface CountKpi extends CountDelta {
  value: number;
  spark: SparkPoint[];
}
export interface CollectedKpi {
  total_paise: number;
  total: string;
  cash_paise: number;
  cash: string;
  card_paise: number;
  card: string;
  upi_paise: number;
  upi: string;
  cash_share: Share;
  card_share: Share;
  upi_share: Share;
  change: MoneyDelta;
}
export interface TrustKpi {
  final_days: number;
  provisional_days: number;
  held_back_days: number;
  awaiting_days: number;
  total_days: number;
  held_back_paise: number;
  held_back: string;
  final_share: Share;
  provisional_share: Share;
  held_back_share: Share;
  awaiting_share: Share;
}
export interface RestatementSummary {
  count: number;
  net_impact_paise: number;
  net_impact: string;
  decreases: number;
  increases: number;
  high_count: number;
  final_days_changed: number;
}
export type RestatementsKpi = RestatementSummary & CountDelta;

export interface SeriesPoint {
  bucket: string;
  sales_paise: number;
  sales: string;
  returns_paise: number;
  returns: string;
  net_sales_paise: number;
  net_sales: string;
  cash_paise: number;
  cash: string;
  card_paise: number;
  card: string;
  upi_paise: number;
  upi: string;
  txn_count: number;
  store_days: number;
  final_days: number;
  provisional_days: number;
  final_paise: number;
  final: string;
  provisional_paise: number;
  provisional: string;
  avg_basket_paise: number | null;
  avg_basket: string | null;
  return_rate_pct10: number | null;
}

export interface RankedStore extends MoneyDelta {
  store_id: string;
  store_name: string;
  region: string;
  net_sales_paise: number;
  net_sales: string;
  txn_count: number;
  store_days: number;
  final_days: number;
  cash_paise: number;
  card_paise: number;
  upi_paise: number;
  share: Share;
  avg_basket_paise: number | null;
  avg_basket: string | null;
}
export interface RegionRow extends MoneyDelta {
  region: string;
  net_sales_paise: number;
  net_sales: string;
  txn_count: number;
  stores: number;
  share: Share;
  avg_basket_paise: number | null;
  avg_basket: string | null;
}
export interface HeatCell {
  date: string;
  status: StoreDayStatus;
  under_review: boolean;
  net_sales_paise: number | null;
  net_sales: string | null;
}
export interface HeatRow {
  store_id: string;
  store_name: string;
  region: string;
  cells: HeatCell[];
}

export interface FinanceDashboard {
  range: { from: string; to: string; store: string | null; region: string | null };
  previous: { from: string; to: string; has_data: boolean };
  grain: FinGrain;
  regions_available: string[];
  kpis: {
    net_sales: MoneyKpi;
    gross_sales: MoneyKpi;
    returns: ReturnsKpi;
    transactions: CountKpi;
    avg_basket: MoneyKpi;
    collected: CollectedKpi;
    trust: TrustKpi;
    restatements: RestatementsKpi;
  };
  trend: SeriesPoint[];
  daily: SeriesPoint[];
  ranking: RankedStore[];
  regions: RegionRow[];
  heatmap: { dates: string[]; stores: HeatRow[] };
}
export interface FinanceQuery {
  from?: string;
  to?: string;
  store?: string;
  region?: string;
}

export interface FinanceRestatementRow extends Restatement {
  store_name: string;
}
export interface FinanceRestatements {
  range: { from: string; to: string; store: string | null; region: string | null };
  severity: "INFO" | "HIGH" | null;
  summary: RestatementSummary;
  items: FinanceRestatementRow[];
}
export interface AsOfTotals {
  final_paise: number;
  final: string;
  provisional_paise: number;
  provisional: string;
  net_published_paise: number;
  net_published: string;
  final_days: number;
  provisional_days: number;
  held_back_days: number;
}
export interface AsOfDiff {
  net_published_paise: number;
  net_published: string;
  final_days: number;
  provisional_days: number;
  held_back_days: number;
}
export interface AsOfChange {
  store_id: string;
  store_name: string;
  business_date: string;
  then_status: StoreDayStatus;
  now_status: StoreDayStatus;
  then_net_paise: number;
  then_net: string;
  now_net_paise: number;
  now_net: string;
  delta_paise: number;
  delta: string;
}
export interface FinanceAsOf {
  as_of: string;
  range: { from: string; to: string; store: string | null; region: string | null };
  then: AsOfTotals;
  now: AsOfTotals;
  difference: AsOfDiff;
  store_days: number;
  changed_count: number;
  changed: AsOfChange[];
}

export interface FinanceApi {
  getFinanceDashboard(q: FinanceQuery, grain: FinGrain): Promise<FinanceDashboard>;
  getFinanceRestatements(q: FinanceQuery & { severity?: "INFO" | "HIGH" }): Promise<FinanceRestatements>;
  getFinanceAsOf(q: FinanceQuery & { as_of: string }): Promise<FinanceAsOf>;
}

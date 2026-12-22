// Data-engineering views: ingestion, data-health summary and the rule matrix (GET, viewer). Rates are integer
// tenths of a percent (1000 = 100.0%); every delta is computed by the API against the previous period.
import type { FileStatus, Range, RangeQuery } from "./api";

/** A figure with its previous-period twin. `previous`/`delta` are null when the previous period holds no data. */
export interface Delta {
  value: number;
  previous: number | null;
  delta: number | null;
  /** Relative change in tenths of a percent; null without a (non-zero) base. */
  delta_pct10: number | null;
}

export type FileFlag = "late" | "replayed" | "no_trailer";

export interface IngestionDay {
  date: string;
  files: number;
  accepted: number;
  truncated: number;
  rejected: number;
  late: number;
  replays: number;
}
export interface CodeCount {
  code: string;
  title: string;
  count: number;
}
export interface IngestionSummary {
  range: Range;
  previous_range: { from: string; to: string };
  kpis: { files: Delta; accepted: Delta; replays: Delta; rejected: Delta; truncated: Delta; late: Delta; row_errors: Delta };
  clean_pct10: number;
  clean_previous_pct10: number | null;
  on_time_pct10: number;
  bytes: number;
  last_received_at: string | null;
  daily: IngestionDay[];
  rejects_by_reason: CodeCount[];
  row_errors_by_code: CodeCount[];
}

export interface IngestionFile {
  file_id: number;
  original_name: string;
  store_id: string | null;
  till_id: string | null;
  business_date: string | null;
  status: FileStatus;
  reject_code: string | null;
  reject_title: string | null;
  reject_detail: string | null;
  received_at: string;
  size_bytes: number;
  record_rows: number | null;
  malformed_rows: number | null;
  has_valid_trailer: number | null;
  late: boolean;
  receipts: number;
  replays: number;
  row_errors: number;
}
export interface IngestionFilesQuery extends RangeQuery {
  status?: FileStatus;
  reason?: string;
  flag?: FileFlag;
  limit?: number;
  offset?: number;
}
export interface IngestionFiles {
  range: Range;
  total: number;
  items: IngestionFile[];
  next_offset: number | null;
}

export interface RowError {
  file_id: number;
  line_no: number;
  code: string;
  title: string | null;
  excerpt: string;
  original_name: string;
  store_id: string | null;
  till_id: string | null;
  business_date: string | null;
}
export interface RowErrors {
  range: Range;
  total: number;
  items: RowError[];
  next_offset: number | null;
}
export interface RowErrorsQuery extends RangeQuery {
  code?: string;
  limit?: number;
  offset?: number;
}

export interface HealthRule {
  rule: string;
  title: string;
  severity: "HIGH" | "MEDIUM" | "LOW";
  evaluated: number;
  violations: number;
  pass_rate_pct10: number;
}
export interface QualitySummary {
  range: Range;
  health: Delta;
  rule_pass: Delta;
  freshness: Delta;
  dimensions: ({ key: "complete" | "consistent" | "valid" | "timely" | "unique" | "integrity" } & Delta)[];
  open_anomalies: Delta & { by_severity: { HIGH: number; MEDIUM: number; LOW: number } };
  rules: HealthRule[];
  rule_pass_daily: { date: string; pass_rate_pct10: number }[];
  last_run: {
    run_id: number;
    mode: string;
    status: string;
    started_at: string;
    finished_at: string | null;
    files_seen: number;
    files_new: number;
    files_replayed: number;
    files_rejected: number;
    store_days_published: number;
    store_days_quarantined: number;
  } | null;
  last_file_received_at: string | null;
}

export type MatrixBy = "day" | "store";
export interface RuleMatrix {
  range: Range;
  by: MatrixBy;
  rules: { rule: string; title: string }[];
  items: { key: string; label: string; cells: Record<string, { evaluated: number; violations: number }> }[];
}

export interface IngestionApi {
  getIngestionSummary(q: RangeQuery): Promise<IngestionSummary>;
  listIngestionFiles(q: IngestionFilesQuery): Promise<IngestionFiles>;
  listRowErrors(q: RowErrorsQuery): Promise<RowErrors>;
  getQualitySummary(q: RangeQuery): Promise<QualitySummary>;
  getRuleMatrix(q: RangeQuery, by: MatrixBy): Promise<RuleMatrix>;
}

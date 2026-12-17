// Hand-written types mirroring docs/api-contract.md. Money is integer paise plus a formatted string.
export type Role = "viewer" | "approver" | "admin";
export type StoreDayStatus = "AWAITING" | "PROVISIONAL" | "FINAL" | "QUARANTINED";
export type CaseStatus = "OPEN" | "AUTO_RESOLVED" | "RELEASED";
export type ReleaseAction = "ACCEPT_INCOMING" | "KEEP_EXISTING" | "OVERRIDE_PUBLISH";
export type Severity = "INFO" | "WARN" | "HIGH";
export type ExplainDepth = "quick" | "deep";
export type LikelyCause =
  | "TRUNCATED_UPLOAD"
  | "MISSING_ROWS"
  | "CONFLICTING_RESEND"
  | "TRAILER_INCONSISTENT"
  | "VALUE_CORRUPTION"
  | "UNBALANCED_TXN"
  | "OTHER";

export interface Page<T> {
  items: T[];
  next_cursor: string | null;
}

export interface Problem {
  type: string;
  title: string;
  status: number;
  detail?: string;
  instance?: string;
  errors?: { field: string; message: string }[];
}

export interface User {
  username: string;
  role: Role;
}
export interface LoginResponse {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
  user: User;
}

export interface StoreNode {
  store_id: string;
  store_name: string;
  city: string;
  region: string;
  latitude: number;
  longitude: number;
  status: StoreDayStatus;
  reasons: string[];
  overdue: boolean;
  under_review: boolean;
  is_override: boolean;
  net_sales_paise: number | null;
  net_sales: string | null;
  tills_expected: number;
  tills_reported: number;
  current_version: number | null;
  restated_after_final: boolean;
  open_case_id: number | null;
}
export interface StoresResponse {
  date: string;
  items: StoreNode[];
}

export interface PublishedVersion {
  version: number;
  status: "PROVISIONAL" | "FINAL";
  is_override: boolean;
  override_case_id: number | null;
  sales_paise: number;
  sales: string;
  returns_paise: number;
  returns: string;
  discount_paise: number;
  discount: string;
  net_sales_paise: number;
  net_sales: string;
  cash_paise: number;
  cash: string;
  card_paise: number;
  card: string;
  upi_paise: number;
  upi: string;
  txn_count: number;
  line_count: number;
  tills_expected: number;
  tills_reported: number;
  figures_hash: string;
  published_at: string;
  superseded_at: string | null;
  published_run_id: number;
}

export interface Restatement {
  restatement_id: number;
  store_id: string;
  business_date: string;
  from_version: number;
  to_version: number;
  old_net_paise: number;
  old_net: string;
  new_net_paise: number;
  new_net: string;
  delta_paise: number;
  delta: string;
  old_status: string;
  new_status: string;
  was_final: boolean;
  severity: "INFO" | "HIGH";
  reason_code: "LATE_FILE" | "RESEND_COMPLETION" | "RELEASE" | "BACKFILL";
  trigger_file_id: number | null;
  run_id: number;
  at: string;
}

export interface CaseSummary {
  case_id: number;
  store_id: string;
  store_name: string;
  business_date: string;
  status: CaseStatus;
  reason_codes: string[];
  opened_at: string;
  age_hours: number;
}

export interface TillSummary {
  till_id: string;
  received: boolean;
  reconciled: boolean;
  files: number;
  rules_failed: string[];
  trailer_net_sales_paise: number | null;
  trailer_net_sales: string | null;
  loaded_net_sales_paise: number | null;
  loaded_net_sales: string | null;
}

export interface Transition {
  from_status: StoreDayStatus | null;
  to_status: StoreDayStatus;
  actor: string;
  reason: string;
  at: string;
}

export interface StoreDay {
  store_id: string;
  store_name: string;
  business_date: string;
  status: StoreDayStatus;
  overdue: boolean;
  under_review: boolean;
  tills_expected: number;
  tills_received: number;
  tills_reconciled: number;
  finalise_after: string;
  current: PublishedVersion | null;
  tills: TillSummary[];
  versions: PublishedVersion[];
  restatements: Restatement[];
  open_case: CaseSummary | null;
  transitions: Transition[];
  last_published_notice: string | null;
}

export type FileStatus = "RECEIVED" | "PARSED" | "PARSED_INCOMPLETE" | "REJECTED";
export interface TillFile {
  file_id: number;
  original_name: string;
  status: FileStatus;
  first_received_at: string;
  received_at: string;
  is_replay: boolean;
  file_seq: number | null;
  record_rows: number | null;
  malformed_rows: number | null;
  has_valid_trailer: boolean | null;
  reject_code: string | null;
  reject_detail: string | null;
}
export interface TrailerFigures {
  record_count?: number;
  txn_count: number;
  line_count: number;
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
  source_file_id?: number;
  source_line_no?: number;
}
export interface RuleResult {
  rule_code: string;
  name: string;
  passed: boolean;
  expected_value: number | null;
  actual_value: number | null;
  is_money: boolean;
  detail: Record<string, unknown>;
}
export interface TillDetail {
  store_id: string;
  till_id: string;
  business_date: string;
  files: TillFile[];
  trailer: TrailerFigures | null;
  loaded: TrailerFigures;
  rules: RuleResult[];
  rows_file_id: number | null;
}

export interface FileDetail {
  file_id: number;
  sha256: string;
  original_name: string;
  size_bytes: number;
  store_id: string | null;
  till_id: string | null;
  business_date: string | null;
  file_seq: number | null;
  format_version: string | null;
  status: FileStatus;
  has_valid_trailer: boolean | null;
  record_rows: number | null;
  malformed_rows: number | null;
  reject_code: string | null;
  reject_detail: string | null;
  first_received_at: string;
  parsed_at: string | null;
  receipts: { received_name: string; received_at: string; is_replay: boolean }[];
  rejected_rows: { source_line_no: number; error_code: string; raw_excerpt: string }[];
}
export interface FileRow {
  source_line_no: number;
  record_type: "L" | "P" | "Z";
  txn_no: number | null;
  line_no: number | null;
  txn_ts: string | null;
  txn_type: "SALE" | "RETURN" | null;
  sku: string | null;
  qty: number | null;
  unit_price_paise: number | null;
  unit_price: string | null;
  discount_paise: number | null;
  discount: string | null;
  line_amount_paise: number | null;
  line_amount: string | null;
  tender: "CASH" | "CARD" | "UPI" | null;
  amount_paise: number | null;
  amount: string | null;
  raw: string;
}

export interface LineageFile {
  file_id: number;
  till_id: string;
  original_name: string;
  line_rows: number;
  payment_rows: number;
  net_paise: number;
  net: string;
}
export interface Lineage {
  store_id: string;
  business_date: string;
  version: number;
  status: "PROVISIONAL" | "FINAL";
  net_sales_paise: number;
  net_sales: string;
  figures_hash: string;
  versions_available: number[];
  files: LineageFile[];
  files_total_net_paise: number;
}

export interface SalesTotals {
  provisional_paise: number;
  provisional: string;
  final_paise: number;
  final: string;
  net_published_paise: number;
  net_published: string;
  held_back_store_days: number;
  stores_final: number;
  stores_provisional: number;
  stores_quarantined: number;
  stores_awaiting: number;
}
export interface SalesResponse {
  date: string;
  as_of: string | null;
  region: string | null;
  totals: SalesTotals;
  regions: {
    region: string;
    provisional_paise: number;
    provisional: string;
    final_paise: number;
    final: string;
    held_back_store_days: number;
  }[];
}
export interface DailySales {
  date: string;
  final_paise: number;
  final: string;
  provisional_paise: number;
  provisional: string;
}
export interface MetricsSummary {
  date: string;
  chain_net_published_paise: number;
  chain_net_published: string;
  store_days_final: number;
  store_days_provisional: number;
  store_days_quarantined: number;
  store_days_awaiting: number;
  held_back: number;
  open_cases: number;
  restatements_24h: number;
  restatements_final_24h: number;
  freshness: {
    deadline_local: string;
    store_days_with_files_by_0200: number;
    published_by_0600: number;
    breaches: number;
    last_run_finished_at: string | null;
  };
}

export interface CaseEvidence {
  failing_rules: {
    till_id: string;
    rule_code: string;
    name: string;
    expected_value: number | null;
    actual_value: number | null;
    is_money: boolean;
  }[];
  tills: { till_id: string; files: number; status: string }[];
  files: {
    file_id: number;
    till_id: string;
    status: string;
    received_at: string;
    reject_code: string | null;
  }[];
  rejected_rows: { file_id: number; source_line_no: number; error_code: string }[];
  conflicts: {
    key: string;
    field: string;
    old_value: string;
    new_value: string;
    existing_file_id: number;
    incoming_file_id: number;
  }[];
}
export interface Explanation {
  case_id: number;
  summary: string;
  likely_cause: LikelyCause;
  evidence_points: string[];
  recommended_action: string;
  auto_resolves_if: string;
  confidence: "low" | "medium" | "high";
  source: "QUICK" | "DEEP" | "FALLBACK";
  model: string | null;
  cached: boolean;
  generated_at: string;
  advisory: string;
}
export interface CaseDetail extends CaseSummary {
  resolution_action: ReleaseAction | "DATA_COMPLETED" | null;
  resolved_by: string | null;
  resolved_at: string | null;
  resolution_note: string | null;
  evidence: CaseEvidence;
  last_published: PublishedVersion | null;
  available_actions: ReleaseAction[];
  explanation: Explanation | null;
}
export interface QuarantinePage extends Page<CaseSummary> {
  open_count: number;
}
export interface ReleaseResponse {
  command_id: number;
  case_id: number;
  action: ReleaseAction;
  status: "PENDING";
}

export type BackfillMode = "REPUBLISH" | "REINGEST";
export interface BackfillRequest {
  from_date: string;
  to_date: string;
  store_ids: string[] | null;
  mode: BackfillMode;
}
export interface Backfill {
  backfill_id: number;
  from_date: string;
  to_date: string;
  store_ids: string[] | null;
  mode: BackfillMode;
  requested_by: string;
  created_at: string;
  status: "PENDING" | "RUNNING" | "DONE" | "FAILED";
  checkpoints?: {
    business_date: string;
    status: "PENDING" | "DONE" | "FAILED";
    run_id: number | null;
    started_at: string | null;
    finished_at: string | null;
  }[];
  progress: { done: number; failed: number; total: number };
}
export interface PipelineRun {
  run_id: number;
  mode: string;
  status: "RUNNING" | "SUCCEEDED" | "FAILED";
  code_version: string;
  started_at: string;
  finished_at: string | null;
  duration_seconds: number | null;
  files_seen: number;
  files_new: number;
  files_replayed: number;
  files_rejected: number;
  store_days_evaluated: number;
  store_days_published: number;
  store_days_quarantined: number;
  error: string | null;
}
export interface Alert {
  alert_id: number;
  severity: Severity;
  code: string;
  store_id: string | null;
  business_date: string | null;
  message: string;
  created_at: string;
  acknowledged_by: string | null;
  acknowledged_at: string | null;
}
export interface ChaosScorecard {
  seed: number;
  generated_at: string;
  faults_injected: number;
  faults_handled_correctly: number;
  handling_rate_pct: string;
  invariants_passed: number;
  invariants_total: number;
  by_fault: { fault: string; injected: number; handled: number; expected: string; actual: string }[];
  baseline_naive?: { wrong_published_store_days: number };
}

export interface QuarantineQuery {
  status?: CaseStatus;
  reason?: string;
  store?: string;
  min_age_hours?: number;
  cursor?: string;
}

// The surface used by the UI. Implemented by the HTTP client and by the mock layer.
export interface Api {
  login(username: string, password: string): Promise<LoginResponse>;
  me(): Promise<User>;
  listStores(date?: string): Promise<StoresResponse>;
  getStoreDay(store: string, date: string): Promise<StoreDay>;
  getTill(store: string, date: string, till: string): Promise<TillDetail>;
  getFile(id: number): Promise<FileDetail>;
  getFileRows(id: number, cursor?: string): Promise<Page<FileRow>>;
  getLineage(store: string, date: string, version?: number): Promise<Lineage>;
  getSales(q: { date?: string; as_of?: string; region?: string }): Promise<SalesResponse>;
  getDailySales(from: string, to: string): Promise<{ items: DailySales[] }>;
  listRestatements(q: { since?: string; severity?: "INFO" | "HIGH"; cursor?: string }): Promise<Page<Restatement>>;
  getMetrics(date?: string): Promise<MetricsSummary>;
  listQuarantine(q: QuarantineQuery): Promise<QuarantinePage>;
  getCase(id: number): Promise<CaseDetail>;
  explain(id: number, depth: ExplainDepth): Promise<Explanation>;
  release(id: number, action: ReleaseAction, note: string): Promise<ReleaseResponse>;
  listBackfills(): Promise<Page<Backfill>>;
  getBackfill(id: number): Promise<Backfill>;
  createBackfill(req: BackfillRequest): Promise<Backfill>;
  listRuns(): Promise<Page<PipelineRun>>;
  listAlerts(): Promise<Page<Alert>>;
  getChaos(): Promise<ChaosScorecard>;
}

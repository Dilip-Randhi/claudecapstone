import type { Api } from "../types/api";
import { request } from "./client";

const enc = encodeURIComponent;

export const httpApi: Api = {
  login: (username, password) => request("/auth/login", { method: "POST", body: { username, password } }),
  me: () => request("/auth/me"),
  listStores: (date) => request("/stores", { query: { date } }),
  getStoreDay: (s, d) => request(`/store-days/${enc(s)}/${enc(d)}`),
  getTill: (s, d, t) => request(`/store-days/${enc(s)}/${enc(d)}/tills/${enc(t)}`),
  getFile: (id) => request(`/files/${id}`),
  getFileRows: (id, cursor) => request(`/files/${id}/rows`, { query: { cursor } }),
  getLineage: (s, d, version) => request(`/lineage/${enc(s)}/${enc(d)}`, { query: { version } }),
  getSales: (q) => request("/sales", { query: q }),
  getDailySales: (from, to) => request("/sales/daily", { query: { from, to } }),
  listRestatements: (q) => request("/restatements", { query: q }),
  getMetrics: (date) => request("/metrics/summary", { query: { date } }),
  listQuarantine: (q) => request("/quarantine", { query: { status: "OPEN", ...q } }),
  getCase: (id) => request(`/quarantine/${id}`),
  explain: (id, depth) => request(`/quarantine/${id}/explain`, { method: "POST", body: { depth } }),
  release: (id, action, note) =>
    request(`/quarantine/${id}/release`, { method: "POST", body: { action, note } }),
  listBackfills: () => request("/backfills"),
  getBackfill: (id) => request(`/backfills/${id}`),
  createBackfill: (req) => request("/backfills", { method: "POST", body: req }),
  listRuns: () => request("/runs"),
  listAlerts: () => request("/alerts"),
  getChaos: () => request("/chaos/latest"),
};

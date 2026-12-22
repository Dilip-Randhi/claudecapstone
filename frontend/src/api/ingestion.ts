import type { IngestionApi } from "../types/ingestion";
import { request } from "./client";

/** HTTP implementation of the data-engineering endpoints (merged into `httpApi`). */
export const ingestionHttp: IngestionApi = {
  getIngestionSummary: (q) => request("/ingestion/summary", { query: { ...q } }),
  listIngestionFiles: (q) => request("/ingestion/files", { query: { ...q } }),
  listRowErrors: (q) => request("/ingestion/rejects", { query: { ...q } }),
  getQualitySummary: (q) => request("/quality/summary", { query: { ...q } }),
  getRuleMatrix: (q, by) => request("/quality/rules/matrix", { query: { ...q, by } }),
};

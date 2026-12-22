import type { FinanceApi } from "../types/finance";
import { request } from "./client";

export const financeHttp: FinanceApi = {
  getFinanceDashboard: (q, grain) => request("/finance/dashboard", { query: { ...q, grain } }),
  getFinanceRestatements: (q) => request("/finance/restatements", { query: { ...q } }),
  getFinanceAsOf: (q) => request("/finance/as-of", { query: { ...q } }),
};

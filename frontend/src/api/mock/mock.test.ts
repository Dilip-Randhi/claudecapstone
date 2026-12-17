import { describe, expect, it } from "vitest";
import { mockApi } from ".";
import { DATES, STORES } from "./data";

describe("mock layer", () => {
  it("is deterministic across calls", async () => {
    const a = await mockApi.listStores("2026-12-01");
    const b = await mockApi.listStores("2026-12-01");
    expect(JSON.stringify(a)).toBe(JSON.stringify(b));
    const s1 = await mockApi.getStoreDay("S005", "2026-11-27");
    const s2 = await mockApi.getStoreDay("S005", "2026-11-27");
    expect(JSON.stringify(s1)).toBe(JSON.stringify(s2));
    expect(JSON.stringify(await mockApi.getFileRows(10000))).toBe(JSON.stringify(await mockApi.getFileRows(10000)));
  });

  it("covers 12 stores and 14 days with every state present", async () => {
    expect(STORES).toHaveLength(12);
    expect(DATES).toHaveLength(14);
    const seen = new Set<string>();
    for (const d of DATES) for (const s of (await mockApi.listStores(d)).items) seen.add(s.status);
    expect([...seen].sort()).toEqual(["AWAITING", "FINAL", "PROVISIONAL", "QUARANTINED"]);
  });

  it("keeps money as integer paise with matching strings", async () => {
    const { items } = await mockApi.listStores("2026-11-20");
    for (const s of items) {
      expect(Number.isInteger(s.net_sales_paise)).toBe(true);
      expect(s.net_sales).toMatch(/^₹[\d,]+\.\d{2}$/);
    }
    const sd = await mockApi.getStoreDay("S001", "2026-11-20");
    const c = sd.current;
    expect(c).not.toBeNull();
    if (c) {
      expect(c.cash_paise + c.card_paise + c.upi_paise).toBe(c.net_sales_paise);
      expect(c.sales_paise - c.returns_paise).toBe(c.net_sales_paise);
    }
  });

  it("lineage files sum to the published net (invariant I3), for every version", async () => {
    for (const [store, date] of [["S001", "2026-11-20"], ["S005", "2026-11-27"], ["S003", "2026-12-01"]] as const) {
      const sd = await mockApi.getStoreDay(store, date);
      for (const v of sd.versions) {
        const l = await mockApi.getLineage(store, date, v.version);
        expect(l.files_total_net_paise).toBe(l.net_sales_paise);
      }
    }
  });

  it("serves as-of figures that differ from the current ones", async () => {
    const now = await mockApi.getSales({ date: "2026-11-27" });
    const early = await mockApi.getSales({ date: "2026-11-27", as_of: "2026-11-28T02:00:00Z" });
    expect(early.totals.net_published_paise).not.toBe(now.totals.net_published_paise);
  });

  it("enforces role and note rules on release", async () => {
    sessionStorage.setItem("posrecon.token", "mock.v.viewer");
    await expect(mockApi.release(1, "OVERRIDE_PUBLISH", "x".repeat(25))).rejects.toMatchObject({ status: 403 });
    sessionStorage.setItem("posrecon.token", "mock.a.approver");
    await expect(mockApi.release(1, "OVERRIDE_PUBLISH", "short")).rejects.toMatchObject({ status: 422 });
    await expect(mockApi.release(1, "OVERRIDE_PUBLISH", "x".repeat(25))).resolves.toMatchObject({ status: "PENDING" });
    sessionStorage.clear();
  });

  it("labels the deterministic fallback explanation", async () => {
    const ex = await mockApi.explain(3, "quick");
    expect(ex.source).toBe("FALLBACK");
    expect(ex.model).toBeNull();
  });
});

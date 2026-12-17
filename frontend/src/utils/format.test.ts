import { describe, expect, it } from "vitest";
import { addDays } from "./dates";
import { compactPaise, formatPaise } from "./format";

describe("format helpers", () => {
  it("formats paise with Indian grouping", () => {
    expect(formatPaise(45230000)).toBe("₹4,52,300.00");
    expect(formatPaise(5)).toBe("₹0.05");
    expect(formatPaise(-120000)).toBe("-₹1,200.00");
    expect(formatPaise(123456789)).toBe("₹12,34,567.89");
  });
  it("compacts axis ticks and adds days", () => {
    expect(compactPaise(45230000)).toBe("₹4.5L");
    expect(addDays("2026-12-01", -13)).toBe("2026-11-18");
  });
});

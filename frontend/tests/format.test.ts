import { describe, expect, it } from "vitest";
import { date, decimal, label, money, quantity, safeNext } from "@/lib/format";

const plain = (s: string) => s.replaceAll("\u00a0", " ");

describe("format", () => {
  it("keeps exact cents on large amounts", () => {
    expect(plain(money("90071992547409.93", "ZAR"))).toBe("R 90 071 992 547 409.93");
    expect(plain(money("1300.00", "USD"))).toBe("US$ 1 300.00");
    expect(money(null, null)).toBe("Hidden");
  });
  it("trims quantities but not money", () => {
    expect(quantity("10.000")).toBe("10");
    expect(quantity("2.500")).toBe("2.5");
    expect(decimal("-3.10", 2)).toBe("\u22123.10");
  });
  it("does not shift calendar dates across time zones", () => expect(date("2027-03-01")).toBe("1 Mar 2027"));
  it("turns codes into words", () => expect(label("short_pick")).toBe("Short pick"));
  it("refuses redirects to other sites", () => {
    expect(safeNext("/portal/orders", "/")).toBe("/portal/orders");
    for (const bad of ["//evil.example", "/\\evil.example", "https://evil.example", null]) expect(safeNext(bad, "/ok")).toBe("/ok");
  });
});

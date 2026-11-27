import { ms, pct, usd, usdTick } from "@/lib/utils";

describe("formatters", () => {
  it("formats percentages and missing values", () => {
    expect(pct(0.756)).toBe("75.6%");
    expect(pct(null)).toBe("—");
  });
  it("formats latency including sub-millisecond spans", () => {
    expect(ms(1530)).toBe("1.53s");
    expect(ms(187.4)).toBe("187ms");
    expect(ms(0.25)).toBe("0.25ms");
  });
  it("labels small costs without collapsing distinct ticks", () => {
    expect(usd(0)).toBe("$0");
    expect(usd(0.0023)).toBe("$0.0023");
    expect(usdTick(0.015)).not.toBe(usdTick(0.02));
  });
});

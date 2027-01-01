import { describe, expect, it } from "vitest";
import { barWidths, chartWeeks, formatLb, windowLabel } from "./liftOverview";

describe("barWidths", () => {
  it("scales to the biggest change, up or down", () => {
    expect(barWidths([{ percent: 10 }, { percent: -5 }, { percent: 2.5 }])).toEqual([100, 50, 25]);
  });
  it("keeps a tiny change visible", () => {
    expect(barWidths([{ percent: 50 }, { percent: 0.1 }])[1]).toBe(4);
  });
  it("is all zero, not NaN, when nothing changed", () => {
    expect(barWidths([{ percent: 0 }, { percent: 0 }])).toEqual([0, 0]);
  });
  it("copes with no lifts", () => expect(barWidths([])).toEqual([]));
});

describe("chartWeeks", () => {
  it("never shows fewer than 12", () => {
    expect(chartWeeks(4)).toBe(12);
    expect(chartWeeks(26)).toBe(26);
  });
});

it("formats pounds with separators", () => expect(formatLb(4210.4)).toBe("4,210 lb"));
it("names a window in words", () => expect(windowLabel("26")).toBe("26 weeks"));

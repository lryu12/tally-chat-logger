import { describe, expect, it } from "vitest";
import { parseGoals, sameGoals, toDraft } from "./goals";

const good = { runs: 4, lifts: 3, distance_km: 40 };

describe("parseGoals", () => {
  it("accepts whole numbers in range", () => {
    expect(parseGoals(toDraft(good))).toEqual({ ok: true, goals: good });
  });
  it("trims spaces", () => {
    expect(parseGoals({ runs: " 5 ", lifts: "3", distance_km: "40" })).toMatchObject({ ok: true });
  });
  it.each([
    ["", "empty"],
    ["0", "below the minimum"],
    ["15", "above the maximum"],
    ["2.5", "not whole"],
    ["four", "not a number"],
    ["1e1", "written as an exponent"],
  ])("refuses %j (%s) for runs", (text) => {
    const result = parseGoals({ ...toDraft(good), runs: text });
    expect(result.ok).toBe(false);
    if (!result.ok) expect(Object.keys(result.errors)).toEqual(["runs"]);
  });
  it("reports every bad field at once", () => {
    const result = parseGoals({ runs: "0", lifts: "x", distance_km: "9999" });
    expect(result.ok).toBe(false);
    if (!result.ok) expect(Object.keys(result.errors)).toEqual(["runs", "lifts", "distance_km"]);
  });
});

describe("sameGoals", () => {
  it("compares every field", () => {
    expect(sameGoals(good, { ...good })).toBe(true);
    expect(sameGoals(good, { ...good, distance_km: 41 })).toBe(false);
  });
});

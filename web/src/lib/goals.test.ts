import { describe, expect, it } from "vitest";
import type { Overview } from "../api/types";
import { nudge, parseGoals, sameGoals, toDraft, withGoals } from "./goals";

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

describe("nudge", () => {
  it("moves runs and lifts by one and distance by five", () => {
    expect(nudge(good, "runs", 1).runs).toBe(5);
    expect(nudge(good, "lifts", -1).lifts).toBe(2);
    expect(nudge(good, "distance_km", 1).distance_km).toBe(45);
  });
  it("leaves the other goals alone", () => {
    expect(nudge(good, "runs", 1)).toEqual({ ...good, runs: 5 });
  });
  it("stops at the limits instead of going past them", () => {
    expect(nudge({ ...good, runs: 1 }, "runs", -1).runs).toBe(1);
    expect(nudge({ ...good, runs: 14 }, "runs", 1).runs).toBe(14);
    expect(nudge({ ...good, distance_km: 3 }, "distance_km", -1).distance_km).toBe(1);
    expect(nudge({ ...good, distance_km: 498 }, "distance_km", 1).distance_km).toBe(500);
  });
});

describe("withGoals", () => {
  const overview = {
    weekly_runs: 2,
    goals: { runs: { done: 2, goal: 4 }, lifts: { done: 1, goal: 3 }, distance_km: { done: 12.5, goal: 40 } },
  } as unknown as Overview;

  it("changes the goals and keeps the progress", () => {
    const next = withGoals(overview, { runs: 6, lifts: 2, distance_km: 55 });
    expect(next.goals).toEqual({
      runs: { done: 2, goal: 6 },
      lifts: { done: 1, goal: 2 },
      distance_km: { done: 12.5, goal: 55 },
    });
    expect(next.weekly_runs).toBe(2);
  });
  it("does not change the original", () => {
    withGoals(overview, { runs: 6, lifts: 2, distance_km: 55 });
    expect(overview.goals["runs"]?.goal).toBe(4);
  });
});

import { describe, expect, it } from "vitest";
import type { WeekRuns } from "../api/types";
import { METRICS, average } from "./runMetrics";

const week: WeekRuns = {
  week_start: "2026-12-21",
  runs: 2,
  distance_m: 12400,
  duration_s: 4260,
  longest_m: 8000,
  pace_s_per_km: 343.5,
  avg_heart_rate: null,
};

describe("METRICS", () => {
  it("reads distance in km, pace per km, and time in seconds", () => {
    expect(METRICS.distance.value(week)).toBeCloseTo(12.4);
    expect(METRICS.pace.value(week)).toBe(343.5);
    expect(METRICS.time.value(week)).toBe(4260);
  });
  it("writes each as a person would say it", () => {
    expect(METRICS.distance.text(12.4)).toBe("12.4 km");
    expect(METRICS.pace.text(343.5)).toBe("5:44 /km");
    expect(METRICS.time.text(4260)).toBe("1h 11m");
  });
  it("shows a dash, not NaN, for a week with no pace", () => {
    expect(METRICS.pace.text(null)).toBe("– /km");
    expect(METRICS.distance.text(null)).toBe("–");
  });
});

describe("average", () => {
  it("skips weeks without a value", () => expect(average([300, null, 360])).toBe(330));
  it("is null when there is nothing to average", () => expect(average([null, null])).toBeNull());
});

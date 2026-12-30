import { describe, expect, it } from "vitest";
import { accentFor, addDays, weeklyE1rm } from "./lifts";

const session = (date: string, e1: number) => ({
  date, sets: 3, total_reps: 24, top_weight_lb: 100, best_e1rm_lb: e1, volume_lb: 2400,
});

describe("addDays", () => {
  it("crosses month and year ends", () => {
    expect(addDays("2026-12-28", 7)).toBe("2027-01-04");
    expect(addDays("2026-02-25", 7)).toBe("2026-03-04");
  });
});

describe("weeklyE1rm", () => {
  const weekly = [
    { week_start: "2026-12-14", sessions: 2, volume_lb: 0 },
    { week_start: "2026-12-21", sessions: 0, volume_lb: 0 },
    { week_start: "2026-12-28", sessions: 1, volume_lb: 0 },
  ];
  it("takes the best session of each week and leaves empty weeks as gaps", () => {
    const sessions = [session("2026-12-15", 200), session("2026-12-20", 210), session("2026-12-28", 215)];
    expect(weeklyE1rm({ weekly, sessions })).toEqual([210, null, 215]);
  });
  it("counts a session on the last day of a week in that week, not the next", () => {
    expect(weeklyE1rm({ weekly, sessions: [session("2026-12-20", 190)] })[0]).toBe(190);
  });
});

describe("accentFor", () => {
  it("wraps around", () => expect(accentFor(5)).toBe(accentFor(0)));
});

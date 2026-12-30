import type { Lift } from "../api/types";

/** "2026-12-28" + 7 days, as a date string. Pure calendar arithmetic, so no time zone
 *  can shift it. */
export function addDays(iso: string, days: number): string {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(Date.UTC(y ?? 0, (m ?? 1) - 1, (d ?? 1) + days)).toISOString().slice(0, 10);
}

/** Best estimated 1RM in each week of `lift.weekly`, null for a week without a session,
 *  so the chart leaves a gap instead of inventing a number. */
export function weeklyE1rm(lift: Pick<Lift, "weekly" | "sessions">): (number | null)[] {
  return lift.weekly.map((week) => {
    const end = addDays(week.week_start, 7);
    const best = lift.sessions
      .filter((s) => s.date >= week.week_start && s.date < end)
      .map((s) => s.best_e1rm_lb);
    return best.length ? Math.max(...best) : null;
  });
}

/** A distinct accent per exercise card, in a fixed order so a card keeps its colour. */
export const ACCENTS = ["#78bfb1", "#b1b96f", "#cf937a", "#7fa8e0", "#e9b79c"] as const;
export const accentFor = (index: number): string => ACCENTS[index % ACCENTS.length] ?? ACCENTS[0];

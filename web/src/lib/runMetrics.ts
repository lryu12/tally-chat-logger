import type { WeekRuns } from "../api/types";
import { COLORS } from "./charts";
import { formatClock, formatDuration, formatPace } from "./format";

export type MetricKey = "distance" | "pace" | "time";

export interface Metric {
  label: string;
  color: string;
  kind: "bar" | "line";
  /** Lower is better, so the axis runs the other way. */
  invert: boolean;
  value: (week: WeekRuns) => number | null;
  /** Full text for a tooltip or the headline number: "12.4 km". */
  text: (value: number | null) => string;
  /** The same, split so the unit can be styled apart. */
  parts: (value: number | null) => { number: string; unit: string };
  axis: (value: number) => string;
}

export const METRICS: Record<MetricKey, Metric> = {
  distance: {
    label: "Weekly distance",
    color: COLORS.teal,
    kind: "bar",
    invert: false,
    value: (w) => w.distance_m / 1000,
    text: (v) => (v == null ? "–" : `${v.toFixed(1)} km`),
    parts: (v) => ({ number: v == null ? "–" : v.toFixed(1), unit: "km this week" }),
    axis: (v) => String(v),
  },
  pace: {
    label: "Average pace",
    color: COLORS.blue,
    kind: "line",
    invert: true,
    value: (w) => w.pace_s_per_km,
    text: (v) => `${formatPace(v)} /km`,
    parts: (v) => ({ number: formatPace(v), unit: "/km this week" }),
    axis: (v) => formatClock(v),
  },
  time: {
    label: "Time on feet",
    color: COLORS.peach,
    kind: "bar",
    invert: false,
    value: (w) => w.duration_s,
    text: (v) => (v == null ? "–" : formatDuration(v)),
    parts: (v) => ({ number: v == null ? "–" : formatDuration(v), unit: "this week" }),
    axis: (v) => `${Math.round(v / 3600)}h`,
  },
};

/** Mean of the weeks that have a value; null when none do. Weeks without runs have no
 *  pace, and counting them as zero would drag the line. */
export function average(values: (number | null)[]): number | null {
  const real = values.filter((v): v is number => v != null);
  return real.length ? real.reduce((a, b) => a + b, 0) / real.length : null;
}

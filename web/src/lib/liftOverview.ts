import type { LiftGain } from "../api/types";

export const WINDOWS = [
  { value: "4", text: "4W", label: "4 weeks" },
  { value: "12", text: "12W", label: "12 weeks" },
  { value: "26", text: "6M", label: "26 weeks" },
  { value: "52", text: "1Y", label: "52 weeks" },
] as const;

export type WindowValue = (typeof WINDOWS)[number]["value"];

export const windowLabel = (value: WindowValue): string =>
  WINDOWS.find((w) => w.value === value)?.label ?? `${value} weeks`;

/** The chart shows at least 12 weeks, as the server does, so a short window keeps a shape. */
export const chartWeeks = (weeks: number): number => Math.max(weeks, 12);

/** "4,210 lb" for a weight total; thousands separated, no decimals. */
export const formatLb = (value: number): string => `${Math.round(value).toLocaleString("en-US")} lb`;

/** Bar widths for the improvement ranking: each as a share of the largest change
 *  (up or down), so the biggest bar fills the row and a tiny change still shows. */
export function barWidths(gains: Pick<LiftGain, "percent">[]): number[] {
  const biggest = Math.max(0, ...gains.map((g) => Math.abs(g.percent)));
  if (biggest === 0) return gains.map(() => 0);
  return gains.map((g) => Math.max(4, (Math.abs(g.percent) / biggest) * 100));
}

import type { Overview } from "../api/types";
import { COLORS, progress, ringOption } from "../lib/charts";
import { Chart } from "./Chart";

const ROWS = [
  { key: "runs", label: "Runs", color: COLORS.teal, radius: "96%", unit: "" },
  { key: "lifts", label: "Lifts", color: COLORS.peach, radius: "80%", unit: "" },
  { key: "distance_km", label: "Distance", color: COLORS.blue, radius: "64%", unit: " km" },
] as const;

/** Three rings for the week's goals; the centre is the mean progress. The legend
 *  underneath carries the same numbers as text. */
export function WeeklyRing({ goals }: { goals: Overview["goals"] }) {
  const rows = ROWS.map((r) => {
    const g = goals[r.key] ?? { done: 0, goal: 0 };
    return { ...r, ...g, percent: progress(g.done, g.goal) };
  });
  const overall = Math.round(rows.reduce((sum, r) => sum + r.percent, 0) / rows.length);

  return (
    <section aria-label="Weekly goals" className="mt-8">
      <div className="relative mx-auto aspect-square w-full max-w-[400px]">
        <Chart className="absolute inset-0" option={ringOption(rows)} />
        <div className="pointer-events-none absolute inset-0 grid place-content-center text-center">
          <div className="text-[clamp(54px,5vw,78px)] font-extralight leading-none tracking-tighter">
            {overall}
            <small className="ml-1 text-xl font-normal tracking-normal text-muted">%</small>
          </div>
          <div className="mx-auto mt-2 max-w-[8.5rem] text-xs sm:text-[13px] font-normal text-muted sm:max-w-none">of this week's goals</div>
        </div>
      </div>
      <ul className="mx-auto mt-5 grid max-w-[360px] gap-2.5">
        {rows.map((r) => (
          <li
            key={r.key}
            className="flex items-center justify-between rounded-[18px] border border-line bg-white/[0.04] px-[18px] py-3 text-[13px] font-normal text-muted"
          >
            <span className="flex items-center">
              <i className="mr-2.5 inline-block size-[9px] rounded-full" style={{ background: r.color }} />
              {r.label}
            </span>
            <b className="text-lg font-light tracking-tight text-ink">
              {Math.round(r.done)}
              <small className="ml-[3px] text-xs font-normal text-muted">
                / {r.goal}
                {r.unit}
              </small>
            </b>
          </li>
        ))}
      </ul>
    </section>
  );
}

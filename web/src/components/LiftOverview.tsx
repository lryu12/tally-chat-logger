import { useMemo } from "react";
import { useLiftStats } from "../api/hooks";
import { COLORS, weeklyOption } from "../lib/charts";
import { formatSignedPercent, formatShortDate } from "../lib/format";
import { barWidths, formatLb, windowLabel, type WindowValue } from "../lib/liftOverview";
import { Chart } from "./Chart";
import { StatCard } from "./StatCard";

const name = (exercise: string) => exercise.replace(/_/g, " ");

/** The numbers across every lift, before the per-exercise cards: the biggest gain, the
 *  change in weekly volume, weekly volume over time, and every lift ranked by change. */
export function LiftOverview({ window: range }: { window: WindowValue }) {
  const weeks = Number(range);
  const stats = useLiftStats(weeks);
  const data = stats.data;

  const option = useMemo(
    () =>
      data
        ? weeklyOption({
            labels: data.weekly_volume.map((w) => formatShortDate(w.week_start)),
            values: data.weekly_volume.map((w) => w.volume_lb),
            color: COLORS.olive,
            kind: "bar",
            invert: false,
            average: data.weekly_volume.length
              ? data.weekly_volume.reduce((sum, w) => sum + w.volume_lb, 0) / data.weekly_volume.length
              : null,
            axis: (v) => (v >= 1000 ? `${v / 1000}k` : String(v)),
            tooltip: (v) => (v == null ? "–" : formatLb(v)),
          })
        : null,
    [data],
  );

  if (stats.isPending) {
    return <p className="mt-8 text-muted" role="status">Loading the overall numbers…</p>;
  }
  if (stats.isError || !data || !option) {
    return <p className="mt-8 text-terra" role="alert">Could not load the overall numbers.</p>;
  }

  const period = windowLabel(range);
  const best = data.biggest_improvement;
  const volume = data.volume;
  const widths = barWidths(data.improvements);

  return (
    <section aria-label="Overall" className="mt-8">
      <div className="grid gap-[18px] sm:grid-cols-2 xl:grid-cols-3">
        <StatCard
          title="Biggest improvement"
          sub={
            best
              ? `${name(best.exercise)} · ${Math.round(best.previous_lb)} → ${Math.round(best.current_lb)} lb est. 1RM`
              : `No lift has improved in the last ${period}`
          }
          value={best ? formatSignedPercent(best.percent).replace("%", "") : "–"}
          unit={best ? "%" : undefined}
        />
        <StatCard
          title="Average volume change"
          sub={
            volume
              ? `${formatLb(volume.previous)} → ${formatLb(volume.current)} a week`
              : `Needs lifting in both of the last two ${period} periods`
          }
          value={volume ? formatSignedPercent(volume.percent).replace("%", "") : "–"}
          unit={volume ? "%" : undefined}
        />
        <StatCard
          title="Average strength change"
          sub={
            data.improvements.length
              ? `Across ${data.improvements.length} ${data.improvements.length === 1 ? "lift" : "lifts"} · ${data.workouts} ${data.workouts === 1 ? "workout" : "workouts"}`
              : "Needs a lift in both periods to compare"
          }
          value={
            data.average_improvement_percent == null
              ? "–"
              : formatSignedPercent(data.average_improvement_percent).replace("%", "")
          }
          unit={data.average_improvement_percent == null ? undefined : "%"}
        />
      </div>

      <div className="mt-[18px] grid gap-[18px] lg:grid-cols-[1.75fr_1fr]">
        <section aria-label="Weekly volume" className="glass p-[22px] pb-3.5">
          <div className="text-[13px] font-normal text-muted">Weekly volume · all lifts</div>
          <div className="mt-1 text-[13px] text-faint">Weight × reps, summed over every exercise</div>
          <Chart className="mt-2 h-[280px] w-full" option={option} />
        </section>

        <section aria-label="Improvement by lift" className="glass p-[22px]">
          <h3 className="text-lg font-normal">Improvement by lift</h3>
          <p className="mt-1 text-[13px] text-muted">Best estimated 1RM, last {period} vs the {period} before</p>
          {data.improvements.length === 0 ? (
            <p className="mt-4 text-sm text-muted">Nothing to compare yet.</p>
          ) : (
            <ol className="mt-4 grid gap-3.5">
              {data.improvements.map((g, i) => (
                <li key={g.exercise}>
                  <div className="flex items-baseline justify-between gap-3 text-sm">
                    <span className="capitalize">{name(g.exercise)}</span>
                    <span className={g.percent < 0 ? "text-terra" : "text-teal"}>{formatSignedPercent(g.percent)}</span>
                  </div>
                  <div className="mt-1.5 h-[5px] overflow-hidden rounded-full bg-white/[0.07]" aria-hidden="true">
                    <i
                      className={`block h-full rounded-full ${g.percent < 0 ? "bg-terra" : "bg-gradient-to-r from-teal to-blue"}`}
                      style={{ width: `${widths[i]}%` }}
                    />
                  </div>
                </li>
              ))}
            </ol>
          )}
        </section>
      </div>
    </section>
  );
}

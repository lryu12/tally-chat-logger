import { useMemo } from "react";
import { useOverview, useRuns } from "../api/hooks";
import type { Me, Overview } from "../api/types";
import { COLORS } from "../lib/charts";
import { formatClock, formatKm, formatPace, formatPercent, formatShortDate, greeting } from "../lib/format";
import { StatCard } from "./StatCard";
import { WeekStrip } from "./WeekStrip";
import { WeeklyRing } from "./WeeklyRing";

function headline(o: Overview): string {
  const gain = o.pace_improvement?.percent;
  if (gain == null) return "Log a few runs and your trends will show up here.";
  return gain >= 0
    ? `Your pace is ${formatPercent(gain, 0)} faster than the four weeks before.`
    : `Your pace is ${formatPercent(gain, 0)} slower than the four weeks before.`;
}

function Title({ me }: { me: Me }) {
  return (
    <>
      <h1 className="text-5xl font-extralight tracking-tighter sm:text-6xl">Dashboard</h1>
      <p className="mt-3 text-muted">{greeting(new Date(), me.timezone)}, Louis.</p>
    </>
  );
}

export function Dashboard({ me }: { me: Me }) {
  const overview = useOverview();
  // The trend lines are extra: if the run history fails, the cards still show.
  const runs = useRuns();
  const weeks = runs.data?.weeks;
  const trend = useMemo(
    () => ({
      km: weeks?.map((w) => w.distance_m / 1000),
      pace: weeks?.map((w) => w.pace_s_per_km),
      hr: weeks?.map((w) => w.avg_heart_rate),
    }),
    [weeks],
  );

  if (overview.isPending) {
    return (
      <>
        <Title me={me} />
        <p className="mt-10 text-muted" role="status">Loading your week…</p>
      </>
    );
  }
  if (overview.isError) {
    return (
      <>
        <Title me={me} />
        <p className="mt-10 text-terra" role="alert">Could not load your week.</p>
      </>
    );
  }

  const o = overview.data;
  const pb = o.pr_5k;
  return (
    <>
      <div className="grid grid-cols-[minmax(0,1fr)] gap-8 lg:grid-cols-[minmax(300px,0.85fr)_minmax(0,1.75fr)] lg:gap-[34px]">
        <div>
          <Title me={me} />
          <p className="mt-3 max-w-[360px] leading-relaxed text-muted">{headline(o)}</p>
          <WeeklyRing goals={o.goals} />
        </div>
        <div className="lg:pt-24">
          <WeekStrip days={o.days} today={o.today} />
          <section aria-label="This week" className="mt-6 grid grid-cols-[minmax(0,1fr)] gap-4 sm:grid-cols-2 xl:grid-cols-3">
            <StatCard
              title="Weekly distance"
              sub={`Mon to Sun · ${o.weekly_runs} ${o.weekly_runs === 1 ? "run" : "runs"}`}
              value={formatKm(o.weekly_distance_m)}
              unit="km"
              spark={trend.km && { data: trend.km, color: COLORS.teal }}
            />
            <StatCard
              title="Average pace"
              sub="Last 4 weeks"
              value={formatPace(o.avg_pace_s_per_km)}
              unit="/km"
              spark={trend.pace && { data: trend.pace, color: COLORS.blue, invert: true }}
            />
            <StatCard
              title="5k personal best"
              sub={pb ? `Set ${formatShortDate(pb.run_date)}` : "No 5k logged yet"}
              value={pb ? formatClock(pb.equivalent_time_s) : "–"}
            />
            <StatCard
              title="Average heart rate"
              sub="Last 4 weeks"
              value={o.avg_heart_rate == null ? "–" : String(Math.round(o.avg_heart_rate))}
              unit="bpm"
              spark={trend.hr && { data: trend.hr, color: COLORS.terra }}
            />
            <StatCard
              title="Lifting volume"
              sub={`This week · ${o.weekly_lift_workouts} ${o.weekly_lift_workouts === 1 ? "session" : "sessions"}`}
              value={(o.weekly_lift_volume_lb / 1000).toFixed(1)}
              unit="k lb"
            />
          </section>
        </div>
      </div>
    </>
  );

}

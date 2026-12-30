import { useMemo, useState } from "react";
import { useRuns } from "../api/hooks";
import type { Improvement, Runs } from "../api/types";
import { weeklyOption } from "../lib/charts";
import { formatClock, formatPace, formatPercent, formatShortDate } from "../lib/format";
import { METRICS, average, type MetricKey } from "../lib/runMetrics";
import { Chart } from "./Chart";
import { Segmented } from "./Segmented";

const RANGES = [
  { value: "4", text: "4W" },
  { value: "12", text: "12W" },
  { value: "26", text: "6M" },
] as const;

const METRIC_OPTIONS = [
  { value: "distance", text: "Distance" },
  { value: "pace", text: "Pace" },
  { value: "time", text: "Time" },
] as const;

function Records({ prs }: { prs: Runs["prs"] }) {
  return (
    <section aria-label="Personal records" className="glass p-[22px]">
      <h3 className="text-lg font-normal">Personal records</h3>
      {prs.length === 0 ? (
        <p className="mt-3 text-sm text-muted">Log a run of a mile or more to set your first record.</p>
      ) : (
        <table className="mt-3 w-full border-collapse">
          <tbody>
            {prs.map((pr) => (
              <tr key={pr.distance} className="border-b border-line last:border-0">
                <th scope="row" className="py-[11px] text-left text-sm font-normal text-muted">{pr.distance}</th>
                <td className="py-[11px] text-right text-[22px] font-extralight tracking-tight">{formatClock(pr.equivalent_time_s)}</td>
                <td className="py-[11px] pl-3.5 text-right text-xs text-faint">{formatShortDate(pr.run_date)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

function Change({ label, change, better, worse, from, to }: {
  label: string;
  change: Improvement | null;
  better: string;
  worse: string;
  from: (n: number) => string;
  to: (n: number) => string;
}) {
  return (
    <>
      <div className="text-[13px] font-normal text-muted">{label}</div>
      <div className="text-right text-[26px] font-extralight tracking-tight">
        {change ? formatPercent(change.percent) : "–"}
        <span className="ml-1.5 text-sm font-normal text-muted">{change ? (change.percent >= 0 ? better : worse) : ""}</span>
      </div>
      <div className="col-span-2 mb-3 h-[5px] overflow-hidden rounded-full bg-white/[0.07]" aria-hidden="true">
        <i
          className="block h-full rounded-full bg-gradient-to-r from-teal to-blue"
          style={{ width: `${change ? Math.min(100, Math.abs(change.percent) * 6) : 0}%` }}
        />
      </div>
      {change ? (
        <div className="col-span-2 -mt-1.5 mb-1 text-[11.5px] text-faint">
          {from(change.previous)} → {to(change.current)}
        </div>
      ) : null}
    </>
  );
}

function Improvements({ runs }: { runs: Runs }) {
  return (
    <section aria-label="Improvement" className="glass p-[22px]">
      <h3 className="text-lg font-normal">Last 4 weeks vs the 4 before</h3>
      <div className="mt-3.5 grid grid-cols-[1fr_auto] items-center gap-x-3">
        <Change
          label="Pace"
          change={runs.pace_improvement}
          better="faster"
          worse="slower"
          from={(n) => `${formatPace(n)} per km`}
          to={(n) => `${formatPace(n)} per km`}
        />
        <Change
          label="Distance"
          change={runs.distance_change}
          better="more"
          worse="less"
          from={(n) => `${(n / 1000).toFixed(0)} km`}
          to={(n) => `${(n / 1000).toFixed(0)} km`}
        />
      </div>
    </section>
  );
}

export function RunsPage() {
  const [range, setRange] = useState<(typeof RANGES)[number]["value"]>("12");
  const [metricKey, setMetricKey] = useState<MetricKey>("distance");
  const runs = useRuns(Number(range));
  const metric = METRICS[metricKey];

  const option = useMemo(() => {
    const weeks = runs.data?.weeks ?? [];
    const values = weeks.map(metric.value);
    return weeklyOption({
      labels: weeks.map((w) => formatShortDate(w.week_start)),
      values,
      color: metric.color,
      kind: metric.kind,
      invert: metric.invert,
      average: average(values),
      axis: metric.axis,
      tooltip: metric.text,
    });
  }, [runs.data, metric]);

  const latest = runs.data?.weeks.at(-1);
  const big = metric.parts(latest ? metric.value(latest) : null);
  const empty = runs.data != null && runs.data.weeks.every((w) => w.runs === 0);

  return (
    <>
      <h1 className="text-5xl font-extralight tracking-tighter sm:text-6xl">Runs</h1>
      <p className="mt-3 text-muted">Distance, pace and time per week, with records and improvement.</p>

      {runs.isPending ? (
        <p className="mt-10 text-muted" role="status">Loading your runs…</p>
      ) : runs.isError ? (
        <p className="mt-10 text-terra" role="alert">Could not load your runs.</p>
      ) : empty ? (
        <p className="mt-10 text-muted">No runs in this period yet. Send one to the bot and it will show up here.</p>
      ) : (
        <div className="mt-8 grid gap-[18px] lg:grid-cols-[1.75fr_1fr]">
          <section aria-label="Weekly chart" className="glass p-[22px] pb-3.5">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <div className="text-[13px] font-normal text-muted">{metric.label}</div>
                <div className="mt-1 text-[46px] font-extralight leading-none tracking-tighter">
                  {big.number}
                  <span className="ml-1.5 text-sm font-normal tracking-normal text-muted">{big.unit}</span>
                </div>
              </div>
              <div className="flex flex-wrap gap-2">
                <Segmented label="Metric" options={METRIC_OPTIONS} value={metricKey} onChange={setMetricKey} />
                <Segmented label="Range" options={RANGES} value={range} onChange={setRange} />
              </div>
            </div>
            <Chart className="mt-1.5 h-[392px] w-full" option={option} />
          </section>
          <div className="grid content-start gap-[18px]">
            <Records prs={runs.data.prs} />
            <Improvements runs={runs.data} />
          </div>
        </div>
      )}
    </>
  );
}

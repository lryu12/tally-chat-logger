import { useMemo, useState } from "react";
import { useLift, useLifts } from "../api/hooks";
import type { Lift, LiftSummary } from "../api/types";
import { liftOption } from "../lib/charts";
import { formatSignedPercent, formatShortDate } from "../lib/format";
import { accentFor, weeklyE1rm } from "../lib/lifts";
import { Chart } from "./Chart";
import { Segmented } from "./Segmented";

const RANGES = [
  { value: "12", text: "12W" },
  { value: "26", text: "6M" },
  { value: "52", text: "1Y" },
] as const;

function ExerciseCard({
  lift,
  color,
  selected,
  onSelect,
}: {
  lift: LiftSummary;
  color: string;
  selected: boolean;
  onSelect: () => void;
}) {
  return (
    <button
      type="button"
      aria-pressed={selected}
      onClick={onSelect}
      className={`relative flex min-h-[190px] cursor-pointer flex-col overflow-hidden rounded-[26px] border p-[18px] text-left transition hover:-translate-y-0.5 ${
        selected ? "border-white/40" : "border-line"
      }`}
      style={{ background: `linear-gradient(150deg, ${color}8c, rgba(30,40,55,0.5))` }}
    >
      <h3 className="text-lg font-normal capitalize tracking-tight">{lift.exercise}</h3>
      <div className="mt-0.5 text-[11.5px] text-white/65">
        {lift.sessions} {lift.sessions === 1 ? "session" : "sessions"} · last {formatShortDate(lift.last_session)}
      </div>
      <div className="mt-auto flex items-end justify-between gap-2 pt-6">
        <div className="text-[46px] font-extralight leading-none tracking-tighter">
          {Math.round(lift.latest_e1rm_lb)}
          <span className="ml-1.5 text-sm font-normal tracking-normal text-muted">lb</span>
        </div>
        {lift.improvement_percent != null ? (
          <span className="rounded-full bg-white/10 px-2.5 py-1 text-xs font-normal">
            {formatSignedPercent(lift.improvement_percent)}
          </span>
        ) : null}
      </div>
    </button>
  );
}

function Facts({ lift }: { lift: Lift }) {
  const { pr } = lift;
  const recent = lift.weekly.slice(-4).reduce((n, w) => n + w.sessions, 0);
  const rows: [string, string, string][] = [
    ["Best estimated 1RM", pr.best_e1rm_lb == null ? "–" : String(Math.round(pr.best_e1rm_lb)), "lb"],
    ["Heaviest set", String(Math.round(pr.heaviest.weight_lb)), `lb × ${pr.heaviest.reps}`],
    ["Improvement, 4 weeks", lift.improvement ? formatSignedPercent(lift.improvement.percent).replace("%", "") : "–", "%"],
    ["Sessions, last 4 weeks", String(recent), recent === 1 ? "session" : "sessions"],
  ];
  return (
    <section aria-label="Facts" className="glass grid content-start gap-1 p-[22px]">
      {rows.map(([label, value, unit]) => (
        <div key={label} className="flex items-baseline justify-between border-b border-line py-3.5 last:border-0">
          <span className="text-[13px] font-normal text-muted">{label}</span>
          <span className="text-right text-[26px] font-extralight tracking-tight">
            {value}
            <small className="ml-1 text-xs font-normal text-muted">{unit}</small>
          </span>
        </div>
      ))}
    </section>
  );
}

export function LiftsPage() {
  const lifts = useLifts();
  const [chosen, setChosen] = useState<string>();
  const [range, setRange] = useState<(typeof RANGES)[number]["value"]>("26");

  // Until something is picked, the most recently trained exercise (the API's first).
  const exercise = chosen ?? lifts.data?.[0]?.exercise;
  const index = Math.max(0, lifts.data?.findIndex((l) => l.exercise === exercise) ?? 0);
  const color = accentFor(index);
  const detail = useLift(exercise, Number(range));

  const option = useMemo(() => {
    const d = detail.data;
    if (!d) return null;
    return liftOption({
      labels: d.weekly.map((w) => formatShortDate(w.week_start)),
      e1rm: weeklyE1rm(d),
      volume: d.weekly.map((w) => w.volume_lb),
      color,
    });
  }, [detail.data, color]);

  // From the summary, so a short range that holds no session still shows where you are.
  const latest = lifts.data?.[index]?.latest_e1rm_lb;

  return (
    <>
      <h1 className="text-5xl font-extralight tracking-tighter sm:text-6xl">Lifts</h1>
      <p className="mt-3 text-muted">One card per exercise, with estimated 1RM and weekly volume.</p>

      {lifts.isPending ? (
        <p className="mt-10 text-muted" role="status">Loading your lifts…</p>
      ) : lifts.isError ? (
        <p className="mt-10 text-terra" role="alert">Could not load your lifts.</p>
      ) : lifts.data.length === 0 ? (
        <p className="mt-10 text-muted">No lifts yet. Send a workout to the bot and it will show up here.</p>
      ) : (
        <>
          <section aria-label="Exercises" className="mt-8 grid gap-[18px] sm:grid-cols-2 xl:grid-cols-4">
            {lifts.data.map((l, i) => (
              <ExerciseCard
                key={l.exercise}
                lift={l}
                color={accentFor(i)}
                selected={l.exercise === exercise}
                onSelect={() => setChosen(l.exercise)}
              />
            ))}
          </section>

          {detail.isError ? (
            <p className="mt-8 text-terra" role="alert">Could not load this exercise.</p>
          ) : (
            <div className="mt-[18px] grid gap-[18px] lg:grid-cols-[1.8fr_1fr]">
              <section aria-label="Estimated 1RM" className="glass p-[22px] pb-3">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="text-[13px] font-normal capitalize text-muted">{exercise} · estimated 1RM</div>
                    <div className="mt-1 text-[46px] font-extralight leading-none tracking-tighter">
                      {latest == null ? "–" : Math.round(latest)}
                      <span className="ml-1.5 text-sm font-normal tracking-normal text-muted">lb now</span>
                    </div>
                  </div>
                  <Segmented label="Range" options={RANGES} value={range} onChange={setRange} />
                </div>
                {option ? <Chart className="mt-1 h-[300px] w-full" option={option} /> : <div className="h-[300px]" role="status" aria-label="Loading" />}
              </section>
              {detail.data ? <Facts lift={detail.data} /> : null}
            </div>
          )}
        </>
      )}
    </>
  );
}

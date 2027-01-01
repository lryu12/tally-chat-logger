import { useState } from "react";
import { useSaveGoals } from "../api/hooks";
import type { Goals, Overview } from "../api/types";
import { COLORS, progress, ringOption } from "../lib/charts";
import { GOAL_LIMITS, GOAL_STEP, nudge, type GoalKey } from "../lib/goals";
import { Chart } from "./Chart";

const ROWS = [
  { key: "runs", label: "Runs", color: COLORS.teal, radius: "96%", unit: "" },
  { key: "lifts", label: "Lifts", color: COLORS.peach, radius: "80%", unit: "" },
  { key: "distance_km", label: "Distance", color: COLORS.blue, radius: "64%", unit: " km" },
] as const satisfies readonly { key: GoalKey; label: string; color: string; radius: string; unit: string }[];

const STEP_LABEL: Record<GoalKey, string> = { runs: "runs", lifts: "lift sessions", distance_km: "kilometres" };

function Stepper({
  goalKey,
  value,
  onChange,
}: {
  goalKey: GoalKey;
  value: number;
  onChange: (direction: 1 | -1) => void;
}) {
  const { min, max } = GOAL_LIMITS[goalKey];
  const button =
    "grid size-7 cursor-pointer place-items-center rounded-full border border-line bg-white/[0.06] text-base leading-none text-ink hover:bg-white/[0.12] disabled:cursor-default disabled:opacity-30";
  return (
    <span className="flex items-center gap-2">
      <button
        type="button"
        className={button}
        disabled={value <= min}
        aria-label={`Fewer ${STEP_LABEL[goalKey]} per week`}
        onClick={() => onChange(-1)}
      >
        −
      </button>
      <output aria-label={`Weekly ${STEP_LABEL[goalKey]} goal`} className="min-w-[2ch] text-center">
        {value}
      </output>
      <button
        type="button"
        className={button}
        disabled={value >= max}
        aria-label={`More ${STEP_LABEL[goalKey]} per week`}
        onClick={() => onChange(1)}
      >
        +
      </button>
    </span>
  );
}

/** Three rings for the week's goals; the centre is the mean progress. The legend
 *  underneath carries the same numbers as text. "Adjust goals" turns the legend into
 *  steppers and the ring previews each change before it is saved. */
export function WeeklyRing({ goals }: { goals: Overview["goals"] }) {
  const save = useSaveGoals();
  // null while not editing; otherwise the goals being tried out.
  const [draft, setDraft] = useState<Goals | null>(null);

  const saved: Goals = {
    runs: goals["runs"]?.goal ?? 0,
    lifts: goals["lifts"]?.goal ?? 0,
    distance_km: goals["distance_km"]?.goal ?? 0,
  };
  const shown = draft ?? saved;
  const rows = ROWS.map((r) => {
    const done = goals[r.key]?.done ?? 0;
    return { ...r, done, goal: shown[r.key], percent: progress(done, shown[r.key]) };
  });
  const overall = Math.round(rows.reduce((sum, r) => sum + r.percent, 0) / rows.length);

  function startEditing() {
    save.reset();
    setDraft(saved);
  }

  return (
    <section aria-label="Weekly goals" className="mt-8">
      <div className="relative mx-auto aspect-square w-full max-w-[400px]">
        <Chart className="absolute inset-0" option={ringOption(rows)} />
        <div className="pointer-events-none absolute inset-0 grid place-content-center text-center">
          <div className="text-[clamp(54px,5vw,78px)] font-extralight leading-none tracking-tighter">
            {overall}
            <small className="ml-1 text-xl font-normal tracking-normal text-muted">%</small>
          </div>
          <div className="mx-auto mt-2 max-w-[8.5rem] text-xs font-normal text-muted sm:max-w-none sm:text-[13px]">
            of this week's goals
          </div>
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
            {draft ? (
              <span className="flex items-center gap-2 text-ink">
                <b className="text-lg font-light tracking-tight">{Math.round(r.done)}</b>
                <span className="text-xs text-muted">/</span>
                <Stepper
                  goalKey={r.key}
                  value={r.goal}
                  onChange={(direction) => setDraft(nudge(draft, r.key, direction))}
                />
                {r.unit ? <span className="text-xs text-muted">{r.unit.trim()}</span> : null}
              </span>
            ) : (
              <b className="text-lg font-light tracking-tight text-ink">
                {Math.round(r.done)}
                <small className="ml-[3px] text-xs font-normal text-muted">
                  / {r.goal}
                  {r.unit}
                </small>
              </b>
            )}
          </li>
        ))}
      </ul>

      <div className="mx-auto mt-4 flex max-w-[360px] flex-wrap items-center justify-center gap-3">
        {draft ? (
          <>
            <button
              type="button"
              disabled={save.isPending}
              onClick={() => save.mutate(draft, { onSuccess: () => setDraft(null) })}
              className="cursor-pointer rounded-full bg-ink px-6 py-2.5 text-sm font-medium text-[#121826] disabled:cursor-default disabled:opacity-50"
            >
              {save.isPending ? "Saving…" : "Save goals"}
            </button>
            <button
              type="button"
              disabled={save.isPending}
              onClick={() => {
                save.reset();
                setDraft(null);
              }}
              className="cursor-pointer rounded-full border border-line px-5 py-2.5 text-sm text-muted hover:text-ink"
            >
              Cancel
            </button>
            {save.isError ? (
              <p role="alert" className="w-full text-center text-[13px] text-terra">
                Could not save. Try again.
              </p>
            ) : null}
            <p className="w-full text-center text-[11.5px] text-faint">
              Steps of {GOAL_STEP.runs} run, {GOAL_STEP.lifts} session, {GOAL_STEP.distance_km} km.
            </p>
          </>
        ) : (
          <button
            type="button"
            onClick={startEditing}
            className="cursor-pointer rounded-full border border-line bg-white/[0.04] px-5 py-2.5 text-sm text-muted hover:text-ink"
          >
            Adjust goals
          </button>
        )}
      </div>
    </section>
  );
}

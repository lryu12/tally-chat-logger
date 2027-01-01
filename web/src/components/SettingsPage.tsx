import { useState, type FormEvent } from "react";
import { useSaveGoals } from "../api/hooks";
import type { Me } from "../api/types";
import { GOAL_LIMITS, parseGoals, sameGoals, toDraft, type GoalKey } from "../lib/goals";

const FIELDS: { key: GoalKey; label: string; unit: string }[] = [
  { key: "runs", label: "Runs per week", unit: "runs" },
  { key: "lifts", label: "Lift sessions per week", unit: "sessions" },
  { key: "distance_km", label: "Running distance per week", unit: "km" },
];

export function SettingsPage({ me }: { me: Me }) {
  const save = useSaveGoals();
  const [draft, setDraft] = useState(() => toDraft(me.goals));
  const parsed = parseGoals(draft);
  // Compared with what was last saved, so the page does not depend on its parent
  // handing back the new goals before it can say "Saved".
  const baseline = save.data?.goals ?? me.goals;
  const dirty = !parsed.ok || !sameGoals(parsed.goals, baseline);
  // Show a field's problem once it has been touched, not on first load.
  const [touched, setTouched] = useState<Partial<Record<GoalKey, boolean>>>({});

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (parsed.ok) save.mutate(parsed.goals);
  }

  return (
    <>
      <h1 className="text-5xl font-extralight tracking-tighter sm:text-6xl">Settings</h1>
      <p className="mt-3 text-muted">Your weekly targets and where your weeks start and end.</p>

      <form onSubmit={onSubmit} aria-label="Weekly goals" className="glass mt-8 max-w-xl p-6 sm:p-8">
        <h2 className="text-xl font-normal tracking-tight">Weekly goals</h2>
        <p className="mt-1 text-[13px] text-muted">These set the rings on your dashboard.</p>

        <div className="mt-6 grid gap-5">
          {FIELDS.map(({ key, label, unit }) => {
            const error = !parsed.ok && touched[key] ? parsed.errors[key] : undefined;
            return (
              <div key={key}>
                <label htmlFor={`goal-${key}`} className="text-[13px] font-normal text-muted">
                  {label}
                </label>
                <div className="mt-1.5 flex items-center gap-3">
                  <input
                    id={`goal-${key}`}
                    inputMode="numeric"
                    autoComplete="off"
                    value={draft[key]}
                    aria-invalid={error ? true : undefined}
                    aria-describedby={error ? `goal-${key}-error` : undefined}
                    onChange={(e) => {
                      setDraft({ ...draft, [key]: e.target.value });
                      setTouched({ ...touched, [key]: true });
                      save.reset();
                    }}
                    className="w-28 rounded-2xl border border-line bg-white/[0.05] px-4 py-3 text-2xl font-extralight tracking-tight outline-none focus:border-white/40"
                  />
                  <span className="text-sm text-muted">
                    {unit} · {GOAL_LIMITS[key].min}–{GOAL_LIMITS[key].max}
                  </span>
                </div>
                {error ? (
                  <p id={`goal-${key}-error`} role="alert" className="mt-1.5 text-[13px] text-terra">
                    {error}
                  </p>
                ) : null}
              </div>
            );
          })}
        </div>

        <div className="mt-7 flex items-center gap-4">
          <button
            type="submit"
            disabled={!parsed.ok || !dirty || save.isPending}
            className="cursor-pointer rounded-full bg-ink px-7 py-3 text-sm font-medium text-[#121826] disabled:cursor-default disabled:opacity-40"
          >
            {save.isPending ? "Saving…" : "Save goals"}
          </button>
          {save.isSuccess && !dirty ? (
            <span role="status" className="text-sm text-teal">Saved</span>
          ) : null}
          {save.isError ? (
            <span role="alert" className="text-sm text-terra">Could not save. Try again.</span>
          ) : null}
        </div>
      </form>

      <section aria-label="Time zone" className="glass mt-4 max-w-xl p-6 sm:p-8">
        <h2 className="text-xl font-normal tracking-tight">Time zone</h2>
        <p className="mt-3 text-[28px] font-extralight tracking-tight">{me.timezone.replace(/_/g, " ")}</p>
        <p className="mt-1 text-[13px] text-muted">
          It follows this browser, so your weeks move with you when you travel.
        </p>
      </section>
    </>
  );
}

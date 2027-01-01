import type { Goals, Overview } from "../api/types";

/** The same limits the server and the database enforce. */
export const GOAL_LIMITS = {
  runs: { min: 1, max: 14 },
  lifts: { min: 1, max: 14 },
  distance_km: { min: 1, max: 500 },
} as const;

export type GoalKey = keyof Goals;
export type GoalDraft = Record<GoalKey, string>;

export const toDraft = (goals: Goals): GoalDraft => ({
  runs: String(goals.runs),
  lifts: String(goals.lifts),
  distance_km: String(goals.distance_km),
});

export type ParsedGoals = { ok: true; goals: Goals } | { ok: false; errors: Partial<Record<GoalKey, string>> };

/** Whole numbers within the limits, or a message per field that is not. */
export function parseGoals(draft: GoalDraft): ParsedGoals {
  const errors: Partial<Record<GoalKey, string>> = {};
  const values = {} as Goals;
  for (const key of Object.keys(GOAL_LIMITS) as GoalKey[]) {
    const { min, max } = GOAL_LIMITS[key];
    const text = draft[key].trim();
    const value = Number(text);
    if (!/^\d+$/.test(text) || value < min || value > max) {
      errors[key] = `Enter a whole number from ${min} to ${max}.`;
    } else {
      values[key] = value;
    }
  }
  return Object.keys(errors).length ? { ok: false, errors } : { ok: true, goals: values };
}

export const sameGoals = (a: Goals, b: Goals) =>
  a.runs === b.runs && a.lifts === b.lifts && a.distance_km === b.distance_km;

/** How far one tap of + or − moves each goal. */
export const GOAL_STEP: Record<GoalKey, number> = { runs: 1, lifts: 1, distance_km: 5 };

/** `goals` with one goal moved a step up or down, held inside the allowed range so a
 *  stepper can never produce a value the server would refuse. */
export function nudge(goals: Goals, key: GoalKey, direction: 1 | -1): Goals {
  const { min, max } = GOAL_LIMITS[key];
  const next = Math.min(max, Math.max(min, goals[key] + direction * GOAL_STEP[key]));
  return { ...goals, [key]: next };
}

/** The overview with its goals replaced, so the ring shows a saved change at once
 *  instead of the old goals until the refetch lands. Progress ("done") is untouched. */
export function withGoals(overview: Overview, goals: Goals): Overview {
  const goal = (key: GoalKey) => ({ done: overview.goals[key]?.done ?? 0, goal: goals[key] });
  return { ...overview, goals: { runs: goal("runs"), lifts: goal("lifts"), distance_km: goal("distance_km") } };
}

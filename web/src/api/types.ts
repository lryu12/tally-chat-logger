// Types come from the API itself: `npm run types` regenerates schema.d.ts from the
// FastAPI app, so a renamed or retyped field fails the build here and not in the browser.
import type { components } from "./schema";

type Schemas = components["schemas"];

export type Me = Schemas["MeOut"];
export type Goals = Schemas["GoalsOut"];
export type Overview = Schemas["OverviewOut"];
export type Runs = Schemas["RunsOut"];
export type WeekRuns = Schemas["WeekRunsOut"];
export type DistancePR = Schemas["DistancePROut"];
export type Improvement = Schemas["ImprovementOut"];
export type LiftSummary = Schemas["LiftSummaryOut"];
export type Lift = Schemas["LiftOut"];
export type LiftStats = Schemas["LiftStatsOut"];
export type LiftGain = Schemas["LiftGainOut"];

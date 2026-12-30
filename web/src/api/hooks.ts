import { useQuery } from "@tanstack/react-query";
import { AuthError, getJson } from "./client";
import type { Lift, LiftSummary, Me, Overview, Runs } from "./types";

// A missing login will not fix itself by asking again; anything else gets one retry.
const retry = (failures: number, error: Error) =>
  !(error instanceof AuthError) && failures < 1;

export function useMe() {
  return useQuery({
    queryKey: ["me"],
    queryFn: ({ signal }) => getJson<Me>("/api/me", signal),
    retry,
    staleTime: 5 * 60_000,
  });
}

export function useOverview() {
  return useQuery({
    queryKey: ["overview"],
    queryFn: ({ signal }) => getJson<Overview>("/api/overview", signal),
    retry,
    staleTime: 60_000,
  });
}

export function useRuns(weeks = 12) {
  return useQuery({
    queryKey: ["runs", weeks],
    queryFn: ({ signal }) => getJson<Runs>(`/api/runs?weeks=${weeks}`, signal),
    retry,
    staleTime: 60_000,
  });
}

export function useLifts() {
  return useQuery({
    queryKey: ["lifts"],
    queryFn: ({ signal }) => getJson<LiftSummary[]>("/api/lifts", signal),
    retry,
    staleTime: 60_000,
  });
}

/** One exercise's history. Waits until an exercise is chosen. */
export function useLift(exercise: string | undefined, weeks: number) {
  return useQuery({
    queryKey: ["lift", exercise, weeks],
    queryFn: ({ signal }) =>
      getJson<Lift>(`/api/lifts/${encodeURIComponent(exercise ?? "")}?weeks=${weeks}`, signal),
    enabled: exercise != null,
    retry,
    staleTime: 60_000,
  });
}

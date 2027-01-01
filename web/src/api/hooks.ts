import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AuthError, getJson, putJson } from "./client";
import type { Goals, Lift, LiftSummary, Me, Overview, Runs } from "./types";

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

/** Everything computed from the user's time zone or goals, so it is fetched again
 *  after either changes. The user's own record ("me") is replaced directly instead. */
export function refreshWeeklyData(client: ReturnType<typeof useQueryClient>) {
  return client.invalidateQueries({ predicate: (query) => query.queryKey[0] !== "me" });
}

export function useSaveGoals() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (goals: Goals) => putJson<Me>("/api/me/goals", goals),
    onSuccess: (me) => {
      client.setQueryData(["me"], me);
      void refreshWeeklyData(client);
    },
  });
}

import { useSyncExternalStore } from "react";

export type Route = "dashboard" | "runs";

/** The page named by the URL hash (#/runs). A hash needs nothing from the server, and
 *  anything unknown falls back to the dashboard. */
export function parseRoute(hash: string): Route {
  return hash.replace(/^#\/?/, "") === "runs" ? "runs" : "dashboard";
}

function subscribe(onChange: () => void) {
  window.addEventListener("hashchange", onChange);
  return () => window.removeEventListener("hashchange", onChange);
}

export function useRoute(): Route {
  return parseRoute(useSyncExternalStore(subscribe, () => window.location.hash));
}

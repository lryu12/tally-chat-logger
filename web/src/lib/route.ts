import { useSyncExternalStore } from "react";

export type Route = "dashboard" | "runs" | "lifts" | "settings";

/** The page named by the URL hash (#/runs). A hash needs nothing from the server, and
 *  anything unknown falls back to the dashboard. */
export function parseRoute(hash: string): Route {
  const name = hash.replace(/^#\/?/, "");
  return name === "runs" || name === "lifts" || name === "settings" ? name : "dashboard";
}

function subscribe(onChange: () => void) {
  window.addEventListener("hashchange", onChange);
  return () => window.removeEventListener("hashchange", onChange);
}

export function useRoute(): Route {
  return parseRoute(useSyncExternalStore(subscribe, () => window.location.hash));
}

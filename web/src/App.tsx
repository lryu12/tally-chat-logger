import { useMe } from "./api/hooks";
import { AuthError } from "./api/client";
import type { Me } from "./api/types";
import { Dashboard } from "./components/Dashboard";
import { ErrorState } from "./components/ErrorState";
import { LiftsPage } from "./components/LiftsPage";
import { SettingsPage } from "./components/SettingsPage";
import { RunsPage } from "./components/RunsPage";
import { Shell } from "./components/Shell";
import { SignedOut } from "./components/SignedOut";
import { useRoute } from "./lib/route";
import { useTimezoneSync } from "./lib/timezone";

/** Renders nothing: keeps the saved time zone equal to the browser's while the app is open. */
function TimezoneSync({ me }: { me: Me }) {
  useTimezoneSync(me);
  return null;
}

/** Decides what to show from who is asking: a login prompt, an error, or the app. */
export function App() {
  const me = useMe();
  const route = useRoute();

  if (me.isPending) {
    return (
      <div className="grid min-h-screen place-items-center text-muted" role="status">
        Loading…
      </div>
    );
  }
  if (me.isError) {
    return me.error instanceof AuthError ? (
      <SignedOut />
    ) : (
      <ErrorState onRetry={() => void me.refetch()} />
    );
  }
  return (
    <Shell route={route}>
      <TimezoneSync me={me.data} />
      {route === "runs" ? <RunsPage /> : route === "lifts" ? <LiftsPage /> : route === "settings" ? <SettingsPage me={me.data} /> : <Dashboard me={me.data} />}
    </Shell>
  );
}

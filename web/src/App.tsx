import { useMe } from "./api/hooks";
import { AuthError } from "./api/client";
import { Dashboard } from "./components/Dashboard";
import { ErrorState } from "./components/ErrorState";
import { LiftsPage } from "./components/LiftsPage";
import { RunsPage } from "./components/RunsPage";
import { Shell } from "./components/Shell";
import { SignedOut } from "./components/SignedOut";
import { useRoute } from "./lib/route";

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
      {route === "runs" ? <RunsPage /> : route === "lifts" ? <LiftsPage /> : <Dashboard me={me.data} />}
    </Shell>
  );
}

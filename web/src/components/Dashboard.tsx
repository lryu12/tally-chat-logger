import { useOverview } from "../api/hooks";
import type { Me } from "../api/types";
import { formatKm, formatPace, greeting } from "../lib/format";

function Stat({ label, value, unit }: { label: string; value: string; unit?: string }) {
  return (
    <article className="glass p-6">
      <div className="text-sm font-normal text-muted">{label}</div>
      <div className="mt-6 text-5xl font-extralight tracking-tight">
        {value}
        {unit ? <span className="ml-1.5 text-sm font-normal text-muted">{unit}</span> : null}
      </div>
    </article>
  );
}

/** A first live page: the week's numbers from the API. The ring, charts and the rest
 *  of the approved design are built on top of this. */
export function Dashboard({ me }: { me: Me }) {
  const overview = useOverview();

  return (
    <>
      <h1 className="text-5xl font-extralight tracking-tighter sm:text-6xl">Dashboard</h1>
      <p className="mt-3 text-muted">{greeting(new Date(), me.timezone)}, Louis.</p>

      {overview.isPending ? (
        <p className="mt-10 text-muted" role="status">
          Loading your week…
        </p>
      ) : overview.isError ? (
        <p className="mt-10 text-terra" role="alert">
          Could not load your week.
        </p>
      ) : (
        <section aria-label="This week" className="mt-10 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Stat
            label="Runs this week"
            value={String(overview.data.weekly_runs)}
            unit={`/ ${overview.data.goals["runs"]?.goal ?? 0}`}
          />
          <Stat label="Distance" value={formatKm(overview.data.weekly_distance_m)} unit="km" />
          <Stat
            label="Lift sessions"
            value={String(overview.data.weekly_lift_workouts)}
            unit={`/ ${overview.data.goals["lifts"]?.goal ?? 0}`}
          />
          <Stat label="Average pace" value={formatPace(overview.data.avg_pace_s_per_km)} unit="/km" />
        </section>
      )}
    </>
  );
}

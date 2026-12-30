import type { Overview } from "../api/types";
import { COLORS } from "../lib/charts";

/** Mon to Sun with a dot under each day for a run (teal) or a lift (peach). */
export function WeekStrip({ days, today }: { days: Overview["days"]; today: string }) {
  return (
    <section aria-label="This week by day">
      <ol className="flex justify-between gap-2 sm:justify-center">
        {days.map((d) => {
          const isToday = d.date === today;
          const did = [d.run && "run", d.lift && "lift"].filter(Boolean).join(" and ");
          return (
            <li
              key={d.date}
              aria-current={isToday ? "date" : undefined}
              className={`min-w-0 flex-1 rounded-[20px] px-2 py-2 text-center sm:max-w-[72px] ${
                isToday ? "border border-line bg-white/[0.07]" : "border border-transparent"
              }`}
            >
              <div className="flex h-2 justify-center gap-1" aria-hidden="true">
                {d.run && <i className="size-1.5 rounded-full" style={{ background: COLORS.teal }} />}
                {d.lift && <i className="size-1.5 rounded-full" style={{ background: COLORS.peach }} />}
              </div>
              <div className={`text-[26px] leading-tight ${isToday ? "font-light text-ink" : "font-extralight text-muted"}`}>
                {Number(d.date.slice(8))}
              </div>
              <div className={`mt-0.5 text-[11px] font-normal ${isToday ? "text-ink" : "text-faint"}`}>{d.weekday}</div>
              {did && <span className="sr-only">{did}</span>}
            </li>
          );
        })}
      </ol>
      <p className="mt-2 flex justify-end gap-4 text-[11px] text-muted" aria-hidden="true">
        <span><i className="mr-1.5 inline-block size-[7px] rounded-full" style={{ background: COLORS.teal }} />Run</span>
        <span><i className="mr-1.5 inline-block size-[7px] rounded-full" style={{ background: COLORS.peach }} />Lift</span>
      </p>
    </section>
  );
}

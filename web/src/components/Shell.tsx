import type { ReactNode } from "react";

const NAV = ["Dashboard", "Runs", "Lifts", "History"] as const;

export function Shell({ children }: { children: ReactNode }) {
  return (
    <div className="mx-auto max-w-[1480px] px-4 py-5 sm:px-7">
      <div className="rounded-shell border border-line bg-white/[0.03] p-5 shadow-[0_30px_80px_rgb(0_0_0/0.35)] sm:p-8">
        <header className="flex items-center justify-between gap-4">
          <div className="text-2xl font-normal tracking-tight">
            tally<span className="font-extralight text-muted">.ai</span>
          </div>
          <nav
            aria-label="Main"
            className="hidden gap-2 rounded-full border border-line bg-white/[0.04] p-1.5 lg:flex"
          >
            {NAV.map((name, i) => (
              <span
                key={name}
                aria-current={i === 0 ? "page" : undefined}
                className={
                  i === 0
                    ? "rounded-full bg-ink px-5 py-2.5 text-sm font-medium text-[#121826]"
                    : "rounded-full px-5 py-2.5 text-sm font-normal text-muted"
                }
              >
                {name}
              </span>
            ))}
          </nav>
          <div
            aria-hidden="true"
            className="grid h-11 w-11 place-items-center rounded-full bg-gradient-to-br from-blue to-peach font-semibold text-[#121826]"
          >
            L
          </div>
        </header>
        <main className="mt-8">{children}</main>
      </div>
    </div>
  );
}

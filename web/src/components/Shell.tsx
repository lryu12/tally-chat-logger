import type { ReactNode } from "react";
import type { Route } from "../lib/route";

// Pages that exist have a route; the rest are shown but not yet links.
const NAV: readonly { name: string; route?: Route }[] = [
  { name: "Dashboard", route: "dashboard" },
  { name: "Runs", route: "runs" },
  { name: "Lifts", route: "lifts" },
  { name: "History" },
];

const PILL = "whitespace-nowrap rounded-full px-3 py-2.5 text-[13px] sm:px-5 sm:text-sm";

export function Shell({ route, children }: { route: Route; children: ReactNode }) {
  return (
    <div className="mx-auto max-w-[1480px] px-4 py-5 sm:px-7">
      <div className="rounded-shell border border-line bg-white/[0.03] p-5 shadow-[0_30px_80px_rgb(0_0_0/0.35)] sm:p-8">
        <header className="flex flex-wrap items-center justify-between gap-4">
          {/* Same width as the avatar, so the nav stays centred without a logo. */}
          <div aria-hidden="true" className="hidden lg:block lg:w-11" />
          <nav
            aria-label="Main"
            className="order-last flex w-full justify-start gap-1 overflow-x-auto sm:justify-center rounded-full border border-line bg-white/[0.04] p-1.5 sm:gap-2 lg:order-none lg:w-auto"
          >
            {NAV.map(({ name, route: target }) =>
              target ? (
                <a
                  key={name}
                  href={target === "dashboard" ? "#/" : `#/${target}`}
                  aria-current={target === route ? "page" : undefined}
                  className={
                    target === route
                      ? `${PILL} bg-ink font-medium text-[#121826]`
                      : `${PILL} font-normal text-muted hover:text-ink`
                  }
                >
                  {name}
                </a>
              ) : (
                <span key={name} className={`${PILL} font-normal text-muted/50`}>
                  {name}
                </span>
              ),
            )}
          </nav>
          <a
            href="#/settings"
            aria-label="Settings"
            aria-current={route === "settings" ? "page" : undefined}
            className={`ml-auto grid h-11 w-11 place-items-center rounded-full bg-gradient-to-br from-blue to-peach font-semibold text-[#121826] lg:ml-0 ${
              route === "settings" ? "ring-2 ring-ink" : ""
            }`}
          >
            L
          </a>
        </header>
        <main className="mt-8">{children}</main>
      </div>
    </div>
  );
}

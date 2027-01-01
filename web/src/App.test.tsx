import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import type { Me, Overview, Runs } from "./api/types";

// jsdom has no canvas; the charts are decoration, so tests check the text around them.
vi.mock("./components/Chart", () => ({ Chart: () => null }));

// Where the browser says it is. Tests change it to simulate travelling.
const browser = vi.hoisted(() => ({ zone: "America/Vancouver" as string | null }));
vi.mock("./lib/browserZone", () => ({ browserTimeZone: () => browser.zone }));

const runs: Runs = { weeks: [], prs: [], pace_improvement: null, distance_change: null };

const me: Me = { id: 1, timezone: "America/Vancouver", goals: { runs: 4, lifts: 3, distance_km: 40 } };

const overview: Overview = {
  today: "2026-12-26",
  week_start: "2026-12-21",
  days: [
    { date: "2026-12-21", weekday: "Mon", run: true, lift: false },
    { date: "2026-12-22", weekday: "Tue", run: false, lift: true },
    { date: "2026-12-26", weekday: "Sat", run: true, lift: true },
  ],
  goals: {
    runs: { done: 2, goal: 4 },
    lifts: { done: 1, goal: 3 },
    distance_km: { done: 15, goal: 40 },
  },
  weekly_runs: 2,
  weekly_distance_m: 15000,
  weekly_lift_workouts: 1,
  weekly_lift_volume_lb: 1550,
  avg_pace_s_per_km: 320,
  avg_heart_rate: 155,
  pace_improvement: null,
  pr_5k: null,
};

const reply = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

/** Answer fetches by path; an unexpected path fails the test loudly. */
function stubApi(routes: Record<string, () => Response>) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const handler = routes[String(input)];
      if (!handler) throw new Error(`unexpected request to ${String(input)}`);
      return handler();
    }),
  );
}

function renderApp() {
  // No retry delay, so the retry-once behaviour does not slow the tests.
  const client = new QueryClient({ defaultOptions: { queries: { retryDelay: 0 } } });
  return render(
    <QueryClientProvider client={client}>
      <App />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
  browser.zone = "America/Vancouver";
});

describe("App", () => {
  it("tells a visitor without a login how to get one", async () => {
    stubApi({ "/api/me": () => reply({ detail: "Not logged in" }, 401) });

    renderApp();

    expect(await screen.findByText(/Send/)).toBeInTheDocument();
    expect(screen.getByText("/dashboard")).toBeInTheDocument();
  });

  it("does not ask for the week's data when nobody is logged in", async () => {
    stubApi({ "/api/me": () => reply({}, 401) }); // /api/overview would throw if requested

    renderApp();

    await screen.findByText("/dashboard");
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it("shows the week's numbers for a logged-in user", async () => {
    stubApi({ "/api/me": () => reply(me), "/api/overview": () => reply(overview), "/api/runs?weeks=12": () => reply(runs) });

    renderApp();

    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
    const week = await screen.findByRole("region", { name: "This week" });
    expect(week).toHaveTextContent("Weekly distanceMon to Sun · 2 runs15.0km");
    expect(week).toHaveTextContent("Average paceLast 4 weeks5:20/km");
    expect(week).toHaveTextContent("Average heart rateLast 4 weeks155bpm");
    expect(week).toHaveTextContent("Lifting volumeThis week · 1 session1.6k lb");
    expect(week).toHaveTextContent("5k personal bestNo 5k logged yet–");

    const goals = screen.getByRole("region", { name: "Weekly goals" });
    expect(goals).toHaveTextContent("Runs2/ 4");
    expect(goals).toHaveTextContent("Lifts1/ 3");
    expect(goals).toHaveTextContent("Distance15/ 40 km");
    expect(goals).toHaveTextContent("40%"); // mean of 50, 33.3 and 37.5
  });

  it("marks today and what was done each day", async () => {
    stubApi({ "/api/me": () => reply(me), "/api/overview": () => reply(overview), "/api/runs?weeks=12": () => reply(runs) });

    renderApp();

    const strip = await screen.findByRole("region", { name: "This week by day" });
    expect(strip).toHaveTextContent("21Monrun");
    expect(strip).toHaveTextContent("22Tuelift");
    expect(strip).toHaveTextContent("26Satrun and lift");
    expect(screen.getByText("Sat").closest("li")).toHaveAttribute("aria-current", "date");
  });

  it("greets in the user's own time zone", async () => {
    stubApi({ "/api/me": () => reply(me), "/api/overview": () => reply(overview), "/api/runs?weeks=12": () => reply(runs) });

    renderApp();

    expect(await screen.findByText(/^Good (morning|afternoon|evening), Louis\.$/)).toBeInTheDocument();
  });

  it("shows a dash, not NaN, when there is no pace yet", async () => {
    const empty: Overview = { ...overview, weekly_runs: 0, weekly_distance_m: 0, avg_pace_s_per_km: null };
    stubApi({ "/api/me": () => reply(me), "/api/overview": () => reply(empty), "/api/runs?weeks=12": () => reply(runs) });

    renderApp();

    const week = await screen.findByRole("region", { name: "This week" });
    expect(week).toHaveTextContent("Average paceLast 4 weeks–/km");
    expect(week).not.toHaveTextContent("NaN");
  });

  it("keeps the page up and says so when only the week's data fails", async () => {
    stubApi({ "/api/me": () => reply(me), "/api/overview": () => reply({}, 500), "/api/runs?weeks=12": () => reply(runs) });

    renderApp();

    expect(await screen.findByText("Could not load your week.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
  });

  it("offers a retry when the first load fails, and recovers", async () => {
    let attempts = 0;
    stubApi({
      "/api/me": () => (++attempts <= 2 ? reply({}, 500) : reply(me)), // first try and its one retry fail
      "/api/overview": () => reply(overview),
      "/api/runs?weeks=12": () => reply(runs),
    });

    renderApp();

    await userEvent.click(await screen.findByRole("button", { name: "Retry" }));

    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
  });

  it("shows a loading state first", () => {
    stubApi({ "/api/me": () => reply(me), "/api/overview": () => reply(overview), "/api/runs?weeks=12": () => reply(runs) });

    renderApp();

    expect(screen.getByRole("status")).toHaveTextContent("Loading");
  });

  it("tells the server when the browser is in another time zone, and reloads the week", async () => {
    browser.zone = "Asia/Seoul";
    let saved: unknown;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url === "/api/me/timezone") {
          saved = JSON.parse(String(init?.body));
          // Slower than the dashboard's own requests, as on a real network, so the
          // week was already fetched in the old zone by the time this lands.
          await new Promise((r) => setTimeout(r, 40));
          return reply({ ...me, timezone: "Asia/Seoul" });
        }
        if (url === "/api/me") return reply(me);
        if (url === "/api/overview") return reply(overview);
        if (url === "/api/runs?weeks=12") return reply(runs);
        throw new Error(`unexpected request to ${url}`);
      }),
    );

    renderApp();

    await screen.findByRole("heading", { name: "Dashboard" });
    await vi.waitFor(() => expect(saved).toEqual({ timezone: "Asia/Seoul" }));
    // The week's numbers depend on the zone, so they are asked for again.
    await vi.waitFor(() =>
      expect(vi.mocked(fetch).mock.calls.filter(([url]) => String(url) === "/api/overview").length).toBe(2),
    );
  });

  it("does not touch the server when the zone already matches", async () => {
    stubApi({ "/api/me": () => reply(me), "/api/overview": () => reply(overview), "/api/runs?weeks=12": () => reply(runs) });

    renderApp();

    await screen.findByRole("heading", { name: "Dashboard" });
    const paths = vi.mocked(fetch).mock.calls.map(([url]) => String(url));
    expect(paths).not.toContain("/api/me/timezone");
  });

  it("leaves things as they were, without retrying, if the server refuses the zone", async () => {
    browser.zone = "Etc/Unknown";
    let attempts = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url === "/api/me/timezone") {
          attempts++;
          return reply({ detail: "Unknown time zone" }, 422);
        }
        if (url === "/api/me") return reply(me);
        if (url === "/api/overview") return reply(overview);
        return reply(runs);
      }),
    );

    renderApp();

    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
    await vi.waitFor(() => expect(attempts).toBe(1));
    await new Promise((r) => setTimeout(r, 50));
    expect(attempts).toBe(1);
  });
});

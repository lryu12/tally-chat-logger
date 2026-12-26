import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import type { Me, Overview } from "./api/types";

const me: Me = { id: 1, timezone: "America/Vancouver" };

const overview: Overview = {
  today: "2026-12-26",
  week_start: "2026-12-21",
  days: [],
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

afterEach(() => vi.unstubAllGlobals());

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
    stubApi({ "/api/me": () => reply(me), "/api/overview": () => reply(overview) });

    renderApp();

    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
    const week = await screen.findByRole("region", { name: "This week" });
    expect(week).toHaveTextContent("Runs this week2/ 4");
    expect(week).toHaveTextContent("Distance15.0km");
    expect(week).toHaveTextContent("Lift sessions1/ 3");
    expect(week).toHaveTextContent("Average pace5:20/km");
  });

  it("greets in the user's own time zone", async () => {
    stubApi({ "/api/me": () => reply(me), "/api/overview": () => reply(overview) });

    renderApp();

    expect(await screen.findByText(/^Good (morning|afternoon|evening), Louis\.$/)).toBeInTheDocument();
  });

  it("shows a dash, not NaN, when there is no pace yet", async () => {
    const empty: Overview = { ...overview, weekly_runs: 0, weekly_distance_m: 0, avg_pace_s_per_km: null };
    stubApi({ "/api/me": () => reply(me), "/api/overview": () => reply(empty) });

    renderApp();

    const week = await screen.findByRole("region", { name: "This week" });
    expect(week).toHaveTextContent("Average pace–/km");
    expect(week).not.toHaveTextContent("NaN");
  });

  it("keeps the page up and says so when only the week's data fails", async () => {
    stubApi({ "/api/me": () => reply(me), "/api/overview": () => reply({}, 500) });

    renderApp();

    expect(await screen.findByText("Could not load your week.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
  });

  it("offers a retry when the first load fails, and recovers", async () => {
    let attempts = 0;
    stubApi({
      "/api/me": () => (++attempts <= 2 ? reply({}, 500) : reply(me)), // first try and its one retry fail
      "/api/overview": () => reply(overview),
    });

    renderApp();

    await userEvent.click(await screen.findByRole("button", { name: "Retry" }));

    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
  });

  it("shows a loading state first", () => {
    stubApi({ "/api/me": () => reply(me), "/api/overview": () => reply(overview) });

    renderApp();

    expect(screen.getByRole("status")).toHaveTextContent("Loading");
  });
});

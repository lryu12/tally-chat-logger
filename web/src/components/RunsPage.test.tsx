import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Runs } from "../api/types";
import { RunsPage } from "./RunsPage";

vi.mock("./Chart", () => ({ Chart: () => null }));

const week = (week_start: string, runs: number, km: number, pace: number | null) => ({
  week_start,
  runs,
  distance_m: km * 1000,
  duration_s: Math.round(km * (pace ?? 0)),
  longest_m: km * 1000,
  pace_s_per_km: pace,
  avg_heart_rate: null,
});

const data: Runs = {
  weeks: [week("2026-12-14", 3, 20, 330), week("2026-12-21", 2, 12.4, 345)],
  prs: [
    { distance: "5k", run_date: "2026-12-07", distance_m: 5000, duration_s: 1500, pace_s_per_km: 300, equivalent_time_s: 1500 },
  ],
  pace_improvement: { current: 330, previous: 350, percent: 5.7 },
  distance_change: { current: 60000, previous: 80000, percent: -25 },
};

function stub(body: Runs) {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } })));
}

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retryDelay: 0 } } });
  return render(<QueryClientProvider client={client}><RunsPage /></QueryClientProvider>);
}

afterEach(() => vi.unstubAllGlobals());

describe("RunsPage", () => {
  it("leads with this week's distance and switches metric", async () => {
    stub(data);
    renderPage();

    const chart = await screen.findByRole("region", { name: "Weekly chart" });
    expect(chart).toHaveTextContent("Weekly distance12.4km this week");

    await userEvent.click(screen.getByRole("button", { name: "Pace" }));
    expect(chart).toHaveTextContent("Average pace5:45/km this week");
    expect(screen.getByRole("button", { name: "Pace" })).toHaveAttribute("aria-pressed", "true");
  });

  it("asks the API for the chosen range", async () => {
    stub(data);
    renderPage();
    await screen.findByRole("region", { name: "Weekly chart" });

    await userEvent.click(screen.getByRole("button", { name: "6M" }));

    expect(fetch).toHaveBeenLastCalledWith("/api/runs?weeks=26", expect.anything());
  });

  it("lists records and says which way each change went", async () => {
    stub(data);
    renderPage();

    const records = await screen.findByRole("region", { name: "Personal records" });
    expect(within(records).getByText("5k")).toBeInTheDocument();
    expect(records).toHaveTextContent("25:00");
    expect(records).toHaveTextContent("Dec 7");

    const change = screen.getByRole("region", { name: "Improvement" });
    expect(change).toHaveTextContent("5.7%faster");
    expect(change).toHaveTextContent("25.0%less");
    expect(change).toHaveTextContent("80 km → 60 km");
  });

  it("explains an empty period instead of drawing an empty chart", async () => {
    stub({ ...data, weeks: [week("2026-12-21", 0, 0, null)], prs: [] });
    renderPage();

    expect(await screen.findByText(/No runs in this period yet/)).toBeInTheDocument();
  });
});

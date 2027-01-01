import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Lift, LiftStats, LiftSummary } from "../api/types";
import { LiftsPage } from "./LiftsPage";

vi.mock("./Chart", () => ({ Chart: () => null }));

// The API's order is the page's order: most often trained first.
const summaries: LiftSummary[] = [
  { exercise: "bench_press", sessions: 12, recent_sessions: 6, last_session: "2026-12-20", latest_e1rm_lb: 190, best_e1rm_lb: 195, improvement_percent: -1.5 },
  { exercise: "squat", sessions: 9, recent_sessions: 3, last_session: "2026-12-28", latest_e1rm_lb: 245.6, best_e1rm_lb: 250, improvement_percent: 4.2 },
];

const stats: LiftStats = {
  weeks: 12,
  workouts: 9,
  biggest_improvement: { exercise: "squat", percent: 12.5, current_lb: 262.5, previous_lb: 233.3 },
  average_improvement_percent: 5.3,
  volume: { current: 863, previous: 431, percent: 100 },
  weekly_volume: [{ week_start: "2026-12-21", sessions: 2, volume_lb: 2675 }],
  improvements: [
    { exercise: "squat", percent: 12.5, current_lb: 262.5, previous_lb: 233.3 },
    { exercise: "bench_press", percent: -1.5, current_lb: 190, previous_lb: 193 },
  ],
};

const detail = (exercise: string, heaviest: number): Lift => ({
  exercise,
  sessions: [{ date: "2026-12-28", sets: 3, total_reps: 15, top_weight_lb: heaviest, best_e1rm_lb: 245.6, volume_lb: 3000 }],
  weekly: [
    { week_start: "2026-12-14", sessions: 1, volume_lb: 2800 },
    { week_start: "2026-12-21", sessions: 0, volume_lb: 0 },
    { week_start: "2026-12-28", sessions: 1, volume_lb: 3000 },
  ],
  pr: {
    best_e1rm_lb: 250,
    best_e1rm_set: { date: "2026-12-14", weight_lb: 215, reps: 5 },
    heaviest: { date: "2026-12-28", weight_lb: heaviest, reps: 5 },
  },
  improvement: { current: 245, previous: 235, percent: 4.2 },
});

function stubApi(list: LiftSummary[] = summaries, overall: LiftStats = stats) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      let body: unknown;
      if (url.startsWith("/api/lift-stats")) body = overall;
      else if (url.startsWith("/api/lifts/squat")) body = detail("squat", 225);
      else if (url.startsWith("/api/lifts/bench_press")) body = detail("bench_press", 175);
      else if (url.startsWith("/api/lifts")) body = list;
      else throw new Error(`unexpected request to ${url}`);
      return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
    }),
  );
}

const paths = () => vi.mocked(fetch).mock.calls.map(([url]) => String(url));

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retryDelay: 0 } } });
  return render(<QueryClientProvider client={client}><LiftsPage /></QueryClientProvider>);
}

afterEach(() => vi.unstubAllGlobals());

describe("LiftsPage: overall", () => {
  it("leads with the biggest improvement and the volume change", async () => {
    stubApi();
    renderPage();

    const overall = await screen.findByRole("region", { name: "Overall" });
    expect(overall).toHaveTextContent("Biggest improvement");
    expect(overall).toHaveTextContent("squat · 233 → 263 lb est. 1RM");
    expect(overall).toHaveTextContent("+12.5");
    expect(overall).toHaveTextContent("Average volume change");
    expect(overall).toHaveTextContent("431 lb → 863 lb a week");
    expect(overall).toHaveTextContent("+100.0");
    expect(overall).toHaveTextContent("Average strength change");
    expect(overall).toHaveTextContent("Across 2 lifts · 9 workouts");
  });

  it("ranks every lift by change, and shows a drop as a drop", async () => {
    stubApi();
    renderPage();

    const ranking = await screen.findByRole("region", { name: "Improvement by lift" });
    const rows = within(ranking).getAllByRole("listitem");
    expect(rows[0]).toHaveTextContent("squat+12.5%");
    expect(rows[1]).toHaveTextContent("bench press−1.5%");
  });

  it("says so, rather than naming a winner, when no lift improved", async () => {
    stubApi(summaries, { ...stats, biggest_improvement: null, volume: null, average_improvement_percent: null, improvements: [] });
    renderPage();

    const overall = await screen.findByRole("region", { name: "Overall" });
    expect(overall).toHaveTextContent("No lift has improved in the last 12 weeks");
    expect(overall).toHaveTextContent("Needs lifting in both");
    expect(overall).not.toHaveTextContent("NaN");
    expect(screen.getByText("Nothing to compare yet.")).toBeInTheDocument();
  });

  it("asks for the period picked, everywhere at once", async () => {
    stubApi();
    renderPage();
    await screen.findByRole("region", { name: "Overall" });

    await userEvent.click(screen.getByRole("button", { name: "6M" }));

    await vi.waitFor(() => expect(paths()).toContain("/api/lift-stats?weeks=26"));
    expect(paths()).toContain("/api/lifts?weeks=26");
  });

  it("keeps the exercises when only the overall numbers fail", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.startsWith("/api/lift-stats")) return new Response("{}", { status: 500 });
        const body = url.startsWith("/api/lifts/") ? detail("bench_press", 175) : summaries;
        return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
      }),
    );
    renderPage();

    expect(await screen.findByText("Could not load the overall numbers.")).toBeInTheDocument();
    expect(await screen.findByRole("region", { name: "Exercises" })).toBeInTheDocument();
  });
});

describe("LiftsPage: by exercise", () => {
  it("lists exercises in the order the API gives, most often trained first", async () => {
    stubApi();
    renderPage();

    const cards = await screen.findByRole("region", { name: "Exercises" });
    const names = within(cards).getAllByRole("heading").map((h) => h.textContent);
    expect(names).toEqual(["bench press", "squat"]); // squat was more recent, bench more often
    expect(cards).toHaveTextContent("6 sessions in 12w");
    expect(cards).toHaveTextContent("3 sessions in 12w");
    expect(cards).toHaveTextContent("190lb−1.5%");
    expect(cards).toHaveTextContent("246lb+4.2%");
  });

  it("opens the most often trained exercise first", async () => {
    stubApi();
    renderPage();

    const facts = await screen.findByRole("region", { name: "Facts" });
    expect(facts).toHaveTextContent("Heaviest set175lb × 5");
    // The change and session count follow the chosen period, like the card above.
    expect(facts).toHaveTextContent("Improvement, last 12 weeks−1.5%");
    expect(facts).toHaveTextContent("Sessions, last 12 weeks6sessions");
    expect(paths()).toContain("/api/lifts/bench_press?weeks=12");
  });

  it("switches exercise when a card is tapped", async () => {
    stubApi();
    renderPage();
    await screen.findByRole("region", { name: "Facts" });

    await userEvent.click(screen.getByRole("button", { name: /squat/ }));

    expect(await screen.findByText("Heaviest set")).toBeInTheDocument();
    await vi.waitFor(() => expect(screen.getByRole("region", { name: "Facts" })).toHaveTextContent("225lb × 5"));
    expect(screen.getByRole("button", { name: /squat/ })).toHaveAttribute("aria-pressed", "true");
  });

  it("explains an empty history", async () => {
    stubApi([], { ...stats, biggest_improvement: null, volume: null, average_improvement_percent: null, improvements: [], weekly_volume: [], workouts: 0 });
    renderPage();

    expect(await screen.findByText(/No lifts yet/)).toBeInTheDocument();
  });
});

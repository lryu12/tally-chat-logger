import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Lift, LiftSummary } from "../api/types";
import { LiftsPage } from "./LiftsPage";

vi.mock("./Chart", () => ({ Chart: () => null }));

const summaries: LiftSummary[] = [
  { exercise: "squat", sessions: 9, last_session: "2026-12-28", latest_e1rm_lb: 245.6, best_e1rm_lb: 250, improvement_percent: 4.2 },
  { exercise: "bench press", sessions: 12, last_session: "2026-12-20", latest_e1rm_lb: 190, best_e1rm_lb: 195, improvement_percent: -1.5 },
];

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

function stubApi(list: LiftSummary[]) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      const body = url === "/api/lifts" ? list : url.startsWith("/api/lifts/squat") ? detail("squat", 225) : detail("bench press", 175);
      return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
    }),
  );
}

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retryDelay: 0 } } });
  return render(<QueryClientProvider client={client}><LiftsPage /></QueryClientProvider>);
}

afterEach(() => vi.unstubAllGlobals());

describe("LiftsPage", () => {
  it("shows a card per exercise and opens the most recently trained one", async () => {
    stubApi(summaries);
    renderPage();

    const cards = await screen.findByRole("region", { name: "Exercises" });
    expect(cards).toHaveTextContent("squat9 sessions · last Dec 28246lb+4.2%");
    expect(cards).toHaveTextContent("bench press12 sessions · last Dec 20190lb−1.5%");
    expect(await screen.findByRole("region", { name: "Facts" })).toHaveTextContent("Heaviest set225lb × 5");
    expect(fetch).toHaveBeenCalledWith("/api/lifts/squat?weeks=26", expect.anything());
  });

  it("switches exercise when a card is tapped, encoding the name", async () => {
    stubApi(summaries);
    renderPage();
    await screen.findByRole("region", { name: "Facts" });

    await userEvent.click(screen.getByRole("button", { name: /bench press/ }));

    expect(await screen.findByText("175", { exact: false })).toBeInTheDocument();
    expect(fetch).toHaveBeenCalledWith("/api/lifts/bench%20press?weeks=26", expect.anything());
    expect(screen.getByRole("button", { name: /bench press/ })).toHaveAttribute("aria-pressed", "true");
  });

  it("summarises the last four weeks", async () => {
    stubApi(summaries);
    renderPage();

    const facts = await screen.findByRole("region", { name: "Facts" });
    expect(facts).toHaveTextContent("Best estimated 1RM250lb");
    expect(facts).toHaveTextContent("Improvement, 4 weeks+4.2%");
    expect(facts).toHaveTextContent("Sessions, last 4 weeks2sessions");
  });

  it("explains an empty history", async () => {
    stubApi([]);
    renderPage();

    expect(await screen.findByText(/No lifts yet/)).toBeInTheDocument();
  });
});

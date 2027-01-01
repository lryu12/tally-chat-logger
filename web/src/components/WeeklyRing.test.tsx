import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Overview } from "../api/types";
import { WeeklyRing } from "./WeeklyRing";

const ringOption = vi.hoisted(() => ({ last: undefined as unknown }));
vi.mock("./Chart", () => ({
  Chart: ({ option }: { option: unknown }) => {
    ringOption.last = option;
    return null;
  },
}));

const goals: Overview["goals"] = {
  runs: { done: 2, goal: 4 },
  lifts: { done: 1, goal: 3 },
  distance_km: { done: 20, goal: 40 },
};

function stubSave(status = 200) {
  const puts: unknown[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
      const body = JSON.parse(String(init?.body));
      puts.push(body);
      return new Response(
        JSON.stringify(status === 200 ? { id: 1, timezone: "America/Vancouver", goals: body } : { detail: "no" }),
        { status, headers: { "Content-Type": "application/json" } },
      );
    }),
  );
  return puts;
}

function renderRing() {
  const client = new QueryClient({ defaultOptions: { queries: { retryDelay: 0 }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <WeeklyRing goals={goals} />
    </QueryClientProvider>,
  );
}

const ring = () => screen.getByRole("region", { name: "Weekly goals" });
const goalValue = (name: RegExp) => screen.getByRole("status", { name });

afterEach(() => vi.unstubAllGlobals());

describe("WeeklyRing", () => {
  it("shows progress against the saved goals, with no steppers until asked", () => {
    renderRing();

    expect(ring()).toHaveTextContent("Runs2/ 4");
    expect(ring()).toHaveTextContent("Distance20/ 40 km");
    expect(ring()).toHaveTextContent("44%"); // mean of 50, 33.3 and 50
    expect(screen.queryByRole("button", { name: /Fewer/ })).not.toBeInTheDocument();
  });

  it("turns the rows into steppers and previews a change in the ring before saving", async () => {
    renderRing();
    await userEvent.click(screen.getByRole("button", { name: "Adjust goals" }));

    await userEvent.click(screen.getByRole("button", { name: "Fewer runs per week" }));
    await userEvent.click(screen.getByRole("button", { name: "More kilometres per week" }));

    expect(goalValue(/runs/)).toHaveTextContent("3");
    expect(goalValue(/kilometres/)).toHaveTextContent("45");
    // The ring itself moved: runs are now 2 of 3.
    const series = (ringOption.last as { series: { data: { value: number }[] }[] }).series;
    expect(series[0]?.data[0]?.value).toBeCloseTo((2 / 3) * 100);
  });

  it("saves exactly the goals on screen, then goes back to showing them", async () => {
    const puts = stubSave();
    renderRing();
    await userEvent.click(screen.getByRole("button", { name: "Adjust goals" }));
    await userEvent.click(screen.getByRole("button", { name: "More lift sessions per week" }));
    await userEvent.click(screen.getByRole("button", { name: "Save goals" }));

    expect(puts).toEqual([{ runs: 4, lifts: 4, distance_km: 40 }]);
    expect(await screen.findByRole("button", { name: "Adjust goals" })).toBeInTheDocument();
  });

  it("discards the changes on cancel and sends nothing", async () => {
    const puts = stubSave();
    renderRing();
    await userEvent.click(screen.getByRole("button", { name: "Adjust goals" }));
    await userEvent.click(screen.getByRole("button", { name: "More runs per week" }));
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));

    expect(ring()).toHaveTextContent("Runs2/ 4");
    expect(puts).toEqual([]);
  });

  it("stops at the limits by disabling the button", async () => {
    renderRing();
    await userEvent.click(screen.getByRole("button", { name: "Adjust goals" }));

    for (let i = 0; i < 20; i++) {
      const more = screen.getByRole("button", { name: "More runs per week" });
      if (more.hasAttribute("disabled")) break;
      await userEvent.click(more);
    }

    expect(goalValue(/runs/)).toHaveTextContent("14");
    expect(screen.getByRole("button", { name: "More runs per week" })).toBeDisabled();
  });

  it("stays in edit mode and says so when the save fails", async () => {
    stubSave(500);
    renderRing();
    await userEvent.click(screen.getByRole("button", { name: "Adjust goals" }));
    await userEvent.click(screen.getByRole("button", { name: "More runs per week" }));
    await userEvent.click(screen.getByRole("button", { name: "Save goals" }));

    expect(await within(ring()).findByRole("alert")).toHaveTextContent("Could not save");
    expect(goalValue(/runs/)).toHaveTextContent("5"); // the edit is still there to retry
  });
});

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Me } from "../api/types";
import { SettingsPage } from "./SettingsPage";

const me: Me = { id: 1, timezone: "America/Los_Angeles", goals: { runs: 4, lifts: 3, distance_km: 40 } };

function stubPut(status = 200) {
  const puts: unknown[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
      puts.push(JSON.parse(String(init?.body)));
      const body = status === 200 ? { ...me, goals: puts.at(-1) } : { detail: "no" };
      return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
    }),
  );
  return puts;
}

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retryDelay: 0 }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <SettingsPage me={me} />
    </QueryClientProvider>,
  );
}

const field = (name: RegExp) => screen.getByLabelText(name);
const save = () => screen.getByRole("button", { name: /Save goals|Saving/ });

afterEach(() => vi.unstubAllGlobals());

describe("SettingsPage", () => {
  it("starts with the saved goals and nothing to save", () => {
    renderPage();

    expect(field(/Runs per week/)).toHaveValue("4");
    expect(field(/Lift sessions/)).toHaveValue("3");
    expect(field(/distance/i)).toHaveValue("40");
    expect(save()).toBeDisabled();
  });

  it("shows the time zone in words, not underscores", () => {
    renderPage();
    expect(screen.getByRole("region", { name: "Time zone" })).toHaveTextContent("America/Los Angeles");
  });

  it("sends the changed goals as numbers", async () => {
    const puts = stubPut();
    renderPage();

    await userEvent.clear(field(/Runs per week/));
    await userEvent.type(field(/Runs per week/), "5");
    await userEvent.click(save());

    expect(puts).toEqual([{ runs: 5, lifts: 3, distance_km: 40 }]);
    expect(await screen.findByRole("status")).toHaveTextContent("Saved");
  });

  it("says what is wrong with a value and will not send it", async () => {
    const puts = stubPut();
    renderPage();

    await userEvent.clear(field(/distance/i));
    await userEvent.type(field(/distance/i), "9999");

    expect(await screen.findByRole("alert")).toHaveTextContent("whole number from 1 to 500");
    expect(field(/distance/i)).toHaveAttribute("aria-invalid", "true");
    expect(save()).toBeDisabled();
    expect(puts).toEqual([]);
  });

  it("does not complain about an untouched field", () => {
    renderPage();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("reports a failed save without claiming success", async () => {
    stubPut(500);
    renderPage();

    await userEvent.clear(field(/Runs per week/));
    await userEvent.type(field(/Runs per week/), "6");
    await userEvent.click(save());

    expect(await screen.findByRole("alert")).toHaveTextContent("Could not save");
    expect(screen.queryByText("Saved")).not.toBeInTheDocument();
  });
});

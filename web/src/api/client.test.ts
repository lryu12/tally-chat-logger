import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, AuthError, getJson } from "./client";

const reply = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

afterEach(() => vi.unstubAllGlobals());

describe("getJson", () => {
  it("returns the parsed body on success", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => reply({ id: 1 })));

    await expect(getJson("/api/me")).resolves.toEqual({ id: 1 });
  });

  it("sends the login cookie and asks for JSON", async () => {
    const fetchMock = vi.fn(async () => reply({}));
    vi.stubGlobal("fetch", fetchMock);

    await getJson("/api/me");

    expect(fetchMock).toHaveBeenCalledWith(
      "/api/me",
      expect.objectContaining({
        credentials: "same-origin",
        headers: { Accept: "application/json" },
      }),
    );
  });

  it("raises AuthError for a 401, so the page can show how to log in", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => reply({ detail: "Not logged in" }, 401)));

    await expect(getJson("/api/me")).rejects.toBeInstanceOf(AuthError);
  });

  it.each([400, 404, 500, 503])("raises ApiError carrying the status for a %s", async (status) => {
    vi.stubGlobal("fetch", vi.fn(async () => reply({}, status)));

    const error = await getJson("/api/x").catch((e: unknown) => e);

    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(status);
  });

  it("does not mistake an ApiError for an AuthError", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => reply({}, 500)));

    const error = await getJson("/api/x").catch((e: unknown) => e);

    expect(error).not.toBeInstanceOf(AuthError);
  });
});

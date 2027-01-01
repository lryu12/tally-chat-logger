import { describe, expect, it } from "vitest";
import { parseRoute } from "./route";

describe("parseRoute", () => {
  it.each([
    ["", "dashboard"],
    ["#/", "dashboard"],
    ["#/runs", "runs"],
    ["#runs", "runs"],
    ["#/lifts", "lifts"],
    ["#/settings", "settings"],
    ["#/nope", "dashboard"],
  ])("%s -> %s", (hash, route) => expect(parseRoute(hash)).toBe(route));
});

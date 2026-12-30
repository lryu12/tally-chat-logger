import { describe, expect, it } from "vitest";
import { progress } from "./charts";

describe("progress", () => {
  it("is the share of the goal done", () => expect(progress(2, 4)).toBe(50));
  it("stops at 100 when the goal is beaten", () => expect(progress(6, 4)).toBe(100));
  it("is 0, not NaN or Infinity, for a goal of zero", () => expect(progress(3, 0)).toBe(0));
});

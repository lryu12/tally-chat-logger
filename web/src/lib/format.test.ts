import { describe, expect, it } from "vitest";
import {
  formatClock,
  formatDuration,
  formatKm,
  formatPace,
  formatPercent,
  formatShortDate,
  formatSignedPercent,
  greeting,
} from "./format";

describe("formatClock", () => {
  it.each([
    [0, "0:00"],
    [45, "0:45"],
    [332, "5:32"],
    [1660, "27:40"],
    [3599, "59:59"],
    [3600, "1:00:00"],
    [3930, "1:05:30"],
    [43201, "12:00:01"],
  ])("%s seconds is %s", (seconds, text) => {
    expect(formatClock(seconds)).toBe(text);
  });

  it("rounds before splitting, so a fraction never reads 0:60", () => {
    expect(formatClock(59.6)).toBe("1:00");
    expect(formatClock(119.5)).toBe("2:00");
    expect(formatClock(3599.6)).toBe("1:00:00");
    expect(formatClock(332.4)).toBe("5:32");
  });

  it.each([NaN, Infinity, -Infinity, -1])("shows a dash for %s", (bad) => {
    expect(formatClock(bad)).toBe("–");
  });
});

describe("formatPace", () => {
  it("formats a pace and dashes a missing one", () => {
    expect(formatPace(343)).toBe("5:43");
    expect(formatPace(null)).toBe("–");
    expect(formatPace(undefined)).toBe("–");
  });
});

describe("formatKm", () => {
  it("converts metres to kilometres", () => {
    expect(formatKm(5000)).toBe("5.0");
    expect(formatKm(32100)).toBe("32.1");
    expect(formatKm(0)).toBe("0.0");
    expect(formatKm(4988.97, 2)).toBe("4.99");
  });
});

describe("formatDuration", () => {
  it.each([
    [0, "0m"],
    [29, "0m"],
    [30, "1m"],
    [45 * 60, "45m"],
    [3900, "1h 05m"],
    [7200, "2h 00m"],
  ])("%s seconds is %s", (seconds, text) => {
    expect(formatDuration(seconds)).toBe(text);
  });

  it("dashes nonsense", () => {
    expect(formatDuration(NaN)).toBe("–");
    expect(formatDuration(-5)).toBe("–");
  });
});

describe("percentages", () => {
  it("formats the size of a change without a sign", () => {
    expect(formatPercent(4.236)).toBe("4.2%");
    expect(formatPercent(-4.236)).toBe("4.2%");
  });

  it("formats a signed change with a real minus sign", () => {
    expect(formatSignedPercent(4.236)).toBe("+4.2%");
    expect(formatSignedPercent(-1)).toBe("−1.0%");
  });

  it("gives zero, and values that round to zero, no sign", () => {
    expect(formatSignedPercent(0)).toBe("0.0%");
    expect(formatSignedPercent(0.04)).toBe("0.0%");
    expect(formatSignedPercent(-0.04)).toBe("0.0%");
  });
});

describe("greeting", () => {
  const noon = new Date("2026-12-26T12:00:00Z");

  it("depends on the hour in the viewer's own time zone", () => {
    expect(greeting(noon, "America/Vancouver")).toBe("Good morning"); // 04:00
    expect(greeting(noon, "America/New_York")).toBe("Good morning"); // 07:00
    expect(greeting(noon, "Europe/London")).toBe("Good afternoon"); // 12:00
    expect(greeting(noon, "Asia/Seoul")).toBe("Good evening"); // 21:00
  });

  it("treats midnight as morning, not hour 24", () => {
    expect(greeting(new Date("2026-12-26T08:00:00Z"), "America/Vancouver")).toBe("Good morning");
  });
});

describe("formatShortDate", () => {
  it("names the month and drops the zero", () => expect(formatShortDate("2026-12-05")).toBe("Dec 5"));
  it("gives a dash for nonsense", () => expect(formatShortDate("soon")).toBe("–"));
});

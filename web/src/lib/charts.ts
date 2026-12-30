import type { EChartsCoreOption } from "echarts/core";

export const COLORS = {
  teal: "#78bfb1",
  peach: "#e9b79c",
  blue: "#7fa8e0",
  olive: "#b1b96f",
  terra: "#cf937a",
} as const;

export interface RingGoal {
  key: string;
  color: string;
  radius: string;
  /** 0 to 100, already capped. */
  percent: number;
}

/** Share of a goal done, capped at 100; a goal of zero counts as nothing done. */
export function progress(done: number, goal: number): number {
  return goal > 0 ? Math.min(100, (done / goal) * 100) : 0;
}

/** Concentric rings, one per weekly goal, as in the approved mock. */
export function ringOption(goals: RingGoal[]): EChartsCoreOption {
  return {
    series: goals.map((g) => ({
      type: "gauge",
      startAngle: 90,
      endAngle: -270,
      radius: g.radius,
      center: ["50%", "50%"],
      min: 0,
      max: 100,
      pointer: { show: false },
      progress: {
        show: true,
        roundCap: true,
        width: 20,
        itemStyle: { color: g.color, shadowBlur: 14, shadowColor: g.color + "55" },
      },
      axisLine: { roundCap: true, lineStyle: { width: 20, color: [[1, "rgba(255,255,255,0.07)"]] } },
      axisTick: { show: false },
      splitLine: { show: false },
      axisLabel: { show: false },
      detail: { show: false },
      data: [{ value: g.percent }],
      animationDuration: 1300,
      animationEasing: "cubicOut",
    })),
  };
}

/** A small trend line (or bars) with the last point marked. `null` leaves a gap.
 *  `invert` flips the axis for pace, where lower is better. */
export function sparkOption(
  data: (number | null)[],
  color: string,
  { bars = false, invert = false } = {},
): EChartsCoreOption {
  const last = data.length - 1;
  const fade = {
    type: "linear",
    x: 0, y: 0, x2: 0, y2: 1,
    colorStops: [
      { offset: 0, color: color + "55" },
      { offset: 1, color: color + "00" },
    ],
  };
  return {
    animationDuration: 900,
    grid: { left: 2, right: 6, top: 8, bottom: 4 },
    xAxis: { type: "category", show: false, data: data.map((_, i) => i) },
    yAxis: { type: "value", show: false, inverse: invert, scale: true },
    series: [
      bars
        ? {
            type: "bar",
            data,
            barWidth: "58%",
            itemStyle: { borderRadius: 3, color: (p: { dataIndex: number }) => (p.dataIndex === last ? color : color + "66") },
          }
        : {
            type: "line",
            data,
            smooth: 0.45,
            showSymbol: false,
            lineStyle: { width: 2, color },
            areaStyle: { color: fade, origin: invert ? "end" : "auto" },
            markPoint:
              data[last] == null
                ? undefined
                : {
                    symbol: "circle",
                    symbolSize: 9,
                    itemStyle: { color: "#121826", borderColor: color, borderWidth: 2 },
                    data: [{ coord: [last, data[last]] }],
                    label: { show: false },
                  },
          },
    ],
  };
}

const AXIS = { text: "#7b859b", line: "rgba(255,255,255,0.07)" };

export interface WeeklyChartInput {
  labels: string[];
  values: (number | null)[];
  color: string;
  kind: "bar" | "line";
  invert: boolean;
  average: number | null;
  axis: (value: number) => string;
  tooltip: (value: number | null) => string;
}

/** The main weekly chart: bars or a line, a dashed average, and a tooltip per week. */
export function weeklyOption(c: WeeklyChartInput): EChartsCoreOption {
  const bar = c.kind === "bar";
  const fade = {
    type: "linear",
    x: 0, y: 0, x2: 0, y2: 1,
    colorStops: [
      { offset: 0, color: c.color },
      { offset: 1, color: c.color + "33" },
    ],
  };
  const font = { color: AXIS.text, fontFamily: "Sora Variable", fontSize: 11 };
  return {
    animationDuration: 700,
    animationEasing: "cubicOut",
    grid: { left: 44, right: 14, top: 16, bottom: 28 },
    tooltip: {
      trigger: "axis",
      backgroundColor: "rgba(18,24,38,0.94)",
      borderColor: "rgba(255,255,255,0.12)",
      borderWidth: 1,
      padding: [10, 14],
      textStyle: { color: "#eaeef6", fontFamily: "Sora Variable", fontWeight: 300, fontSize: 12 },
      axisPointer: { type: "line", lineStyle: { color: "rgba(255,255,255,0.2)" } },
      formatter: (p: { axisValue: string; value: number | null }[]) =>
        `<div style="color:#8a94a8;margin-bottom:4px">Week of ${p[0]?.axisValue}</div><b style="font-weight:500">${c.tooltip(p[0]?.value ?? null)}</b>`,
    },
    xAxis: {
      type: "category",
      data: c.labels,
      boundaryGap: bar,
      axisLine: { lineStyle: { color: AXIS.line } },
      axisTick: { show: false },
      axisLabel: { ...font, hideOverlap: true, showMaxLabel: true },
    },
    yAxis: {
      type: "value",
      inverse: c.invert,
      scale: !bar,
      splitLine: { lineStyle: { color: AXIS.line } },
      axisLabel: { ...font, formatter: (v: number) => c.axis(v) },
    },
    series: [
      {
        type: c.kind,
        data: c.values,
        smooth: 0.35,
        showSymbol: !bar,
        symbolSize: 7,
        barWidth: c.values.length > 12 ? "55%" : "42%",
        itemStyle: bar
          ? { borderRadius: [8, 8, 2, 2], color: fade }
          : { color: "#121826", borderColor: c.color, borderWidth: 2 },
        lineStyle: { width: 2.5, color: c.color },
        areaStyle: bar ? undefined : { color: { ...fade, colorStops: [{ offset: 0, color: c.color + "55" }, { offset: 1, color: c.color + "00" }] }, origin: c.invert ? "end" : "auto" },
        markLine:
          c.average == null
            ? undefined
            : {
                silent: true,
                symbol: "none",
                label: { show: true, position: "insideStartTop", color: "#8a94a8", fontSize: 10, formatter: "avg" },
                lineStyle: { color: "rgba(255,255,255,0.25)", type: "dashed" },
                data: [{ yAxis: c.average }],
              },
      },
    ],
  };
}

export interface LiftChartInput {
  labels: string[];
  e1rm: (number | null)[];
  volume: number[];
  color: string;
}

/** Estimated 1RM as a line over weekly volume as quiet bars, each on its own axis. */
export function liftOption(c: LiftChartInput): EChartsCoreOption {
  const font = { color: AXIS.text, fontFamily: "Sora Variable", fontSize: 11 };
  const last = c.e1rm.length - 1 - [...c.e1rm].reverse().findIndex((v) => v != null);
  return {
    animationDuration: 700,
    grid: { left: 46, right: 52, top: 14, bottom: 28 },
    tooltip: {
      trigger: "axis",
      backgroundColor: "rgba(18,24,38,0.94)",
      borderColor: "rgba(255,255,255,0.12)",
      borderWidth: 1,
      padding: [10, 14],
      textStyle: { color: "#eaeef6", fontFamily: "Sora Variable", fontWeight: 300, fontSize: 12 },
      axisPointer: { type: "line", lineStyle: { color: "rgba(255,255,255,0.2)" } },
      formatter: (p: { axisValue: string; marker: string; seriesName: string; value: number | null }[]) =>
        `<div style="color:#8a94a8;margin-bottom:4px">Week of ${p[0]?.axisValue}</div>` +
        p
          .filter((s) => s.value != null)
          .map((s) => `<div>${s.marker} ${s.seriesName}: <b style="font-weight:500">${Math.round(s.value ?? 0).toLocaleString()} lb</b></div>`)
          .join(""),
    },
    xAxis: {
      type: "category",
      data: c.labels,
      axisLine: { lineStyle: { color: AXIS.line } },
      axisTick: { show: false },
      axisLabel: { ...font, hideOverlap: true, showMaxLabel: true },
    },
    yAxis: [
      { type: "value", scale: true, splitLine: { lineStyle: { color: AXIS.line } }, axisLabel: font },
      {
        type: "value",
        splitLine: { show: false },
        axisLabel: { ...font, formatter: (v: number) => `${v / 1000}k` },
      },
    ],
    series: [
      {
        name: "Volume",
        type: "bar",
        yAxisIndex: 1,
        data: c.volume,
        barWidth: "46%",
        itemStyle: { borderRadius: [6, 6, 0, 0], color: "rgba(255,255,255,0.13)" },
        z: 1,
      },
      {
        name: "Est. 1RM",
        type: "line",
        data: c.e1rm,
        connectNulls: true,
        smooth: 0.35,
        showSymbol: c.e1rm.filter((v) => v != null).length < 3,
        lineStyle: { width: 3, color: c.color },
        itemStyle: { color: c.color },
        z: 3,
        markPoint:
          last < 0
            ? undefined
            : {
                symbol: "circle",
                symbolSize: 11,
                itemStyle: { color: "#121826", borderColor: c.color, borderWidth: 2 },
                data: [{ coord: [last, c.e1rm[last]] }],
                label: { show: false },
              },
      },
    ],
  };
}

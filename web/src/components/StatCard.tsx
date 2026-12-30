import type { ReactNode } from "react";
import { sparkOption } from "../lib/charts";
import { Chart } from "./Chart";

export interface Spark {
  data: (number | null)[];
  color: string;
  bars?: boolean;
  invert?: boolean;
}

/** A big number with its title, and an optional trend. With fewer than two real
 *  points a trend says nothing, so it is left out. */
export function StatCard({
  title,
  sub,
  value,
  unit,
  spark,
}: {
  title: string;
  sub: string;
  value: string;
  unit?: string;
  spark?: Spark;
}): ReactNode {
  const showSpark = spark && spark.data.filter((v) => v != null).length >= 2;
  return (
    <article className="glass flex min-h-[210px] flex-col p-6">
      <h3 className="text-xl font-normal tracking-tight">{title}</h3>
      <div className="mt-1 text-[12.5px] text-muted">{sub}</div>
      <div className="mt-auto flex items-end justify-between gap-3 pt-6">
        <div className="whitespace-nowrap text-[clamp(40px,3.6vw,58px)] font-extralight leading-none tracking-tighter">
          {value}
          {unit ? <span className="ml-1.5 text-sm font-normal tracking-normal text-muted">{unit}</span> : null}
        </div>
        {showSpark ? (
          <Chart
            className="h-[70px] min-w-0 max-w-[46%] flex-1"
            option={sparkOption(spark.data, spark.color, { bars: spark.bars, invert: spark.invert })}
          />
        ) : null}
      </div>
    </article>
  );
}

"use client";

import { CartesianGrid, ComposedChart, Line, Scatter, XAxis, YAxis, ZAxis } from "recharts";

import { type ChartConfig, ChartContainer, ChartLegend, ChartLegendContent, ChartTooltip } from "@/components/ui/chart";
import type { Schemas } from "@/lib/api-schema-types";
import { dayMonthYear } from "@/lib/format";
import { movingAverage } from "@/lib/series";

const MONTH = new Intl.DateTimeFormat("en-US", { month: "short", year: "2-digit", timeZone: "UTC" });
const WINDOW = 25; // games in the moving average

type Dot = { time: number; value: number; day?: string; outcome?: string; blunders?: number; who: string };

/**
 * Every analysed game's accuracy as a faint dot (thousands overlap, so the line carries
 * the trend): the mean of the last 25 games. The site's own accuracy, where it gives one,
 * as orange dots (its formula differs from ours).
 */
export function GameAccuracyChart({ games, site }: { games: Schemas["GameQuality"][]; site: string }) {
  const config = {
    ours: { label: "Ours, per game", color: "var(--chart-1)" },
    trend: { label: `Ours, last ${WINDOW} games`, color: "#dbe7ff" },
    site: { label: site, color: "var(--chart-3)" },
  } satisfies ChartConfig;
  const sorted = [...games].sort((a, b) => a.end_time.localeCompare(b.end_time));
  const dots = (pick: (g: Schemas["GameQuality"]) => string | null, who: string): Dot[] =>
    sorted.flatMap((g) => {
      const value = pick(g);
      return value === null
        ? []
        : [{ time: Date.parse(g.end_time), value: Number(value), day: g.end_time.slice(0, 10), outcome: g.outcome, blunders: g.blunders, who }];
    });
  const ours = dots((g) => g.accuracy, "Ours");
  const theirs = dots((g) => g.source_accuracy, site);
  if (ours.length === 0) return <p className="text-sm text-muted-foreground">No analysed games yet.</p>;
  const trend = movingAverage(ours.map((d) => d.value), WINDOW).map((value, i) => ({ time: ours[i].time, value, who: "trend" }));

  return (
    <ChartContainer config={config} className="aspect-auto h-72 w-full">
      <ComposedChart margin={{ left: 4, right: 8, top: 8 }}>
        <CartesianGrid vertical={false} />
        <XAxis
          dataKey="time"
          type="number"
          scale="time"
          domain={["dataMin", "dataMax"]}
          allowDuplicatedCategory={false}
          tickFormatter={(t: number) => MONTH.format(t)}
          tickLine={false}
          axisLine={false}
          minTickGap={32}
        />
        <YAxis dataKey="value" type="number" domain={[0, 100]} tickCount={6} tickLine={false} axisLine={false} width={32} />
        <ZAxis range={[10, 10]} />
        <ChartTooltip
          cursor={false}
          content={({ payload }) => {
            const d = payload?.[0]?.payload as Dot | undefined;
            if (!d) return null;
            return (
              <div className="rounded-lg border bg-popover px-3 py-2 text-xs shadow-md">
                {d.who === "trend" ? (
                  <div>Last {WINDOW} games: {d.value.toFixed(1)}%</div>
                ) : (
                  <>
                    <div className="font-medium">{dayMonthYear(d.day ?? "")} · {d.outcome}</div>
                    <div className="text-muted-foreground">
                      {d.who}: {d.value.toFixed(1)}% · {d.blunders} blunder{d.blunders === 1 ? "" : "s"}
                    </div>
                  </>
                )}
              </div>
            );
          }}
        />
        <ChartLegend content={<ChartLegendContent />} />
        <Scatter name="ours" data={ours} fill="var(--color-ours)" fillOpacity={0.22} isAnimationActive={false} />
        {theirs.length > 0 && <Scatter name="site" data={theirs} fill="var(--color-site)" fillOpacity={0.6} isAnimationActive={false} />}
        <Line name="trend" data={trend} dataKey="value" stroke="var(--color-trend)" strokeWidth={2} dot={false} isAnimationActive={false} />
      </ComposedChart>
    </ChartContainer>
  );
}

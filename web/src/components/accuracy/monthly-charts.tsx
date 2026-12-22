"use client";

import { CartesianGrid, Line, LineChart, XAxis, YAxis } from "recharts";

import { type ChartConfig, ChartContainer, ChartLegend, ChartLegendContent, ChartTooltip, ChartTooltipContent } from "@/components/ui/chart";
import type { Schemas } from "@/lib/api-schema-types";

const MONTH = new Intl.DateTimeFormat("en-US", { month: "short", year: "2-digit", timeZone: "UTC" });
const LONG_MONTH = new Intl.DateTimeFormat("en-US", { month: "long", year: "numeric", timeZone: "UTC" });

const accuracyConfig = { accuracy: { label: "Accuracy %", color: "var(--chart-1)" } } satisfies ChartConfig;
const errorsConfig = {
  inaccuracies: { label: "Inaccuracies", color: "var(--chart-4)" },
  mistakes: { label: "Mistakes", color: "var(--chart-3)" },
  blunders: { label: "Blunders", color: "var(--chart-5)" },
} satisfies ChartConfig;

type Point = {
  time: number;
  games: number;
  accuracy: number | null;
  inaccuracies: number | null;
  mistakes: number | null;
  blunders: number | null;
};

const n = (v: string | null) => (v === null ? null : Number(v));

function points(months: Schemas["MonthlyQuality"][]): Point[] {
  return months
    .filter((m) => m.analysed_games > 0)
    .map((m) => ({
      time: Date.parse(`${m.month}T00:00:00Z`),
      games: m.analysed_games,
      accuracy: n(m.accuracy),
      inaccuracies: n(m.inaccuracies_per_game),
      mistakes: n(m.mistakes_per_game),
      blunders: n(m.blunders_per_game),
    }));
}

const tooltip = (
  <ChartTooltip
    content={
      <ChartTooltipContent
        labelFormatter={(_, payload) => {
          const p = payload?.[0]?.payload as Point | undefined;
          return p ? `${LONG_MONTH.format(p.time)} · ${p.games} analysed games` : "";
        }}
      />
    }
  />
);

const xAxis = (
  <XAxis
    dataKey="time"
    type="number"
    scale="time"
    domain={["dataMin", "dataMax"]}
    tickFormatter={(t: number) => MONTH.format(t)}
    tickLine={false}
    axisLine={false}
    minTickGap={32}
  />
);

/** Accuracy per month; the axis starts at 50 or lower, so a one-point change stays small. */
export function AccuracyByMonth({ months }: { months: Schemas["MonthlyQuality"][] }) {
  const data = points(months);
  if (data.length === 0) return <p className="text-sm text-muted-foreground">No analysed games yet.</p>;
  const low = Math.min(...data.map((d) => d.accuracy ?? 100));
  const bottom = Math.min(50, Math.floor(low / 10) * 10);
  return (
    <ChartContainer config={accuracyConfig} className="aspect-auto h-64 w-full">
      <LineChart data={data} margin={{ left: 4, right: 8, top: 8 }}>
        <CartesianGrid vertical={false} />
        {xAxis}
        <YAxis domain={[bottom, 100]} tickCount={6} tickLine={false} axisLine={false} width={32} />
        {tooltip}
        <Line dataKey="accuracy" stroke="var(--color-accuracy)" strokeWidth={2} dot={{ r: 2.5 }} isAnimationActive={false} />
      </LineChart>
    </ChartContainer>
  );
}

/** Inaccuracies, mistakes and blunders per game, per month. */
export function ErrorsByMonth({ months }: { months: Schemas["MonthlyQuality"][] }) {
  const data = points(months);
  if (data.length === 0) return <p className="text-sm text-muted-foreground">No analysed games yet.</p>;
  return (
    <ChartContainer config={errorsConfig} className="aspect-auto h-64 w-full">
      <LineChart data={data} margin={{ left: 4, right: 8, top: 8 }}>
        <CartesianGrid vertical={false} />
        {xAxis}
        <YAxis tickLine={false} axisLine={false} width={32} />
        {tooltip}
        <ChartLegend content={<ChartLegendContent />} />
        {(["inaccuracies", "mistakes", "blunders"] as const).map((k) => (
          <Line key={k} dataKey={k} stroke={`var(--color-${k})`} strokeWidth={2} dot={false} isAnimationActive={false} />
        ))}
      </LineChart>
    </ChartContainer>
  );
}

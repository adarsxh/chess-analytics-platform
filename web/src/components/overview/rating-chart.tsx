"use client";

import { useState } from "react";
import { Area, AreaChart, CartesianGrid, XAxis, YAxis } from "recharts";

import { type ChartConfig, ChartContainer, ChartTooltip, ChartTooltipContent } from "@/components/ui/chart";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { dayMonthYear } from "@/lib/format";
import type { RatingSeries } from "@/lib/ratings";

const config = { rating: { label: "Rating", color: "var(--chart-1)" } } satisfies ChartConfig;
const MIN_SPAN = 100; // one game or a flat rating still gets a readable axis
const MONTH = new Intl.DateTimeFormat("en-US", { month: "short", year: "2-digit", timeZone: "UTC" });
const DAY = new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric", timeZone: "UTC" });
const SHORT_SPAN_MS = 120 * 86_400_000; // under ~4 months: label days, not months

/** One rating at a time (platform × time class), the most played first. */
export function RatingChart({ series }: { series: RatingSeries[] }) {
  const [key, setKey] = useState(series[0]?.key);
  const shown = series.find((s) => s.key === key) ?? series[0];
  if (!shown) return <p className="text-sm text-muted-foreground">No rated games in this range.</p>;

  const data = shown.points.map((p) => ({ time: Date.parse(`${p.day}T00:00:00Z`), day: p.day, rating: p.rating }));
  const ratings = data.map((d) => d.rating);
  let lo = Math.min(...ratings);
  let hi = Math.max(...ratings);
  if (hi - lo < MIN_SPAN) {
    const mid = (hi + lo) / 2;
    lo = mid - MIN_SPAN / 2;
    hi = mid + MIN_SPAN / 2;
  }
  const axisDate = data[data.length - 1].time - data[0].time < SHORT_SPAN_MS ? DAY : MONTH;
  // Round axis numbers: steps of 50 or 100, the axis starting and ending on one.
  const step = hi - lo > 300 ? 100 : 50;
  const bottom = Math.floor(lo / step) * step;
  const top = Math.ceil(hi / step) * step;
  const ticks = Array.from({ length: (top - bottom) / step + 1 }, (_, i) => bottom + i * step);

  return (
    <div className="flex flex-1 flex-col gap-3">
      {series.length > 1 && (
        <ToggleGroup
          aria-label="Rating shown"
          size="sm"
          spacing={1}
          value={[shown.key]}
          onValueChange={(value) => value[0] && setKey(value[0])}
          className="flex-wrap"
        >
          {series.map((s) => (
            <ToggleGroupItem key={s.key} value={s.key} className="px-2.5 text-xs">
              {s.label}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
      )}
      <ChartContainer config={config} className="aspect-auto min-h-72 w-full flex-1">
        <AreaChart data={data} margin={{ left: 4, right: 8, top: 8, bottom: 0 }}>
          <defs>
            <linearGradient id="rating-fill" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="var(--color-rating)" stopOpacity={0.25} />
              <stop offset="100%" stopColor="var(--color-rating)" stopOpacity={0} />
            </linearGradient>
          </defs>
          <CartesianGrid vertical={false} />
          <XAxis
            dataKey="time"
            type="number"
            scale="time"
            domain={["dataMin", "dataMax"]}
            tickFormatter={(t: number) => axisDate.format(t)}
            tickLine={false}
            axisLine={false}
            minTickGap={40}
          />
          <YAxis
            domain={[bottom, top]}
            ticks={ticks}
            allowDecimals={false}
            tickLine={false}
            axisLine={false}
            width={40}
          />
          <ChartTooltip
            content={
              <ChartTooltipContent
                labelFormatter={(_, payload) => dayMonthYear(String(payload?.[0]?.payload?.day ?? ""))}
              />
            }
          />
          <Area
            dataKey="rating"
            type="monotone"
            stroke="var(--color-rating)"
            strokeWidth={2}
            fill="url(#rating-fill)"
            isAnimationActive={false}
          />
        </AreaChart>
      </ChartContainer>
      <p className="text-xs text-muted-foreground">
        Rating after the last rated game of each day played · {shown.games.toLocaleString("en-US")} games
      </p>
    </div>
  );
}

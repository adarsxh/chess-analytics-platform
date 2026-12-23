"use client";

import { Area, AreaChart, CartesianGrid, ReferenceLine, XAxis, YAxis } from "recharts";

import { type ChartConfig, ChartContainer, ChartTooltip } from "@/components/ui/chart";
import { LABEL_BY_ID, type MoveLabel } from "@/lib/moves";
import { GLYPH, numbered, type Step } from "@/lib/review";

const config = { win: { label: "Your win chance", color: "var(--chart-1)" } } satisfies ChartConfig;

/**
 * Your win chance through the game, a dot on each of your Great moves and errors. Click
 * anywhere to jump to that move.
 */
export function EvalGraph({ steps, ply, onPick }: { steps: Step[]; ply: number; onPick: (ply: number) => void }) {
  const data = steps.map((s) => ({ ply: s.ply, win: s.win === null ? null : Math.round(s.win * 10) / 10 }));
  return (
    <ChartContainer config={config} className="aspect-auto h-36 w-full cursor-pointer">
      <AreaChart
        data={data}
        margin={{ left: 0, right: 4, top: 10, bottom: 4 }}
        onClick={(state) => {
          const index = Number(state.activeTooltipIndex);
          if (Number.isInteger(index) && index >= 0 && index < steps.length) onPick(index);
        }}
      >
        <defs>
          <linearGradient id="win-fill" x1="0" x2="0" y1="0" y2="1">
            <stop offset="0%" stopColor="var(--color-win)" stopOpacity={0.45} />
            <stop offset="100%" stopColor="var(--color-win)" stopOpacity={0.05} />
          </linearGradient>
        </defs>
        <CartesianGrid vertical={false} strokeOpacity={0.4} />
        <XAxis dataKey="ply" type="number" domain={[0, Math.max(1, steps.length - 1)]} hide />
        <YAxis domain={[0, 100]} ticks={[0, 50, 100]} tickFormatter={(v: number) => `${v}%`} tickLine={false} axisLine={false} width={40} interval={0} />
        <ReferenceLine y={50} stroke="var(--muted-foreground)" strokeOpacity={0.5} strokeDasharray="3 3" />
        <ReferenceLine x={ply} stroke="var(--foreground)" strokeOpacity={0.7} />
        <ChartTooltip
          cursor={{ stroke: "var(--muted-foreground)", strokeOpacity: 0.5 }}
          content={({ payload }) => {
            const point = payload?.[0]?.payload as { ply: number } | undefined;
            const step = point && steps[point.ply];
            if (!step) return null;
            const before = steps[step.ply - 1];
            return (
              <div className="rounded-lg border bg-popover px-3 py-2 text-xs shadow-md">
                <div className="font-medium">{step.san && before ? numbered(before.fen, [step.san]) : "Start"}</div>
                <div className="text-muted-foreground">
                  {step.win === null ? "Not analysed" : `Your win chance ${step.win.toFixed(0)}%`}
                  {step.mine && step.label && GLYPH[step.label] ? ` · ${LABEL_BY_ID[step.label as MoveLabel].name}` : ""}
                </div>
              </div>
            );
          }}
        />
        <Area
          dataKey="win"
          type="monotone"
          stroke="var(--color-win)"
          strokeWidth={1.5}
          fill="url(#win-fill)"
          isAnimationActive={false}
          connectNulls
          dot={(props: { cx?: number; cy?: number; index?: number }) => {
            const step = props.index === undefined ? undefined : steps[props.index];
            const glyph = step?.mine && step.label ? GLYPH[step.label] : undefined;
            if (!step || !glyph || props.cx === undefined || props.cy === undefined) return <g key={props.index} />;
            return (
              <circle
                key={props.index}
                cx={props.cx}
                cy={props.cy}
                r={3.5}
                fill={LABEL_BY_ID[step.label as MoveLabel].color}
                stroke="var(--background)"
                strokeWidth={1}
              />
            );
          }}
          activeDot={{ r: 3 }}
        />
      </AreaChart>
    </ChartContainer>
  );
}

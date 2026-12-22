import type { ReactNode } from "react";

import { Sparkline } from "@/components/overview/sparkline";
import type { Schemas } from "@/lib/api-schema-types";
import { count, decimal, monthYear, percent } from "@/lib/format";
import { type RatingSeries, ratingSummary } from "@/lib/ratings";

function Kpi({ label, value, aside, children }: { label: string; value: string; aside?: ReactNode; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-2 rounded-xl border bg-card p-5">
      <span className="text-sm text-muted-foreground">{label}</span>
      <div className="flex flex-wrap items-baseline gap-x-2.5">
        <span className="text-3xl font-bold tracking-tight tabular-nums">{value}</span>
        {aside}
      </div>
      {children}
    </div>
  );
}

function Bar({ parts, label }: { parts: { value: number; color: string }[]; label: string }) {
  const total = parts.reduce((sum, p) => sum + p.value, 0) || 1;
  return (
    <div role="img" aria-label={label} className="mt-2 flex h-2 gap-0.5 overflow-hidden rounded-full">
      {parts.map((p, i) => (
        <div key={i} style={{ width: `${(p.value / total) * 100}%`, background: p.color }} />
      ))}
    </div>
  );
}

export function KpiCards({
  overview,
  series,
  accuracy,
  weaknesses,
}: {
  overview: Schemas["OverviewStats"];
  series: RatingSeries | undefined;
  accuracy: Schemas["AccuracyStats"];
  weaknesses: Schemas["Weaknesses"];
}) {
  const { total } = overview;
  const summary = series && ratingSummary(series);
  const q = accuracy.summary;
  const phase = (name: string) => weaknesses.by_phase.find((r) => r.phase === name)?.accuracy;
  return (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
      <Kpi
        label={series ? `${series.label} rating` : "Rating"}
        value={summary ? String(summary.current) : "–"}
        aside={
          summary && (
            <span className={`text-sm font-medium tabular-nums ${summary.change >= 0 ? "text-chart-1" : "text-chart-3"}`}>
              {summary.change >= 0 ? "+" : "−"}
              {Math.abs(summary.change)} since {monthYear(summary.since)}
            </span>
          )
        }
      >
        <Sparkline values={series?.points.map((p) => p.rating) ?? []} />
        <span className="text-xs text-muted-foreground">
          {summary ? `Peak ${summary.peak.rating} · ${monthYear(summary.peak.day)}` : "No rated games"}
        </span>
      </Kpi>
      <Kpi label="Score" value={percent(total.score_percent)} aside={<span className="text-sm text-muted-foreground">of {count(total.games)} games</span>}>
        <Bar
          label={`${count(total.wins)} wins, ${count(total.draws)} draws, ${count(total.losses)} losses`}
          parts={[
            { value: total.wins, color: "var(--chart-1)" },
            { value: total.draws, color: "var(--chart-2)" },
            { value: total.losses, color: "var(--chart-3)" },
          ]}
        />
        <span className="text-xs text-muted-foreground tabular-nums">
          {count(total.wins)} W · {count(total.draws)} D · {count(total.losses)} L
        </span>
      </Kpi>
      <Kpi label="Accuracy (Stockfish)" value={percent(q.accuracy)} aside={<span className="text-sm text-muted-foreground">{percent(accuracy.coverage.percent, 0)} analysed</span>}>
        <div className="mt-2 h-2 overflow-hidden rounded-full bg-input">
          <div className="h-2 rounded-full bg-chart-1" style={{ width: `${Number(q.accuracy ?? 0)}%` }} />
        </div>
        <span className="text-xs text-muted-foreground tabular-nums">
          Opening {decimal(phase("opening"), 1)} · Middlegame {decimal(phase("middlegame"), 1)} · Endgame {decimal(phase("endgame"), 1)}
        </span>
      </Kpi>
      <Kpi label="Blunders per game" value={decimal(q.blunders_per_game)} aside={<span className="text-sm text-muted-foreground">{decimal(q.mistakes_per_game)} mistakes</span>}>
        <Bar
          label={`${decimal(q.inaccuracies_per_game)} inaccuracies, ${decimal(q.mistakes_per_game)} mistakes, ${decimal(q.blunders_per_game)} blunders per game`}
          parts={[
            { value: Number(q.inaccuracies_per_game ?? 0), color: "var(--chart-4)" },
            { value: Number(q.mistakes_per_game ?? 0), color: "var(--chart-3)" },
            { value: Number(q.blunders_per_game ?? 0), color: "var(--chart-5)" },
          ]}
        />
        <span className="text-xs text-muted-foreground tabular-nums">
          {decimal(q.inaccuracies_per_game)} inaccuracies · {decimal(q.mistakes_per_game)} mistakes · {decimal(q.blunders_per_game)} blunders
        </span>
      </Kpi>
    </div>
  );
}

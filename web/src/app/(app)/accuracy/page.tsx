import type { Metadata } from "next";
import { Suspense } from "react";

import { AnalyseStrip } from "@/components/accuracy/analyse-strip";
import { GameAccuracyChart } from "@/components/accuracy/game-accuracy-chart";
import { AccuracyByMonth, ErrorsByMonth } from "@/components/accuracy/monthly-charts";
import { OpponentTable } from "@/components/accuracy/opponent-table";
import { StackedBar } from "@/components/bars";
import { Kpi } from "@/components/kpi";
import { LabelMixChart } from "@/components/moves/label-mix-chart";
import { SegmentMoves } from "@/components/moves/segment-moves";
import { Panel } from "@/components/panel";
import { games, NoGames, ScopeGate, scopeName, StatsHeader } from "@/components/scope-gate";
import { Skeleton } from "@/components/ui/skeleton";
import type { Schemas } from "@/lib/api";
import { signedInFetch } from "@/lib/dal";
import { parseFilters, PLATFORMS } from "@/lib/filters";
import { count, decimal, percent } from "@/lib/format";
import { bucketRows, parseMoveRef, parseSegment } from "@/lib/moves";
import { getStats, readable, scopeFor } from "@/lib/stats";
import { searchString } from "@/lib/url";

export const metadata: Metadata = { title: "Accuracy" };

export default function AccuracyPage({ searchParams }: PageProps<"/accuracy">) {
  return (
    <div className="mx-auto flex max-w-[1400px] flex-col gap-6">
      <Suspense fallback={<PageSkeleton />}>
        <Accuracy searchParams={searchParams} />
      </Suspense>
    </div>
  );
}

async function Accuracy({ searchParams }: { searchParams: PageProps<"/accuracy">["searchParams"] }) {
  const params = await searchParams;
  const filters = parseFilters(params);
  const scope = await scopeFor(filters);
  if (!readable(scope)) return <ScopeGate title="Accuracy" filters={filters} scope={scope} />;
  const query = searchString(params);
  const segment = parseSegment(params);
  const move = parseMoveRef(params);

  const [accuracy, months, weaknesses, progress] = await Promise.all([
    getStats("accuracy", scope, filters),
    getStats("accuracy-by-month", scope, filters),
    getStats("weaknesses", scope, filters),
    scope.kind === "player"
      ? signedInFetch<Schemas["AnalysisProgressResponse"]>(
          `/api/v1/players/${encodeURIComponent(scope.username)}/analysis`,
          { platform: scope.platform },
        )
      : null,
  ]);
  const { coverage, summary: q } = accuracy;
  if (coverage.total_games === 0) return <NoGames title="Accuracy" filters={filters} />;

  const site = scope.kind === "player" ? PLATFORMS[scope.platform] : "Chess.com / Lichess";
  const ownSegment = segment && ["phase", "position"].includes(segment.dimension) ? segment : null;

  return (
    <>
      <StatsHeader
        title="Accuracy"
        filters={filters}
        subtitle={`${scopeName(scope)} · ${games(coverage.analysed_games)} analysed of ${count(coverage.total_games)}`}
      />
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Kpi label="Accuracy (Stockfish)" value={percent(q.accuracy)} aside={<span className="text-sm text-muted-foreground">{percent(coverage.percent, 0)} analysed</span>}>
          <div className="mt-2 h-2 overflow-hidden rounded-full bg-input">
            <div className="h-2 rounded-full bg-chart-1" style={{ width: `${Number(q.accuracy ?? 0)}%` }} />
          </div>
          <span className="text-xs text-muted-foreground">Our own, from Stockfish: not the site&apos;s number.</span>
        </Kpi>
        <ErrorKpi label="Inaccuracies per game" value={q.inaccuracies_per_game} color="var(--chart-4)" summary={q} />
        <ErrorKpi label="Mistakes per game" value={q.mistakes_per_game} color="var(--chart-3)" summary={q} />
        <ErrorKpi label="Blunders per game" value={q.blunders_per_game} color="var(--chart-5)" summary={q} />
      </div>

      {progress && scope.kind === "player" ? (
        <AnalyseStrip platform={scope.platform} initial={progress} />
      ) : (
        coverage.analysed_games < coverage.total_games && (
          <p className="text-sm text-muted-foreground">
            {count(coverage.total_games - coverage.analysed_games)} games aren&apos;t analysed yet. Pick Chess.com or
            Lichess above to analyse them (analysis runs per account).
          </p>
        )
      )}

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <Panel title="Accuracy by month">
          <AccuracyByMonth months={months} />
        </Panel>
        <Panel title="Errors per game by month">
          <ErrorsByMonth months={months} />
        </Panel>
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <LabelMixChart
          title="Your moves by game phase"
          dimension="phase"
          buckets={bucketRows(weaknesses.by_phase, "phase", (r) => r.phase)}
          selected={ownSegment}
          query={query}
          footnote="Opening: your first 10 moves · endgame: 6 or fewer pieces besides kings and pawns. Click a segment to see those moves."
        />
        <LabelMixChart
          title="Your moves by position"
          dimension="position"
          buckets={bucketRows(weaknesses.by_position, "position", (r) => r.position)}
          selected={ownSegment}
          query={query}
          footnote="Before the move: winning ≥ 70% win chance, losing ≤ 30%. Lost positions show few errors: there's little left to lose."
        />
      </div>
      <SegmentMoves scope={scope} filters={filters} segment={ownSegment} move={move} query={query} pathname="/accuracy" />

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <OpponentTable rows={weaknesses.by_opponent} />
        <Panel title="Accuracy per game">
          <GameAccuracyChart games={accuracy.games} site={site} />
        </Panel>
      </div>
    </>
  );
}

function ErrorKpi({
  label,
  value,
  color,
  summary,
}: {
  label: string;
  value: string | null;
  color: string;
  summary: Schemas["QualitySummary"];
}) {
  const total =
    Number(summary.inaccuracies_per_game ?? 0) + Number(summary.mistakes_per_game ?? 0) + Number(summary.blunders_per_game ?? 0);
  return (
    <Kpi label={label} value={decimal(value)}>
      <StackedBar
        className="mt-2 bg-input"
        label={`${decimal(value)} of ${total.toFixed(2)} errors per game`}
        parts={[
          { value: Number(value ?? 0), color },
          { value: Math.max(0, total - Number(value ?? 0)), color: "transparent" },
        ]}
      />
      <span className="text-xs text-muted-foreground tabular-nums">of {total.toFixed(2)} errors per game</span>
    </Kpi>
  );
}

function PageSkeleton() {
  return (
    <>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex flex-col gap-2">
          <Skeleton className="h-8 w-40" />
          <Skeleton className="h-4 w-72" />
        </div>
        <Skeleton className="h-9 w-[30rem] max-w-full" />
      </div>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {[0, 1, 2, 3].map((i) => (
          <Skeleton key={i} className="h-36 rounded-xl" />
        ))}
      </div>
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <Skeleton className="h-80 rounded-xl" />
        <Skeleton className="h-80 rounded-xl" />
      </div>
    </>
  );
}

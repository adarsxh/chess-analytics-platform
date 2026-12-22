import type { Metadata } from "next";
import { Suspense } from "react";

import { WdlBar } from "@/components/bars";
import { EmptyState } from "@/components/empty-state";
import { Kpi } from "@/components/kpi";
import { LabelMixChart } from "@/components/moves/label-mix-chart";
import { SegmentMoves } from "@/components/moves/segment-moves";
import { NoGames, ScopeGate, scopeName, StatsHeader } from "@/components/scope-gate";
import { Skeleton } from "@/components/ui/skeleton";
import { parseFilters } from "@/lib/filters";
import { count, percent } from "@/lib/format";
import { bucketRows, parseMoveRef, parseSegment } from "@/lib/moves";
import { getStats, readable, scopeFor } from "@/lib/stats";
import { searchString } from "@/lib/url";
import { cn } from "@/lib/utils";

export const metadata: Metadata = { title: "Time" };

export default function TimePage({ searchParams }: PageProps<"/time">) {
  return (
    <div className="mx-auto flex max-w-[1400px] flex-col gap-6">
      <Suspense fallback={<PageSkeleton />}>
        <Time searchParams={searchParams} />
      </Suspense>
    </div>
  );
}

/** How the clock relates to errors and results (ADR-031). Timed games only. */
async function Time({ searchParams }: { searchParams: PageProps<"/time">["searchParams"] }) {
  const params = await searchParams;
  const filters = parseFilters(params);
  const scope = await scopeFor(filters);
  if (!readable(scope)) return <ScopeGate title="Time" filters={filters} scope={scope} />;
  const query = searchString(params);
  const segment = parseSegment(params);
  const move = parseMoveRef(params);

  const [overview, time] = await Promise.all([getStats("overview", scope, filters), getStats("time", scope, filters)]);
  if (overview.total.games === 0) return <NoGames title="Time" filters={filters} />;
  if (time.coverage.total_games === 0) {
    return (
      <>
        <StatsHeader title="Time" filters={filters} />
        <EmptyState title="No timed games here">Daily games give each move its own days, so there is no clock to run short of.</EmptyState>
      </>
    );
  }

  const trouble = time.games.find((g) => g.clock === "time_trouble");
  const enough = time.games.find((g) => g.clock === "enough_time");
  const timed = (trouble?.games ?? 0) + (enough?.games ?? 0);
  const ownSegment = segment && ["clock", "think_time"].includes(segment.dimension) ? segment : null;
  const inTrouble = time.by_clock.find((r) => r.clock === "time_trouble")?.moves ?? 0;
  const moves = time.by_clock.reduce((sum, r) => sum + r.moves, 0);

  return (
    <>
      <StatsHeader
        title="Time"
        filters={filters}
        subtitle={`${scopeName(scope)} · ${count(timed)} timed games · ${count(time.coverage.analysed_games)} analysed`}
      />
      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        <Kpi
          label="Games in time trouble"
          value={timed ? `${Math.round(((trouble?.games ?? 0) / timed) * 100)}%` : "–"}
          aside={<span className="text-sm text-muted-foreground">{count(trouble?.games ?? 0)} games</span>}
        >
          <span className="text-xs text-muted-foreground">
            Your clock fell under 10% of the start (60 s in a 10-minute game), or ran out.
          </span>
        </Kpi>
        {[
          { label: "Score in those games", row: trouble },
          { label: "Score in the others", row: enough },
        ].map(({ label, row }) => (
          <Kpi
            key={label}
            label={label}
            value={percent(row?.score_percent)}
            aside={<span className="text-sm text-muted-foreground">of {count(row?.games ?? 0)} games</span>}
          >
            {row && <WdlBar className="mt-2" wins={row.wins} draws={row.draws} losses={row.losses} />}
            <span className={cn("text-xs tabular-nums", row ? "text-muted-foreground" : "")}>
              {row ? `${count(row.wins)} W · ${count(row.draws)} D · ${count(row.losses)} L` : "No games"}
            </span>
          </Kpi>
        ))}
      </div>
      {time.coverage.analysed_games === 0 ? (
        <EmptyState title="No analysed timed games yet">Analyse games on the Accuracy page to see your moves against the clock.</EmptyState>
      ) : (
        <>
          <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
            <LabelMixChart
              title="Your moves by clock left"
              dimension="clock"
              buckets={bucketRows(time.by_clock, "clock", (r) => r.clock)}
              selected={ownSegment}
              query={query}
              footnote={`${count(inTrouble)} of your ${count(moves)} moves were made in time trouble. Click a segment to see those moves.`}
            />
            <LabelMixChart
              title="Your moves by time spent"
              dimension="think_time"
              buckets={bucketRows(time.by_think_time, "think_time", (r) => r.think_time)}
              selected={ownSegment}
              query={query}
              footnote="Hard positions take longer, so long thinks and errors go together: it doesn't mean thinking causes them."
            />
          </div>
          <SegmentMoves scope={scope} filters={filters} segment={ownSegment} move={move} query={query} pathname="/time" />
        </>
      )}
    </>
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
      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        {[0, 1, 2].map((i) => (
          <Skeleton key={i} className="h-36 rounded-xl" />
        ))}
      </div>
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <Skeleton className="h-72 rounded-xl" />
        <Skeleton className="h-72 rounded-xl" />
      </div>
    </>
  );
}

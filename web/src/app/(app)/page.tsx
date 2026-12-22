import type { Metadata } from "next";
import { Suspense } from "react";

import { EmptyState } from "@/components/empty-state";
import { FilterBar } from "@/components/filter-bar";
import { Findings } from "@/components/overview/findings";
import { KpiCards } from "@/components/overview/kpi-cards";
import { RatingChart } from "@/components/overview/rating-chart";
import { ThinkTime } from "@/components/overview/think-time";
import { TopOpenings } from "@/components/overview/top-openings";
import { PageHeader } from "@/components/page-header";
import { Panel } from "@/components/panel";
import { Skeleton } from "@/components/ui/skeleton";
import { parseFilters, PLATFORMS } from "@/lib/filters";
import { count, monthYear } from "@/lib/format";
import { findings } from "@/lib/insights";
import { ratingSeries } from "@/lib/ratings";
import { getStats, scopeFor } from "@/lib/stats";

export const metadata: Metadata = { title: "Overview" };

export default function OverviewPage({ searchParams }: PageProps<"/">) {
  return (
    <div className="mx-auto flex max-w-[1400px] flex-col gap-6">
      <Suspense fallback={<OverviewSkeleton />}>
        <Overview searchParams={searchParams} />
      </Suspense>
    </div>
  );
}

async function Overview({ searchParams }: { searchParams: PageProps<"/">["searchParams"] }) {
  const filters = parseFilters(await searchParams);
  const scope = await scopeFor(filters);
  const header = (subtitle?: string) => (
    <PageHeader title="Overview" subtitle={subtitle} actions={<FilterBar filters={filters} />} />
  );

  if (scope.kind === "not-linked") {
    return (
      <>
        {header()}
        <EmptyState title={`No ${PLATFORMS[scope.platform]} account linked`}>
          Link it under My accounts (on the current dashboard for now), then its games appear here.
        </EmptyState>
      </>
    );
  }
  if (scope.kind === "all" && scope.accounts === 0) {
    return (
      <>
        {header()}
        <EmptyState title="Link a chess account to begin">
          Link your Chess.com or Lichess account under My accounts (on the current dashboard for
          now). Its games are synced and analysed automatically.
        </EmptyState>
      </>
    );
  }

  const [overview, ratings, accuracy, weaknesses, time, openings] = await Promise.all([
    getStats("overview", scope, filters),
    getStats("rating-history", scope, filters),
    getStats("accuracy", scope, filters),
    getStats("weaknesses", scope, filters),
    getStats("time", scope, filters),
    getStats("openings", scope, filters),
  ]);

  if (overview.total.games === 0) {
    return (
      <>
        {header()}
        <EmptyState title="No games in this range">Try another time control or a longer period.</EmptyState>
      </>
    );
  }

  const series = ratingSeries(ratings);
  const days = ratings.map((p) => p.day).sort();
  const who = scope.kind === "player" ? `${scope.username} on ${PLATFORMS[scope.platform]}` : "All linked accounts";
  const [from, to] = [days[0], days[days.length - 1]].map((d) => (d ? monthYear(d) : ""));
  const span = !from ? "" : from === to ? ` · ${from}` : ` · ${from} – ${to}`;
  const games = overview.total.games;

  return (
    <>
      {header(`${who} · ${count(games)} game${games === 1 ? "" : "s"}${span}`)}
      <KpiCards overview={overview} series={series[0]} accuracy={accuracy} weaknesses={weaknesses} />
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
        <Panel title="Rating history" className="xl:col-span-2">
          <RatingChart series={series} />
        </Panel>
        <Findings items={findings({ overview, weaknesses, time, openings })} />
      </div>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <ThinkTime time={time} />
        <TopOpenings openings={openings} />
      </div>
    </>
  );
}

function OverviewSkeleton() {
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
          <Skeleton key={i} className="h-40 rounded-xl" />
        ))}
      </div>
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
        <Skeleton className="h-96 rounded-xl xl:col-span-2" />
        <Skeleton className="h-96 rounded-xl" />
      </div>
    </>
  );
}

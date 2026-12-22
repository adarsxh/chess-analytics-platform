import type { Metadata } from "next";
import { Suspense } from "react";

import { OpeningExplorer } from "@/components/openings/opening-explorer";
import { OpeningTable } from "@/components/openings/opening-table";
import { StandoutCards } from "@/components/openings/standout-cards";
import { Panel } from "@/components/panel";
import { games, NoGames, ScopeGate, scopeName, StatsHeader } from "@/components/scope-gate";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError } from "@/lib/api";
import { type Filters, parseFilters } from "@/lib/filters";
import { type OpeningsView, parseOpeningsView, withParams } from "@/lib/openings";
import { getStats, type ReadableScope, readable, scopeFor } from "@/lib/stats";

export const metadata: Metadata = { title: "Openings" };

export default function OpeningsPage({ searchParams }: PageProps<"/openings">) {
  return (
    <div className="mx-auto flex max-w-[1400px] flex-col gap-6">
      <Suspense fallback={<OpeningsSkeleton />}>
        <Openings searchParams={searchParams} />
      </Suspense>
    </div>
  );
}

async function Openings({ searchParams }: { searchParams: PageProps<"/openings">["searchParams"] }) {
  const params = await searchParams;
  const filters = parseFilters(params);
  const view = parseOpeningsView(params);
  const scope = await scopeFor(filters);
  if (!readable(scope)) return <ScopeGate title="Openings" filters={filters} scope={scope} />;

  const [overview, openings, explorer] = await Promise.all([
    getStats("overview", scope, filters),
    getStats("openings", scope, filters, { group_by: view.group, limit: 100 }),
    explorerAt(scope, filters, view),
  ]);
  if (overview.total.games === 0) return <NoGames title="Openings" filters={filters} />;

  const query = new URLSearchParams(
    Object.entries(params).flatMap(([k, v]) => (typeof v === "string" ? [[k, v]] : [])),
  );
  const groupHref = {
    family: `/openings${withParams(query, { group: null })}`,
    name: `/openings${withParams(query, { group: "name" })}`,
  };
  const { white, black } = overview.by_color;
  const subtitle = `${scopeName(scope)} · ${games(white?.games ?? 0)} as White · ${games(black?.games ?? 0)} as Black`;

  return (
    <>
      <StatsHeader title="Openings" filters={filters} subtitle={subtitle} />
      <StandoutCards openings={openings} />
      <Panel title="Opening explorer">
        <p className="-mt-2 text-sm text-muted-foreground">
          Your own games, move by move: what was played next, how often, and how you scored.
        </p>
        <OpeningExplorer data={explorer} />
      </Panel>
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <OpeningTable color="white" openings={openings} group={view.group} groupHref={groupHref} />
        <OpeningTable color="black" openings={openings} group={view.group} groupHref={groupHref} />
      </div>
    </>
  );
}

/** The explorer at the URL's line; an illegal line (e.g. edited by hand) starts over. */
async function explorerAt(scope: ReadableScope, filters: Filters, view: OpeningsView) {
  const at = (line: string[]) => getStats("explorer", scope, filters, { color: view.color, moves: line.join(",") });
  try {
    return await at(view.line);
  } catch (error) {
    if (error instanceof ApiError && error.status === 422 && view.line.length > 0) return at([]);
    throw error;
  }
}

function OpeningsSkeleton() {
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
      <Skeleton className="h-[34rem] rounded-xl" />
    </>
  );
}

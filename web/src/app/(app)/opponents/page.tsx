import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { scoreColor, WdlBar } from "@/components/bars";
import { EmptyState } from "@/components/empty-state";
import { Kpi } from "@/components/kpi";
import { CountryChart } from "@/components/opponents/country-chart";
import { Panel } from "@/components/panel";
import { NoGames, ScopeGate, scopeName, StatsHeader } from "@/components/scope-gate";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { DEFAULT_MIN_GAMES, flag, MIN_GAMES_CHOICES, overallScore, parseMinGames } from "@/lib/countries";
import { parseFilters } from "@/lib/filters";
import { count, decimal, percent } from "@/lib/format";
import { getStats, readable, scopeFor } from "@/lib/stats";
import { searchString, withParams } from "@/lib/url";
import { cn } from "@/lib/utils";

export const metadata: Metadata = { title: "Opponents" };

const TOP = 15; // countries in the chart; the table lists them all

export default function OpponentsPage({ searchParams }: PageProps<"/opponents">) {
  return (
    <div className="mx-auto flex max-w-[1400px] flex-col gap-6">
      <Suspense fallback={<PageSkeleton />}>
        <Opponents searchParams={searchParams} />
      </Suspense>
    </div>
  );
}

/** Results by the opponent's country (ADR-033): self-declared on their profiles. */
async function Opponents({ searchParams }: { searchParams: PageProps<"/opponents">["searchParams"] }) {
  const params = await searchParams;
  const filters = parseFilters(params);
  const scope = await scopeFor(filters);
  if (!readable(scope)) return <ScopeGate title="Opponents" filters={filters} scope={scope} />;
  const minGames = parseMinGames(params.min);
  const query = searchString(params);

  const data = await getStats("countries", scope, filters);
  const { coverage, countries } = data;
  if (coverage.games === 0) return <NoGames title="Opponents" filters={filters} />;

  const shown = countries.filter((c) => c.games >= minGames);
  const overall = overallScore(countries);
  const ranked = [...shown].filter((c) => c.score_percent !== null).sort((a, b) => Number(b.score_percent) - Number(a.score_percent));
  const best = ranked[0];
  const toughest = ranked.length > 1 ? ranked[ranked.length - 1] : undefined;

  return (
    <>
      <StatsHeader
        title="Opponents"
        filters={filters}
        subtitle={`${scopeName(scope)} · opponents from ${count(countries.length)} countries`}
      />
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Kpi label="Countries faced" value={count(countries.length)} aside={<span className="text-sm text-muted-foreground">{count(shown.length)} with {minGames}+ games</span>}>
          <span className="text-xs text-muted-foreground">Countries are self-declared on profiles.</span>
        </Kpi>
        <Kpi label="Country known" value={percent((coverage.with_country / coverage.games) * 100, 0)} aside={<span className="text-sm text-muted-foreground">of {count(coverage.games)} games</span>}>
          <span className="text-xs text-muted-foreground">
            {coverage.not_checked_yet
              ? `${count(coverage.not_checked_yet)} opponents not looked up yet (in the background after each sync).`
              : "Every opponent looked up."}
          </span>
        </Kpi>
        <CountryKpi label="You do best against" row={best} />
        <CountryKpi label="Toughest for you" row={toughest} />
      </div>

      <div className="flex items-center gap-3 text-sm">
        <span className="text-muted-foreground">Minimum games per country</span>
        <div className="flex rounded-md border p-0.5" role="group" aria-label="Minimum games per country">
          {MIN_GAMES_CHOICES.map((n) => (
            <Link
              key={n}
              href={withParams(query, { min: n === DEFAULT_MIN_GAMES ? null : String(n) })}
              scroll={false}
              aria-current={n === minGames ? "true" : undefined}
              className={cn("rounded px-2.5 py-1 tabular-nums", n === minGames ? "bg-muted font-medium" : "text-muted-foreground hover:text-foreground")}
            >
              {n}
            </Link>
          ))}
        </div>
        <span className="text-xs text-muted-foreground">With few games a score says little: 1 win is 100%.</span>
      </div>

      {shown.length === 0 ? (
        <EmptyState title={`No country with ${minGames}+ games`}>Lower the minimum, or pick a longer period.</EmptyState>
      ) : (
        <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
          <CountryChart rows={shown.slice(0, TOP)} overall={overall} />
          <Panel title="All countries">
            <div className="max-h-[36rem] overflow-y-auto">
              <Table>
                <TableHeader className="sticky top-0 bg-card">
                  <TableRow>
                    <TableHead>Country</TableHead>
                    <TableHead className="text-right">Games</TableHead>
                    <TableHead className="w-[22%]">W / D / L</TableHead>
                    <TableHead className="text-right">Score</TableHead>
                    <TableHead className="text-right">Accuracy</TableHead>
                    <TableHead className="text-right" title="Blunders per game">Blunders</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {shown.map((c) => (
                    <TableRow key={c.country_code}>
                      <TableCell className="max-w-44 truncate font-medium">
                        <span className="mr-1.5">{flag(c.country_code)}</span>
                        {c.country}
                      </TableCell>
                      <TableCell className="text-right tabular-nums">{count(c.games)}</TableCell>
                      <TableCell>
                        <WdlBar wins={c.wins} draws={c.draws} losses={c.losses} />
                      </TableCell>
                      <TableCell className={cn("text-right font-medium tabular-nums", scoreColor(Number(c.score_percent ?? 50)))}>
                        {percent(c.score_percent)}
                      </TableCell>
                      <TableCell className="text-right tabular-nums">{percent(c.accuracy)}</TableCell>
                      <TableCell className="text-right tabular-nums">{decimal(c.blunders_per_game)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </Panel>
        </div>
      )}
    </>
  );
}

function CountryKpi({ label, row }: { label: string; row?: { country: string; country_code: string; games: number; wins: number; draws: number; losses: number; score_percent: string | null } }) {
  if (!row) {
    return (
      <Kpi label={label} value="–">
        <span className="text-xs text-muted-foreground">Needs two countries with enough games.</span>
      </Kpi>
    );
  }
  return (
    <Kpi
      label={label}
      value={`${flag(row.country_code)} ${row.country}`.trim()}
      aside={<span className={cn("text-sm font-medium tabular-nums", scoreColor(Number(row.score_percent ?? 50)))}>{percent(row.score_percent)}</span>}
    >
      <WdlBar className="mt-1" wins={row.wins} draws={row.draws} losses={row.losses} />
      <span className="text-xs text-muted-foreground">{count(row.games)} games</span>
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
      <Skeleton className="h-[30rem] rounded-xl" />
    </>
  );
}

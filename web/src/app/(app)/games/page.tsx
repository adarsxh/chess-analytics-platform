import { ChevronLeft, ChevronRight } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { type ReactNode, Suspense } from "react";

import { GamePanel } from "@/components/games/game-panel";
import { GamesTable } from "@/components/games/games-table";
import { MovePanel } from "@/components/moves/move-panel";
import { Panel } from "@/components/panel";
import { games as gameCount, NoGames, ScopeGate, scopeName, StatsHeader } from "@/components/scope-gate";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { owned } from "@/lib/accounts";
import { currentUser, getAnalysis, getGame } from "@/lib/dal";
import { parseFilters } from "@/lib/filters";
import { count } from "@/lib/format";
import { notableMoves, PAGE_SIZE, pages, parseGamesView, RESULTS } from "@/lib/games";
import { moveParam, neighbours, parseMoveRef } from "@/lib/moves";
import { getStats, readable, scopeFor } from "@/lib/stats";
import { myColor } from "@/lib/study";
import { searchString, withParams } from "@/lib/url";
import { cn } from "@/lib/utils";

export const metadata: Metadata = { title: "All games" };

export default function GamesPage({ searchParams }: PageProps<"/games">) {
  return (
    <div className="mx-auto flex max-w-[1400px] flex-col gap-6">
      <Suspense fallback={<PageSkeleton />}>
        <Games searchParams={searchParams} />
      </Suspense>
    </div>
  );
}

async function Games({ searchParams }: { searchParams: PageProps<"/games">["searchParams"] }) {
  const params = await searchParams;
  const filters = parseFilters(params);
  const view = parseGamesView(params);
  const scope = await scopeFor(filters);
  if (!readable(scope)) return <ScopeGate title="All games" filters={filters} scope={scope} />;
  const query = searchString(params);
  const move = parseMoveRef(params);

  const listing = await getStats("games", scope, filters, {
    outcome: view.result === "all" ? "" : view.result,
    limit: PAGE_SIZE,
    offset: (view.page - 1) * PAGE_SIZE,
  });
  if (listing.total === 0 && view.result === "all") return <NoGames title="All games" filters={filters} />;
  const last = pages(listing.total);
  const href = (changes: Record<string, string | null>) => `/games${withParams(query, changes)}`;

  return (
    <>
      <StatsHeader title="All games" filters={filters} subtitle={`${scopeName(scope)} · ${gameCount(listing.total)}`} />
      <Panel
        action={
          <div className="flex rounded-md border p-0.5 text-sm" role="group" aria-label="Result">
            {Object.entries(RESULTS).map(([value, label]) => (
              <Link
                key={value}
                href={href({ result: value === "all" ? null : value, page: null, game: null, move: null })}
                scroll={false}
                aria-current={view.result === value ? "true" : undefined}
                className={cn(
                  "rounded px-3 py-1",
                  view.result === value ? "bg-muted font-medium text-foreground" : "text-muted-foreground hover:text-foreground",
                )}
              >
                {label}
              </Link>
            ))}
          </div>
        }
        title="Games"
      >
        {listing.games.length === 0 ? (
          <p className="text-sm text-muted-foreground">No games here.</p>
        ) : (
          <GamesTable games={listing.games} query={query} open={view.game} showPlatform={scope.kind === "all"} />
        )}
        <div className="flex items-center justify-between gap-3 text-sm text-muted-foreground">
          <span>
            Page {count(Math.min(view.page, last))} of {count(last)} · newest first · open a game to see your errors in it
          </span>
          <div className="flex gap-2">
            <PageLink href={view.page > 1 ? href({ page: view.page === 2 ? null : String(view.page - 1), game: null, move: null }) : null}>
              <ChevronLeft aria-hidden="true" /> Newer
            </PageLink>
            <PageLink href={view.page < last ? href({ page: String(view.page + 1), game: null, move: null }) : null}>
              Older <ChevronRight aria-hidden="true" />
            </PageLink>
          </div>
        </div>
      </Panel>
      {view.game !== null && !move && (
        <GamePanel
          gameId={view.game}
          closeHref={href({ game: null })}
          moveHref={(ply) => href({ move: moveParam({ gameId: view.game!, ply }) })}
        />
      )}
      {move && <GameMovePanel move={move} back={href({ move: null })} href={(ply) => href({ move: moveParam({ gameId: move.gameId, ply }) })} />}
    </>
  );
}

/** A move opened from the game panel: steps through that game's notable moves. */
async function GameMovePanel({ move, back, href }: { move: { gameId: number; ply: number }; back: string; href: (ply: number) => string }) {
  const [game, analysis, me] = await Promise.all([getGame(move.gameId), getAnalysis(move.gameId), currentUser()]);
  const color = game ? (myColor(game, owned(me.players).map((p) => p.username)) ?? "white") : "white";
  const refs = notableMoves(analysis, color).map((m) => ({ gameId: move.gameId, ply: m.ply }));
  const step = neighbours(refs, move);
  return (
    <MovePanel
      move={move}
      closeHref={back}
      previousHref={step.previous && href(step.previous.ply)}
      nextHref={step.next && href(step.next.ply)}
      steps={["Previous", "Next"]}
    />
  );
}

function PageLink({ href, children }: { href: string | null; children: ReactNode }) {
  return href ? (
    <Button variant="outline" size="sm" render={<Link href={href} scroll={false} />}>
      {children}
    </Button>
  ) : (
    <Button variant="outline" size="sm" disabled>
      {children}
    </Button>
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
      <Skeleton className="h-[40rem] rounded-xl" />
    </>
  );
}

import { ChevronLeft, ExternalLink } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { AnalyseGame } from "@/components/games/analyse-game";
import { GameReview } from "@/components/game/game-review";
import { PageHeader } from "@/components/page-header";
import { Panel } from "@/components/panel";
import { Skeleton } from "@/components/ui/skeleton";
import { owned } from "@/lib/accounts";
import { currentUser, getAnalysis, getGame } from "@/lib/dal";
import { dayMonthYear, percent } from "@/lib/format";
import { parsePly, startClock, steps } from "@/lib/review";
import { myColor } from "@/lib/study";

export const metadata: Metadata = { title: "Game" };

const RESULT = { win: "Won", loss: "Lost", draw: "Draw" } as const;

export default function GamePage({ params, searchParams }: PageProps<"/games/[gameId]">) {
  return (
    <div className="mx-auto flex max-w-[1400px] flex-col gap-6">
      <Suspense fallback={<PageSkeleton />}>
        <Game params={params} searchParams={searchParams} />
      </Suspense>
    </div>
  );
}

async function Game({
  params,
  searchParams,
}: {
  params: PageProps<"/games/[gameId]">["params"];
  searchParams: PageProps<"/games/[gameId]">["searchParams"];
}) {
  const { gameId: raw } = await params;
  if (!/^\d{1,12}$/.test(raw)) notFound();
  const gameId = Number(raw);
  const [game, analysis, me, query] = await Promise.all([getGame(gameId), getAnalysis(gameId), currentUser(), searchParams]);
  if (!game) notFound();

  const mine = myColor(game, owned(me.players).map((p) => p.username)) ?? "white";
  const theirs = mine === "white" ? "black" : "white";
  const outcome = game[mine].outcome;
  const analysed = analysis?.status === "succeeded";
  const all = steps(game, analysis, mine);
  const site = game.platform === "lichess" ? "Lichess" : "Chess.com";

  return (
    <>
      <Link href="/games" className="-mb-3 flex items-center gap-1 self-start text-sm text-muted-foreground hover:text-foreground">
        <ChevronLeft className="size-4" aria-hidden="true" /> All games
      </Link>
      <PageHeader
        title={`${RESULT[outcome]} vs ${game[theirs].username}`}
        subtitle={[
          `${game.time_class} ${game.time_control}`,
          dayMonthYear(game.end_time.slice(0, 10)),
          `you played ${mine}`,
          game.opening_name,
          game.termination,
        ]
          .filter(Boolean)
          .join(" · ")}
        actions={
          <div className="flex items-center gap-4">
            {analysed && (
              <dl className="flex gap-4 text-right">
                <Accuracy term="Your accuracy" value={percent(analysis.accuracy[mine])} />
                <Accuracy term="Theirs" value={percent(analysis.accuracy[theirs])} />
              </dl>
            )}
            <a
              href={game.url}
              target="_blank"
              rel="noreferrer"
              className="flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground"
            >
              Game on {site} <ExternalLink className="size-3" aria-hidden="true" />
            </a>
          </div>
        }
      />
      {!analysed && (
        <Panel>
          {analysis && analysis.status !== "failed" ? (
            <p className="text-sm text-muted-foreground">The analysis is running: reload the page in a minute for the graph and your errors.</p>
          ) : (
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p className="text-sm text-muted-foreground">This game isn&apos;t analysed yet: you can step through it, but there are no evaluations.</p>
              <AnalyseGame gameId={game.game_id} />
            </div>
          )}
        </Panel>
      )}
      <Panel>
        <GameReview
          key={game.game_id}
          gameId={game.game_id}
          steps={all}
          me={mine}
          players={{
            white: { name: game.white.username, rating: game.white.rating_after ?? null },
            black: { name: game.black.username, rating: game.black.rating_after ?? null },
          }}
          initialPly={parsePly(query, all.length - 1)}
          startClockMs={startClock(game.time_control)}
          analysed={analysed}
        />
      </Panel>
    </>
  );
}

function Accuracy({ term, value }: { term: string; value: string }) {
  return (
    <div className="flex flex-col">
      <dt className="text-xs text-muted-foreground">{term}</dt>
      <dd className="text-lg font-semibold tabular-nums">{value}</dd>
    </div>
  );
}

function PageSkeleton() {
  return (
    <>
      <div className="flex flex-col gap-2">
        <Skeleton className="h-8 w-72" />
        <Skeleton className="h-4 w-96 max-w-full" />
      </div>
      <Skeleton className="h-[42rem] rounded-xl" />
    </>
  );
}

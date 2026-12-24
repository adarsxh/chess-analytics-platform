import { ChevronLeft, ChevronRight, ExternalLink, Maximize2 } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { ChessBoard } from "@/components/chess-board";
import { ExplainMove } from "@/components/moves/explain-move";
import { MoveSheet } from "@/components/moves/move-sheet";
import { Button } from "@/components/ui/button";
import type { Schemas } from "@/lib/api";
import { owned } from "@/lib/accounts";
import { currentUser, getAnalysis, getGame } from "@/lib/dal";
import { dayMonthYear, percent } from "@/lib/format";
import { clock, LABEL_BY_ID, type MoveLabel, type MoveRef, seconds } from "@/lib/moves";
import { squares } from "@/lib/openings";
import { myColor, studyMove } from "@/lib/study";

const PLAYED = "rgba(240, 138, 60, 0.9)";
const BEST = "rgba(91, 157, 255, 0.9)";

/**
 * One of your moves on the board, in a side panel: the position before it, your move
 * (orange arrow) and the engine's best (blue), what it cost, the clock, and "Show why".
 * "Open in game" shows the same move on the game page.
 */
export async function MovePanel({
  move,
  closeHref,
  previousHref,
  nextHref,
  steps = ["Newer", "Older"],
}: {
  move: MoveRef;
  closeHref: string;
  previousHref: string | null;
  nextHref: string | null;
  steps?: [string, string]; // what Previous / Next mean in the list being stepped through
}) {
  const [game, analysis, me] = await Promise.all([
    getGame(move.gameId),
    getAnalysis(move.gameId),
    currentUser(),
  ]);
  const studied = game && studyMove(game, analysis, move.ply);
  if (!game || !studied) {
    return (
      <MoveSheet title="Move not found" description="The game or move doesn't exist (any more)." closeHref={closeHref}>
        <p className="text-sm text-muted-foreground">Close this panel and pick another move.</p>
      </MoveSheet>
    );
  }

  const mine = myColor(game, owned(me.players).map((p) => p.username)) ?? studied.mover;
  const opponent = mine === "white" ? game.black : game.white;
  const label = studied.label && studied.label !== "forced" ? LABEL_BY_ID[studied.label as MoveLabel] : null;
  const foundBest = studied.best === studied.uci;
  const arrows = [
    ...(studied.best && !foundBest ? [arrow(studied.best, BEST)] : []),
    arrow(studied.uci, foundBest ? BEST : PLAYED),
  ];
  const number = `${studied.moveNumber}${studied.mover === "white" ? "." : "…"}`;
  const result = { win: "Won", loss: "Lost", draw: "Draw" }[outcomeOf(game, mine)];

  return (
    <MoveSheet
      title={`${number} ${studied.san}${label ? ` · ${label.name}` : ""}`}
      description={`vs ${opponent.username}${opponent.rating_after ? ` (${opponent.rating_after})` : ""} · ${game.time_class} · ${dayMonthYear(game.end_time.slice(0, 10))} · ${result}`}
      closeHref={closeHref}
    >
      <ChessBoard id="move-panel" position={studied.fenBefore} boardOrientation={mine} arrows={arrows} allowDragging={false} />
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm">
        <Legend color={foundBest ? BEST : PLAYED} text={`You played ${studied.san}`} />
        {studied.best && !foundBest && <Legend color={BEST} text={`Best: ${studied.bestSan}`} />}
        {foundBest && <span className="text-muted-foreground">That was the engine&apos;s best move.</span>}
      </div>

      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Fact term="Win % lost" value={percent(studied.winLoss, 1)} color={label?.color} />
        <Fact term="Evaluation" value={studied.evalBefore && studied.evalAfter ? `${studied.evalBefore} → ${studied.evalAfter}` : "–"} />
        <Fact term="Thought" value={seconds(studied.thoughtMs)} />
        <Fact term="Clock after" value={clock(studied.clockAfterMs)} />
      </dl>

      {label && ["great", "inaccuracy", "mistake", "blunder"].includes(label.id) && (
        <ExplainMove gameId={game.game_id} ply={studied.ply} />
      )}

      <div className="flex items-center justify-between gap-2 border-t pt-4">
        <div className="flex gap-2">
          <StepLink href={previousHref} label={`${steps[0]} move`}>
            <ChevronLeft aria-hidden="true" /> {steps[0]}
          </StepLink>
          <StepLink href={nextHref} label={`${steps[1]} move`}>
            {steps[1]} <ChevronRight aria-hidden="true" />
          </StepLink>
        </div>
        <div className="flex items-center gap-3">
          <Button variant="outline" size="sm" render={<Link href={`/games/${game.game_id}?ply=${studied.ply}`} />}>
            <Maximize2 aria-hidden="true" /> Open in game
          </Button>
          <a
            href={game.url}
            target="_blank"
            rel="noreferrer"
            className="flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground"
          >
            {game.platform === "lichess" ? "Lichess" : "Chess.com"} <ExternalLink className="size-3" aria-hidden="true" />
          </a>
        </div>
      </div>
    </MoveSheet>
  );
}

function arrow(uci: string, color: string) {
  const [startSquare, endSquare] = squares(uci);
  return { startSquare, endSquare, color };
}

function outcomeOf(game: Schemas["GameDetail"], mine: "white" | "black"): "win" | "loss" | "draw" {
  if (game.result === "draw") return "draw";
  return (game.result === "white_win") === (mine === "white") ? "win" : "loss";
}

function Legend({ color, text }: { color: string; text: string }) {
  return (
    <span className="flex items-center gap-1.5">
      <span className="h-1 w-4 rounded-full" style={{ background: color }} />
      {text}
    </span>
  );
}

function Fact({ term, value, color }: { term: string; value: string; color?: string }) {
  return (
    <div className="flex flex-col gap-0.5 rounded-lg bg-muted px-3 py-2">
      <dt className="text-xs text-muted-foreground">{term}</dt>
      <dd className="text-sm font-semibold tabular-nums" style={color ? { color } : undefined}>
        {value}
      </dd>
    </div>
  );
}

function StepLink({ href, label, children }: { href: string | null; label: string; children: ReactNode }) {
  if (!href) {
    return (
      <Button variant="outline" size="sm" disabled aria-label={label}>
        {children}
      </Button>
    );
  }
  return (
    <Button variant="outline" size="sm" aria-label={label} render={<Link href={href} scroll={false} />}>
      {children}
    </Button>
  );
}

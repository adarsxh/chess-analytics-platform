import { ExternalLink, Maximize2 } from "lucide-react";
import Link from "next/link";

import { ChessBoard } from "@/components/chess-board";
import { AnalyseGame } from "@/components/games/analyse-game";
import { MoveSheet } from "@/components/moves/move-sheet";
import { Button } from "@/components/ui/button";
import { owned } from "@/lib/accounts";
import { currentUser, getAnalysis, getGame } from "@/lib/dal";
import { dayMonthYear, percent } from "@/lib/format";
import { notableMoves } from "@/lib/games";
import { LABEL_BY_ID, type MoveLabel } from "@/lib/moves";
import { myColor } from "@/lib/study";

const RESULT = { win: "Won", loss: "Lost", draw: "Draw" } as const;

/**
 * One game in a side panel: result, opening, both accuracies, the final position, and your
 * Great moves and errors; each opens in the move panel. "Open full game" goes to the game page.
 */
export async function GamePanel({
  gameId,
  closeHref,
  moveHref,
}: {
  gameId: number;
  closeHref: string;
  moveHref: (ply: number) => string;
}) {
  const [game, analysis, me] = await Promise.all([
    getGame(gameId),
    getAnalysis(gameId),
    currentUser(),
  ]);
  if (!game) {
    return (
      <MoveSheet title="Game not found" description="It doesn't exist (any more)." closeHref={closeHref}>
        <p className="text-sm text-muted-foreground">Close this panel and pick another game.</p>
      </MoveSheet>
    );
  }
  const mine = myColor(game, owned(me.players).map((p) => p.username)) ?? "white";
  const theirs = mine === "white" ? "black" : "white";
  const [me_, opponent] = [game[mine], game[theirs]];
  const analysed = analysis?.status === "succeeded";
  const notable = notableMoves(analysis, mine);
  const counts = Object.fromEntries(
    (["great", "inaccuracy", "mistake", "blunder"] as const).map((l) => [l, notable.filter((m) => m.label === l).length]),
  );

  return (
    <MoveSheet
      title={`${RESULT[me_.outcome]} vs ${opponent.username}${opponent.rating_after ? ` (${opponent.rating_after})` : ""}`}
      description={`${game.time_class} ${game.time_control} · ${dayMonthYear(game.end_time.slice(0, 10))} · you played ${mine}${game.opening_name ? ` · ${game.opening_name}` : ""}`}
      closeHref={closeHref}
    >
      <Button size="sm" className="self-start" render={<Link href={`/games/${game.game_id}${notable[0] ? `?ply=${notable[0].ply}` : ""}`} />}>
        <Maximize2 aria-hidden="true" /> Open full game
      </Button>
      <ChessBoard id="game-panel" position={game.final_fen} boardOrientation={mine} allowDragging={false} />
      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Fact term="Your accuracy" value={analysed ? percent(analysis.accuracy[mine]) : "–"} />
        <Fact term="Theirs" value={analysed ? percent(analysis.accuracy[theirs]) : "–"} />
        <Fact term="Rating after" value={me_.rating_after ? String(me_.rating_after) : "–"} />
        <Fact term="Moves" value={String(Math.ceil(game.ply_count / 2))} />
      </dl>

      {!analysis || analysis.status === "failed" ? (
        <div className="flex flex-col gap-2">
          <p className="text-sm text-muted-foreground">This game isn&apos;t analysed yet.</p>
          <AnalyseGame gameId={game.game_id} />
        </div>
      ) : !analysed ? (
        <p className="text-sm text-muted-foreground">The analysis is running: reopen the game in a minute.</p>
      ) : notable.length === 0 ? (
        <p className="text-sm text-muted-foreground">No errors and no Great moves of yours in this game.</p>
      ) : (
        <div className="flex flex-col gap-2">
          <h3 className="text-sm font-semibold">
            Your moves to study
            <span className="ml-2 font-normal text-muted-foreground">
              {plural(counts.great, "great move")} · {plural(counts.blunder, "blunder")} · {plural(counts.mistake, "mistake")} ·{" "}
              {plural(counts.inaccuracy, "inaccuracy", "inaccuracies")}
            </span>
          </h3>
          <ul className="flex flex-col divide-y rounded-lg border">
            {notable.map((m) => {
              const label = LABEL_BY_ID[m.label as MoveLabel];
              return (
                <li key={m.ply}>
                  <Link href={moveHref(m.ply)} scroll={false} className="flex items-center justify-between gap-3 px-3 py-2 text-sm hover:bg-muted">
                    <span className="font-semibold tabular-nums">
                      {Math.ceil(m.ply / 2)}
                      {m.color === "white" ? ". " : "… "}
                      {m.san}
                    </span>
                    <span className="flex items-center gap-3">
                      <span className="text-xs tabular-nums text-muted-foreground">{percent(m.win_loss, 0)} lost</span>
                      <span className="w-20 text-right text-xs font-medium" style={{ color: label.color }}>
                        {label.name}
                      </span>
                    </span>
                  </Link>
                </li>
              );
            })}
          </ul>
        </div>
      )}
      <a href={game.url} target="_blank" rel="noreferrer" className="flex items-center gap-1 self-end text-xs text-muted-foreground hover:text-foreground">
        Game on {game.platform === "lichess" ? "Lichess" : "Chess.com"} <ExternalLink className="size-3" aria-hidden="true" />
      </a>
    </MoveSheet>
  );
}

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

function Fact({ term, value }: { term: string; value: string }) {
  return (
    <div className="flex flex-col gap-0.5 rounded-lg bg-muted px-3 py-2">
      <dt className="text-xs text-muted-foreground">{term}</dt>
      <dd className="text-sm font-semibold tabular-nums">{value}</dd>
    </div>
  );
}

"use client";

import { Chess } from "chess.js";
import { ChevronLeft, RotateCcw } from "lucide-react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useOptimistic, useState, useTransition } from "react";

import { MeterBar, scoreColor, WdlBar } from "@/components/bars";
import { ChessBoard, LAST_MOVE } from "@/components/chess-board";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import type { Schemas } from "@/lib/api-schema-types";
import { count, percent } from "@/lib/format";
import { type Color, explorerParams, MIN_GAMES, moveLabel, squares, withParams } from "@/lib/openings";
import { cn } from "@/lib/utils";

const ARROW = { good: "rgba(91, 157, 255, 0.85)", bad: "rgba(240, 138, 60, 0.85)", few: "rgba(150, 160, 175, 0.7)" };

/**
 * Walk through your own games' openings: the board, the line so far, and every move played
 * next with how often and how you scored. Pick a move in the table or drag it on the board.
 */
export function OpeningExplorer({ data }: { data: Schemas["Explorer"] }) {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const [pending, startTransition] = useTransition();
  const [fen, setFen] = useOptimistic(data.fen);
  const [notice, setNotice] = useState<string | null>(null);
  const [hovered, setHovered] = useState<string | null>(null);

  const line = data.moves.map((m) => m.uci);
  const atLimit = line.length >= data.depth_limit;
  const turn = data.fen.split(" ")[1] === "w" ? "w" : "b";

  const go = (color: Color, next: string[], nextFen?: string) => {
    setNotice(null);
    setHovered(null);
    startTransition(() => {
      if (nextFen) setFen(nextFen);
      router.push(`${pathname}${withParams(params, explorerParams(color, next))}`, { scroll: false });
    });
  };

  const play = (uci: string) => {
    const board = new Chess(data.fen);
    const [from, to] = squares(uci);
    board.move({ from, to, promotion: uci[4] ?? "q" });
    go(data.color, [...line, uci], board.fen());
  };

  const back = () => line.length > 0 && go(data.color, line.slice(0, -1));

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "ArrowLeft" || event.target instanceof HTMLInputElement) return;
      if (line.length > 0) go(data.color, line.slice(0, -1));
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const onPieceDrop = ({ sourceSquare, targetSquare }: { sourceSquare: string; targetSquare: string | null }) => {
    if (!targetSquare || atLimit) return false;
    const played = data.next.find((n) => n.uci.startsWith(sourceSquare + targetSquare));
    if (played) {
      play(played.uci);
      return true;
    }
    try {
      const move = new Chess(data.fen).move({ from: sourceSquare, to: targetSquare, promotion: "q" });
      setNotice(`${move.san} never came up here in your games.`);
    } catch {
      // Illegal: the piece goes back.
    }
    return false;
  };

  const shown = hovered ? data.next.filter((n) => n.uci === hovered) : data.next.slice(0, 3);
  const arrows = pending
    ? []
    : shown.map((n) => {
        const [startSquare, endSquare] = squares(n.uci);
        const score = Number(n.score_percent ?? 50);
        const color = n.games < MIN_GAMES ? ARROW.few : score >= 50 ? ARROW.good : ARROW.bad;
        return { startSquare, endSquare, color };
      });
  const last = line.at(-1);
  const squareStyles = last && !pending ? Object.fromEntries(squares(last).map((s) => [s, LAST_MOVE])) : {};

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,460px)_1fr]">
      <div className="flex flex-col gap-3">
        <ChessBoard
          id="explorer"
          position={fen}
          boardOrientation={data.color}
          arrows={arrows}
          squareStyles={squareStyles}
          canDragPiece={({ piece }) => !atLimit && !pending && piece.pieceType.startsWith(turn)}
          onPieceDrop={onPieceDrop}
        />
        <div className="flex gap-2">
          <Button variant="outline" size="sm" onClick={back} disabled={line.length === 0}>
            <ChevronLeft aria-hidden="true" /> Back
          </Button>
          <Button variant="outline" size="sm" onClick={() => go(data.color, [])} disabled={line.length === 0}>
            <RotateCcw aria-hidden="true" /> Start position
          </Button>
        </div>
      </div>

      <div className={cn("flex min-w-0 flex-col gap-4 transition-opacity", pending && "opacity-60")}>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <ToggleGroup
            aria-label="Your colour"
            variant="outline"
            spacing={0}
            value={[data.color]}
            onValueChange={(value) => value[0] && value[0] !== data.color && go(value[0] as Color, [])}
          >
            <ToggleGroupItem value="white" className="h-8 px-3">As White</ToggleGroupItem>
            <ToggleGroupItem value="black" className="h-8 px-3">As Black</ToggleGroupItem>
          </ToggleGroup>
          <div className="flex items-center gap-3 text-sm">
            <span className="text-muted-foreground">{count(data.games)} games</span>
            <span className={cn("font-semibold tabular-nums", scoreColor(Number(data.score_percent ?? 50)))}>
              {percent(data.score_percent, 0)} score
            </span>
          </div>
        </div>

        <nav aria-label="Line" className="flex flex-wrap items-center gap-1 text-sm">
          <LineStep label="Start" current={line.length === 0} onClick={() => go(data.color, [])} />
          {data.moves.map((m, ply) => (
            <LineStep
              key={ply}
              label={ply % 2 === 0 ? moveLabel(ply, m.san) : m.san}
              current={ply === line.length - 1}
              onClick={() => go(data.color, line.slice(0, ply + 1))}
            />
          ))}
        </nav>
        <WdlBar wins={data.wins} draws={data.draws} losses={data.losses} />

        {data.next.length === 0 ? (
          <p className="rounded-lg border border-dashed p-6 text-center text-sm text-muted-foreground">
            {atLimit
              ? `The explorer stops after move ${data.depth_limit / 2}.`
              : "No game of yours went further than this."}
          </p>
        ) : (
          <>
            <p className="text-sm text-muted-foreground">
              {data.your_turn ? "Your move: what you played here." : "Their move: what your opponents played here."}
            </p>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Move</TableHead>
                  <TableHead className="text-right">Games</TableHead>
                  <TableHead className="w-[28%]">Played</TableHead>
                  <TableHead className="text-right">Your score</TableHead>
                  <TableHead className="w-[22%]">W / D / L</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.next.map((n) => {
                  const few = n.games < MIN_GAMES;
                  const share = Number(n.share_percent);
                  return (
                    <TableRow
                      key={n.uci}
                      tabIndex={0}
                      aria-label={`Play ${n.san}`}
                      className={cn("cursor-pointer", few && "text-muted-foreground")}
                      onClick={() => play(n.uci)}
                      onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), play(n.uci))}
                      onMouseEnter={() => setHovered(n.uci)}
                      onMouseLeave={() => setHovered(null)}
                      onFocus={() => setHovered(n.uci)}
                      onBlur={() => setHovered(null)}
                    >
                      <TableCell className="font-semibold">
                        {moveLabel(line.length, n.san)}
                        {few && <span title={`Fewer than ${MIN_GAMES} games`}> ·</span>}
                      </TableCell>
                      <TableCell className="text-right tabular-nums">{count(n.games)}</TableCell>
                      <TableCell>
                        <div className="flex items-center gap-2">
                          <MeterBar value={share} label={`${share.toFixed(0)}% of games`} />
                          <span className="w-9 text-right text-xs tabular-nums text-muted-foreground">{share.toFixed(0)}%</span>
                        </div>
                      </TableCell>
                      <TableCell className={cn("text-right font-medium tabular-nums", !few && scoreColor(Number(n.score_percent ?? 50)))}>
                        {percent(n.score_percent, 0)}
                      </TableCell>
                      <TableCell>
                        <WdlBar wins={n.wins} draws={n.draws} losses={n.losses} />
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          </>
        )}
        <p className="text-xs text-muted-foreground" role={notice ? "status" : undefined}>
          {notice ?? `Pick a move or drag it on the board; ← goes back. Moves marked · have fewer than ${MIN_GAMES} games.`}
        </p>
      </div>
    </div>
  );
}

function LineStep({ label, current, onClick }: { label: string; current: boolean; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-current={current ? "step" : undefined}
      className={cn(
        "rounded px-1.5 py-0.5 tabular-nums hover:bg-muted",
        current ? "bg-primary/15 font-semibold text-foreground" : "text-muted-foreground",
      )}
    >
      {label}
    </button>
  );
}

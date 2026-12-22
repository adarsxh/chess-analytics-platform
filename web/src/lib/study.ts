/**
 * One of your moves, ready to study: the position before it, what you played, what the
 * engine preferred, and the evaluation before and after, from your side. Pure.
 */
import { Chess } from "chess.js";

import type { Schemas } from "@/lib/api-schema-types";

export type Color = "white" | "black";

export type StudiedMove = {
  ply: number;
  moveNumber: number;
  mover: Color;
  fenBefore: string;
  san: string;
  uci: string;
  best: string | null; // the engine's best move (UCI), when analysed
  bestSan: string | null;
  label: Schemas["ClassifiedMove"]["label"] | null;
  winLoss: number | null;
  evalBefore: string | null;
  evalAfter: string | null;
  thoughtMs: number | null;
  clockAfterMs: number | null;
};

/** Null when the game has no such move. */
export function studyMove(
  game: Schemas["GameDetail"],
  analysis: Schemas["GameAnalysisResponse"] | null,
  ply: number,
): StudiedMove | null {
  const move = game.moves.find((m) => m.ply === ply);
  if (!move) return null;
  const fenBefore = ply === 1 ? game.initial_fen : (game.moves.find((m) => m.ply === ply - 1)?.fen_after ?? null);
  if (!fenBefore) return null;
  const mover: Color = fenBefore.split(" ")[1] === "b" ? "black" : "white";
  const fullmove = Number(fenBefore.split(" ")[5] ?? 1);
  const usable = analysis?.status === "succeeded" ? analysis : null;
  const classified = usable?.moves.find((m) => m.ply === ply) ?? null;
  const at = (p: number) => usable?.positions.find((x) => x.ply === p) ?? null;
  const before = at(ply - 1);
  const after = at(ply);
  return {
    ply,
    moveNumber: Number.isFinite(fullmove) ? fullmove : Math.ceil(ply / 2),
    mover,
    fenBefore,
    san: move.san,
    uci: move.uci,
    best: before?.best_move_uci ?? null,
    bestSan: before?.best_move_uci ? sanOf(fenBefore, before.best_move_uci) : null,
    label: classified?.label ?? null,
    winLoss: classified ? Number(classified.win_loss) : null,
    evalBefore: before ? evaluation(before, mover) : null,
    evalAfter: after ? evaluation(after, mover) : null,
    thoughtMs: move.time_spent_ms,
    clockAfterMs: move.clock_ms,
  };
}

/** A UCI move in SAN ("g1f3" → "Nf3"); the UCI itself if it isn't legal there. */
export function sanOf(fen: string, uci: string): string {
  try {
    return new Chess(fen).move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] }).san;
  } catch {
    return uci;
  }
}

/** The engine's evaluation from `side`'s point of view: "+1.2", "−0.4", "Mate in 3", "Mated in 2". */
export function evaluation(position: Schemas["EvaluatedPosition"], side: Color): string {
  const sign = side === "white" ? 1 : -1;
  if (position.mate_in !== null) {
    if (position.mate_in === 0) return "Checkmate";
    const mate = position.mate_in * sign;
    return mate > 0 ? `Mate in ${mate}` : `Mated in ${-mate}`;
  }
  if (position.score_cp === null) return "–";
  const raw = (position.score_cp * sign) / 100;
  const pawns = (Math.sign(raw) * Math.round(Math.abs(raw) * 10)) / 10; // to 0.1, ties away from 0: no "−0.0"
  return `${pawns > 0 ? "+" : pawns < 0 ? "−" : ""}${Math.abs(pawns).toFixed(1)}`;
}

/** The colour the user played in the game, from their linked accounts' usernames. */
export function myColor(game: Schemas["GameDetail"], usernames: string[]): Color | null {
  const mine = new Set(usernames.map((u) => u.toLowerCase()));
  if (mine.has(game.white.username.toLowerCase())) return "white";
  if (mine.has(game.black.username.toLowerCase())) return "black";
  return null;
}

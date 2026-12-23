/**
 * The game page's logic (pure): every position of one game with what the engine thought of
 * it, from your side, ready to step through (?ply=N). Labels only on your moves: the app
 * judges your play, not your opponents'.
 */
import { Chess } from "chess.js";

import type { Schemas } from "@/lib/api-schema-types";
import { NOTABLE } from "@/lib/games";
import { type Color, evaluation, sanOf } from "@/lib/study";

// Same curve as the classifier (Lichess's fit; classification/moves.py).
const WIN_CURVE_SLOPE = 0.00368208;
const CP_CLAMP = 1000;
const LINE_LENGTH = 8; // engine moves shown

type Position = Schemas["EvaluatedPosition"];

export type Step = {
  ply: number; // 0 = the start position
  fen: string; // after this ply
  san: string | null; // the move that led here (null at the start)
  uci: string | null;
  mover: Color | null;
  mine: boolean; // you played the move that led here
  label: Schemas["ClassifiedMove"]["label"] | null; // only on your moves
  winLoss: number | null; // your win % lost by it (your moves only)
  bestBefore: string | null; // what the engine wanted instead (SAN), when it differs
  win: number | null; // your win chance here, 0–100
  eval: string | null; // "+1.2" from your side
  line: string[]; // the engine's best continuation from here, in SAN
  bestUci: string | null; // its first move
  thoughtMs: number | null;
  clockMs: number | null; // the mover's clock after the move
};

/** White's win chance (0–100) for an engine score from White's side. Mate 0 = the side to move is mated. */
export function whiteWin(scoreCp: number | null, mateIn: number | null, whiteToMove: boolean): number | null {
  if (mateIn !== null) return mateIn === 0 ? (whiteToMove ? 0 : 100) : mateIn > 0 ? 100 : 0;
  if (scoreCp === null) return null;
  const cp = Math.max(-CP_CLAMP, Math.min(CP_CLAMP, scoreCp));
  return 50 + 50 * (2 / (1 + Math.exp(-WIN_CURVE_SLOPE * cp)) - 1);
}

/** Your win chance (0–100) in an evaluated position; scores are from White's side. */
export function winChance(position: Position, side: Color): number | null {
  const white = whiteWin(position.score_cp, position.mate_in, position.ply % 2 === 0); // even ply: White to move
  if (white === null) return null;
  return side === "white" ? white : 100 - white;
}

/** The engine's line (UCI) as SAN from `fen`, stopping at the first move that isn't legal. */
export function lineSan(fen: string, pv: string[], max = LINE_LENGTH): string[] {
  const board = new Chess(fen);
  const out: string[] = [];
  for (const uci of pv.slice(0, max)) {
    try {
      out.push(board.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] }).san);
    } catch {
      break;
    }
  }
  return out;
}

/** Every position of the game, from the start (ply 0) to the end. */
export function steps(game: Schemas["GameDetail"], analysis: Schemas["GameAnalysisResponse"] | null, me: Color): Step[] {
  const usable = analysis?.status === "succeeded" ? analysis : null;
  const positions = new Map(usable?.positions.map((p) => [p.ply, p]) ?? []);
  const verdicts = new Map(usable?.moves.map((m) => [m.ply, m]) ?? []);
  const moves = [...game.moves].sort((a, b) => a.ply - b.ply);

  const at = (ply: number, fen: string) => {
    const p = positions.get(ply);
    const line = p ? lineSan(fen, p.pv_uci.length ? p.pv_uci : p.best_move_uci ? [p.best_move_uci] : []) : [];
    return {
      win: p ? winChance(p, me) : null,
      eval: p ? evaluation(p, me) : null,
      line,
      bestUci: line.length ? (p?.pv_uci[0] ?? p?.best_move_uci ?? null) : null,
    };
  };

  const out: Step[] = [
    {
      ply: 0, fen: game.initial_fen, san: null, uci: null, mover: null, mine: false, label: null, winLoss: null,
      bestBefore: null, thoughtMs: null, clockMs: null, ...at(0, game.initial_fen),
    },
  ];
  for (const move of moves) {
    const before = out[out.length - 1];
    const mover: Color = before.fen.split(" ")[1] === "b" ? "black" : "white";
    const mine = mover === me;
    const verdict = mine ? verdicts.get(move.ply) : undefined;
    const best = positions.get(move.ply - 1)?.best_move_uci ?? null;
    out.push({
      ply: move.ply,
      fen: move.fen_after,
      san: move.san,
      uci: move.uci,
      mover,
      mine,
      label: verdict?.label ?? null,
      winLoss: verdict ? Number(verdict.win_loss) : null,
      bestBefore: mine && best && best !== move.uci ? sanOf(before.fen, best) : null,
      thoughtMs: move.time_spent_ms,
      clockMs: move.clock_ms,
      ...at(move.ply, move.fen_after),
    });
  }
  return out;
}

/** The ply in the URL (?ply=12), kept inside the game; the start when missing. */
export function parsePly(params: Record<string, string | string[] | undefined>, last: number): number {
  const raw = params.ply;
  if (typeof raw !== "string" || !/^\d{1,4}$/.test(raw)) return 0;
  return Math.min(Number(raw), last);
}

/** Plies of your Great moves and errors, in order: the ones worth jumping between. */
export const notablePlies = (all: Step[]) =>
  all.filter((s) => s.mine && s.label && (NOTABLE as readonly string[]).includes(s.label)).map((s) => s.ply);

/** The next (or previous) notable ply after `ply`, or null. */
export function jump(notable: number[], ply: number, direction: 1 | -1): number | null {
  return (direction === 1 ? notable.find((p) => p > ply) : notable.findLast((p) => p < ply)) ?? null;
}

/** The starting clock of a time control ("600+5" → 600 000 ms); null for daily games. */
export function startClock(timeControl: string): number | null {
  const match = /^(\d+)(\+\d+)?$/.exec(timeControl);
  return match ? Number(match[1]) * 1000 : null;
}

/** Each side's clock at `ply`: the time left after their last move so far. */
export function clocksAt(all: Step[], ply: number, start: number | null = null): Record<Color, number | null> {
  const clocks: Record<Color, number | null> = { white: start, black: start };
  for (const s of all.slice(1, ply + 1)) if (s.mover) clocks[s.mover] = s.clockMs;
  return clocks;
}

/** Annotation glyph for a label, as on chess sites. */
export const GLYPH: Partial<Record<Schemas["ClassifiedMove"]["label"], string>> = {
  great: "!!",
  inaccuracy: "?!",
  mistake: "?",
  blunder: "??",
};

/** A line of SAN moves from `fen` with move numbers: "13. Qd2 Nc6 14. O-O" or "13… Nc6 14. O-O". */
export function numbered(fen: string, sans: string[]): string {
  const [, turn, , , , full] = fen.split(" ");
  let number = Number(full) || 1;
  let white = turn !== "b";
  return sans
    .map((san, i) => {
      const text = white ? `${number}. ${san}` : i === 0 ? `${number}… ${san}` : san;
      if (!white) number += 1;
      white = !white;
      return text;
    })
    .join(" ");
}

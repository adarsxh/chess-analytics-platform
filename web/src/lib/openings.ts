/**
 * Openings page logic (pure: server and client). The explorer's state lives in the URL
 * (?color=&line=e2e4,e7e5) like the filters, so a line can be reloaded, shared and stepped
 * back through with the browser's Back button.
 */
import type { Schemas } from "@/lib/api-schema-types";

export type Color = "white" | "black";
export type Grouping = "family" | "name";

type Params = Record<string, string | string[] | undefined>;

/** The explorer goes this many half-moves deep at most (the API's `depth_limit`). */
export const MAX_LINE = 30;
/** Below this many games a score is mostly noise: tables mark it, standouts skip it. */
export const MIN_GAMES = 5;
/** Best and weakest openings need more: 83% from 6 games is mostly luck. */
export const STANDOUT_MIN_GAMES = 10;

const UCI = /^[a-h][1-8][a-h][1-8][qrbn]?$/;

export type OpeningsView = { color: Color; line: string[]; group: Grouping };

export function parseOpeningsView(params: Params): OpeningsView {
  const line = typeof params.line === "string" ? params.line.split(",") : [];
  const valid = line.every((m) => UCI.test(m)) ? line.slice(0, MAX_LINE) : [];
  return {
    color: params.color === "black" ? "black" : "white",
    line: valid,
    group: params.group === "name" ? "name" : "family",
  };
}

/**
 * The current URL with some parameters changed (`null` removes one); the filters and
 * anything else stay. Defaults are left out so URLs stay short.
 */
export function withParams(current: string | URLSearchParams, changes: Record<string, string | null>): string {
  const query = new URLSearchParams(current);
  for (const [key, value] of Object.entries(changes)) {
    if (value === null || value === "") query.delete(key);
    else query.set(key, value);
  }
  const text = query.toString();
  return text ? `?${text}` : "";
}

/** The explorer at a line: `line` is null at the start position, `color` white by default. */
export function explorerParams(color: Color, line: string[]): Record<string, string | null> {
  return { color: color === "white" ? null : color, line: line.length ? line.join(",") : null };
}

/** "3. Bb5" for White's move, "3… a6" for Black's: `ply` counts from 0 at the start. */
export function moveLabel(ply: number, san: string): string {
  const number = Math.floor(ply / 2) + 1;
  return ply % 2 === 0 ? `${number}. ${san}` : `${number}… ${san}`;
}

/** "1. e4 e5 2. Nf3", or "Start position". */
export function lineText(moves: { san: string }[]): string {
  if (moves.length === 0) return "Start position";
  return moves.map((m, ply) => (ply % 2 === 0 ? `${ply / 2 + 1}. ${m.san}` : m.san)).join(" ");
}

export type Standout = { opening: Schemas["OpeningStats"]; score: number };

/**
 * The best and weakest scoring openings of one colour, among those with enough games to
 * mean something. The weakest is left out when it is also the best (one opening only).
 */
export function standouts(
  openings: Schemas["OpeningStats"][],
  color: Color,
  minGames = STANDOUT_MIN_GAMES,
): { best: Standout | null; worst: Standout | null } {
  const ranked = openings
    .filter((o) => o.color === color && o.games >= minGames && o.score_percent !== null)
    .map((opening) => ({ opening, score: Number(opening.score_percent) }))
    .sort((a, b) => b.score - a.score || b.opening.games - a.opening.games);
  const best = ranked[0] ?? null;
  const worst = ranked.length > 1 ? ranked[ranked.length - 1] : null;
  return { best, worst };
}

/** Squares of a UCI move, for highlighting: "e2e4" → ["e2", "e4"]. */
export function squares(uci: string): [string, string] {
  return [uci.slice(0, 2), uci.slice(2, 4)];
}

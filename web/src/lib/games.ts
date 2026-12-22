/**
 * All games page logic (pure): the result filter, page and opened game in the URL
 * (?result=loss&page=2&game=8672), and the moves worth a look in one game.
 */
import type { Schemas } from "@/lib/api-schema-types";

export const PAGE_SIZE = 50;
export const RESULTS = { all: "All", win: "Wins", loss: "Losses", draw: "Draws" } as const;
export type ResultChoice = keyof typeof RESULTS;

type Params = Record<string, string | string[] | undefined>;

export type GamesView = { result: ResultChoice; page: number; game: number | null };

export function parseGamesView(params: Params): GamesView {
  const result = typeof params.result === "string" && params.result in RESULTS ? (params.result as ResultChoice) : "all";
  const page = typeof params.page === "string" && /^\d{1,5}$/.test(params.page) ? Math.max(1, Number(params.page)) : 1;
  const game = typeof params.game === "string" && /^\d{1,12}$/.test(params.game) ? Number(params.game) : null;
  return { result, page, game };
}

export const pages = (total: number) => Math.max(1, Math.ceil(total / PAGE_SIZE));

/** Labels worth studying, in the order a game panel lists them. */
export const NOTABLE = ["great", "blunder", "mistake", "inaccuracy"] as const;

/** The player's Great moves and errors in one game, in move order. */
export function notableMoves(
  analysis: Schemas["GameAnalysisResponse"] | null,
  color: "white" | "black",
): Schemas["ClassifiedMove"][] {
  if (analysis?.status !== "succeeded") return [];
  return analysis.moves.filter((m) => m.color === color && (NOTABLE as readonly string[]).includes(m.label));
}

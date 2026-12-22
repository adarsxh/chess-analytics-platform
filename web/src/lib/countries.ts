/** Opponents page logic (pure): the minimum games per country, flags, and the overall score. */
import type { Schemas } from "@/lib/api-schema-types";

export const MIN_GAMES_CHOICES = [1, 5, 10, 20, 50] as const;
export const DEFAULT_MIN_GAMES = 10;

export function parseMinGames(value: unknown): number {
  const n = Number(value);
  return (MIN_GAMES_CHOICES as readonly number[]).includes(n) ? n : DEFAULT_MIN_GAMES;
}

/** The flag emoji of an ISO 3166-1 alpha-2 code; none for Chess.com's own (XE England…). */
export function flag(code: string): string {
  if (!/^[A-Z]{2}$/.test(code) || code.startsWith("X")) return "";
  return String.fromCodePoint(...[...code].map((c) => 0x1f1e6 + c.charCodeAt(0) - 65));
}

/** Your score over every game with a known country: the chart's reference line. */
export function overallScore(rows: Schemas["CountryStats"][]): number | null {
  const games = rows.reduce((sum, r) => sum + r.games, 0);
  if (!games) return null;
  const points = rows.reduce((sum, r) => sum + r.wins + r.draws / 2, 0);
  return Math.round((points * 1000) / games) / 10;
}

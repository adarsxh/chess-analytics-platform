import { describe, expect, it } from "vitest";

import { flag, overallScore, parseMinGames } from "@/lib/countries";

describe("countries", () => {
  it("reads the minimum games, 10 by default", () => {
    expect([parseMinGames("5"), parseMinGames("7"), parseMinGames(undefined)]).toEqual([5, 10, 10]);
  });

  it("draws flags for ISO codes only", () => {
    expect(flag("IN")).toBe("🇮🇳");
    expect(flag("XE")).toBe("");
    expect(flag("in")).toBe("");
  });

  it("scores all games with a known country together", () => {
    const row = (games: number, wins: number, draws: number) => ({ games, wins, draws }) as never;
    expect(overallScore([row(10, 5, 2), row(10, 2, 0)])).toBe(40);
    expect(overallScore([])).toBeNull();
  });
});

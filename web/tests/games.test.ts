import { describe, expect, it } from "vitest";

import { notableMoves, pages, parseGamesView } from "@/lib/games";

describe("parseGamesView", () => {
  it("defaults to all results, page 1 and no game open", () => {
    expect(parseGamesView({})).toEqual({ result: "all", page: 1, game: null });
  });

  it("reads the result, page and game, and ignores anything else", () => {
    expect(parseGamesView({ result: "loss", page: "3", game: "8672" })).toEqual({ result: "loss", page: 3, game: 8672 });
    expect(parseGamesView({ result: "lost", page: "-1", game: "x" })).toEqual({ result: "all", page: 1, game: null });
    expect(parseGamesView({ page: "0" }).page).toBe(1);
  });
});

describe("pages", () => {
  it("counts pages of 50, at least one", () => {
    expect([pages(0), pages(50), pages(51)]).toEqual([1, 1, 2]);
  });
});

describe("notableMoves", () => {
  const move = (ply: number, color: string, label: string) => ({ ply, color, label, san: "x", uci: "a1a2", win_loss: "0" });
  const analysis = {
    status: "succeeded",
    moves: [move(1, "white", "great"), move(2, "black", "blunder"), move(3, "white", "best"), move(5, "white", "mistake")],
  } as never;

  it("keeps the player's Great moves and errors only", () => {
    expect(notableMoves(analysis, "white").map((m) => m.ply)).toEqual([1, 5]);
  });

  it("is empty without a finished analysis", () => {
    expect(notableMoves(null, "white")).toEqual([]);
    expect(notableMoves({ status: "running", moves: [] } as never, "white")).toEqual([]);
  });
});

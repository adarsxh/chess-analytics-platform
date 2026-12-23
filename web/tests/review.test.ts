import { describe, expect, it } from "vitest";

import { clocksAt, jump, lineSan, notablePlies, numbered, parsePly, startClock, steps, winChance } from "@/lib/review";

const START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";
const AFTER_E4 = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1";
const AFTER_E5 = "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2";
const AFTER_NF3 = "rnbqkbnr/pppp1ppp/8/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R b KQkq - 1 2";

const game = {
  initial_fen: START,
  moves: [
    { ply: 2, san: "e5", uci: "e7e5", fen_after: AFTER_E5, clock_ms: 590_000, time_spent_ms: 10_000 },
    { ply: 1, san: "e4", uci: "e2e4", fen_after: AFTER_E4, clock_ms: 598_000, time_spent_ms: 2_000 },
    { ply: 3, san: "Nf3", uci: "g1f3", fen_after: AFTER_NF3, clock_ms: 596_000, time_spent_ms: 2_000 },
  ],
} as never;

const position = (ply: number, score_cp: number | null, best: string | null, pv: string[] = [], mate_in: number | null = null) =>
  ({ ply, score_cp, mate_in, best_move_uci: best, pv_uci: pv, depth: 20 }) as never;

const analysis = {
  status: "succeeded",
  moves: [
    { ply: 1, color: "white", san: "e4", uci: "e2e4", label: "best", win_loss: "0.0" },
    { ply: 2, color: "black", san: "e5", uci: "e7e5", label: "blunder", win_loss: "35.0" },
    { ply: 3, color: "white", san: "Nf3", uci: "g1f3", label: "mistake", win_loss: "22.5" },
  ],
  positions: [
    position(0, 20, "e2e4", ["e2e4", "e7e5", "g1f3"]),
    position(1, 30, "c7c5"),
    position(2, 25, "g1f3"),
    position(3, 30, "b8c6", ["b8c6", "zzzz", "f8c5"]),
  ],
} as never;

describe("steps", () => {
  const all = steps(game, analysis, "black");

  it("has the start and every move in order", () => {
    expect(all.map((s) => s.san)).toEqual([null, "e4", "e5", "Nf3"]);
    expect(all.map((s) => s.fen)).toEqual([START, AFTER_E4, AFTER_E5, AFTER_NF3]);
  });

  it("labels only your moves and says what the engine wanted", () => {
    expect(all.map((s) => s.label)).toEqual([null, null, "blunder", null]);
    expect(all[2]).toMatchObject({ mine: true, mover: "black", winLoss: 35, bestBefore: "c5" });
    expect(all[3]).toMatchObject({ mine: false, bestBefore: null, winLoss: null });
  });

  it("speaks from your side and turns the engine line into SAN, up to the first bad move", () => {
    expect(all[0]).toMatchObject({ eval: "−0.2", line: ["e4", "e5", "Nf3"], bestUci: "e2e4" });
    expect(all[3]).toMatchObject({ line: ["Nc6"], bestUci: "b8c6" });
    expect(all[1].line).toEqual(["c5"]); // no pv: the best move alone
    expect(all[2].win).toBeLessThan(50);
  });

  it("works without an analysis", () => {
    const bare = steps(game, null, "white");
    expect(bare).toHaveLength(4);
    expect(bare[1]).toMatchObject({ label: null, win: null, eval: null, line: [], bestUci: null });
  });
});

describe("winChance", () => {
  it("is 50% at equality and follows the side", () => {
    expect(winChance(position(0, 0, null), "white")).toBe(50);
    expect(winChance(position(0, 300, null), "white")).toBeCloseTo(75.2, 0);
    expect(winChance(position(0, 300, null), "black")).toBeCloseTo(24.8, 0);
  });

  it("handles mates, including the side to move being mated", () => {
    expect(winChance(position(5, null, null, [], 2), "white")).toBe(100);
    expect(winChance(position(5, null, null, [], -2), "white")).toBe(0);
    expect(winChance(position(5, null, null, [], 0), "white")).toBe(100); // after ply 5 Black is to move, and mated
    expect(winChance(position(6, null, null, [], 0), "white")).toBe(0);
    expect(winChance(position(6, null, null), "white")).toBeNull();
  });
});

describe("lineSan", () => {
  it("stops at the limit", () => {
    expect(lineSan(START, ["e2e4", "e7e5", "g1f3"], 2)).toEqual(["e4", "e5"]);
  });
});

describe("parsePly", () => {
  it("reads the ply and keeps it inside the game", () => {
    expect(parsePly({ ply: "2" }, 3)).toBe(2);
    expect(parsePly({ ply: "99" }, 3)).toBe(3);
    expect(parsePly({ ply: "-1" }, 3)).toBe(0);
    expect(parsePly({}, 3)).toBe(0);
  });
});

describe("notable moves and jumping", () => {
  const all = steps(game, analysis, "white");
  it("lists your notable plies and jumps between them", () => {
    expect(notablePlies(all)).toEqual([3]);
    expect(jump([3, 9, 20], 9, 1)).toBe(20);
    expect(jump([3, 9, 20], 9, -1)).toBe(3);
    expect(jump([3, 9, 20], 20, 1)).toBeNull();
  });

  it("gives each side's clock after their last move", () => {
    expect(clocksAt(all, 0)).toEqual({ white: null, black: null });
    expect(clocksAt(all, 2)).toEqual({ white: 598_000, black: 590_000 });
    expect(clocksAt(all, 3)).toEqual({ white: 596_000, black: 590_000 });
    expect(clocksAt(all, 1, 600_000)).toEqual({ white: 598_000, black: 600_000 });
  });

  it("reads the starting clock from the time control", () => {
    expect(startClock("600")).toBe(600_000);
    expect(startClock("180+2")).toBe(180_000);
    expect(startClock("1/86400")).toBeNull();
  });
});

describe("numbered", () => {
  it("numbers a line from either side", () => {
    expect(numbered(START, ["e4", "e5", "Nf3"])).toBe("1. e4 e5 2. Nf3");
    expect(numbered(AFTER_E4, ["e5", "Nf3", "Nc6"])).toBe("1… e5 2. Nf3 Nc6");
    expect(numbered(START, [])).toBe("");
  });
});

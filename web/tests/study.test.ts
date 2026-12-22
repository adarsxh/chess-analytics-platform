import { describe, expect, it } from "vitest";

import { evaluation, myColor, studyMove } from "@/lib/study";

const START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";
const AFTER_E4 = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1";
const AFTER_E5 = "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2";

const game = {
  initial_fen: START,
  white: { username: "Someone" },
  black: { username: "Me_Here" },
  moves: [
    { ply: 1, san: "e4", uci: "e2e4", fen_after: AFTER_E4, clock_ms: 598_000, time_spent_ms: 2_000 },
    { ply: 2, san: "e5", uci: "e7e5", fen_after: AFTER_E5, clock_ms: 590_000, time_spent_ms: 10_000 },
  ],
} as never;

const position = (ply: number, score_cp: number | null, mate_in: number | null = null, best = "g1f3") =>
  ({ ply, score_cp, mate_in, best_move_uci: best, pv_uci: [], depth: 20 }) as never;

const analysis = {
  status: "succeeded",
  moves: [{ ply: 2, color: "black", san: "e5", uci: "e7e5", label: "best", win_loss: "0.4" }],
  positions: [position(0, 20), position(1, 30, null, "c7c5"), position(2, 25)],
} as never;

describe("studyMove", () => {
  it("gives the position before the move, from the mover's side", () => {
    const move = studyMove(game, analysis, 2)!;
    expect(move).toMatchObject({ mover: "black", moveNumber: 1, fenBefore: AFTER_E4, san: "e5", best: "c7c5", bestSan: "c5" });
    expect(move).toMatchObject({ label: "best", winLoss: 0.4, evalBefore: "−0.3", evalAfter: "−0.3", thoughtMs: 10_000 });
  });

  it("uses the game's start position for the first move", () => {
    expect(studyMove(game, analysis, 1)?.fenBefore).toBe(START);
  });

  it("works without an analysis, and gives null for a move that doesn't exist", () => {
    expect(studyMove(game, null, 2)).toMatchObject({ best: null, label: null, evalBefore: null });
    expect(studyMove(game, analysis, 9)).toBeNull();
  });
});

describe("evaluation", () => {
  it("speaks from the given side", () => {
    expect(evaluation(position(0, 120), "white")).toBe("+1.2");
    expect(evaluation(position(0, 120), "black")).toBe("−1.2");
    expect(evaluation(position(0, 3), "black")).toBe("0.0");
    expect(evaluation(position(0, null, 3), "black")).toBe("Mated in 3");
    expect(evaluation(position(0, null, -2), "black")).toBe("Mate in 2");
    expect(evaluation(position(0, null, 0), "white")).toBe("Checkmate");
  });
});

describe("myColor", () => {
  it("finds the user's side by username, ignoring case", () => {
    expect(myColor(game, ["me_here"])).toBe("black");
    expect(myColor(game, ["nobody"])).toBeNull();
  });
});

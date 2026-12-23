import { describe, expect, it } from "vitest";

import { finalEval, labelFor, moverLoss, parseInfo, soundOf } from "@/lib/uci";

const START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";
const BLACK_TO_MOVE = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1";

describe("parseInfo", () => {
  it("reads depth, score and line, from your side", () => {
    const line = "info depth 12 seldepth 18 multipv 1 score cp 30 nodes 1000 nps 9 time 5 pv e2e4 e7e5 g1f3";
    expect(parseInfo(line, START, "white")).toMatchObject({ depth: 12, eval: "+0.3", pv: ["e2e4", "e7e5", "g1f3"] });
    expect(parseInfo(line, START, "black")).toMatchObject({ eval: "−0.3" });
    expect(parseInfo(line, START, "white")!.win).toBeGreaterThan(50);
  });

  it("turns the side to move's score into White's", () => {
    // Black to move and +2.00 for Black: bad for White.
    const info = parseInfo("info depth 10 score cp 200 pv c7c5", BLACK_TO_MOVE, "white")!;
    expect(info.eval).toBe("−2.0");
    expect(info.win).toBeCloseTo(32.4, 0);
  });

  it("handles mates", () => {
    expect(parseInfo("info depth 20 score mate 3 pv d1h5", START, "white")).toMatchObject({ win: 100, eval: "Mate in 3" });
    expect(parseInfo("info depth 20 score mate -2 pv a2a3", START, "white")).toMatchObject({ win: 0, eval: "Mated in 2" });
  });

  it("skips lines without a score, bounds and second lines", () => {
    expect(parseInfo("info string NNUE evaluation enabled", START, "white")).toBeNull();
    expect(parseInfo("info depth 5 currmove e2e4 currmovenumber 1", START, "white")).toBeNull();
    expect(parseInfo("info depth 9 score cp 20 lowerbound pv e2e4", START, "white")).toBeNull();
    expect(parseInfo("info depth 9 multipv 2 score cp 20 pv d2d4", START, "white")).toBeNull();
    expect(parseInfo("bestmove e2e4", START, "white")).toBeNull();
  });
});

describe("finalEval", () => {
  it("knows who won a checkmate, and stalemate is a draw", () => {
    expect(finalEval(BLACK_TO_MOVE, "white", true)).toMatchObject({ win: 100, eval: "Checkmate" }); // Black to move, mated
    expect(finalEval(BLACK_TO_MOVE, "black", true)).toMatchObject({ win: 0 });
    expect(finalEval(START, "white", false)).toMatchObject({ win: 50, eval: "Stalemate" });
  });
});

describe("soundOf", () => {
  it("picks check over capture over a plain move", () => {
    expect(soundOf("e4")).toBe("move");
    expect(soundOf("Bxf7")).toBe("capture");
    expect(soundOf("Bxf7+")).toBe("check");
    expect(soundOf("Qh7#")).toBe("check");
    expect(soundOf("O-O")).toBe("move");
  });
});

describe("labelFor and moverLoss", () => {
  it("labels by the classifier's rules", () => {
    expect(labelFor({ forced: true, best: false, winLoss: 50 })).toBe("forced");
    expect(labelFor({ forced: false, best: true, winLoss: 0 })).toBe("best");
    expect(labelFor({ forced: false, best: false, winLoss: 30 })).toBe("blunder");
    expect(labelFor({ forced: false, best: false, winLoss: 25 })).toBe("mistake");
    expect(labelFor({ forced: false, best: false, winLoss: 10 })).toBe("inaccuracy");
    expect(labelFor({ forced: false, best: false, winLoss: 5 })).toBe("good");
    expect(labelFor({ forced: false, best: false, winLoss: 1.9 })).toBe("excellent");
  });

  it("measures the loss from the mover's side, never below zero", () => {
    expect(moverLoss(60, 25, true)).toBe(35);
    expect(moverLoss(60, 25, false)).toBe(0); // their move lowered your chance: good for them
    expect(moverLoss(25, 60, false)).toBe(35); // their move raised your chance: they lost 35
  });
});

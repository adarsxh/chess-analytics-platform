import { describe, expect, it } from "vitest";

import { findings, MAX_FINDINGS } from "@/lib/insights";

const rates = (moves: number, blunders: string) => ({ moves, blunders_per_100: blunders });

const time = (slow: string, quick: string, moves = 1000) =>
  ({
    games: [],
    by_think_time: [
      { ...rates(moves, quick), think_time: "under_2s" },
      { ...rates(moves, slow), think_time: "30s_plus" },
    ],
  }) as never;

describe("findings", () => {
  it("names long thinks only when clearly worse and backed by enough moves", () => {
    expect(findings({ time: time("11.6", "2.6") })[0].tag).toBe("Long thinks");
    expect(findings({ time: time("11.6", "2.6") })[0].text).toContain("**4.5×**");
    expect(findings({ time: time("3.0", "2.6") })).toEqual([]); // not 1.3× worse
    expect(findings({ time: time("11.6", "2.6", 100) })).toEqual([]); // too few moves
  });

  it("finds the weakest phase", () => {
    const weaknesses = {
      by_phase: [
        { ...rates(24572, "4.0"), phase: "opening" },
        { ...rates(30810, "7.5"), phase: "middlegame" },
        { ...rates(25291, "4.5"), phase: "endgame" },
      ],
      by_position: [],
    } as never;
    const [finding] = findings({ weaknesses });
    expect(finding.tag).toBe("Middlegame");
    expect(finding.text).toContain("**7.5** times per 100 moves in the middlegame, against 4.0 in the opening");
  });

  it("compares colours only with a real gap", () => {
    const overview = (white: string, black: string) =>
      ({
        by_color: {
          white: { games: 100, score_percent: white },
          black: { games: 100, score_percent: black },
        },
      }) as never;
    expect(findings({ overview: overview("51.9", "49.2") })).toEqual([]);
    expect(findings({ overview: overview("58.0", "49.0") })[0].tag).toBe("Colours");
  });

  it("returns at most four", () => {
    expect(MAX_FINDINGS).toBe(4);
  });
});

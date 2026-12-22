import { describe, expect, it } from "vitest";

import { bucketRows, clock, mix, neighbours, parseMoveRef, parseSegment, seconds, segmentParam } from "@/lib/moves";

const bucket = (extra: Record<string, unknown>) =>
  ({ moves: 100, accuracy: "80", great_per_100: "1", best_per_100: "40", excellent_per_100: "20", good_per_100: "20",
     inaccuracies_per_100: "10", mistakes_per_100: "5", blunders_per_100: "4", ...extra }) as never;

describe("parseSegment", () => {
  it("reads a chart segment and writes it back", () => {
    const segment = parseSegment({ segment: "think_time:30s_plus:blunder" });
    expect(segment).toEqual({ dimension: "think_time", bucket: "30s_plus", label: "blunder" });
    expect(segmentParam(segment!)).toBe("think_time:30s_plus:blunder");
  });

  it("refuses unknown dimensions, buckets and labels, and forced moves", () => {
    for (const value of ["colour:white:blunder", "phase:late:blunder", "phase:opening:forced", "phase", ""]) {
      expect(parseSegment({ segment: value })).toBeNull();
    }
  });
});

describe("parseMoveRef", () => {
  it("reads game:ply", () => {
    expect(parseMoveRef({ move: "1234:27" })).toEqual({ gameId: 1234, ply: 27 });
  });

  it("refuses anything else, and ply 0 (no move made yet)", () => {
    for (const value of ["1234", "a:1", "1234:0", "1:2:3"]) expect(parseMoveRef({ move: value })).toBeNull();
  });
});

describe("charts", () => {
  it("splits a bucket by label, best to worst", () => {
    const parts = mix(bucket({}));
    expect(parts.map((p) => p.label)).toEqual(["great", "best", "excellent", "good", "inaccuracy", "mistake", "blunder"]);
    expect(parts.at(-1)?.per100).toBe(4);
  });

  it("orders buckets for display and skips missing ones", () => {
    const rows = [bucket({ phase: "endgame" }), bucket({ phase: "opening" })] as { phase: string }[];
    expect(bucketRows(rows as never[], "phase", (r: { phase: string }) => r.phase).map((b) => b.name)).toEqual([
      "Opening",
      "Endgame",
    ]);
  });
});

describe("time text", () => {
  it("writes clocks and think times", () => {
    expect(clock(65_000)).toBe("1:05");
    expect(clock(3_725_000)).toBe("1:02:05");
    expect(seconds(4_300)).toBe("4.3 s");
    expect(seconds(42_600)).toBe("43 s");
    expect(clock(null)).toBe("–");
  });
});

describe("neighbours", () => {
  it("finds the moves before and after", () => {
    const list = [{ gameId: 1, ply: 5 }, { gameId: 2, ply: 9 }, { gameId: 3, ply: 1 }];
    expect(neighbours(list, { gameId: 2, ply: 9 })).toEqual({ previous: list[0], next: list[2] });
    expect(neighbours(list, { gameId: 9, ply: 9 })).toEqual({ previous: null, next: null });
  });
});

describe("movingAverage", () => {
  it("averages the last n values, fewer at the start", async () => {
    const { movingAverage } = await import("@/lib/series");
    expect(movingAverage([10, 20, 30, 40], 2)).toEqual([10, 15, 25, 35]);
  });
});

describe("findings' segments", () => {
  it("are segments the pages can open", () => {
    for (const value of ["clock:time_trouble:blunder", "think_time:30s_plus:blunder", "phase:middlegame:blunder", "position:winning:blunder"]) {
      expect(parseSegment({ segment: value })).not.toBeNull();
    }
  });
});

import { describe, expect, it } from "vitest";

import { ratingSeries, ratingSummary } from "@/lib/ratings";

const point = (platform: "chesscom" | "lichess", time_class: string, day: string, rating: number, games = 1) =>
  ({ platform, time_class, day, rating, games }) as never;

describe("ratingSeries", () => {
  it("keeps platforms and time classes apart, most played first", () => {
    const series = ratingSeries([
      point("chesscom", "rapid", "2026-01-02", 610, 3),
      point("chesscom", "rapid", "2026-01-01", 600, 4),
      point("lichess", "rapid", "2026-01-01", 1700, 1),
    ]);
    expect(series.map((s) => s.label)).toEqual(["Chess.com rapid", "Lichess rapid"]);
    expect(series[0].points.map((p) => p.day)).toEqual(["2026-01-01", "2026-01-02"]);
    expect(series[0].games).toBe(7);
  });

  it("names only the time class for one platform", () => {
    expect(ratingSeries([point("chesscom", "blitz", "2026-01-01", 500)])[0].label).toBe("Blitz");
  });
});

describe("ratingSummary", () => {
  it("gives the current rating, change and peak", () => {
    const [series] = ratingSeries([
      point("chesscom", "rapid", "2025-01-01", 586),
      point("chesscom", "rapid", "2026-07-16", 921),
      point("chesscom", "rapid", "2026-12-21", 814),
    ]);
    expect(ratingSummary(series)).toEqual({
      current: 814,
      change: 228,
      since: "2025-01-01",
      peak: { day: "2026-07-16", rating: 921 },
    });
  });
});

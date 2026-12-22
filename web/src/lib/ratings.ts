import type { Schemas } from "@/lib/api-schema-types";

const PLATFORM_NAMES = { chesscom: "Chess.com", lichess: "Lichess" } as const;

export type RatingSeries = {
  key: string;
  label: string;
  games: number;
  points: { day: string; rating: number }[];
};

/**
 * One series per platform and time class (ratings are never mixed, ADR-040), most played
 * first. The platform is named only when there are several.
 */
export function ratingSeries(points: Schemas["RatingPoint"][]): RatingSeries[] {
  const groups = new Map<string, RatingSeries>();
  const platforms = new Set(points.map((p) => p.platform));
  for (const p of points) {
    const key = `${p.platform}:${p.time_class}`;
    let series = groups.get(key);
    if (!series) {
      const timeClass = p.time_class.charAt(0).toUpperCase() + p.time_class.slice(1);
      const label = platforms.size > 1 ? `${PLATFORM_NAMES[p.platform]} ${p.time_class}` : timeClass;
      series = { key, label, games: 0, points: [] };
      groups.set(key, series);
    }
    series.games += p.games;
    series.points.push({ day: p.day, rating: p.rating });
  }
  for (const series of groups.values()) series.points.sort((a, b) => a.day.localeCompare(b.day));
  return [...groups.values()].sort((a, b) => b.games - a.games);
}

/** Headline numbers of one series. */
export function ratingSummary(series: RatingSeries) {
  const first = series.points[0];
  const last = series.points[series.points.length - 1];
  const peak = series.points.reduce((best, p) => (p.rating > best.rating ? p : best), first);
  return { current: last.rating, change: last.rating - first.rating, since: first.day, peak };
}

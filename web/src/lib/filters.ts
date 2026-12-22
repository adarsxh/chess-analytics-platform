/**
 * The filters every statistics page shares, kept in the URL (?platform=&time_class=&range=)
 * so a view can be reloaded, bookmarked and shared. Pure: used on server and client.
 */
export const PLATFORMS = { all: "All", chesscom: "Chess.com", lichess: "Lichess" } as const;
export type PlatformChoice = keyof typeof PLATFORMS;

export const TIME_CLASSES = {
  all: "All time controls",
  bullet: "Bullet",
  blitz: "Blitz",
  rapid: "Rapid",
  classical: "Classical",
  daily: "Daily",
} as const;
export type TimeClassChoice = keyof typeof TIME_CLASSES;

export const RANGES = {
  all: "All time",
  "30d": "Last 30 days",
  "90d": "Last 90 days",
  "1y": "Last 12 months",
} as const;
export type RangeChoice = keyof typeof RANGES;

export type Filters = { platform: PlatformChoice; timeClass: TimeClassChoice; range: RangeChoice };

type Params = Record<string, string | string[] | undefined>;

function pick<K extends string>(value: unknown, allowed: Record<K, string>, fallback: K): K {
  return typeof value === "string" && value in allowed ? (value as K) : fallback;
}

export function parseFilters(params: Params): Filters {
  return {
    platform: pick(params.platform, PLATFORMS, "all"),
    timeClass: pick(params.time_class, TIME_CLASSES, "all"),
    range: pick(params.range, RANGES, "all"),
  };
}

/** The filters as the URL's query string, over any other parameters; defaults are left out. */
export function filtersQuery(filters: Filters, others?: URLSearchParams | string): string {
  const query = new URLSearchParams(others);
  const set = (key: string, value: string) => (value === "all" ? query.delete(key) : query.set(key, value));
  set("platform", filters.platform);
  set("time_class", filters.timeClass);
  set("range", filters.range);
  const text = query.toString();
  return text ? `?${text}` : "";
}

const RANGE_DAYS: Record<RangeChoice, number | null> = { all: null, "30d": 30, "90d": 90, "1y": 365 };

/** The API's filter parameters (`since` counted back from `today`, UTC). */
export function apiFilters(
  filters: Filters,
  today: Date = new Date(),
): { time_class?: string; since?: string } {
  const days = RANGE_DAYS[filters.range];
  const since = days === null ? undefined : isoDay(new Date(today.getTime() - days * 86_400_000));
  return { time_class: filters.timeClass === "all" ? undefined : filters.timeClass, since };
}

function isoDay(date: Date): string {
  return date.toISOString().slice(0, 10);
}

import "server-only";

import { owned } from "@/lib/accounts";

import type { Schemas } from "@/lib/api";
import { currentUser, signedInFetch } from "@/lib/dal";
import { apiFilters, type Filters } from "@/lib/filters";

/** What each statistics view returns (the API's schemas). */
export type StatsViews = {
  overview: Schemas["OverviewStats"];
  "rating-history": Schemas["RatingPoint"][];
  accuracy: Schemas["AccuracyStats"];
  weaknesses: Schemas["Weaknesses"];
  time: Schemas["TimeManagement"];
  openings: Schemas["OpeningStats"][];
  explorer: Schemas["Explorer"];
  "accuracy-by-month": Schemas["MonthlyQuality"][];
  moves: Schemas["MoveList"];
  games: Schemas["GameList"];
  countries: Schemas["Countries"];
};

/** Whose games a page shows: every account you own (verified, ADR-054), or the one on the
 * chosen platform. Saved profiles you haven't verified never count as "you". */
export type Scope =
  | { kind: "all"; accounts: number }
  | { kind: "player"; platform: "chesscom" | "lichess"; username: string }
  | { kind: "not-linked"; platform: "chesscom" | "lichess" };

/** A scope with an account to read (it may still have no games in the filters). */
export type ReadableScope = Exclude<Scope, { kind: "not-linked" }>;

export function readable(scope: Scope): scope is ReadableScope {
  return scope.kind === "player" || (scope.kind === "all" && scope.accounts > 0);
}

export async function scopeFor(filters: Filters): Promise<Scope> {
  const me = await currentUser();
  const mine = owned(me.players);
  if (filters.platform === "all") return { kind: "all", accounts: mine.length };
  const player = mine.find((p) => p.platform === filters.platform);
  return player
    ? { kind: "player", platform: player.platform, username: player.username }
    : { kind: "not-linked", platform: filters.platform };
}

/** One statistics view for the scope and filters. */
export async function getStats<V extends keyof StatsViews>(
  view: V,
  scope: ReadableScope,
  filters: Filters,
  extra: Record<string, string | number> = {},
): Promise<StatsViews[V]> {
  const query = { ...apiFilters(filters), ...extra };
  if (scope.kind === "all") return signedInFetch(`/api/v1/me/stats/${view}`, query);
  return signedInFetch(
    `/api/v1/players/${encodeURIComponent(scope.username)}/stats/${view}`,
    { ...query, platform: scope.platform },
  );
}

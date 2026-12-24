import "server-only";

import { redirect } from "next/navigation";
import { cache } from "react";

import { ApiError, apiFetch, type Schemas, Unauthorized } from "@/lib/api";
import { sessionToken } from "@/lib/session";

/**
 * Data access for pages (the Next.js "Data Access Layer"): every read goes through here,
 * carries the session, and sends the user to sign in when there is none or it expired.
 */
export async function signedInFetch<T>(
  path: string,
  query?: Record<string, string | number | undefined | null>,
): Promise<T> {
  const token = await sessionToken();
  if (!token) redirect("/sign-in");
  try {
    return await apiFetch<T>(path, { token, query });
  } catch (error) {
    // Expired or signed out elsewhere: a Route Handler deletes the cookie (pages can't).
    if (error instanceof Unauthorized) redirect("/session-expired");
    throw error;
  }
}

/** The signed-in user and their linked chess accounts; once per render. */
export const currentUser = cache(() => signedInFetch<Schemas["MeResponse"]>("/api/v1/me"));

/** null for a 404 (missing game, no analysis); other errors and redirects pass through. */
async function orNull<T>(read: Promise<T>): Promise<T | null> {
  try {
    return await read;
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  }
}

/** One game with its moves; once per render however many panels ask. */
export const getGame = cache((gameId: number) => orNull(signedInFetch<Schemas["GameDetail"]>(`/api/v1/games/${gameId}`)));

/** The game's engine analysis, or null if it has none. */
export const getAnalysis = cache((gameId: number) =>
  orNull(signedInFetch<Schemas["GameAnalysisResponse"]>(`/api/v1/games/${gameId}/analysis`)),
);

/** A linked account's profile: record and when it was last synced. */
export const getPlayer = cache((platform: string, username: string) =>
  orNull(signedInFetch<Schemas["PlayerResponse"]>(`/api/v1/players/${encodeURIComponent(username)}`, { platform })),
);

/** How many of an account's games are analysed, queued and running. */
export const getAnalysisProgress = cache((platform: string, username: string) =>
  orNull(signedInFetch<Schemas["AnalysisProgressResponse"]>(`/api/v1/players/${encodeURIComponent(username)}/analysis`, { platform })),
);

/** Your ownership claims (ADR-054): pending ones carry their one-time code. */
export const getClaims = cache(() => signedInFetch<Schemas["ClaimResponse"][]>("/api/v1/me/claims"));

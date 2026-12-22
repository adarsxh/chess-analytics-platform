"use server";

import { ApiError, apiFetch, type Schemas, Unauthorized } from "@/lib/api";
import { sessionToken } from "@/lib/session";
import { currentUser } from "@/lib/dal";
import { PLATFORMS, type PlatformChoice } from "@/lib/filters";

export type SyncState = { message: string; ok: boolean } | undefined;

/** Queue a sync of the linked account(s) on the chosen platform ("all": every one). */
export async function syncNow(platform: PlatformChoice, _: SyncState): Promise<SyncState> {
  const token = await sessionToken();
  if (!token) return { ok: false, message: "Sign in again to sync." };
  const me = await currentUser();
  const accounts = me.players.filter((p) => platform === "all" || p.platform === platform);
  if (accounts.length === 0) {
    return { ok: false, message: `No ${platform === "all" ? "" : `${PLATFORMS[platform]} `}account linked.` };
  }
  try {
    await Promise.all(
      accounts.map((p) =>
        apiFetch(`/api/v1/players/${encodeURIComponent(p.username)}/sync`, {
          method: "POST",
          token,
          query: { platform: p.platform },
        }),
      ),
    );
  } catch (error) {
    if (error instanceof Unauthorized) return { ok: false, message: "Sign in again to sync." };
    const reason = error instanceof ApiError ? error.message : "the server is not reachable";
    return { ok: false, message: `Sync failed: ${reason}.` };
  }
  const n = accounts.length;
  return {
    ok: true,
    message: `Sync started for ${n} account${n === 1 ? "" : "s"}. New games appear in a minute or two.`,
  };
}

export type Explanation =
  | { ok: true; headline: string; details: string[]; motifs: string[] }
  | { ok: false; message: string };

/** Why a move is an error or Great (ADR-036): asked for only when the user wants it. */
export async function explainMove(gameId: number, ply: number): Promise<Explanation> {
  // Arguments come from the browser: check them, the types aren't enforced at runtime.
  if (!Number.isSafeInteger(gameId) || !Number.isSafeInteger(ply) || gameId < 1 || ply < 1) {
    return { ok: false, message: "Unknown move." };
  }
  const token = await sessionToken();
  if (!token) return { ok: false, message: "Sign in again." };
  try {
    const result = await apiFetch<Schemas["MoveExplanation"]>(
      `/api/v1/games/${gameId}/moves/${ply}/explanation`,
      { token },
    );
    return { ok: true, headline: result.headline, details: result.details, motifs: result.motifs };
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) {
      return { ok: false, message: "No explanation for this move (it needs a finished analysis)." };
    }
    return { ok: false, message: error instanceof ApiError ? error.message : "The server is not reachable." };
  }
}

export type AnalysisState =
  | { ok: true; progress: Schemas["AnalysisProgressResponse"]; message?: string }
  | { ok: false; message: string };

/**
 * "Analyse all" (ADR-028) for the linked account on one platform: read the progress,
 * start analysing the rest, or stop. The account comes from the session, never the page.
 */
export async function analysis(platform: "chesscom" | "lichess", action: "read" | "start" | "stop"): Promise<AnalysisState> {
  if (!["chesscom", "lichess"].includes(platform) || !["read", "start", "stop"].includes(action)) {
    return { ok: false, message: "Unknown request." };
  }
  const token = await sessionToken();
  if (!token) return { ok: false, message: "Sign in again." };
  const me = await currentUser();
  const player = me.players.find((p) => p.platform === platform);
  if (!player) return { ok: false, message: `No ${PLATFORMS[platform]} account linked.` };
  const path = `/api/v1/players/${encodeURIComponent(player.username)}/analysis`;
  const query = { platform };
  try {
    let message: string | undefined;
    if (action === "start") {
      await apiFetch(path, { method: "POST", token, query });
      message = "Analysis queued: it runs behind syncs and new games.";
    } else if (action === "stop") {
      const { cancelled } = await apiFetch<Schemas["AnalyseAllCancelledResponse"]>(path, { method: "DELETE", token, query });
      message = `Stopped: ${cancelled.toLocaleString("en-US")} queued games withdrawn. Running ones finish.`;
    }
    const progress = await apiFetch<Schemas["AnalysisProgressResponse"]>(path, { token, query });
    return { ok: true, progress, message };
  } catch (error) {
    return { ok: false, message: error instanceof ApiError ? error.message : "The server is not reachable." };
  }
}

/** Queue an engine analysis of one game (ahead of background work, ADR-028). */
export async function analyseGame(gameId: number): Promise<{ ok: boolean; message: string }> {
  if (!Number.isSafeInteger(gameId) || gameId < 1) return { ok: false, message: "Unknown game." };
  const token = await sessionToken();
  if (!token) return { ok: false, message: "Sign in again." };
  try {
    await apiFetch(`/api/v1/games/${gameId}/analysis`, { method: "POST", token });
    return { ok: true, message: "Analysis queued: about a minute. Reopen the game to see it." };
  } catch (error) {
    return { ok: false, message: error instanceof ApiError ? error.message : "The server is not reachable." };
  }
}

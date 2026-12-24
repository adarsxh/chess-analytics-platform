"use server";

import { revalidatePath } from "next/cache";

import { checkUsername, isPlatform, owned, PLATFORM_NAMES } from "@/lib/accounts";
import { ApiError, apiFetch, type Schemas, Unauthorized } from "@/lib/api";
import { sessionToken } from "@/lib/session";
import { currentUser } from "@/lib/dal";
import { PLATFORMS, type PlatformChoice } from "@/lib/filters";

export type SyncState = { message: string; ok: boolean } | undefined;

/** Queue a sync of your account(s) on the chosen platform ("all": every one you own). */
export async function syncNow(platform: PlatformChoice, _: SyncState): Promise<SyncState> {
  const token = await sessionToken();
  if (!token) return { ok: false, message: "Sign in again to sync." };
  const me = await currentUser();
  const accounts = owned(me.players).filter((p) => platform === "all" || p.platform === platform);
  if (accounts.length === 0) {
    return { ok: false, message: `No verified ${platform === "all" ? "" : `${PLATFORMS[platform]} `}account.` };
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
 * "Analyse all" (ADR-028) for your verified account on one platform (ADR-054): read the
 * progress, start analysing the rest, or stop. The account comes from the session, never the page.
 */
export async function analysis(platform: "chesscom" | "lichess", action: "read" | "start" | "stop"): Promise<AnalysisState> {
  if (!["chesscom", "lichess"].includes(platform) || !["read", "start", "stop"].includes(action)) {
    return { ok: false, message: "Unknown request." };
  }
  const token = await sessionToken();
  if (!token) return { ok: false, message: "Sign in again." };
  const me = await currentUser();
  const player = owned(me.players).find((p) => p.platform === platform);
  if (!player) return { ok: false, message: `No verified ${PLATFORMS[platform]} account.` };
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

export type AccountState = { ok: boolean; message: string; username?: string } | undefined;

const failure = (error: unknown) =>
  error instanceof Unauthorized
    ? "Sign in again."
    : error instanceof ApiError
      ? `${error.message.charAt(0).toUpperCase()}${error.message.slice(1)}.`
      : "The server is not reachable.";

/** Link a Chess.com or Lichess account (from the My accounts form); its first sync starts at once. */
export async function linkAccount(_: AccountState, form: FormData): Promise<AccountState> {
  const typed = String(form.get("username") ?? "").slice(0, 100); // put back in the field after an error
  const platform = form.get("platform");
  if (!isPlatform(platform)) return { ok: false, message: "Pick Chess.com or Lichess.", username: typed };
  const checked = checkUsername(typed);
  if (!checked.ok) return { ...checked, username: typed };
  const token = await sessionToken();
  if (!token) return { ok: false, message: "Sign in again.", username: typed };
  try {
    await apiFetch("/api/v1/me/players", { method: "POST", token, body: { platform, username: checked.username } });
  } catch (error) {
    return { ok: false, message: failure(error), username: typed };
  }
  revalidatePath("/", "layout"); // every page and the sidebar show the new account
  return {
    ok: true,
    message: `Saved ${checked.username} on ${PLATFORM_NAMES[platform]}. Its games are syncing. If it's yours, verify it above.`,
  };
}

/** One of *your* linked accounts, or null: the browser can send anything. */
async function linked(platform: unknown, username: unknown) {
  if (!isPlatform(platform) || typeof username !== "string") return null;
  const me = await currentUser();
  return me.players.find((p) => p.platform === platform && p.username.toLowerCase() === username.toLowerCase()) ?? null;
}

/** Unlink an account; its games stay in the database (other users may have linked it too). */
export async function unlinkAccount(platform: string, username: string): Promise<AccountState> {
  const token = await sessionToken();
  if (!token) return { ok: false, message: "Sign in again." };
  const player = await linked(platform, username);
  if (!player) return { ok: false, message: "That account isn't linked." };
  try {
    await apiFetch(`/api/v1/me/players/${player.platform}/${encodeURIComponent(player.username)}`, { method: "DELETE", token });
  } catch (error) {
    if (!(error instanceof ApiError && error.status === 404)) return { ok: false, message: failure(error) }; // 404: gone already
  }
  revalidatePath("/", "layout");
  return { ok: true, message: `Removed ${player.username}.` };
}

/** Sync one linked account now. */
export async function syncAccount(platform: string, username: string): Promise<AccountState> {
  const token = await sessionToken();
  if (!token) return { ok: false, message: "Sign in again." };
  const player = await linked(platform, username);
  if (!player) return { ok: false, message: "That account isn't linked." };
  try {
    await apiFetch(`/api/v1/players/${encodeURIComponent(player.username)}/sync`, { method: "POST", token, query: { platform: player.platform } });
  } catch (error) {
    return { ok: false, message: failure(error) };
  }
  return { ok: true, message: "Sync started: new games appear in a minute or two." };
}

// --------------------------------------------------- verify it's yours (ADR-054) ---

export type ClaimState =
  | { ok: boolean; message?: string; claim?: Schemas["ClaimResponse"] }
  | undefined;

/** Start (or continue) verifying one of your saved accounts: returns its one-time code. */
export async function startClaim(platform: string, username: string): Promise<ClaimState> {
  const token = await sessionToken();
  if (!token) return { ok: false, message: "Sign in again." };
  const player = await linked(platform, username);
  if (!player) return { ok: false, message: "That account isn't saved." };
  try {
    const claim = await apiFetch<Schemas["ClaimResponse"]>("/api/v1/me/claims", {
      method: "POST",
      token,
      body: { platform: player.platform, username: player.username },
    });
    return { ok: true, claim };
  } catch (error) {
    return { ok: false, message: failure(error) };
  }
}

/** Look for the code in the profile now. */
export async function checkClaim(claimId: number): Promise<ClaimState> {
  if (!Number.isSafeInteger(claimId) || claimId < 1) return { ok: false, message: "Unknown verification." };
  const token = await sessionToken();
  if (!token) return { ok: false, message: "Sign in again." };
  try {
    const claim = await apiFetch<Schemas["ClaimResponse"]>(`/api/v1/me/claims/${claimId}/check`, { method: "POST", token });
    if (claim.status === "verified") {
      revalidatePath("/", "layout"); // the dashboard now shows this account
      return { ok: true, claim, message: "Verified: it's yours. You can remove the code from your profile now." };
    }
    return {
      ok: false,
      claim,
      message:
        claim.platform === "chesscom"
          ? "The code isn't in the profile yet. Put it in Location and save. Chess.com's public data can lag up to a day behind your edits, so try again in a few hours."
          : "The code isn't in the profile yet. Check that you saved it, then try again.",
    };
  } catch (error) {
    return { ok: false, message: failure(error) };
  }
}

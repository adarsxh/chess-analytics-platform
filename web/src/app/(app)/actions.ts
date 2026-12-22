"use server";

import { ApiError, apiFetch, Unauthorized } from "@/lib/api";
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

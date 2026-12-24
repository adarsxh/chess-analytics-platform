/**
 * My accounts page logic (pure): checking a username before it is linked, and how long
 * ago an account was synced.
 */
export const PLATFORM_NAMES = { chesscom: "Chess.com", lichess: "Lichess" } as const;
export type Platform = keyof typeof PLATFORM_NAMES;

const USERNAME = /^[A-Za-z0-9_-]{1,50}$/; // the API's rule (schemas.USERNAME_PATTERN)

export const isPlatform = (value: unknown): value is Platform => typeof value === "string" && value in PLATFORM_NAMES;

/** The username to link, trimmed, or why it can't be one. */
export function checkUsername(raw: unknown): { ok: true; username: string } | { ok: false; message: string } {
  const username = typeof raw === "string" ? raw.trim() : "";
  if (!username) return { ok: false, message: "Enter a username." };
  if (!USERNAME.test(username)) return { ok: false, message: "Usernames have only letters, digits, _ and -, up to 50." };
  return { ok: true, username };
}

/** "just now", "5 min ago", "3 h ago", "2 days ago", then the date. */
export function ago(iso: string | null, now: number = Date.now()): string {
  if (!iso) return "not yet";
  const minutes = Math.floor((now - Date.parse(iso)) / 60_000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  const days = Math.floor(hours / 24);
  if (days < 30) return `${days} day${days === 1 ? "" : "s"} ago`;
  return new Intl.DateTimeFormat("en-US", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" }).format(Date.parse(iso));
}

/**
 * The accounts the user proved are theirs (ADR-054). Saved profiles are someone's games to
 * look at; only owned ones fill the dashboard, count as "you" and get "Analyse all".
 */
export function owned<T extends { verified?: boolean }>(players: T[]): T[] {
  return players.filter((p) => p.verified);
}

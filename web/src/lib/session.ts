import "server-only";

import { cookies } from "next/headers";

/**
 * The API's session token, kept in an HttpOnly cookie (ADR-043): page scripts can't read
 * it, and only this server forwards it to the API. Its lifetime is the API session's.
 */
export const SESSION_COOKIE = "chess_session";

export async function sessionToken(): Promise<string | undefined> {
  return (await cookies()).get(SESSION_COOKIE)?.value;
}

/** Only in a Server Action or Route Handler (HTTP can't set cookies mid-stream). */
export async function startSession(token: string, expiresAt: string): Promise<void> {
  (await cookies()).set(SESSION_COOKIE, token, {
    httpOnly: true,
    // Off only for plain-http local runs (compose); a deployment is https.
    secure: process.env.CHESS_COOKIE_SECURE !== "false",
    sameSite: "lax",
    path: "/",
    expires: new Date(expiresAt),
  });
}

export async function endSession(): Promise<void> {
  (await cookies()).delete(SESSION_COOKIE);
}

import "server-only";

import { redirect } from "next/navigation";
import { cache } from "react";

import { apiFetch, type Schemas, Unauthorized } from "@/lib/api";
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

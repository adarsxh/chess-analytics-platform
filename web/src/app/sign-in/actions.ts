"use server";

import { redirect } from "next/navigation";

import { ApiError, apiFetch, type Schemas } from "@/lib/api";
import { endSession, sessionToken, startSession } from "@/lib/session";

export type FormState = { error?: string; email?: string } | undefined;

async function authenticate(
  path: "/api/v1/auth/login" | "/api/v1/auth/register",
  formData: FormData,
): Promise<FormState> {
  const email = String(formData.get("email") ?? "").trim();
  const password = String(formData.get("password") ?? "");
  if (!email || !password) return { error: "Enter your email and password.", email };
  try {
    const signed = await apiFetch<Schemas["SignedInResponse"]>(path, {
      method: "POST",
      body: { email, password },
    });
    await startSession(signed.token, signed.expires_at);
  } catch (error) {
    if (error instanceof ApiError && error.status < 500) {
      return { error: sentence(error.message), email };
    }
    return { error: "The server is not reachable. Try again in a moment.", email };
  }
  redirect("/"); // outside try: redirect works by throwing
}

export async function signIn(_: FormState, formData: FormData): Promise<FormState> {
  return authenticate("/api/v1/auth/login", formData);
}

export async function createAccount(_: FormState, formData: FormData): Promise<FormState> {
  return authenticate("/api/v1/auth/register", formData);
}

export async function signOut(): Promise<void> {
  const token = await sessionToken();
  if (token) {
    // Already expired is fine: signed out either way.
    await apiFetch("/api/v1/auth/logout", { method: "POST", token }).catch(() => undefined);
  }
  await endSession();
  redirect("/sign-in");
}

function sentence(text: string): string {
  const trimmed = text.trim();
  return trimmed.charAt(0).toUpperCase() + trimmed.slice(1) + (/[.!?]$/.test(trimmed) ? "" : ".");
}

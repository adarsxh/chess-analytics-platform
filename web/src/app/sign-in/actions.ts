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

export type ResetState = { ok?: boolean; error?: string; email?: string } | undefined;

/** "Forgot password?": ask the API to email a reset link. Same answer whether or not the email has an account. */
export async function requestReset(_: ResetState, formData: FormData): Promise<ResetState> {
  const email = String(formData.get("email") ?? "").trim().slice(0, 320);
  if (!email) return { error: "Enter your email.", email };
  try {
    await apiFetch("/api/v1/auth/password-reset", { method: "POST", body: { email } });
  } catch (error) {
    if (error instanceof ApiError && error.status < 500) return { error: sentence(error.message), email };
    return { error: "The server is not reachable. Try again in a moment.", email };
  }
  return { ok: true, email };
}

/** Set the new password with the emailed token, then sign in again. */
export async function confirmReset(_: ResetState, formData: FormData): Promise<ResetState> {
  const token = String(formData.get("token") ?? "").slice(0, 200);
  const password = String(formData.get("password") ?? "");
  const repeat = String(formData.get("repeat") ?? "");
  if (!token) return { error: "This link is incomplete: open the one from the email again." };
  if (password !== repeat) return { error: "The two passwords don't match." };
  try {
    await apiFetch("/api/v1/auth/password-reset/confirm", { method: "POST", body: { token, password } });
  } catch (error) {
    if (error instanceof ApiError && error.status < 500) return { error: sentence(error.message) };
    return { error: "The server is not reachable. Try again in a moment." };
  }
  await endSession(); // every session was ended by the reset, this browser's too
  redirect("/sign-in?reset=done");
}

function sentence(text: string): string {
  const trimmed = text.trim();
  return trimmed.charAt(0).toUpperCase() + trimmed.slice(1) + (/[.!?]$/.test(trimmed) ? "" : ".");
}

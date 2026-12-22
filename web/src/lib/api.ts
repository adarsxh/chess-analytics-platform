import "server-only";

import type { components } from "@/lib/api-schema";

/**
 * The FastAPI backend, called only from the Next.js server (ADR-043): the browser never
 * sees the API's address or the session token.
 */
export type Schemas = components["schemas"];

const API_URL = process.env.CHESS_API_URL ?? "http://localhost:8000";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/** 401: no session, or it expired or was signed out elsewhere. */
export class Unauthorized extends ApiError {}

type Query = Record<string, string | number | undefined | null>;

export async function apiFetch<T>(
  path: string,
  options: { method?: string; token?: string; body?: unknown; query?: Query } = {},
): Promise<T> {
  const url = new URL(path, API_URL);
  for (const [key, value] of Object.entries(options.query ?? {})) {
    if (value !== undefined && value !== null && value !== "") {
      url.searchParams.set(key, String(value));
    }
  }
  const headers: Record<string, string> = { Accept: "application/json" };
  if (options.token) headers.Authorization = `Bearer ${options.token}`;
  if (options.body !== undefined) headers["Content-Type"] = "application/json";

  const response = await fetch(url, {
    method: options.method ?? "GET",
    headers,
    body: options.body === undefined ? undefined : JSON.stringify(options.body),
    cache: "no-store",
  });
  if (response.status === 204) return undefined as T;
  const payload: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const message = errorMessage(payload) ?? `${response.status} ${response.statusText}`;
    throw response.status === 401
      ? new Unauthorized(response.status, message)
      : new ApiError(response.status, message);
  }
  return payload as T;
}

/** FastAPI's `detail`: a sentence, or (422) a list of field errors. */
export function errorMessage(payload: unknown): string | null {
  if (!payload || typeof payload !== "object" || !("detail" in payload)) return null;
  const detail = (payload as { detail: unknown }).detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((item: { loc?: unknown[]; msg?: string }) => {
        const field = item.loc?.at(-1);
        return typeof field === "string" ? `${field}: ${item.msg}` : (item.msg ?? "");
      })
      .join("; ");
  }
  return null;
}

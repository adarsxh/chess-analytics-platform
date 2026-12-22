import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, apiFetch, errorMessage, Unauthorized } from "@/lib/api";

function respond(status: number, body?: unknown) {
  const fetchMock = vi.fn().mockResolvedValue(
    new Response(body === undefined ? null : JSON.stringify(body), { status }),
  );
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => vi.unstubAllGlobals());

describe("apiFetch", () => {
  it("sends the token and drops empty query values", async () => {
    const fetchMock = respond(200, { ok: true });
    await apiFetch("/api/v1/me/stats/overview", {
      token: "t0k3n",
      query: { time_class: "rapid", since: "", until: undefined, platform: null },
    });
    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toBe("http://localhost:8000/api/v1/me/stats/overview?time_class=rapid");
    expect(init.headers.Authorization).toBe("Bearer t0k3n");
  });

  it("sends a JSON body", async () => {
    const fetchMock = respond(201, { token: "x" });
    await apiFetch("/api/v1/auth/login", { method: "POST", body: { email: "a@b.test" } });
    const [, init] = fetchMock.mock.calls[0];
    expect(init.method).toBe("POST");
    expect(init.headers["Content-Type"]).toBe("application/json");
    expect(init.body).toBe('{"email":"a@b.test"}');
  });

  it("raises Unauthorized on 401 with the API's message", async () => {
    respond(401, { detail: "wrong email or password" });
    const error = await apiFetch("/x").catch((e: unknown) => e);
    expect(error).toBeInstanceOf(Unauthorized);
    expect((error as Error).message).toBe("wrong email or password");
  });

  it("raises ApiError on other failures, and returns nothing for 204", async () => {
    respond(409, { detail: "an account with this email already exists" });
    await expect(apiFetch("/x")).rejects.toBeInstanceOf(ApiError);
    respond(204);
    await expect(apiFetch("/x", { method: "POST" })).resolves.toBeUndefined();
  });
});

describe("errorMessage", () => {
  it("reads a sentence or FastAPI's field errors", () => {
    expect(errorMessage({ detail: "not found" })).toBe("not found");
    expect(
      errorMessage({ detail: [{ loc: ["body", "password"], msg: "too short" }] }),
    ).toBe("password: too short");
    expect(errorMessage("oops")).toBeNull();
  });
});

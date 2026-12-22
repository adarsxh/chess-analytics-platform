import { NextRequest } from "next/server";
import { describe, expect, it } from "vitest";

import { proxy } from "@/proxy";

function visit(path: string, signedIn: boolean) {
  const request = new NextRequest(new URL(path, "http://localhost:3000"));
  if (signedIn) request.cookies.set("chess_session", "t0k3n");
  return proxy(request);
}

describe("proxy", () => {
  it("sends visitors without a session to sign in", () => {
    expect(visit("/", false).headers.get("location")).toBe("http://localhost:3000/sign-in");
    expect(visit("/openings", false).headers.get("location")).toBe(
      "http://localhost:3000/sign-in",
    );
  });

  it("lets them reach the public pages", () => {
    expect(visit("/sign-in", false).headers.get("location")).toBeNull();
    expect(visit("/session-expired", false).headers.get("location")).toBeNull();
  });

  it("sends signed-in users from sign-in to the app", () => {
    expect(visit("/sign-in", true).headers.get("location")).toBe("http://localhost:3000/");
    expect(visit("/", true).headers.get("location")).toBeNull();
  });
});

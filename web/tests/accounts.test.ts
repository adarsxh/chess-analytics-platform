import { describe, expect, it } from "vitest";

import { ago, checkUsername, isPlatform, owned } from "@/lib/accounts";

describe("checkUsername", () => {
  it("trims and accepts the API's characters", () => {
    expect(checkUsername("  Some_Player-1 ")).toEqual({ ok: true, username: "Some_Player-1" });
  });

  it("rejects empty, odd characters and over-long names", () => {
    expect(checkUsername("   ")).toMatchObject({ ok: false, message: "Enter a username." });
    expect(checkUsername("a b")).toMatchObject({ ok: false });
    expect(checkUsername("x".repeat(51))).toMatchObject({ ok: false });
    expect(checkUsername(null)).toMatchObject({ ok: false });
  });
});

describe("isPlatform", () => {
  it("knows the two platforms only", () => {
    expect(isPlatform("chesscom")).toBe(true);
    expect(isPlatform("lichess")).toBe(true);
    expect(isPlatform("all")).toBe(false);
    expect(isPlatform(undefined)).toBe(false);
  });
});

describe("ago", () => {
  const now = Date.parse("2026-12-23T12:00:00Z");
  it("says how long ago, then the date", () => {
    expect(ago(null, now)).toBe("not yet");
    expect(ago("2026-12-23T11:59:30Z", now)).toBe("just now");
    expect(ago("2026-12-23T11:15:00Z", now)).toBe("45 min ago");
    expect(ago("2026-12-23T07:00:00Z", now)).toBe("5 h ago");
    expect(ago("2026-12-22T11:00:00Z", now)).toBe("1 day ago");
    expect(ago("2026-10-01T00:00:00Z", now)).toBe("Oct 1, 2026");
  });
});

describe("owned", () => {
  it("keeps only the accounts the user verified (ADR-054)", () => {
    const players = [
      { username: "mine", verified: true },
      { username: "friend", verified: false },
      { username: "old" },
    ];
    expect(owned(players).map((p) => p.username)).toEqual(["mine"]);
  });
});

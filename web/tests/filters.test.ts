import { describe, expect, it } from "vitest";

import { apiFilters, filtersQuery, parseFilters } from "@/lib/filters";

describe("filters", () => {
  it("reads the URL, ignoring unknown values", () => {
    expect(parseFilters({ platform: "lichess", time_class: "rapid", range: "90d" })).toEqual({
      platform: "lichess",
      timeClass: "rapid",
      range: "90d",
    });
    expect(parseFilters({ platform: "chess24", time_class: ["rapid"], range: "5y" })).toEqual({
      platform: "all",
      timeClass: "all",
      range: "all",
    });
  });

  it("writes only what differs from the defaults", () => {
    expect(filtersQuery({ platform: "all", timeClass: "all", range: "all" })).toBe("");
    expect(filtersQuery({ platform: "chesscom", timeClass: "blitz", range: "all" })).toBe(
      "?platform=chesscom&time_class=blitz",
    );
  });

  it("keeps a page's own parameters and drops filters set back to the default", () => {
    expect(filtersQuery({ platform: "all", timeClass: "rapid", range: "all" }, "platform=lichess&line=e2e4")).toBe(
      "?line=e2e4&time_class=rapid",
    );
  });

  it("turns a period into the API's `since`", () => {
    const today = new Date("2026-12-22T10:00:00Z");
    expect(apiFilters({ platform: "all", timeClass: "all", range: "30d" }, today)).toEqual({
      time_class: undefined,
      since: "2026-11-22",
    });
    expect(apiFilters({ platform: "all", timeClass: "rapid", range: "all" }, today)).toEqual({
      time_class: "rapid",
      since: undefined,
    });
  });
});

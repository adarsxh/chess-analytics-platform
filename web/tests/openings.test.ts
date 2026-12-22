import { describe, expect, it } from "vitest";

import {
  explorerParams,
  lineText,
  moveLabel,
  parseOpeningsView,
  standouts,
} from "@/lib/openings";
import { withParams } from "@/lib/url";

const opening = (name: string, color: "white" | "black", games: number, score: number | null) =>
  ({ opening: name, color, eco: null, games, wins: 0, draws: 0, losses: 0, score_percent: score === null ? null : String(score) }) as never;

describe("parseOpeningsView", () => {
  it("defaults to White, the start position and families", () => {
    expect(parseOpeningsView({})).toEqual({ color: "white", line: [], group: "family" });
  });

  it("reads a line of UCI moves", () => {
    expect(parseOpeningsView({ color: "black", line: "e2e4,c7c5", group: "name" })).toEqual({
      color: "black",
      line: ["e2e4", "c7c5"],
      group: "name",
    });
  });

  it("drops a line with anything that isn't a move", () => {
    expect(parseOpeningsView({ line: "e2e4,<script>" }).line).toEqual([]);
  });

  it("keeps promotions", () => {
    expect(parseOpeningsView({ line: "a7a8q" }).line).toEqual(["a7a8q"]);
  });
});

describe("withParams", () => {
  it("changes some parameters and keeps the filters", () => {
    expect(withParams("platform=lichess&line=e2e4", { line: "e2e4,e7e5" })).toBe(
      "?platform=lichess&line=e2e4%2Ce7e5",
    );
  });

  it("removes a parameter set to null and gives no ? when empty", () => {
    expect(withParams("line=e2e4", explorerParams("white", []))).toBe("");
  });

  it("writes Black but leaves White out", () => {
    expect(explorerParams("black", ["e2e4"])).toEqual({ color: "black", line: "e2e4" });
  });
});

describe("move text", () => {
  it("numbers White's and Black's moves", () => {
    expect(moveLabel(0, "e4")).toBe("1. e4");
    expect(moveLabel(5, "a6")).toBe("3… a6");
  });

  it("writes a line", () => {
    expect(lineText([])).toBe("Start position");
    expect(lineText([{ san: "e4" }, { san: "e5" }, { san: "Nf3" }])).toBe("1. e4 e5 2. Nf3");
  });
});

describe("standouts", () => {
  it("picks the best and weakest with enough games, one colour only", () => {
    const { best, worst } = standouts(
      [
        opening("Italian Game", "white", 40, 58),
        opening("Scotch Game", "white", 12, 41),
        opening("Bird Opening", "white", 2, 100),
        opening("Sicilian Defense", "black", 30, 70),
      ],
      "white",
    );
    expect(best?.opening.opening).toBe("Italian Game");
    expect(worst?.opening.opening).toBe("Scotch Game");
  });

  it("skips openings with fewer than 10 games", () => {
    const { best } = standouts([opening("London System", "black", 6, 83), opening("Sicilian Defense", "black", 30, 55)], "black");
    expect(best?.opening.opening).toBe("Sicilian Defense");
  });

  it("has no weakest with one opening only, and nothing without games", () => {
    expect(standouts([opening("Italian Game", "white", 40, 58)], "white").worst).toBeNull();
    expect(standouts([], "black")).toEqual({ best: null, worst: null });
  });
});

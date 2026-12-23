/**
 * Talking to the in-browser engine (ADR-050), the pure part: reading its UCI `info`
 * lines into an evaluation from your side, and which sound a move makes. Pure.
 */
import { evaluation, type Color } from "@/lib/study";
import { whiteWin } from "@/lib/review";

export type EngineEval = {
  depth: number;
  win: number; // your win chance, 0–100
  eval: string; // "+1.2" / "Mate in 3", from your side
  pv: string[]; // the engine's line, UCI
};

/**
 * One `info` line of a search in `fen`, from `me`'s side; null for lines without a score
 * (or of a second line, `multipv 2`). UCI scores are from the side to move.
 */
export function parseInfo(line: string, fen: string, me: Color): EngineEval | null {
  if (!line.startsWith("info ") || line.includes(" lowerbound") || line.includes(" upperbound")) return null;
  const multipv = /\bmultipv (\d+)/.exec(line);
  if (multipv && multipv[1] !== "1") return null;
  const depth = /\bdepth (\d+)/.exec(line);
  const score = /\bscore (cp|mate) (-?\d+)/.exec(line);
  if (!depth || !score) return null;
  const whiteToMove = fen.split(" ")[1] !== "b";
  const sign = whiteToMove ? 1 : -1; // to White's side
  const value = Number(score[2]) * sign;
  const [cp, mate] = score[1] === "cp" ? [value, null] : [null, value];
  const white = whiteWin(cp, mate, whiteToMove);
  if (white === null) return null;
  const pv = /\bpv (.+)$/.exec(line)?.[1].trim().split(/\s+/) ?? [];
  // evaluation() reads a stored position: its ply only decides who is mated at mate 0.
  const position = { ply: whiteToMove ? 0 : 1, score_cp: cp, mate_in: mate, best_move_uci: null, pv_uci: [], depth: 0 };
  return { depth: Number(depth[1]), win: me === "white" ? white : 100 - white, eval: evaluation(position, me), pv };
}

/** A position with no legal moves gets no search: the game is over. */
export function finalEval(fen: string, me: Color, checkmate: boolean): EngineEval {
  const whiteToMove = fen.split(" ")[1] !== "b";
  if (!checkmate) return { depth: 0, win: 50, eval: "Stalemate", pv: [] };
  const whiteWon = !whiteToMove;
  const iWon = whiteWon === (me === "white");
  return { depth: 0, win: iWon ? 100 : 0, eval: "Checkmate", pv: [] };
}

export type Sound = "move" | "capture" | "check";

/** The sound for a move in SAN: check wins over capture. */
export function soundOf(san: string): Sound {
  if (san.includes("+") || san.includes("#")) return "check";
  return san.includes("x") ? "capture" : "move";
}

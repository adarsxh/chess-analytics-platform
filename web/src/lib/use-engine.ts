"use client";

/**
 * The in-browser Stockfish (stockfish.js lite, single-threaded, in a Web Worker; ADR-050):
 * evaluates whatever position it is given, deepening live, one search at a time. A new
 * position stops the current search first. Finished results are kept per position, so
 * going back to one shows it at once.
 */
import { Chess } from "chess.js";
import { useEffect, useEffectEvent, useRef, useState } from "react";

import type { Color } from "@/lib/study";
import { type EngineEval, finalEval, parseInfo } from "@/lib/uci";

const ENGINE_URL = "/engine/stockfish-19-lite-single.js";
export const ENGINE_DEPTH = 18; // about a second in a browser for most positions

export type EngineState = { fen: string; result: EngineEval | null; done: boolean };

/**
 * The engine's view of `fen` (null: none wanted), from `me`'s side, and `known(fen)`: the
 * latest result for any position it has looked at (or a finished game's), else null.
 */
export function useEngine(fen: string | null, me: Color): { view: EngineState | null; known: (fen: string) => EngineEval | null } {
  const worker = useRef<Worker | null>(null);
  const searching = useRef<string | null>(null); // the position being searched
  const pending = useRef<string | null>(null); // the next one, once the search stops
  const stopped = useRef(false); // the search was told to stop: its result isn't full depth
  // Latest result per position searched; `done` once the search reached full depth.
  const [results, setResults] = useState<Record<string, { result: EngineEval; done: boolean }>>({});

  const start = (next: string) => {
    searching.current = next;
    pending.current = null;
    stopped.current = false;
    worker.current?.postMessage(`position fen ${next}`);
    worker.current?.postMessage(`go depth ${ENGINE_DEPTH}`);
  };

  const stop = () => {
    if (stopped.current) return;
    stopped.current = true;
    worker.current?.postMessage("stop");
  };

  const onLine = useEffectEvent((line: string) => {
    const current = searching.current;
    if (!current) return;
    if (line.startsWith("bestmove")) {
      searching.current = null;
      // Stopped early: not done, so it is searched again if revisited.
      if (!stopped.current) setResults((r) => (r[current] ? { ...r, [current]: { ...r[current], done: true } } : r));
      if (pending.current) start(pending.current);
      return;
    }
    if (stopped.current) return; // a stopped search still reporting
    const result = parseInfo(line, current, me);
    if (result) setResults((r) => ({ ...r, [current]: { result, done: false } }));
  });

  const want = useEffectEvent((next: string | null) => {
    if (next === null || gameOver(next) || results[next]?.done) {
      // Nothing to search: stop any search, show nothing new.
      pending.current = null;
      if (searching.current) stop();
      return;
    }
    if (!worker.current) {
      worker.current = new Worker(ENGINE_URL);
      worker.current.onmessage = (event: MessageEvent<string>) => onLine(String(event.data));
      worker.current.postMessage("uci");
    }
    if (searching.current) {
      if (searching.current === next && !stopped.current) return;
      pending.current = next; // (if it's the one being stopped, it starts again)
      stop();
    } else {
      start(next);
    }
  });

  useEffect(() => want(fen), [fen]);
  useEffect(
    () => () => {
      worker.current?.terminate();
      worker.current = null;
    },
    [],
  );

  const known = (at: string): EngineEval | null => {
    const over = gameOver(at);
    return over ? finalEval(at, me, over === "checkmate") : (results[at]?.result ?? null);
  };
  if (fen === null) return { view: null, known };
  const over = gameOver(fen);
  const view = over
    ? { fen, result: finalEval(fen, me, over === "checkmate"), done: true }
    : { fen, result: results[fen]?.result ?? null, done: results[fen]?.done ?? false };
  return { view, known };
}

function gameOver(fen: string): "checkmate" | "stalemate" | null {
  const board = new Chess(fen);
  return board.isCheckmate() ? "checkmate" : board.isStalemate() ? "stalemate" : null;
}

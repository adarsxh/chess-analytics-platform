"use client";

import type { CSSProperties } from "react";
import { Chessboard, type ChessboardOptions } from "react-chessboard";

/**
 * The app's chessboard (react-chessboard), in the theme's colours. Every board in the app
 * goes through here so they all look the same (explorer now, game board in Phase 30).
 */
export function ChessBoard(options: ChessboardOptions) {
  return (
    <div className="aspect-square w-full overflow-hidden rounded-lg">
      <Chessboard
        options={{
          lightSquareStyle: { backgroundColor: "#d6dee8" },
          darkSquareStyle: { backgroundColor: "#6a86a6" },
          lightSquareNotationStyle: { color: "#6a86a6", fontWeight: 600 },
          darkSquareNotationStyle: { color: "#d6dee8", fontWeight: 600 },
          dropSquareStyle: { boxShadow: "inset 0 0 0 3px rgba(47, 111, 235, 0.8)" },
          animationDurationInMs: 180,
          allowDrawingArrows: false,
          dragActivationDistance: 5, // a click with a little mouse movement stays a click
          ...options,
        }}
      />
    </div>
  );
}

/** The clicked piece's square. */
export const SELECTED = { backgroundColor: "rgba(47, 111, 235, 0.55)" };

/**
 * Where the clicked piece can go: a dot, or a ring around a piece it can take. Blue when
 * the move came up in your games, grey when it never did.
 */
export function targetStyle(capture: boolean, inGames: boolean): CSSProperties {
  const color = inGames ? "rgba(47, 111, 235, 0.85)" : "rgba(20, 30, 45, 0.35)";
  return {
    backgroundImage: capture
      ? `radial-gradient(circle, transparent 58%, ${color} 60%)`
      : `radial-gradient(circle, ${color} 22%, transparent 24%)`,
    cursor: "pointer",
  };
}

/** Highlight for the last move's squares. */
export const LAST_MOVE = { backgroundColor: "rgba(91, 157, 255, 0.38)" };

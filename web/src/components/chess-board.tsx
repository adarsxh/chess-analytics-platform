"use client";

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
          ...options,
        }}
      />
    </div>
  );
}

/** Highlight for the last move's squares. */
export const LAST_MOVE = { backgroundColor: "rgba(91, 157, 255, 0.38)" };

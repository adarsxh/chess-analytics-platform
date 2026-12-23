import type { Color } from "@/lib/study";
import { cn } from "@/lib/utils";

const WHITE = "#e8edf3";
const BLACK = "#252c36";

/**
 * Beside the board: your win chance as a bar (White's share light, Black's dark, the board's
 * bottom side at the bottom), your % at your end, and what the last move changed (a tag on
 * the dividing line, in the move's label colour when it was yours).
 */
export function EvalBar({
  win,
  me,
  orientation,
  delta,
  deltaColor,
  thinking,
}: {
  win: number | null; // yours, 0–100
  me: Color;
  orientation: Color;
  delta: number | null; // change in your win chance from the last move, in points
  deltaColor?: string;
  thinking: boolean;
}) {
  const mine = win ?? 50;
  const bottomShare = orientation === me ? mine : 100 - mine; // % of the bar from the bottom
  const bottomColor = orientation === "white" ? WHITE : BLACK;
  const topColor = orientation === "white" ? BLACK : WHITE;
  const meAtBottom = orientation === me;
  const shown = Math.round(mine);

  return (
    <div
      role="meter"
      aria-label="Your win chance"
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={win === null ? undefined : shown}
      aria-valuetext={win === null ? "Not evaluated yet" : `${shown}%${delta !== null ? `, ${signed(delta)} from the last move` : ""}`}
      className={cn("relative w-7 shrink-0 overflow-visible rounded-md ring-1 ring-border", thinking && "animate-pulse")}
      style={{ background: topColor }}
    >
      <div
        className="absolute inset-x-0 bottom-0 rounded-b-md transition-[height] duration-300 ease-out"
        style={{ height: `${bottomShare}%`, background: bottomColor }}
      />
      {win !== null && (
        <span
          className={cn(
            "absolute inset-x-0 text-center text-[10px] font-semibold tabular-nums",
            meAtBottom ? "bottom-1" : "top-1",
          )}
          style={{ color: (meAtBottom ? bottomColor : topColor) === WHITE ? BLACK : WHITE }}
        >
          {shown}
        </span>
      )}
      {delta !== null && Math.abs(delta) >= 1 && (
        <span
          className="absolute left-1/2 z-10 -translate-x-1/2 -translate-y-1/2 rounded px-1 text-[10px] font-semibold whitespace-nowrap tabular-nums shadow"
          style={{ top: `${100 - bottomShare}%`, background: deltaColor ?? "var(--muted)", color: deltaColor ? "#fff" : "var(--foreground)" }}
        >
          {signed(delta)}
        </span>
      )}
    </div>
  );
}

const signed = (points: number) => `${points > 0 ? "+" : points < 0 ? "−" : ""}${Math.abs(Math.round(points))}`;

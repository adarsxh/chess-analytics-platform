import { count } from "@/lib/format";
import { cn } from "@/lib/utils";

/** A thin bar split into parts (e.g. wins, draws, losses). */
export function StackedBar({
  parts,
  label,
  className,
}: {
  parts: { value: number; color: string }[];
  label: string;
  className?: string;
}) {
  const total = parts.reduce((sum, p) => sum + p.value, 0) || 1;
  return (
    <div role="img" aria-label={label} className={cn("flex h-2 gap-0.5 overflow-hidden rounded-full", className)}>
      {parts.map((p, i) => (
        <div key={i} style={{ width: `${(p.value / total) * 100}%`, background: p.color }} />
      ))}
    </div>
  );
}

/** Wins, draws and losses: blue, grey, orange (the theme's chart colours). */
export function WdlBar({ wins, draws, losses, className }: { wins: number; draws: number; losses: number; className?: string }) {
  return (
    <StackedBar
      className={className}
      label={`${count(wins)} wins, ${count(draws)} draws, ${count(losses)} losses`}
      parts={[
        { value: wins, color: "var(--chart-1)" },
        { value: draws, color: "var(--chart-2)" },
        { value: losses, color: "var(--chart-3)" },
      ]}
    />
  );
}

/** One value out of 100 as a bar, e.g. how often a move was played. */
export function MeterBar({ value, color = "var(--chart-1)", label }: { value: number; color?: string; label: string }) {
  return (
    <div role="img" aria-label={label} className="h-1.5 w-full overflow-hidden rounded-full bg-muted">
      <div className="h-full rounded-full" style={{ width: `${Math.max(0, Math.min(100, value))}%`, background: color }} />
    </div>
  );
}

/** Blue for a score of 50% or more, orange below. */
export const scoreColor = (score: number) => (score >= 50 ? "text-chart-1" : "text-chart-3");

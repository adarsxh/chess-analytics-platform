import type { ReactNode } from "react";

/** A key number card: label, big value, something beside it, and detail below. */
export function Kpi({ label, value, aside, children }: { label: string; value: string; aside?: ReactNode; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-2 rounded-xl border bg-card p-5">
      <span className="text-sm text-muted-foreground">{label}</span>
      <div className="flex flex-wrap items-baseline gap-x-2.5">
        <span className="text-3xl font-bold tracking-tight tabular-nums">{value}</span>
        {aside}
      </div>
      {children}
    </div>
  );
}

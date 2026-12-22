import { Panel } from "@/components/panel";
import type { Schemas } from "@/lib/api-schema-types";
import { decimal } from "@/lib/format";

const LABELS: Record<string, string> = {
  under_2s: "< 2 s",
  "2_to_5s": "2–5 s",
  "5_to_15s": "5–15 s",
  "15_to_30s": "15–30 s",
  "30s_plus": "30 s+",
};

/** Blunders per 100 moves by how long you thought: bars drawn on the server. */
export function ThinkTime({ time }: { time: Schemas["TimeManagement"] }) {
  const rows = time.by_think_time.filter((r) => r.moves > 0);
  const max = Math.max(...rows.map((r) => Number(r.blunders_per_100 ?? 0)), 0.1);
  const base = Number(rows[0]?.blunders_per_100 ?? 0);
  return (
    <Panel title="Blunders by think time">
      <p className="-mt-2 text-sm text-muted-foreground">
        Blunders per 100 moves, by time spent on the move.{" "}
        <span className="text-chart-3">Orange</span>: at least twice your rate on quick moves.
      </p>
      {rows.length === 0 ? (
        <p className="text-sm text-muted-foreground">No timed moves analysed in this range.</p>
      ) : (
        <div className="flex h-52 items-end gap-3 pt-2" role="list">
          {rows.map((r) => {
            const value = Number(r.blunders_per_100 ?? 0);
            const high = base > 0 && value >= 2 * base;
            return (
              <div key={r.think_time} role="listitem" className="flex h-full flex-1 flex-col items-center justify-end gap-1.5">
                <span className="text-xs font-semibold tabular-nums">{decimal(r.blunders_per_100, 1)}</span>
                <div
                  className="w-full rounded-t-md rounded-b-sm"
                  style={{ height: `${(value / max) * 75}%`, background: high ? "var(--chart-3)" : "color-mix(in oklab, var(--chart-1) 70%, transparent)" }}
                  aria-label={`${LABELS[r.think_time] ?? r.think_time}: ${decimal(r.blunders_per_100, 1)} blunders per 100 moves`}
                />
                <span className="text-[11px] whitespace-nowrap text-muted-foreground">{LABELS[r.think_time] ?? r.think_time}</span>
              </div>
            );
          })}
        </div>
      )}
    </Panel>
  );
}

import { Panel } from "@/components/panel";
import type { Schemas } from "@/lib/api-schema-types";
import { count, percent } from "@/lib/format";
import { flag } from "@/lib/countries";
import { cn } from "@/lib/utils";

/**
 * Your score against each country's players, most played on top, with your overall score
 * as a dashed line: bars past it are countries you do well against.
 */
export function CountryChart({ rows, overall }: { rows: Schemas["CountryStats"][]; overall: number | null }) {
  return (
    <Panel title={`Score by country · top ${rows.length} by games`}>
      <div className="relative flex flex-col gap-2">
        {rows.map((r) => {
          const score = Number(r.score_percent ?? 0);
          return (
            <div key={r.country_code} className="grid grid-cols-[10rem_1fr_3.5rem] items-center gap-3 text-sm">
              <span className="truncate" title={r.country}>
                <span className="mr-1.5">{flag(r.country_code)}</span>
                {r.country}
              </span>
              <div className="relative h-5 rounded bg-muted">
                <div
                  className={cn("h-full rounded", overall !== null && score >= overall ? "bg-chart-1" : "bg-chart-3")}
                  style={{ width: `${score}%` }}
                  title={`${r.country}: ${percent(r.score_percent)} in ${count(r.games)} games`}
                />
                {overall !== null && (
                  <div className="absolute inset-y-[-3px] border-l border-dashed border-foreground/60" style={{ left: `${overall}%` }} />
                )}
              </div>
              <span className="text-right tabular-nums">
                {percent(r.score_percent, 0)}
                <span className="block text-[11px] text-muted-foreground">{count(r.games)} g</span>
              </span>
            </div>
          );
        })}
      </div>
      {overall !== null && (
        <p className="text-xs text-muted-foreground">
          Dashed line: your overall score, {overall.toFixed(1)}%. Blue: you score at least that much against them.
        </p>
      )}
    </Panel>
  );
}

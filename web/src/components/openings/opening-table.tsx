import Link from "next/link";

import { scoreColor, WdlBar } from "@/components/bars";
import { Panel } from "@/components/panel";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { Schemas } from "@/lib/api-schema-types";
import { count, percent } from "@/lib/format";
import { type Color, type Grouping, MIN_GAMES } from "@/lib/openings";
import { cn } from "@/lib/utils";

/** Results per opening for one colour, most played first. */
export function OpeningTable({
  color,
  openings,
  group,
  groupHref,
}: {
  color: Color;
  openings: Schemas["OpeningStats"][];
  group: Grouping;
  groupHref: Record<Grouping, string>;
}) {
  const rows = openings.filter((o) => o.color === color).sort((a, b) => b.games - a.games);
  return (
    <Panel
      title={color === "white" ? "As White" : "As Black"}
      action={
        <div className="flex rounded-md border p-0.5 text-xs" role="group" aria-label="Group openings by">
          {(["family", "name"] as const).map((g) => (
            <Link
              key={g}
              href={groupHref[g]}
              scroll={false}
              aria-current={g === group ? "true" : undefined}
              className={cn(
                "rounded px-2 py-1",
                g === group ? "bg-muted font-medium text-foreground" : "text-muted-foreground hover:text-foreground",
              )}
            >
              {g === "family" ? "Family" : "Full name"}
            </Link>
          ))}
        </div>
      }
    >
      {rows.length === 0 ? (
        <p className="text-sm text-muted-foreground">No games with {color} in this range.</p>
      ) : (
        <div className="max-h-[28rem] overflow-y-auto">
          <Table>
            <TableHeader className="sticky top-0 bg-card">
              <TableRow>
                <TableHead>Opening</TableHead>
                <TableHead>ECO</TableHead>
                <TableHead className="text-right">Games</TableHead>
                <TableHead className="w-[24%]">W / D / L</TableHead>
                <TableHead className="text-right">Score</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((o) => {
                const few = o.games < MIN_GAMES;
                return (
                  <TableRow key={o.opening} className={few ? "text-muted-foreground" : undefined}>
                    <TableCell className="max-w-64 truncate font-medium" title={o.opening}>
                      {o.opening}
                    </TableCell>
                    <TableCell className="text-muted-foreground">{o.eco ?? "–"}</TableCell>
                    <TableCell className="text-right tabular-nums">{count(o.games)}</TableCell>
                    <TableCell>
                      <WdlBar wins={o.wins} draws={o.draws} losses={o.losses} />
                    </TableCell>
                    <TableCell
                      className={cn("text-right font-medium tabular-nums", !few && scoreColor(Number(o.score_percent ?? 50)))}
                    >
                      {percent(o.score_percent)}
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </div>
      )}
    </Panel>
  );
}

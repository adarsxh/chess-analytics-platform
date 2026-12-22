import { Panel } from "@/components/panel";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { Schemas } from "@/lib/api-schema-types";
import { count, percent } from "@/lib/format";

export function TopOpenings({ openings }: { openings: Schemas["OpeningStats"][] }) {
  const top = [...openings].sort((a, b) => b.games - a.games).slice(0, 6);
  return (
    <Panel title="Most played openings">
      {top.length === 0 ? (
        <p className="text-sm text-muted-foreground">No games in this range.</p>
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Opening</TableHead>
              <TableHead>As</TableHead>
              <TableHead className="text-right">Games</TableHead>
              <TableHead className="text-right">Score</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {top.map((o) => {
              const score = Number(o.score_percent ?? 50);
              return (
                <TableRow key={`${o.opening}:${o.color}`}>
                  <TableCell className="max-w-56 truncate font-medium" title={o.opening}>{o.opening}</TableCell>
                  <TableCell className="text-muted-foreground capitalize">{o.color}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(o.games)}</TableCell>
                  <TableCell className={`text-right tabular-nums ${score >= 50 ? "text-chart-1" : "text-chart-3"}`}>
                    {percent(o.score_percent)}
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      )}
    </Panel>
  );
}

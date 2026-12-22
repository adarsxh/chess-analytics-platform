import { scoreColor, WdlBar } from "@/components/bars";
import { Panel } from "@/components/panel";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { Schemas } from "@/lib/api-schema-types";
import { count, decimal, percent } from "@/lib/format";
import { cn } from "@/lib/utils";

const BANDS: Record<Schemas["OpponentQuality"]["band"], string> = {
  much_lower: "25+ lower",
  lower: "10–24 lower",
  similar: "Within ±9",
  higher: "10–24 higher",
  much_higher: "25+ higher",
};

/** Results and errors by the opponent's rating minus yours, before the game (ADR-030). */
export function OpponentTable({ rows }: { rows: Schemas["OpponentQuality"][] }) {
  const ordered = (Object.keys(BANDS) as (keyof typeof BANDS)[]).flatMap((band) => rows.filter((r) => r.band === band));
  return (
    <Panel title="By opponent strength">
      <p className="-mt-2 text-sm text-muted-foreground">Their rating minus yours, before the game.</p>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Opponent</TableHead>
            <TableHead className="text-right">Games</TableHead>
            <TableHead className="w-[22%]">W / D / L</TableHead>
            <TableHead className="text-right">Score</TableHead>
            <TableHead className="text-right">Accuracy</TableHead>
            <TableHead className="text-right">Blunders / game</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {ordered.map((r) => (
            <TableRow key={r.band}>
              <TableCell className="font-medium">{BANDS[r.band]}</TableCell>
              <TableCell className="text-right tabular-nums">{count(r.games)}</TableCell>
              <TableCell>
                <WdlBar wins={r.wins} draws={r.draws} losses={r.losses} />
              </TableCell>
              <TableCell className={cn("text-right font-medium tabular-nums", scoreColor(Number(r.score_percent ?? 50)))}>
                {percent(r.score_percent)}
              </TableCell>
              <TableCell className="text-right tabular-nums">{percent(r.accuracy)}</TableCell>
              <TableCell className="text-right tabular-nums">{decimal(r.blunders_per_game)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      <p className="text-xs text-muted-foreground">
        Your first game in each time control has no rating before it, so it isn&apos;t counted here.
      </p>
    </Panel>
  );
}

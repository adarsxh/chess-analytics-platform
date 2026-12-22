import Link from "next/link";

import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { Schemas } from "@/lib/api-schema-types";
import { dayMonthYear, percent } from "@/lib/format";
import { LABEL_BY_ID } from "@/lib/moves";
import { withParams } from "@/lib/url";
import { cn } from "@/lib/utils";

const RESULT = {
  win: { text: "Won", className: "bg-chart-1/15 text-chart-1" },
  loss: { text: "Lost", className: "bg-chart-3/15 text-chart-3" },
  draw: { text: "Draw", className: "bg-muted text-muted-foreground" },
} as const;

/** One row per game, newest first; a row opens the game panel (?game=). */
export function GamesTable({
  games,
  query,
  open,
  showPlatform,
}: {
  games: Schemas["ListedGame"][];
  query: URLSearchParams;
  open: number | null;
  showPlatform: boolean;
}) {
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Date</TableHead>
          <TableHead>Result</TableHead>
          <TableHead>Opponent</TableHead>
          <TableHead>Time control</TableHead>
          <TableHead className="text-right">Rating</TableHead>
          <TableHead className="text-right">Accuracy</TableHead>
          <TableHead className="text-right" title="Blunders · mistakes · inaccuracies">B · M · I</TableHead>
          <TableHead>Opening</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {games.map((g) => {
          const result = RESULT[g.outcome];
          return (
            <TableRow key={g.game_id} className={cn("relative", open === g.game_id && "bg-muted")}>
              <TableCell className="whitespace-nowrap tabular-nums text-muted-foreground">
                {dayMonthYear(g.end_time.slice(0, 10))}
              </TableCell>
              <TableCell>
                <span className={cn("rounded px-2 py-0.5 text-xs font-semibold", result.className)}>{result.text}</span>
              </TableCell>
              <TableCell className="max-w-48 truncate">
                <span
                  className={cn(
                    "mr-2 inline-block size-2.5 rounded-full border align-middle",
                    g.color === "white" ? "bg-[#e6e9ee]" : "bg-[#20262f]",
                  )}
                  title={`You played ${g.color}`}
                />
                {/* The whole row is the link (stretched): one tab stop per game. */}
                <Link
                  href={withParams(query, { game: String(g.game_id), move: null })}
                  scroll={false}
                  className="font-medium after:absolute after:inset-0"
                  aria-label={`Open the game against ${g.opponent_username} on ${dayMonthYear(g.end_time.slice(0, 10))}`}
                >
                  {g.opponent_username}
                </Link>
                {g.opponent_rating_after !== null && <span className="text-muted-foreground"> ({g.opponent_rating_after})</span>}
              </TableCell>
              <TableCell className="whitespace-nowrap capitalize text-muted-foreground">
                {g.time_class}
                {showPlatform && <span className="normal-case"> · {g.platform === "lichess" ? "Lichess" : "Chess.com"}</span>}
              </TableCell>
              <TableCell className="text-right tabular-nums">{g.rating_after ?? "–"}</TableCell>
              <TableCell className="text-right tabular-nums">{g.analysed ? percent(g.accuracy) : "–"}</TableCell>
              <TableCell className="text-right">
                {g.analysed ? (
                  <span className="inline-flex gap-2 text-xs tabular-nums">
                    <span style={{ color: LABEL_BY_ID.blunder.color }} title="Blunders">{g.blunders}</span>
                    <span style={{ color: LABEL_BY_ID.mistake.color }} title="Mistakes">{g.mistakes}</span>
                    <span style={{ color: LABEL_BY_ID.inaccuracy.color }} title="Inaccuracies">{g.inaccuracies}</span>
                  </span>
                ) : (
                  <span className="text-xs text-muted-foreground">not analysed</span>
                )}
              </TableCell>
              <TableCell className="max-w-56 truncate text-muted-foreground" title={g.opening_name ?? undefined}>
                {g.opening_name ?? "–"}
              </TableCell>
            </TableRow>
          );
        })}
      </TableBody>
    </Table>
  );
}

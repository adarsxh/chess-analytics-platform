import { X } from "lucide-react";
import Link from "next/link";

import { Panel } from "@/components/panel";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { Schemas } from "@/lib/api-schema-types";
import { count, dayMonthYear, percent } from "@/lib/format";
import { clock, DIMENSIONS, LABEL_BY_ID, type MoveRef, moveParam, type Segment, seconds } from "@/lib/moves";
import { withParams } from "@/lib/url";
import { cn } from "@/lib/utils";

/** The moves behind the clicked chart segment, newest first; a row opens the move panel. */
export function MoveList({
  list,
  segment,
  query,
  open,
}: {
  list: Schemas["MoveList"];
  segment: Segment;
  query: URLSearchParams;
  open: MoveRef | null;
}) {
  const label = LABEL_BY_ID[segment.label];
  const bucket = (DIMENSIONS[segment.dimension] as Record<string, string>)[segment.bucket];
  const shown = list.moves.length < list.total ? ` · newest ${count(list.moves.length)}` : "";
  return (
    <Panel
      title={`${label.name} · ${bucket}`}
      action={
        <Link
          href={withParams(query, { segment: null, move: null })}
          scroll={false}
          className="flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground"
        >
          <X className="size-3.5" aria-hidden="true" /> Close
        </Link>
      }
    >
      <p id="moves" className="-mt-2 scroll-mt-6 text-sm text-muted-foreground">
        {count(list.total)} of your moves{shown}. Open one to see the position on the board.
      </p>
      {list.moves.length === 0 ? (
        <p className="text-sm text-muted-foreground">No moves in this segment.</p>
      ) : (
        <div className="max-h-[26rem] overflow-y-auto">
          <Table>
            <TableHeader className="sticky top-0 bg-card">
              <TableRow>
                <TableHead>Date</TableHead>
                <TableHead>Opponent</TableHead>
                <TableHead>Move</TableHead>
                <TableHead className="text-right">Win % lost</TableHead>
                <TableHead className="text-right">Thought</TableHead>
                <TableHead className="text-right">Clock</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {list.moves.map((m) => {
                const ref = { gameId: m.game_id, ply: m.ply };
                const active = open?.gameId === m.game_id && open.ply === m.ply;
                return (
                  <TableRow key={moveParam(ref)} className={cn("relative", active && "bg-muted")}>
                    <TableCell className="text-muted-foreground tabular-nums">{dayMonthYear(m.end_time.slice(0, 10))}</TableCell>
                    <TableCell className="max-w-40 truncate">
                      {m.opponent}
                      {m.opponent_rating !== null && <span className="text-muted-foreground"> ({m.opponent_rating})</span>}
                    </TableCell>
                    <TableCell className="font-semibold">
                      {/* The whole row is the link (stretched): one tab stop per move. */}
                      <Link
                        href={withParams(query, { move: moveParam(ref) })}
                        scroll={false}
                        className="after:absolute after:inset-0"
                        aria-label={`Open move ${m.move_number}${m.color === "white" ? "." : "…"} ${m.san} against ${m.opponent}`}
                      >
                        {m.move_number}
                        {m.color === "white" ? ". " : "… "}
                        {m.san}
                      </Link>
                    </TableCell>
                    <TableCell className="text-right tabular-nums" style={{ color: label.color }}>
                      {percent(m.win_loss, 0)}
                    </TableCell>
                    <TableCell className="text-right tabular-nums">{seconds(m.time_spent_ms)}</TableCell>
                    <TableCell className="text-right tabular-nums text-muted-foreground">{clock(m.clock_before_ms)}</TableCell>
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

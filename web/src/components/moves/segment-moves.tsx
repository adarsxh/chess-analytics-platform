import { MoveList } from "@/components/moves/move-list";
import { MovePanel } from "@/components/moves/move-panel";
import type { Filters } from "@/lib/filters";
import { type MoveRef, moveParam, neighbours, type Segment } from "@/lib/moves";
import { getStats, type ReadableScope } from "@/lib/stats";
import { withParams } from "@/lib/url";

/**
 * Under a page's move charts: the clicked segment's moves, and the studied move's side
 * panel (stepping through that list). Both come from the URL.
 */
export async function SegmentMoves({
  scope,
  filters,
  segment,
  move,
  query,
  pathname,
}: {
  scope: ReadableScope;
  filters: Filters;
  segment: Segment | null;
  move: MoveRef | null;
  query: URLSearchParams;
  pathname: string;
}) {
  const list = segment
    ? await getStats("moves", scope, filters, {
        dimension: segment.dimension,
        bucket: segment.bucket,
        label: segment.label,
        limit: 50,
      })
    : null;
  const refs = (list?.moves ?? []).map((m) => ({ gameId: m.game_id, ply: m.ply }));
  const step = move ? neighbours(refs, move) : { previous: null, next: null };
  const href = (ref: MoveRef | null) => ref && `${pathname}${withParams(query, { move: moveParam(ref) })}`;
  return (
    <>
      {list && segment && <MoveList list={list} segment={segment} query={query} open={move} />}
      {move && (
        <MovePanel
          move={move}
          closeHref={`${pathname}${withParams(query, { move: null })}`}
          previousHref={href(step.previous)}
          nextHref={href(step.next)}
        />
      )}
    </>
  );
}

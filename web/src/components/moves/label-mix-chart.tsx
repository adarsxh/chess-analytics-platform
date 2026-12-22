import Link from "next/link";
import type { ReactNode } from "react";

import { Panel } from "@/components/panel";
import { count, percent } from "@/lib/format";
import { type Dimension, LABELS, mix, type MoveBucket, type Segment, segmentParam } from "@/lib/moves";
import { withParams } from "@/lib/url";
import { cn } from "@/lib/utils";

/**
 * One 100% bar per bucket (e.g. per game phase), split into the move labels from Great
 * (left) to Blunder (right), so both ends line up and compare directly. Every segment is a
 * link: it opens the list of those moves below the chart (the segment is in the URL).
 */
export function LabelMixChart({
  title,
  dimension,
  buckets,
  selected,
  query,
  footnote,
}: {
  title: string;
  dimension: Dimension;
  buckets: { id: string; name: string; row: MoveBucket }[];
  selected: Segment | null;
  query: URLSearchParams;
  footnote?: ReactNode;
}) {
  const mine = selected?.dimension === dimension ? selected : null;
  const href = (segment: Segment) =>
    `${withParams(query, { segment: mine && segmentParam(mine) === segmentParam(segment) ? null : segmentParam(segment), move: null })}#moves`;
  return (
    <Panel title={title}>
      {buckets.every((b) => b.row.moves === 0) ? (
        <p className="text-sm text-muted-foreground">No analysed moves here yet.</p>
      ) : (
        <div className="flex flex-col gap-3">
          {buckets.map((b) => (
            <div key={b.id} className="grid grid-cols-[9.5rem_1fr] items-center gap-3">
              <div className="flex flex-col">
                <span className="text-sm font-medium">{b.name}</span>
                <span className="text-xs text-muted-foreground tabular-nums">
                  {count(b.row.moves)} moves · {percent(b.row.accuracy, 0)}
                </span>
              </div>
              <div className="flex h-7 gap-px overflow-hidden rounded-md">
                {mix(b.row)
                  .filter((p) => p.per100 > 0)
                  .map((p) => {
                    const segment = { dimension, bucket: b.id, label: p.label };
                    const active = mine?.bucket === b.id && mine.label === p.label;
                    return (
                      <Link
                        key={p.label}
                        href={href(segment)}
                        scroll={false}
                        title={`${b.name} · ${p.name}: ${p.per100.toFixed(1)} per 100 moves. Click to see them.`}
                        aria-label={`${b.name}, ${p.name}: ${p.per100.toFixed(1)} per 100 moves`}
                        aria-current={active ? "true" : undefined}
                        className={cn(
                          "flex min-w-0 items-center justify-center text-[11px] font-semibold text-black/70 transition-opacity hover:opacity-100",
                          mine && !active && "opacity-35",
                          active && "ring-2 ring-foreground ring-inset",
                        )}
                        style={{ width: `${p.per100}%`, background: p.color }}
                      >
                        {p.per100 >= 7 ? p.per100.toFixed(0) : ""}
                      </Link>
                    );
                  })}
              </div>
            </div>
          ))}
        </div>
      )}
      <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-muted-foreground">
        {LABELS.map((l) => (
          <span key={l.id} className="flex items-center gap-1.5">
            <span className="size-2.5 rounded-sm" style={{ background: l.color }} />
            {l.name}
          </span>
        ))}
      </div>
      {footnote && <p className="text-xs text-muted-foreground">{footnote}</p>}
    </Panel>
  );
}

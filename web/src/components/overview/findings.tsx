import { ArrowRight } from "lucide-react";
import Link from "next/link";

import { Emphasis, Panel } from "@/components/panel";
import type { Finding } from "@/lib/insights";
import { withParams } from "@/lib/url";

const LINK_TEXT = { time: "See these moves", accuracy: "See these moves", openings: "Open Openings" };

/** `filters`: the page's filter query, kept when a finding opens its page. */
export function Findings({ items, filters }: { items: Finding[]; filters: string }) {
  return (
    <Panel title="What stands out">
      {items.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          Nothing stands out clearly yet: findings appear once enough games are analysed.
        </p>
      ) : (
        <ul className="flex flex-col gap-3">
          {items.map((f) => (
            <li key={f.tag} className="flex flex-col gap-1.5 rounded-lg bg-muted p-4">
              <span className="text-[11px] font-semibold tracking-[0.08em] text-[#f5a66b] uppercase">{f.tag}</span>
              <p className="text-sm leading-relaxed text-muted-foreground">
                <Emphasis text={f.text} />
              </p>
              <Link
                href={`/${f.page}${withParams(filters, { segment: f.segment ?? null })}${f.segment ? "#moves" : ""}`}
                className="flex items-center gap-1 self-start text-xs font-medium text-chart-1 hover:underline"
              >
                {f.segment ? LINK_TEXT[f.page] : LINK_TEXT.openings} <ArrowRight className="size-3" aria-hidden="true" />
              </Link>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

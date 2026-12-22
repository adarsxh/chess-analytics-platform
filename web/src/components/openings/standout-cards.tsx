import { WdlBar } from "@/components/bars";
import type { Schemas } from "@/lib/api-schema-types";
import { count, percent } from "@/lib/format";
import { type Color, type Standout, STANDOUT_MIN_GAMES, standouts } from "@/lib/openings";
import { cn } from "@/lib/utils";

/** Best and weakest opening per colour: where to keep going and what to fix. */
export function StandoutCards({ openings }: { openings: Schemas["OpeningStats"][] }) {
  const colors: Color[] = ["white", "black"];
  const cards = colors.flatMap((color) => {
    const { best, worst } = standouts(openings, color);
    const name = color === "white" ? "White" : "Black";
    return [
      { key: `${color}-best`, label: `Best as ${name}`, item: best, good: true },
      { key: `${color}-worst`, label: `Weakest as ${name}`, item: worst, good: false },
    ];
  });
  return (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
      {cards.map((c) => (
        <Card key={c.key} label={c.label} item={c.item} good={c.good} />
      ))}
    </div>
  );
}

function Card({ label, item, good }: { label: string; item: Standout | null; good: boolean }) {
  return (
    <div className="flex min-w-0 flex-col gap-2 rounded-xl border bg-card p-5">
      <span className="text-sm text-muted-foreground">{label}</span>
      {item ? (
        <>
          <span className="truncate text-lg font-semibold" title={item.opening.opening}>
            {item.opening.opening}
          </span>
          <div className="flex items-baseline gap-2">
            <span className={cn("text-2xl font-bold tabular-nums", good ? "text-chart-1" : "text-chart-3")}>
              {percent(item.score)}
            </span>
            <span className="text-sm text-muted-foreground">in {count(item.opening.games)} games</span>
          </div>
          <WdlBar className="mt-1" wins={item.opening.wins} draws={item.opening.draws} losses={item.opening.losses} />
        </>
      ) : (
        <span className="text-sm text-muted-foreground">
          Needs two openings with {STANDOUT_MIN_GAMES}+ games.
        </span>
      )}
    </div>
  );
}

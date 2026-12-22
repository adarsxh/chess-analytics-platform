"use client";

import { Lightbulb } from "lucide-react";
import { useState, useTransition } from "react";

import { explainMove, type Explanation } from "@/app/(app)/actions";
import { Button } from "@/components/ui/button";

/** "Why?": hidden until asked, so the position can be studied first. */
export function ExplainMove({ gameId, ply }: { gameId: number; ply: number }) {
  const [result, setResult] = useState<{ key: string; value: Explanation } | null>(null);
  const [pending, startTransition] = useTransition();
  const key = `${gameId}:${ply}`;
  const shown = result?.key === key ? result.value : null; // a new move hides the old answer

  if (!shown) {
    return (
      <Button
        variant="outline"
        size="sm"
        className="self-start"
        disabled={pending}
        onClick={() => startTransition(async () => setResult({ key, value: await explainMove(gameId, ply) }))}
      >
        <Lightbulb aria-hidden="true" /> {pending ? "Thinking…" : "Show why"}
      </Button>
    );
  }
  if (!shown.ok) return <p className="text-sm text-muted-foreground">{shown.message}</p>;
  return (
    <div className="flex flex-col gap-2 rounded-lg bg-muted p-4 text-sm" role="status">
      <p className="font-medium">{shown.headline}</p>
      {shown.details.length > 0 && (
        <ul className="flex list-disc flex-col gap-1 pl-4 text-muted-foreground">
          {shown.details.map((d) => (
            <li key={d}>{d}</li>
          ))}
        </ul>
      )}
      {shown.motifs.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {shown.motifs.map((m) => (
            <span key={m} className="rounded bg-background px-2 py-0.5 text-xs capitalize text-muted-foreground">
              {m.replaceAll("_", " ")}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

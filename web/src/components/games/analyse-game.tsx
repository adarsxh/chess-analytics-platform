"use client";

import { Cpu } from "lucide-react";
import { useState, useTransition } from "react";

import { analyseGame } from "@/app/(app)/actions";
import { Button } from "@/components/ui/button";

export function AnalyseGame({ gameId }: { gameId: number }) {
  const [result, setResult] = useState<{ ok: boolean; message: string } | null>(null);
  const [pending, startTransition] = useTransition();
  if (result) {
    return <p className={`text-sm ${result.ok ? "text-muted-foreground" : "text-destructive"}`} role="status">{result.message}</p>;
  }
  return (
    <Button size="sm" className="self-start" disabled={pending} onClick={() => startTransition(async () => setResult(await analyseGame(gameId)))}>
      <Cpu aria-hidden="true" /> {pending ? "Queueing…" : "Analyse this game"}
    </Button>
  );
}

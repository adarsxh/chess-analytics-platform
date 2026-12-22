"use client";

import { Cpu, Square } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState, useTransition } from "react";

import { analysis, type AnalysisState } from "@/app/(app)/actions";
import { Button } from "@/components/ui/button";
import type { Schemas } from "@/lib/api-schema-types";
import { count } from "@/lib/format";

const POLL_MS = 5000;
const SECONDS_PER_GAME = 80; // one worker, Stockfish at 600k nodes, two lines (ADR-034)

type Progress = Schemas["AnalysisProgressResponse"];

export const analysing = (p: Progress) => p.expanding || p.queued + p.running > 0;

/**
 * "Analyse all" (ADR-028) for one account: how much is analysed, a button to analyse the
 * rest (behind all other work) or stop. While it runs it refreshes every 5 s, and the page's
 * numbers reload when it ends.
 */
export function AnalyseStrip({ platform, initial }: { platform: "chesscom" | "lichess"; initial: Progress }) {
  const router = useRouter();
  const [progress, setProgress] = useState(initial);
  const [message, setMessage] = useState<{ text: string; ok: boolean } | null>(null);
  const [pending, startTransition] = useTransition();
  const active = analysing(progress);

  const apply = (state: AnalysisState) => {
    if (!state.ok) return setMessage({ text: state.message, ok: false });
    setProgress(state.progress);
    setMessage(state.message ? { text: state.message, ok: true } : null);
  };

  useEffect(() => {
    if (!active) return;
    const timer = setInterval(async () => {
      const state = await analysis(platform, "read");
      if (!state.ok) return;
      setProgress(state.progress);
      if (!analysing(state.progress)) router.refresh(); // finished: show the new numbers
    }, POLL_MS);
    return () => clearInterval(timer);
  }, [active, platform, router]);

  const { analysed_games: analysed, total_games: total } = progress;
  const share = total ? analysed / total : 0;
  const remaining = total - analysed;
  const hours = Math.max(1, Math.round((remaining * SECONDS_PER_GAME) / 3600));

  return (
    <section className="flex flex-col gap-3 rounded-xl border bg-card p-5" aria-label="Engine analysis">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex min-w-60 flex-1 flex-col gap-2">
          <span className="text-sm">
            <span className="font-semibold tabular-nums">{Math.floor(share * 100)}%</span>
            <span className="text-muted-foreground"> of games analysed · {count(analysed)} of {count(total)}</span>
          </span>
          <div className="h-2 overflow-hidden rounded-full bg-muted" role="progressbar" aria-valuenow={Math.floor(share * 100)} aria-valuemin={0} aria-valuemax={100}>
            <div className="h-full rounded-full bg-chart-1 transition-[width]" style={{ width: `${share * 100}%` }} />
          </div>
        </div>
        {active ? (
          <Button variant="outline" disabled={pending || !(progress.queued || progress.expanding)} onClick={() => startTransition(async () => apply(await analysis(platform, "stop")))}>
            <Square aria-hidden="true" /> Stop
          </Button>
        ) : remaining > 0 ? (
          <Button disabled={pending} onClick={() => startTransition(async () => apply(await analysis(platform, "start")))}>
            <Cpu aria-hidden="true" /> Analyse the other {count(remaining)}
          </Button>
        ) : null}
      </div>
      <p className={`text-xs ${message && !message.ok ? "text-destructive" : "text-muted-foreground"}`} role="status">
        {message?.text ??
          (active
            ? progress.expanding && !progress.queued
              ? "Preparing the list of games…"
              : `${count(progress.queued)} waiting · ${progress.running} being analysed now. Numbers update when it ends.`
            : remaining > 0
              ? `Only analysed games count in accuracy and errors. About ${hours} h on one worker, less with more; it runs behind new games and can be stopped any time.`
              : "Every game is analysed with the current engine settings.")}
      </p>
    </section>
  );
}

"use client";

import { BadgeCheck, Check, Copy, ShieldQuestion } from "lucide-react";
import { useEffect, useState, useTransition } from "react";

import { checkClaim, type ClaimState, startClaim } from "@/app/(app)/actions";
import { HowToVerify } from "@/components/accounts/how-to-verify";
import { Button } from "@/components/ui/button";
import type { Schemas } from "@/lib/api";

type Claim = Schemas["ClaimResponse"];

const SPACING_MS = 20_000; // the API allows one check per 20 s (ADR-054)

/** Seconds until the next check is allowed, ticking every second. */
function useWait(checkedAt: string | null | undefined): number {
  const [now, setNow] = useState(() => Date.now());
  const until = checkedAt ? new Date(checkedAt).getTime() + SPACING_MS : 0;
  useEffect(() => {
    if (until <= Date.now()) return;
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, [until, now]);
  return Math.max(0, Math.ceil((until - now) / 1000));
}

const WHERE = {
  chesscom: "chess.com → Settings → Profile",
  lichess: "lichess.org → Preferences → Edit profile",
} as const;

/**
 * "Verify it's mine" for a saved account (ADR-054): get a one-time code, put it in the
 * public profile, check. Only verified accounts fill the dashboard.
 */
export function VerifyAccount({ platform, username, pending }: { platform: "chesscom" | "lichess"; username: string; pending?: Claim }) {
  const [state, setState] = useState<ClaimState>(pending ? { ok: true, claim: pending } : undefined);
  const [copied, setCopied] = useState(false);
  const [busy, startTransition] = useTransition();
  const claim = state?.claim;
  const wait = useWait(claim?.checked_at);
  const run = (action: () => Promise<ClaimState>) =>
    startTransition(async () => {
      const next = await action();
      setState((prev) => ({ ok: next?.ok ?? false, message: next?.message, claim: next?.claim ?? prev?.claim }));
    });

  if (claim?.status === "verified") {
    return (
      <p role="status" className="flex items-center gap-1.5 text-sm text-emerald-500">
        <BadgeCheck className="size-4" aria-hidden="true" /> {state?.message ?? "Verified: it's yours."}
      </p>
    );
  }

  if (!claim?.code) {
    return (
      <div className="flex flex-col gap-1">
        <div className="flex flex-wrap items-center gap-1">
          <Button variant="outline" size="sm" disabled={busy} onClick={() => run(() => startClaim(platform, username))}>
            <ShieldQuestion aria-hidden="true" /> {busy ? "One moment…" : "Verify it's mine"}
          </Button>
          <HowToVerify platform={platform} />
        </div>
        {state?.message && (
          <p role="status" className="text-xs text-destructive">
            {state.message}
          </p>
        )}
      </div>
    );
  }

  const [first, ...rest] = claim.fields;
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(claim.code ?? "");
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      // Clipboard refused: the code is on screen to copy by hand.
    }
  };

  return (
    <div className="flex max-w-xl flex-col gap-3 rounded-lg border bg-muted/30 p-4 text-sm">
      <div className="flex items-center justify-between gap-2">
        <p className="font-medium">Verify that {username} is yours</p>
        <HowToVerify platform={platform} />
      </div>
      <ol className="flex list-decimal flex-col gap-2 pl-5 text-muted-foreground">
        <li>
          Copy this code:{" "}
          <span className="inline-flex items-center gap-1 align-middle">
            <code className="rounded bg-background px-2 py-0.5 font-mono text-foreground">{claim.code}</code>
            <Button variant="ghost" size="icon-sm" aria-label="Copy the code" onClick={copy}>
              {copied ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
            </Button>
          </span>
        </li>
        <li>
          Paste it into the <span className="text-foreground">{first}</span> field of your profile ({WHERE[platform]}) and save.
          {rest.length > 0 && <> ({rest.join(" or ")} works too, but may not be public.)</>}
        </li>
        <li>Come back and press Check now. Afterwards you can remove the code.</li>
      </ol>
      <div className="flex flex-wrap items-center gap-3">
        <Button size="sm" disabled={busy || wait > 0} onClick={() => run(() => checkClaim(claim.claim_id))}>
          {busy ? "Checking…" : wait > 0 ? `Check again in ${wait}s` : "Check now"}
        </Button>
        <span className="text-xs text-muted-foreground">
          The code works until {new Date(claim.expires_at).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" })}.
        </span>
      </div>
      {state?.message && (
        <p role="status" className={`text-xs ${state.ok ? "text-muted-foreground" : "text-destructive"}`}>
          {state.message}
        </p>
      )}
    </div>
  );
}

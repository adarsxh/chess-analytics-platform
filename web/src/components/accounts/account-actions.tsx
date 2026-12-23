"use client";

import { RefreshCw, Trash2 } from "lucide-react";
import { useState, useTransition } from "react";

import { type AccountState, syncAccount, unlinkAccount } from "@/app/(app)/actions";
import { Button } from "@/components/ui/button";

/** Sync and Remove for one linked account; Remove asks once more, in place. */
export function AccountActions({ platform, username }: { platform: string; username: string }) {
  const [state, setState] = useState<AccountState>(undefined);
  const [confirming, setConfirming] = useState(false);
  const [pending, startTransition] = useTransition();
  const run = (action: () => Promise<AccountState>) => startTransition(async () => setState(await action()));

  return (
    <div className="flex flex-col items-end gap-1">
      <div className="flex gap-2">
        {confirming ? (
          <>
            <Button variant="outline" size="sm" disabled={pending} onClick={() => setConfirming(false)}>
              Keep
            </Button>
            <Button variant="destructive" size="sm" disabled={pending} onClick={() => run(() => unlinkAccount(platform, username))}>
              <Trash2 aria-hidden="true" /> {pending ? "Removing…" : "Remove it"}
            </Button>
          </>
        ) : (
          <>
            <Button variant="outline" size="sm" disabled={pending} onClick={() => run(() => syncAccount(platform, username))}>
              <RefreshCw aria-hidden="true" className={pending ? "animate-spin" : undefined} /> Sync
            </Button>
            <Button variant="ghost" size="sm" disabled={pending} onClick={() => (setState(undefined), setConfirming(true))}>
              Remove
            </Button>
          </>
        )}
      </div>
      <p role="status" className={`text-xs ${state && !state.ok ? "text-destructive" : "text-muted-foreground"}`}>
        {confirming && !state ? "Its games stay; you can link it again." : state?.message}
      </p>
    </div>
  );
}

"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useActionState } from "react";

import { confirmReset } from "@/app/sign-in/actions";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

export function ResetForm() {
  const token = useSearchParams().get("token") ?? "";
  const [state, action, pending] = useActionState(confirmReset, undefined);
  if (!token) {
    return (
      <div className="flex flex-col gap-4">
        <p className="text-sm">This page needs the link from the reset email.</p>
        <Link href="/forgot-password" className="text-sm text-muted-foreground hover:text-foreground">
          Ask for a new link →
        </Link>
      </div>
    );
  }
  return (
    <form action={action} className="flex flex-col gap-4">
      <input type="hidden" name="token" value={token} />
      <div className="flex flex-col gap-2">
        <Label htmlFor="new-password">New password</Label>
        <Input id="new-password" name="password" type="password" autoComplete="new-password" minLength={10} required className="h-10" aria-describedby="new-password-hint" />
        <p id="new-password-hint" className="text-xs text-muted-foreground">
          At least 10 characters.
        </p>
      </div>
      <div className="flex flex-col gap-2">
        <Label htmlFor="repeat-password">Repeat it</Label>
        <Input id="repeat-password" name="repeat" type="password" autoComplete="new-password" minLength={10} required className="h-10" />
      </div>
      {state?.error && (
        <p role="alert" className="rounded-md bg-destructive/10 px-3 py-2 text-sm text-destructive">
          {state.error}{" "}
          {state.error.includes("expired") && (
            <Link href="/forgot-password" className="underline">
              Ask for a new link.
            </Link>
          )}
        </p>
      )}
      <Button type="submit" size="lg" className="h-10" disabled={pending}>
        {pending ? "One moment…" : "Set new password"}
      </Button>
    </form>
  );
}

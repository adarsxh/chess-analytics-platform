"use client";

import Link from "next/link";
import { useActionState } from "react";

import { requestReset } from "@/app/sign-in/actions";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

export function ForgotForm() {
  const [state, action, pending] = useActionState(requestReset, undefined);
  if (state?.ok) {
    return (
      <div className="flex flex-col gap-4" role="status">
        <p className="text-sm">
          If an account has <span className="font-medium">{state.email}</span>, a reset link is on its way. It works once,
          for 30 minutes. Check your spam folder if it doesn&apos;t arrive.
        </p>
        <Link href="/sign-in" className="text-sm text-muted-foreground hover:text-foreground">
          ← Back to sign in
        </Link>
      </div>
    );
  }
  return (
    <form action={action} className="flex flex-col gap-4">
      <div className="flex flex-col gap-2">
        <Label htmlFor="forgot-email">Email</Label>
        <Input id="forgot-email" name="email" type="email" autoComplete="email" defaultValue={state?.email} required className="h-10" />
      </div>
      {state?.error && (
        <p role="alert" className="rounded-md bg-destructive/10 px-3 py-2 text-sm text-destructive">
          {state.error}
        </p>
      )}
      <Button type="submit" size="lg" className="h-10" disabled={pending}>
        {pending ? "One moment…" : "Email me a link"}
      </Button>
      <Link href="/sign-in" className="self-center text-sm text-muted-foreground hover:text-foreground">
        ← Back to sign in
      </Link>
    </form>
  );
}

"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useActionState } from "react";

import { createAccount, type FormState, signIn } from "@/app/sign-in/actions";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

function CredentialsForm({
  id,
  action,
  submit,
  passwordHint,
}: {
  id: string;
  action: (state: FormState, formData: FormData) => Promise<FormState>;
  submit: string;
  passwordHint?: string;
}) {
  const [state, formAction, pending] = useActionState(action, undefined);
  return (
    <form action={formAction} className="flex flex-col gap-4 pt-4">
      <div className="flex flex-col gap-2">
        <Label htmlFor={`${id}-email`}>Email</Label>
        <Input
          id={`${id}-email`}
          name="email"
          type="email"
          autoComplete="email"
          defaultValue={state?.email}
          required
          className="h-10"
        />
      </div>
      <div className="flex flex-col gap-2">
        <Label htmlFor={`${id}-password`}>Password</Label>
        <Input
          id={`${id}-password`}
          name="password"
          type="password"
          autoComplete={id === "create" ? "new-password" : "current-password"}
          minLength={id === "create" ? 10 : undefined}
          required
          className="h-10"
          aria-describedby={passwordHint ? `${id}-hint` : undefined}
        />
        {passwordHint && (
          <p id={`${id}-hint`} className="text-xs text-muted-foreground">
            {passwordHint}
          </p>
        )}
      </div>
      {state?.error && (
        <p role="alert" className="rounded-md bg-destructive/10 px-3 py-2 text-sm text-destructive">
          {state.error}
        </p>
      )}
      <Button type="submit" size="lg" className="h-10" disabled={pending}>
        {pending ? "One moment…" : submit}
      </Button>
      {id === "sign-in" && (
        <Link href="/forgot-password" className="self-center text-sm text-muted-foreground hover:text-foreground">
          Forgot password?
        </Link>
      )}
    </form>
  );
}

export function SignInForm() {
  return (
    <Tabs defaultValue="sign-in">
      <TabsList className="w-full">
        <TabsTrigger value="sign-in">Sign in</TabsTrigger>
        <TabsTrigger value="create">Create account</TabsTrigger>
      </TabsList>
      <TabsContent value="sign-in">
        <CredentialsForm id="sign-in" action={signIn} submit="Sign in" />
      </TabsContent>
      <TabsContent value="create">
        <CredentialsForm
          id="create"
          action={createAccount}
          submit="Create account"
          passwordHint="At least 10 characters."
        />
      </TabsContent>
    </Tabs>
  );
}

/** After a password reset: say it worked, above the form. */
export function ResetNotice() {
  if (useSearchParams().get("reset") !== "done") return null;
  return (
    <p role="status" className="mb-4 rounded-md bg-primary/10 px-3 py-2 text-sm">
      Password changed. Sign in with the new one; every other session was signed out.
    </p>
  );
}

import type { Metadata } from "next";

import { SignInForm } from "@/app/sign-in/sign-in-form";
import { Logo } from "@/components/logo";

export const metadata: Metadata = { title: "Sign in" };

export default function SignInPage() {
  return (
    <main className="flex min-h-screen items-center justify-center px-4 py-12">
      <div className="flex w-full max-w-sm flex-col gap-8">
        <div className="flex flex-col items-center gap-3 text-center">
          <Logo className="size-10" />
          <h1 className="text-2xl font-semibold tracking-tight">Chess Analytics</h1>
          <p className="text-sm text-muted-foreground">
            Your Chess.com and Lichess games, analysed with Stockfish.
          </p>
        </div>
        <div className="rounded-xl border bg-card p-6">
          <SignInForm />
        </div>
      </div>
    </main>
  );
}

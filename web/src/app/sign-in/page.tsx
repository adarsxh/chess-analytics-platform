import type { Metadata } from "next";
import { Suspense } from "react";

import { ResetNotice, SignInForm } from "@/app/sign-in/sign-in-form";
import { AuthShell } from "@/components/auth-shell";

export const metadata: Metadata = { title: "Sign in" };

export default function SignInPage() {
  return (
    <AuthShell subtitle="Your Chess.com and Lichess games, analysed with Stockfish.">
      <Suspense>
        <ResetNotice />
      </Suspense>
      <SignInForm />
    </AuthShell>
  );
}

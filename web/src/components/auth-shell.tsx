import type { ReactNode } from "react";

import { Logo } from "@/components/logo";

/** The signed-out pages' frame: logo, title and a card (sign in, forgot / reset password). */
export function AuthShell({ subtitle, children }: { subtitle: string; children: ReactNode }) {
  return (
    <main className="flex min-h-screen items-center justify-center px-4 py-12">
      <div className="flex w-full max-w-sm flex-col gap-8">
        <div className="flex flex-col items-center gap-3 text-center">
          <Logo className="size-10" />
          <h1 className="text-2xl font-semibold tracking-tight">Chess Analytics</h1>
          <p className="text-sm text-muted-foreground">{subtitle}</p>
        </div>
        <div className="rounded-xl border bg-card p-6">{children}</div>
      </div>
    </main>
  );
}

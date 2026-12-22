import type { Metadata } from "next";
import { Suspense } from "react";

import { Skeleton } from "@/components/ui/skeleton";
import { currentUser } from "@/lib/dal";

export const metadata: Metadata = { title: "Overview" };

export default function OverviewPage() {
  return (
    <div className="flex flex-col gap-6">
      <header className="flex flex-col gap-1">
        <h1 className="text-2xl font-semibold tracking-tight">Overview</h1>
        <Suspense fallback={<Skeleton className="h-4 w-64" />}>
          <Greeting />
        </Suspense>
      </header>
      <section className="rounded-xl border bg-card p-6 text-sm text-muted-foreground">
        The new Overview arrives in Phase 26. Until then, every page is on the current
        dashboard.
      </section>
    </div>
  );
}

async function Greeting() {
  const me = await currentUser();
  const accounts = me.players.length;
  return (
    <p className="text-sm text-muted-foreground">
      Signed in as {me.email} · {accounts} linked account{accounts === 1 ? "" : "s"}
    </p>
  );
}

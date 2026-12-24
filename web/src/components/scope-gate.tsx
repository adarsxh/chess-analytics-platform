import Link from "next/link";
import type { ReactNode } from "react";

import { EmptyState } from "@/components/empty-state";
import { FilterBar } from "@/components/filter-bar";
import { PageHeader } from "@/components/page-header";
import type { Filters } from "@/lib/filters";
import { PLATFORMS } from "@/lib/filters";
import { count } from "@/lib/format";
import type { ReadableScope, Scope } from "@/lib/stats";

/** A statistics page's header: its title, a subtitle and the filter bar. */
export function StatsHeader({ title, filters, subtitle }: { title: string; filters: Filters; subtitle?: ReactNode }) {
  return <PageHeader title={title} subtitle={subtitle} actions={<FilterBar filters={filters} />} />;
}

/** What a statistics page shows when the scope has no account to read (see `readable`). */
export function ScopeGate({ title, filters, scope }: { title: string; filters: Filters; scope: Scope }) {
  const empty =
    scope.kind === "not-linked" ? (
      <EmptyState title={`No verified ${PLATFORMS[scope.platform]} account`}>
        Add your account under <AccountsLink /> and verify it&apos;s yours, then its games appear here.
      </EmptyState>
    ) : scope.kind === "all" && scope.accounts === 0 ? (
      <EmptyState title="Verify your chess account to begin">
        Add your Chess.com or Lichess account under <AccountsLink /> and verify it&apos;s yours with a
        one-time code in your profile. Your games are then synced and analysed automatically.
      </EmptyState>
    ) : null;
  return (
    <>
      <StatsHeader title={title} filters={filters} />
      {empty}
    </>
  );
}

export function NoGames({ title, filters }: { title: string; filters: Filters }) {
  return (
    <>
      <StatsHeader title={title} filters={filters} />
      <EmptyState title="No games in this range">Try another time control or a longer period.</EmptyState>
    </>
  );
}

/** "adarsxh1 on Chess.com", or "All your accounts". */
export function scopeName(scope: ReadableScope): string {
  return scope.kind === "player" ? `${scope.username} on ${PLATFORMS[scope.platform]}` : "All your accounts";
}

export const games = (n: number) => `${count(n)} game${n === 1 ? "" : "s"}`;

function AccountsLink() {
  return (
    <Link href="/accounts" className="font-medium text-foreground underline underline-offset-4">
      My accounts
    </Link>
  );
}

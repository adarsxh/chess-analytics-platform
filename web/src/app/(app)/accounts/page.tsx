import { BadgeCheck, ExternalLink } from "lucide-react";
import type { Metadata } from "next";
import { Suspense } from "react";

import { AccountActions } from "@/components/accounts/account-actions";
import { LinkForm } from "@/components/accounts/link-form";
import { VerifyAccount } from "@/components/accounts/verify-account";
import { WdlBar } from "@/components/bars";
import { PageHeader } from "@/components/page-header";
import { Panel } from "@/components/panel";
import { Skeleton } from "@/components/ui/skeleton";
import { ago, PLATFORM_NAMES } from "@/lib/accounts";
import type { Schemas } from "@/lib/api";
import { currentUser, getAnalysisProgress, getClaims, getPlayer } from "@/lib/dal";
import { count } from "@/lib/format";

export const metadata: Metadata = { title: "My accounts" };

const PROFILE = {
  chesscom: (u: string) => `https://www.chess.com/member/${encodeURIComponent(u)}`,
  lichess: (u: string) => `https://lichess.org/@/${encodeURIComponent(u)}`,
};

export default function AccountsPage() {
  return (
    <div className="mx-auto flex max-w-[1000px] flex-col gap-6">
      <PageHeader
        title="My accounts"
        subtitle="Accounts you saved. Verify the ones that are yours: they fill your dashboard and can be fully analysed."
      />
      <Suspense fallback={<Skeleton className="h-48 rounded-xl" />}>
        <Linked />
      </Suspense>
      <Panel title="Save an account">
        <LinkForm />
      </Panel>
    </div>
  );
}

async function Linked() {
  const [me, claims] = await Promise.all([currentUser(), getClaims()]);
  if (me.players.length === 0) {
    return (
      <Panel title="Saved accounts">
        <p className="text-sm text-muted-foreground">
          None yet. Save your Chess.com or Lichess account below, then verify it&apos;s yours: your dashboard fills in
          once its games are synced.
        </p>
      </Panel>
    );
  }
  const pendingFor = (platform: string, username: string) =>
    claims.find((c) => c.status === "pending" && c.platform === platform && c.username.toLowerCase() === username.toLowerCase());
  return (
    <Panel title="Saved accounts">
      <ul className="flex flex-col divide-y">
        {me.players.map((p) => (
          <li key={`${p.platform}:${p.username}`} className="py-4 first:pt-0 last:pb-0">
            <Suspense fallback={<Skeleton className="h-16" />}>
              <Account platform={p.platform} username={p.username} verified={p.verified ?? false} pending={pendingFor(p.platform, p.username)} />
            </Suspense>
          </li>
        ))}
      </ul>
    </Panel>
  );
}

async function Account({
  platform,
  username,
  verified,
  pending,
}: {
  platform: "chesscom" | "lichess";
  username: string;
  verified: boolean;
  pending?: Schemas["ClaimResponse"];
}) {
  const [player, progress] = await Promise.all([getPlayer(platform, username), getAnalysisProgress(platform, username)]);
  const record = player?.record;
  const synced = player?.last_synced_at ?? null;
  const analysed = progress && progress.total_games > 0 ? Math.round((progress.analysed_games / progress.total_games) * 100) : null;

  return (
    <div className="flex flex-wrap items-start justify-between gap-4">
      <div className="flex min-w-0 flex-col gap-1.5">
        <div className="flex items-center gap-2">
          <a
            href={PROFILE[platform](username)}
            target="_blank"
            rel="noreferrer"
            className="flex items-center gap-1 font-semibold hover:underline"
          >
            {username} <ExternalLink className="size-3 text-muted-foreground" aria-hidden="true" />
          </a>
          <span className="rounded bg-muted px-1.5 py-0.5 text-xs text-muted-foreground">{PLATFORM_NAMES[platform]}</span>
          {verified ? (
            <span className="flex items-center gap-1 rounded bg-emerald-500/10 px-1.5 py-0.5 text-xs text-emerald-500">
              <BadgeCheck className="size-3" aria-hidden="true" /> Yours
            </span>
          ) : (
            <span className="rounded border px-1.5 py-0.5 text-xs text-muted-foreground">Saved</span>
          )}
        </div>
        <p className="text-sm text-muted-foreground">
          {record && record.games > 0 ? `${count(record.games)} games` : "No games yet"}
          {" · "}synced {ago(synced)}
          {analysed !== null && ` · ${analysed}% analysed`}
          {progress && progress.queued + progress.running > 0 && ` (${count(progress.queued + progress.running)} in the queue)`}
        </p>
        {record && record.games > 0 && (
          <div className="w-64 max-w-full">
            <WdlBar wins={record.wins} draws={record.draws} losses={record.losses} />
          </div>
        )}
        {!verified && (
          <div className="pt-2">
            <VerifyAccount platform={platform} username={username} pending={pending} />
          </div>
        )}
      </div>
      <AccountActions platform={platform} username={username} />
    </div>
  );
}

import { signOut } from "@/app/sign-in/actions";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { owned } from "@/lib/accounts";
import { currentUser } from "@/lib/dal";

const PLATFORM_NAMES = { chesscom: "Chess.com", lichess: "Lichess" } as const;

/** Sidebar footer: who is signed in, the accounts they own (ADR-054), sign out. */
export async function AccountPanel() {
  const me = await currentUser();
  const mine = owned(me.players);
  return (
    <div className="flex flex-col gap-3 rounded-xl border border-sidebar-border p-3">
      <span className="text-xs text-muted-foreground">Your accounts</span>
      {mine.length === 0 ? (
        <span className="text-sm text-muted-foreground">None verified yet</span>
      ) : (
        <ul className="flex flex-col gap-1.5 text-sm">
          {mine.map((p) => (
            <li key={`${p.platform}:${p.username}`} className="flex justify-between gap-2">
              <span className="truncate">{p.username}</span>
              <span className="text-muted-foreground">{PLATFORM_NAMES[p.platform]}</span>
            </li>
          ))}
        </ul>
      )}
      <div className="flex flex-col gap-2 border-t border-sidebar-border pt-3">
        <span className="truncate text-xs text-muted-foreground" title={me.email}>
          {me.email}
        </span>
        <form action={signOut}>
          <Button type="submit" variant="outline" size="sm" className="w-full">
            Sign out
          </Button>
        </form>
      </div>
    </div>
  );
}

export function AccountPanelSkeleton() {
  return <Skeleton className="h-36 w-full rounded-xl" />;
}

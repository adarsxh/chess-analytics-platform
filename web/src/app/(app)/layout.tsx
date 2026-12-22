import Link from "next/link";
import { Suspense } from "react";

import { AccountPanel, AccountPanelSkeleton } from "@/components/account-panel";
import { Logo } from "@/components/logo";
import { SidebarNav } from "@/components/sidebar-nav";

/** The signed-in app: sidebar for navigation only, the page beside it. */
export default function AppLayout({ children }: LayoutProps<"/">) {
  return (
    <div className="flex min-h-screen flex-col md:flex-row">
      <aside className="flex flex-col gap-7 border-b border-sidebar-border bg-sidebar px-4 py-6 md:sticky md:top-0 md:h-screen md:w-60 md:shrink-0 md:border-r md:border-b-0">
        <Link href="/" className="flex items-center gap-2.5 px-2">
          <Logo className="size-7" />
          <span className="font-semibold">Chess Analytics</span>
        </Link>
        <SidebarNav />
        <div className="md:mt-auto">
          <Suspense fallback={<AccountPanelSkeleton />}>
            <AccountPanel />
          </Suspense>
        </div>
      </aside>
      <main className="min-w-0 flex-1 px-5 py-7 md:px-9">{children}</main>
    </div>
  );
}

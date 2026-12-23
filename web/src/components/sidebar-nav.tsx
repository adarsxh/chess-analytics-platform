"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense } from "react";

import { NAV } from "@/lib/nav";
import { cn } from "@/lib/utils";

/**
 * The main navigation. The current page is highlighted once the path is known: pages with
 * an id in the path (/games/123) can't be prerendered with it, so the plain nav shows first.
 */
export function SidebarNav() {
  return (
    <Suspense fallback={<Nav pathname={null} />}>
      <CurrentNav />
    </Suspense>
  );
}

function CurrentNav() {
  return <Nav pathname={usePathname()} />;
}

function Nav({ pathname }: { pathname: string | null }) {
  return (
    <nav aria-label="Main" className="flex flex-col gap-5">
      {NAV.map(({ section, items }) => (
        <div key={section} className="flex flex-col gap-0.5">
          <span className="px-3 pb-1.5 text-[11px] font-semibold tracking-[0.08em] text-muted-foreground uppercase">
            {section}
          </span>
          {items.map(({ href, label, icon: Icon, ready }) => {
            const active = pathname !== null && (href === "/" ? pathname === "/" : pathname.startsWith(href));
            const classes = "flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm";
            if (!ready) {
              return (
                <span
                  key={href}
                  aria-disabled="true"
                  className={cn(classes, "cursor-default text-sidebar-foreground/50")}
                >
                  <Icon className="size-4" aria-hidden="true" />
                  {label}
                  <span className="ml-auto text-[10px] tracking-wide uppercase">Soon</span>
                </span>
              );
            }
            return (
              <Link
                key={href}
                href={href}
                aria-current={active ? "page" : undefined}
                className={cn(
                  classes,
                  "text-sidebar-foreground transition-colors hover:bg-sidebar-accent hover:text-sidebar-accent-foreground",
                  active && "bg-sidebar-accent font-medium text-sidebar-accent-foreground",
                )}
              >
                <Icon className="size-4" aria-hidden="true" />
                {label}
              </Link>
            );
          })}
        </div>
      ))}
    </nav>
  );
}

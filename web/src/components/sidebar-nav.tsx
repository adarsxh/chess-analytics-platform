"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { NAV } from "@/lib/nav";
import { cn } from "@/lib/utils";

export function SidebarNav() {
  const pathname = usePathname();
  return (
    <nav aria-label="Main" className="flex flex-col gap-5">
      {NAV.map(({ section, items }) => (
        <div key={section} className="flex flex-col gap-0.5">
          <span className="px-3 pb-1.5 text-[11px] font-semibold tracking-[0.08em] text-muted-foreground uppercase">
            {section}
          </span>
          {items.map(({ href, label, icon: Icon, ready }) => {
            const active = href === "/" ? pathname === "/" : pathname.startsWith(href);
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

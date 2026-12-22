import type { LucideIcon } from "lucide-react";
import { BarChart3, Clock, Crosshair, Grid2x2, List, UserRound, Users } from "lucide-react";

export type NavItem = { href: string; label: string; icon: LucideIcon; ready: boolean };

/** The sidebar. `ready: false` pages are still on the Streamlit dashboard (Phases 27–31). */
export const NAV: { section: string; items: NavItem[] }[] = [
  {
    section: "Analysis",
    items: [
      { href: "/", label: "Overview", icon: BarChart3, ready: true },
      { href: "/openings", label: "Openings", icon: Grid2x2, ready: false },
      { href: "/accuracy", label: "Accuracy", icon: Crosshair, ready: false },
      { href: "/time", label: "Time", icon: Clock, ready: false },
      { href: "/opponents", label: "Opponents", icon: Users, ready: false },
    ],
  },
  { section: "Games", items: [{ href: "/games", label: "All games", icon: List, ready: false }] },
  {
    section: "Account",
    items: [{ href: "/accounts", label: "My accounts", icon: UserRound, ready: false }],
  },
];

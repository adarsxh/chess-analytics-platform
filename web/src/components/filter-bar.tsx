"use client";

import { RefreshCw } from "lucide-react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useActionState, useTransition } from "react";

import { type SyncState, syncNow } from "@/app/(app)/actions";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import {
  type Filters,
  filtersQuery,
  PLATFORMS,
  type PlatformChoice,
  RANGES,
  type RangeChoice,
  TIME_CLASSES,
  type TimeClassChoice,
} from "@/lib/filters";

/** Every statistics page's top bar: whose games, which time control, which period; Sync. */
export function FilterBar({ filters }: { filters: Filters }) {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const [navigating, startNavigation] = useTransition();
  const [sync, syncAction, syncing] = useActionState<SyncState>(
    syncNow.bind(null, filters.platform),
    undefined,
  );

  // The page's own parameters (e.g. the explorer's line) stay; only the filters change.
  const change = (next: Partial<Filters>) =>
    startNavigation(() => router.replace(`${pathname}${filtersQuery({ ...filters, ...next }, params)}`));

  return (
    <div className="flex flex-col items-end gap-2">
      <div
        className="flex flex-wrap items-center gap-2 data-[busy=true]:opacity-70"
        data-busy={navigating}
      >
        <ToggleGroup
          aria-label="Platform"
          variant="outline"
          spacing={0}
          value={[filters.platform]}
          onValueChange={(value) => value[0] && change({ platform: value[0] as PlatformChoice })}
        >
          {Object.entries(PLATFORMS).map(([value, label]) => (
            <ToggleGroupItem key={value} value={value} className="h-9 px-3">
              {label}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
        <Select
          items={TIME_CLASSES}
          value={filters.timeClass}
          onValueChange={(value) => value && change({ timeClass: value as TimeClassChoice })}
        >
          <SelectTrigger aria-label="Time control" className="h-9 min-w-40">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {Object.entries(TIME_CLASSES).map(([value, label]) => (
              <SelectItem key={value} value={value}>
                {label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Select
          items={RANGES}
          value={filters.range}
          onValueChange={(value) => value && change({ range: value as RangeChoice })}
        >
          <SelectTrigger aria-label="Period" className="h-9 min-w-36">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {Object.entries(RANGES).map(([value, label]) => (
              <SelectItem key={value} value={value}>
                {label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <form action={syncAction}>
          <Button type="submit" className="h-9 px-4" disabled={syncing}>
            <RefreshCw className={syncing ? "animate-spin" : undefined} aria-hidden="true" />
            {syncing ? "Syncing…" : "Sync now"}
          </Button>
        </form>
      </div>
      {sync && (
        <p role="status" className={sync.ok ? "text-xs text-muted-foreground" : "text-xs text-destructive"}>
          {sync.message}
        </p>
      )}
    </div>
  );
}

"use client";

import { Link2 } from "lucide-react";
import { useActionState, useState } from "react";

import { linkAccount } from "@/app/(app)/actions";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { type Platform, PLATFORM_NAMES } from "@/lib/accounts";

/** Save a Chess.com or Lichess account by its username (saving doesn't mean owning, ADR-054). */
export function LinkForm() {
  const [state, action, pending] = useActionState(linkAccount, undefined);
  const [platform, setPlatform] = useState<Platform>("chesscom");
  return (
    <form action={action} className="flex flex-col gap-4">
      <input type="hidden" name="platform" value={platform} />
      <div className="flex flex-wrap items-end gap-3">
        <div className="flex flex-col gap-1.5">
          <span className="text-sm font-medium" id="platform-label">
            Platform
          </span>
          <ToggleGroup
            aria-labelledby="platform-label"
            variant="outline"
            spacing={0}
            value={[platform]}
            onValueChange={(value) => value[0] && setPlatform(value[0] as Platform)}
          >
            {Object.entries(PLATFORM_NAMES).map(([id, name]) => (
              <ToggleGroupItem key={id} value={id} className="h-9 px-3">
                {name}
              </ToggleGroupItem>
            ))}
          </ToggleGroup>
        </div>
        <div className="flex min-w-48 flex-1 flex-col gap-1.5">
          <Label htmlFor="username">Username on {PLATFORM_NAMES[platform]}</Label>
          <Input
            id="username"
            name="username"
            required
            maxLength={50}
            autoComplete="off"
            spellCheck={false}
            key={state?.message ?? "form"} // a new answer resets the field: empty after a link, as typed after an error
            defaultValue={state?.ok ? "" : state?.username}
            aria-describedby="link-status"
          />
        </div>
        <Button type="submit" disabled={pending}>
          <Link2 aria-hidden="true" /> {pending ? "Saving…" : "Save account"}
        </Button>
      </div>
      <p id="link-status" role="status" className={`text-sm ${state && !state.ok ? "text-destructive" : "text-muted-foreground"}`}>
        {state?.message ??
          "Saving an account doesn't make it yours. If it is yours, verify it afterwards: then it fills your dashboard and you can analyse all its games."}
      </p>
    </form>
  );
}

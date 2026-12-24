"use client";

import { Dialog } from "@base-ui/react/dialog";
import { CircleHelp, XIcon } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";

/** The how-to clip (docs/media/verify-video-brief.md); until it exists, the steps alone. */
const VIDEO = { src: "/help/verify-chesscom.mp4", poster: "/help/verify-chesscom.jpg" };

const STEPS = {
  chesscom: [
    "Press Verify it's mine and copy your KV- code.",
    "On chess.com open Settings → Profile.",
    "Paste the code into the Location field and press Save.",
    "Come back here and press Check now. Chess.com can take a while to show the change: if it isn't found, try again later.",
    "Once it says Verified, you can delete the code from Location.",
  ],
  lichess: [
    "Press Verify it's mine and copy your KV- code.",
    "On lichess.org open Preferences → Edit profile.",
    "Paste the code into Location (or Biography) and submit.",
    "Come back here and press Check now.",
    "Once it says Verified, you can delete the code.",
  ],
} as const;

/** "How to verify": a short clip (Chess.com) and the steps, in a dialog. */
export function HowToVerify({ platform }: { platform: "chesscom" | "lichess" }) {
  const [videoOk, setVideoOk] = useState(true);
  return (
    <Dialog.Root>
      <Dialog.Trigger render={<Button variant="ghost" size="sm" />}>
        <CircleHelp aria-hidden="true" /> How to verify
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Backdrop className="fixed inset-0 z-50 bg-black/60 transition-opacity data-[ending-style]:opacity-0 data-[starting-style]:opacity-0" />
        <Dialog.Popup className="fixed top-1/2 left-1/2 z-50 flex max-h-[90vh] w-[min(92vw,720px)] -translate-x-1/2 -translate-y-1/2 flex-col gap-4 overflow-y-auto rounded-xl border bg-card p-5 text-sm shadow-xl">
          <div className="flex items-start justify-between gap-4">
            <div>
              <Dialog.Title className="text-base font-semibold">How to verify your account</Dialog.Title>
              <Dialog.Description className="text-muted-foreground">
                About a minute. It proves the account is yours: only you can edit its profile.
              </Dialog.Description>
            </div>
            <Dialog.Close render={<Button variant="ghost" size="icon-sm" aria-label="Close" />}>
              <XIcon aria-hidden="true" />
            </Dialog.Close>
          </div>
          {platform === "chesscom" && videoOk && (
            <video
              className="aspect-video w-full rounded-lg border bg-black"
              src={VIDEO.src}
              poster={VIDEO.poster}
              controls
              autoPlay
              muted
              playsInline
              preload="metadata"
              onError={() => setVideoOk(false)} // not there yet: the steps below are enough
            >
              <track kind="captions" />
            </video>
          )}
          <ol className="flex list-decimal flex-col gap-2 pl-5 text-muted-foreground">
            {STEPS[platform].map((step) => (
              <li key={step}>{step}</li>
            ))}
          </ol>
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

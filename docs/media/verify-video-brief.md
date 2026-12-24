# Video brief: "How to verify your Chess.com account" (KnightVision)

A silent, captioned how-to clip shown in the app's **How to verify** dialog (My accounts).
Goal: a new user watches it once and knows exactly **what to copy, where to paste, what to press**.

## Deliverables

| File | Spec |
|---|---|
| `verify-chesscom.mp4` | 16:9, **1280×720**, H.264 (High), yuv420p, 30 fps, `+faststart`, **no audio track**, ≤ 3 MB |
| `verify-chesscom.jpg` | Poster frame, 1280×720, ≤ 150 KB: the "paste into Location" moment |

Drop both into `web/public/help/` in this repo (exact names; the app already looks for them).
Length **20–30 s**. It autoplays muted in a ~720 px wide dialog, so every caption must be readable
at that size: **≥ 32 px** text at 1280×720, max ~8 words per caption, each on screen ≥ 2 s.

## Script (one scene per step)

| # | Time | On screen | Caption |
|---|---|---|---|
| 1 | 0–4 s | KnightVision, My accounts: cursor clicks **Verify it's mine**; a code box appears (`KV-7QXM4PRA`) | "1. Press **Verify it's mine**" |
| 2 | 4–8 s | Cursor clicks the copy icon next to the code; small "Copied" tick | "2. Copy your code" |
| 3 | 8–13 s | A Chess.com-style **profile settings** form (see "Rights" below): Settings → Profile | "3. Chess.com → Settings → Profile" |
| 4 | 13–19 s | Click into **Location**, the code is pasted in, **Save** is clicked. Zoom/highlight on Location | "4. Paste it into **Location**, then Save" |
| 5 | 19–25 s | Back in KnightVision: **Check now** → green **Verified** badge ("Yours") | "5. Back here, press **Check now**" |
| 6 | 25–28 s | Small end card | "Not found yet? Chess.com can take a few hours. Try again later." |

Use the sample code **`KV-7QXM4PRA`** (fake). Never show a real code, email or username other
than a made-up one like `your_username`.

## Look (match the app, dark theme)

- Background `#0d1117`, cards `#131921`, borders `#1f2732`, text `#e6eaf0`, muted text `#8b96a5`
- Accent / buttons `#2f6feb`, success (Verified) emerald `#10b981`
- Font: **Inter**. Rounded corners (~10 px), soft cursor, gentle zooms (≤ 1.3×), no shake/whip pans
- Highlight the target (button / field) with an accent ring before each click

## Rights (important)

KnightVision is **not affiliated with Chess.com**. Do **not** use Chess.com's logo, piece sets,
board colours, sounds or a pixel copy of its pages. For scene 3–4 build a **neutral, simplified
mock** of a profile settings form: plain labelled fields (First name, Last name, **Location**,
Save), labelled in text "Chess.com → Settings → Profile". The word "Chess.com" in captions is fine.

## Accessibility

Captions are burned in (no audio). The dialog also lists the same 5 steps as text below the video,
so the video is a helper, not the only way in.

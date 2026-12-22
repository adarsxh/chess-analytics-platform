/**
 * The Overview's "What stands out": findings in plain words, from the statistics views.
 * A port of the dashboard's frontend/dashboard/insights.py, same thresholds: a finding
 * speaks only when enough games or moves are behind it and the difference is not noise.
 * Text marks emphasis with **double asterisks**.
 */
import type { Schemas } from "@/lib/api-schema-types";

export const MIN_GAMES = 20; // games behind a score comparison
export const MIN_MOVES = 300; // moves behind an error rate
export const MIN_OPENING_GAMES = 30;
export const SCORE_GAP = 8; // percentage points between two scores
export const RATE_RATIO = 1.3; // how many times higher an error rate must be
export const MAX_FINDINGS = 4;

export type Finding = {
  tag: string; // short label above the text
  text: string;
  page: "time" | "accuracy" | "openings";
  segment?: string; // the chart segment behind it (dimension:bucket:label), opened on the page
};

export type InsightViews = {
  overview?: Schemas["OverviewStats"];
  weaknesses?: Schemas["Weaknesses"];
  time?: Schemas["TimeManagement"];
  openings?: Schemas["OpeningStats"][];
};

const num = (value: string | number | null | undefined): number | null =>
  value === null || value === undefined ? null : Number(value);
const fixed = (value: number, digits: number) => value.toFixed(digits);
const thousands = (value: number) => value.toLocaleString("en-US");
const titleCase = (word: string) => word.charAt(0).toUpperCase() + word.slice(1);

export function findings(views: InsightViews): Finding[] {
  return [
    timeTrouble(views.time),
    longThinks(views.time),
    weakestPhase(views.weaknesses),
    winningPositions(views.weaknesses),
    openings(views.openings),
    colours(views.overview),
  ]
    .filter((f): f is Finding => f !== null)
    .slice(0, MAX_FINDINGS);
}

function timeTrouble(time?: Schemas["TimeManagement"]): Finding | null {
  const trouble = time?.games.find((r) => r.clock === "time_trouble");
  const enough = time?.games.find((r) => r.clock === "enough_time");
  if (!trouble || !enough || Math.min(trouble.games, enough.games) < MIN_GAMES) return null;
  const low = num(trouble.score_percent);
  const high = num(enough.score_percent);
  if (low === null || high === null || high - low < SCORE_GAP) return null;
  return {
    tag: "Time trouble",
    text:
      `You score **${fixed(low, 0)}%** in games where your clock runs low, against ` +
      `**${fixed(high, 0)}%** otherwise (${thousands(trouble.games)} games reached time trouble).`,
    page: "time",
    segment: "clock:time_trouble:blunder",
  };
}

function longThinks(time?: Schemas["TimeManagement"]): Finding | null {
  const slow = time?.by_think_time.find((r) => r.think_time === "30s_plus");
  const quick = time?.by_think_time.find((r) => r.think_time === "under_2s");
  if (!slow || !quick || Math.min(slow.moves, quick.moves) < MIN_MOVES) return null;
  const slowRate = num(slow.blunders_per_100);
  const quickRate = num(quick.blunders_per_100);
  if (!slowRate || !quickRate || slowRate < RATE_RATIO * quickRate) return null;
  return {
    tag: "Long thinks",
    text:
      `After 30 s or more of thinking you blunder **${fixed(slowRate, 1)}** times per 100 ` +
      `moves, **${fixed(slowRate / quickRate, 1)}×** as often as on quick moves. You saw these ` +
      "positions were critical: worth studying.",
    page: "time",
    segment: "think_time:30s_plus:blunder",
  };
}

function weakestPhase(weaknesses?: Schemas["Weaknesses"]): Finding | null {
  const rows = (weaknesses?.by_phase ?? [])
    .filter((r) => r.moves >= MIN_MOVES && r.blunders_per_100 !== null)
    .sort((a, b) => Number(b.blunders_per_100) - Number(a.blunders_per_100));
  if (rows.length < 2) return null;
  const worst = rows[0];
  const best = rows[rows.length - 1];
  const worstRate = Number(worst.blunders_per_100);
  const bestRate = Number(best.blunders_per_100);
  if (bestRate === 0 || worstRate < RATE_RATIO * bestRate) return null;
  return {
    tag: titleCase(worst.phase),
    text:
      `You blunder **${fixed(worstRate, 1)}** times per 100 moves in the ${worst.phase}, ` +
      `against ${fixed(bestRate, 1)} in the ${best.phase}.`,
    page: "accuracy",
    segment: `phase:${worst.phase}:blunder`,
  };
}

function winningPositions(weaknesses?: Schemas["Weaknesses"]): Finding | null {
  const winning = weaknesses?.by_position.find((r) => r.position === "winning");
  const equal = weaknesses?.by_position.find((r) => r.position === "equal");
  if (!winning || !equal || Math.min(winning.moves, equal.moves) < MIN_MOVES) return null;
  const winRate = num(winning.blunders_per_100);
  const equalRate = num(equal.blunders_per_100);
  if (!winRate || !equalRate || winRate < RATE_RATIO * equalRate) return null;
  return {
    tag: "Winning positions",
    text:
      `When you're ahead you blunder **${fixed(winRate, 1)}** times per 100 moves, more than ` +
      `in equal positions (${fixed(equalRate, 1)}). Converting a lead is worth practice.`,
    page: "accuracy",
    segment: "position:winning:blunder",
  };
}

function openings(list?: Schemas["OpeningStats"][]): Finding | null {
  const played = (list ?? [])
    .filter((o) => o.games >= MIN_OPENING_GAMES && o.score_percent !== null)
    .sort((a, b) => Number(a.score_percent) - Number(b.score_percent));
  if (played.length < 2) return null;
  const worst = played[0];
  const best = played[played.length - 1];
  const bestScore = Number(best.score_percent);
  const worstScore = Number(worst.score_percent);
  if (bestScore - worstScore < 2 * SCORE_GAP) return null;
  return {
    tag: "Openings",
    text:
      `**${best.opening}** as ${titleCase(best.color)}: ${fixed(bestScore, 0)}% in ` +
      `${best.games} games. **${worst.opening}** as ${titleCase(worst.color)}: ` +
      `${fixed(worstScore, 0)}% in ${worst.games}.`,
    page: "openings",
  };
}

function colours(overview?: Schemas["OverviewStats"]): Finding | null {
  const white = overview?.by_color.white;
  const black = overview?.by_color.black;
  if (!white || !black || Math.min(white.games, black.games) < MIN_GAMES) return null;
  const w = num(white.score_percent);
  const b = num(black.score_percent);
  if (w === null || b === null || Math.abs(w - b) < SCORE_GAP / 2) return null;
  const [stronger, weaker] = w > b ? ["White", "Black"] : ["Black", "White"];
  return {
    tag: "Colours",
    text: `You score **${fixed(Math.max(w, b), 0)}%** as ${stronger} and ${fixed(Math.min(w, b), 0)}% as ${weaker}.`,
    page: "openings",
  };
}

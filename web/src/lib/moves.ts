/**
 * Move labels, the groupings of the move charts, and the chart segment / studied move kept
 * in the URL (?segment=think_time:30s_plus:blunder&move=1234:27). Pure: server and client.
 * Same definitions as the API's /weaknesses, /time and /moves (ADR-030, ADR-031, ADR-035).
 */
import type { Schemas } from "@/lib/api-schema-types";

export type MoveLabel = Exclude<Schemas["ListedMove"]["label"], "forced">;
/** What every chart bucket has: its moves, accuracy and labels per 100 moves. */
export type MoveBucket = Omit<Schemas["PhaseQuality"], "phase">;

/** Best to worst; `field` is the bucket's per-100 field, `color` the chart colour. */
export const LABELS: { id: MoveLabel; name: string; field: keyof MoveBucket; color: string }[] = [
  { id: "great", name: "Great", field: "great_per_100", color: "#1f5fd6" },
  { id: "best", name: "Best", field: "best_per_100", color: "#5b9dff" },
  { id: "excellent", name: "Excellent", field: "excellent_per_100", color: "#9cc3ff" },
  { id: "good", name: "Good", field: "good_per_100", color: "#566273" },
  { id: "inaccuracy", name: "Inaccuracy", field: "inaccuracies_per_100", color: "#c9a227" },
  { id: "mistake", name: "Mistake", field: "mistakes_per_100", color: "#f08a3c" },
  { id: "blunder", name: "Blunder", field: "blunders_per_100", color: "#e5484d" },
];
export const LABEL_BY_ID = Object.fromEntries(LABELS.map((l) => [l.id, l])) as Record<MoveLabel, (typeof LABELS)[number]>;

/** Each chart's buckets, in display order, with their names. */
export const DIMENSIONS = {
  phase: { opening: "Opening", middlegame: "Middlegame", endgame: "Endgame" },
  position: { winning: "Winning", equal: "Equal", losing: "Losing" },
  clock: { enough_time: "Enough time", time_trouble: "Time trouble" },
  think_time: { under_2s: "< 2 s", "2_to_5s": "2–5 s", "5_to_15s": "5–15 s", "15_to_30s": "15–30 s", "30s_plus": "30 s +" },
} as const;
export type Dimension = keyof typeof DIMENSIONS;

export type Segment = { dimension: Dimension; bucket: string; label: MoveLabel };

type Params = Record<string, string | string[] | undefined>;

export function parseSegment(params: Params): Segment | null {
  if (typeof params.segment !== "string") return null;
  const [dimension, bucket, label] = params.segment.split(":");
  if (!(dimension in DIMENSIONS) || !(label in LABEL_BY_ID)) return null;
  if (!(bucket in DIMENSIONS[dimension as Dimension])) return null;
  return { dimension: dimension as Dimension, bucket, label: label as MoveLabel };
}

export const segmentParam = (s: Segment) => `${s.dimension}:${s.bucket}:${s.label}`;

export type MoveRef = { gameId: number; ply: number };

export function parseMoveRef(params: Params): MoveRef | null {
  if (typeof params.move !== "string") return null;
  const match = /^(\d{1,12}):(\d{1,4})$/.exec(params.move);
  if (!match) return null;
  const [gameId, ply] = [Number(match[1]), Number(match[2])];
  return ply >= 1 ? { gameId, ply } : null;
}

export const moveParam = (m: MoveRef) => `${m.gameId}:${m.ply}`;

export type MixPart = { label: MoveLabel; name: string; color: string; per100: number };

/** One bucket's moves split by label (each per 100 of its moves), best to worst. */
export function mix(bucket: MoveBucket): MixPart[] {
  return LABELS.map((l) => ({ label: l.id, name: l.name, color: l.color, per100: Number(bucket[l.field] ?? 0) }));
}

/** The bucket rows of a chart in display order, with their names. */
export function bucketRows<R extends MoveBucket>(
  rows: R[],
  dimension: Dimension,
  key: (row: R) => string,
): { id: string; name: string; row: R }[] {
  const names: Record<string, string> = DIMENSIONS[dimension];
  return Object.keys(names).flatMap((id) => {
    const row = rows.find((r) => key(r) === id);
    return row ? [{ id, name: names[id], row }] : [];
  });
}

/** "1:05" for a clock, "12.3 s" for a think time. */
export function clock(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return "–";
  const total = Math.floor(ms / 1000);
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const seconds = String(total % 60).padStart(2, "0");
  return hours ? `${hours}:${String(minutes).padStart(2, "0")}:${seconds}` : `${minutes}:${seconds}`;
}

export function seconds(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return "–";
  return ms < 10_000 ? `${(ms / 1000).toFixed(1)} s` : `${Math.round(ms / 1000)} s`;
}

/** The move before and after `current` in a list, for stepping through it. */
export function neighbours<T extends MoveRef>(list: T[], current: MoveRef): { previous: T | null; next: T | null } {
  const i = list.findIndex((m) => m.gameId === current.gameId && m.ply === current.ply);
  if (i < 0) return { previous: null, next: null };
  return { previous: list[i - 1] ?? null, next: list[i + 1] ?? null };
}

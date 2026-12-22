/** A tiny trend line, drawn on the server (no chart library needed). */
export function Sparkline({ values }: { values: number[] }) {
  if (values.length < 2) return <div className="h-9" />;
  const lo = Math.min(...values);
  const hi = Math.max(...values);
  const span = hi - lo || 1;
  const points = values
    .map((v, i) => `${((i / (values.length - 1)) * 200).toFixed(1)},${(34 - ((v - lo) / span) * 32).toFixed(1)}`)
    .join(" ");
  return (
    <svg viewBox="0 0 200 36" preserveAspectRatio="none" className="h-9 w-full" aria-hidden="true">
      <polyline
        points={points}
        fill="none"
        stroke="var(--chart-1)"
        strokeWidth="1.5"
        vectorEffect="non-scaling-stroke"
        strokeLinejoin="round"
      />
    </svg>
  );
}

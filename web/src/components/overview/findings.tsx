import { Emphasis, Panel } from "@/components/panel";
import type { Finding } from "@/lib/insights";

export function Findings({ items }: { items: Finding[] }) {
  return (
    <Panel title="What stands out">
      {items.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          Nothing stands out clearly yet: findings appear once enough games are analysed.
        </p>
      ) : (
        <ul className="flex flex-col gap-3">
          {items.map((f) => (
            <li key={f.tag} className="flex flex-col gap-1.5 rounded-lg bg-muted p-4">
              <span className="text-[11px] font-semibold tracking-[0.08em] text-[#f5a66b] uppercase">{f.tag}</span>
              <p className="text-sm leading-relaxed text-muted-foreground">
                <Emphasis text={f.text} />
              </p>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

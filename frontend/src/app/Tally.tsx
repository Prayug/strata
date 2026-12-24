/* How many of each kind, one bar a kind; a press narrows the list below to it, a second press shows all again. */
export interface Count { key: string; label: string; n: number; tone?: "up" | "down" | "quiet"; hint?: string }

export function Tally({ rows, on, onPick, testid, rowTestid, label }: { rows: Count[]; on: string | null; onPick: (key: string | null) => void; testid: string; rowTestid: string; label: string }) {
  const most = Math.max(...rows.map((r) => r.n), 1);
  return (
    <div className="tally" data-testid={testid} role="group" aria-label={label}>
      {rows.map((r) => (
        <button key={r.key} aria-pressed={on === r.key} onClick={() => onPick(on === r.key ? null : r.key)} title={r.hint} data-testid={`${rowTestid}-${r.key}`}>
          <span>{r.label}</span><i aria-hidden><b data-tone={r.tone} style={{ width: `${(100 * r.n) / most}%` }} /></i><em>{r.n.toLocaleString("en-US")}</em>
        </button>
      ))}
    </div>
  );
}

/* The editable fields of a plan, drawn one way everywhere: a label, an input of the right kind, its unit, and for a time of
   day the same moment on the Pacific clock. */
import { useId } from "react";

export interface Field {
  key: string; label: string; type: "choice" | "time" | "date" | "percent" | "dollars" | "points" | "int" | "number"; default: any;
  choices?: [string | number, string][]; min?: number; max?: number; hint?: string; unit?: string;
}

/** "09:35" in New York is "6:35 Pacific": the two clocks change on the same nights, three hours apart all year. */
export function pacific(hhmm: string): string | null {
  const m = /^(\d{1,2}):(\d{2})$/.exec(hhmm.trim());
  if (!m || +m[1] > 23) return null;
  return `${(+m[1] + 21) % 24}:${m[2]} Pacific`;
}

export function Fields({ fields, values, onChange, disabled }: { fields: Field[]; values: Record<string, any>; onChange: (key: string, value: any) => void; disabled?: boolean }) {
  return <div className="fields">{fields.map((f) => <One key={f.key} f={f} value={values[f.key] ?? f.default ?? ""} onChange={(v) => onChange(f.key, v)} disabled={disabled} />)}</div>;
}

function One({ f, value, onChange, disabled }: { f: Field; value: any; onChange: (v: any) => void; disabled?: boolean }) {
  const id = useId();
  const note = f.type === "time" ? pacific(String(value)) : f.hint;
  const unit = f.unit ?? (f.type === "percent" ? "%" : f.type === "points" ? "points" : "");
  return (
    <div className="field" data-type={f.type}>
      <label htmlFor={id}>{f.label}</label>
      {f.type === "choice" ? (
        <select id={id} value={String(value)} onChange={(e) => onChange(e.target.value)} disabled={disabled || (f.choices ?? []).length < 2} data-testid={`field-${f.key}`}>
          {(f.choices ?? []).map(([v, words]) => <option key={String(v)} value={String(v)}>{words}</option>)}
        </select>
      ) : (
        <span className="in">
          {f.type === "dollars" && <i>$</i>}
          <input id={id} type={f.type === "date" ? "date" : "text"} inputMode={f.type === "int" ? "numeric" : f.type === "time" || f.type === "date" ? undefined : "decimal"} value={String(value)}
            onChange={(e) => onChange(e.target.value)} disabled={disabled} spellCheck={false} autoComplete="off" aria-describedby={note ? `${id}-n` : undefined} data-testid={`field-${f.key}`} />
          {unit && <i>{unit}</i>}
        </span>
      )}
      {note && <small id={`${id}-n`}>{note}</small>}
    </div>
  );
}

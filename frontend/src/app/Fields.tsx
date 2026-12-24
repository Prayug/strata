/* The editable fields of a plan, drawn one way everywhere: a label, an input of the right kind, its unit, and for a time of
   day the same moment on the Pacific clock. */
import { useId, type ReactNode } from "react";
import { DayInput } from "@/components/DayInput";

export interface Field {
  key: string; label: string; type: "choice" | "time" | "date" | "percent" | "dollars" | "points" | "int" | "number" | "text"; default: any;
  choices?: [string | number, string][]; min?: number; max?: number; hint?: string; unit?: string;
}

/** "09:35" in New York is "6:35 Pacific": the two clocks change on the same nights, three hours apart all year. */
export function pacific(hhmm: string): string | null {
  const m = /^(\d{1,2}):(\d{2})$/.exec(hhmm.trim());
  if (!m || +m[1] > 23) return null;
  return `${(+m[1] + 21) % 24}:${m[2]} Pacific`;
}

/** One labelled input. `note` is the small line under it; `changed` and `problem` mark it. */
export function FieldBox({ label, type, value, onChange, choices, before, after, note, disabled, changed, problem, testid, dataPath, placeholder, onBlur }: {
  label: string; type: Field["type"]; value: string; onChange: (v: string) => void; choices?: [string | number, string][]; before?: string; after?: string; note?: ReactNode;
  disabled?: boolean; changed?: boolean; problem?: boolean; testid?: string; dataPath?: string; placeholder?: string; onBlur?: () => void;
}) {
  const id = useId();
  return (
    <div className="fld" data-type={type} data-changed={changed || undefined} data-problem={problem || undefined} data-path={dataPath}>
      <label htmlFor={id}>{label}</label>
      {type === "choice" ? (
        <select id={id} value={value} onChange={(e) => onChange(e.target.value)} disabled={disabled || (choices ?? []).length < 2} aria-describedby={note ? `${id}-n` : undefined} data-testid={testid}>
          {(choices ?? []).map(([v, words]) => <option key={String(v)} value={String(v)}>{words}</option>)}
        </select>
      ) : (
        <span className="in">
          {before && <i>{before}</i>}
          {type === "date" ? <DayInput id={id} value={value} empty={placeholder} onDay={onChange} onBlur={onBlur} disabled={disabled} aria-invalid={problem || undefined} aria-describedby={note ? `${id}-n` : undefined} data-testid={testid} />
          : <input id={id} type="text" inputMode={type === "int" ? "numeric" : type === "time" || type === "text" ? undefined : "decimal"} value={value} placeholder={placeholder}
            onChange={(e) => onChange(e.target.value)} onBlur={onBlur} disabled={disabled} spellCheck={false} autoComplete="off" aria-invalid={problem || undefined} aria-describedby={note ? `${id}-n` : undefined} data-testid={testid} />}
          {after && <i>{after}</i>}
        </span>
      )}
      {note && <small id={`${id}-n`}>{note}</small>}
    </div>
  );
}

export function Fields({ fields, values, onChange, disabled }: { fields: Field[]; values: Record<string, any>; onChange: (key: string, value: any) => void; disabled?: boolean }) {
  return (
    <div className="flds">
      {fields.map((f) => {
        const value = String(values[f.key] ?? f.default ?? "");
        return <FieldBox key={f.key} label={f.label} type={f.type} value={value} onChange={(v) => onChange(f.key, v)} choices={f.choices} disabled={disabled} testid={`field-${f.key}`}
          placeholder={f.type !== "date" ? undefined : f.key === "end" ? "the last stored day" : "the first stored day"}
          before={f.type === "dollars" ? "$" : undefined} after={f.unit ?? (f.type === "percent" ? "%" : f.type === "points" ? "points" : undefined)} note={f.type === "time" ? pacific(value) : f.hint} />;
      })}
    </div>
  );
}

/* A box for one number that is kept as soon as it can be read. What cannot be read is said under the box while it is typed, and when the box is left
   it shows the value that is still in force: what is seen is what is used. */
import { useState, type ReactNode } from "react";
import { noNumber, readNumber, typedNumber } from "@/lib/typed";
import { FieldBox } from "./Fields";

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

export function NumberBox({ label, value, onChange, min, max, whole, before, after, note, testid }: {
  label: string; value: number; onChange: (x: number) => void; min?: number; max?: number; whole?: boolean; before?: string; after?: string; note?: ReactNode; testid?: string;
}) {
  const [typed, setTyped] = useState<string | null>(null), [why, setWhy] = useState<string | null>(null);
  return <FieldBox label={label} type={whole ? "int" : "number"} value={typed ?? String(value)} before={before} after={after} testid={testid} problem={!!why} note={why ?? note}
    onChange={(t) => {
      setTyped(t);
      setWhy(t.trim() && typedNumber(t) === null ? cap(noNumber(t)) : null);
      const r = readNumber(t, { min, max, whole });
      if (r.ok) onChange(r.value);
    }}
    onBlur={() => {
      const r = typed === null ? null : readNumber(typed, { min, max, whole });
      if (r) setWhy(r.ok ? null : `${cap(r.why)} It is still ${value.toLocaleString("en-US")}.`);
      setTyped(null);
    }} />;
}

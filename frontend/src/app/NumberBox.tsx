/* A box for one number that is kept as soon as it can be read. What cannot be read is said under the box while it is typed, and changes nothing: not
   even the part of it typed so far counts ("4" on the way to "4,50"). When the box is left it shows the value in force: what is seen is what is used. */
import { useRef, useState, type ReactNode } from "react";
import { noNumber, readNumber, typedNumber } from "@/lib/typed";
import { FieldBox } from "./Fields";

const cap = (s: string) => s.replace(/^it /, "It ");      // what was typed is quoted as it was typed

export function NumberBox({ label, value, onChange, min, max, whole, cents, before, after, note, testid }: {
  label: string; value: number; onChange: (x: number) => void; min?: number; max?: number; whole?: boolean; cents?: boolean; before?: string; after?: string; note?: ReactNode; testid?: string;
}) {
  const [typed, setTyped] = useState<string | null>(null), [why, setWhy] = useState<string | null>(null);
  const start = useRef(value), rules = { min, max, whole, cents };     // `start`: what was in force before the box was touched
  return <FieldBox label={label} type={whole ? "int" : "number"} value={typed ?? String(value)} before={before} after={after} testid={testid} problem={!!why} note={why ?? note}
    onChange={(t) => {
      if (typed === null) start.current = value;
      setTyped(t);
      setWhy(t.trim() && typedNumber(t) === null ? cap(noNumber(t)) : null);
      const r = readNumber(t, rules);
      onChange(r.ok ? r.value : start.current);
    }}
    onBlur={() => {
      const r = typed === null ? null : readNumber(typed, rules);
      if (r) setWhy(r.ok ? null : `${cap(r.why)} It is still ${start.current.toLocaleString("en-US")}.`);
      setTyped(null);
    }} />;
}

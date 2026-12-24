/* A day. The Mac's web view writes today's date into a date field that holds none, as if it had been chosen. One that is empty is therefore a line of
   text that says what empty means, and becomes a date field when it is entered.
   What is being typed stays in the field and is no day yet: half a date is empty to the page, and a page that put its own day in place of "empty" wrote
   over the month and the day that had been typed ("01012025" became 3 Jan 0025, V14). A day is handed on once its year is written out. */
import { useState, type InputHTMLAttributes } from "react";
import { dayTyped } from "@/lib/typed";

export function DayInput({ value, onDay, empty = "not set", onBlur, onFocus, ...rest }: Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "onChange" | "type" | "placeholder"> & {
  value: string | null | undefined; onDay: (day: string) => void; empty?: string;
}) {
  const [typed, setTyped] = useState<string | null>(null), day = !!value || typed !== null;
  return <input {...rest} type={day ? "date" : "text"} value={typed ?? value ?? ""} placeholder={day ? undefined : empty}
    onFocus={(e) => { setTyped(value ?? ""); onFocus?.(e); }} onBlur={(e) => { setTyped(null); onBlur?.(e); }}
    onChange={(e) => { const t = e.target.value; setTyped(t); if (dayTyped(t, e.target.validity.badInput)) onDay(t); }} />;
}

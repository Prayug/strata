/* A day. The Mac's web view writes today's date into a date field that holds none, as if it had been chosen. One that is empty is therefore a line of
   text that says what empty means, and becomes a date field when it is entered. */
import { useState, type InputHTMLAttributes } from "react";

export function DayInput({ value, onDay, empty = "not set", onBlur, onFocus, ...rest }: Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "onChange" | "type" | "placeholder"> & {
  value: string | null | undefined; onDay: (day: string) => void; empty?: string;
}) {
  const [inside, setInside] = useState(false), day = !!value || inside;
  return <input {...rest} type={day ? "date" : "text"} value={value ?? ""} placeholder={day ? undefined : empty}
    onFocus={(e) => { setInside(true); onFocus?.(e); }} onBlur={(e) => { setInside(false); onBlur?.(e); }}
    onChange={(e) => { const t = e.target.value; if (t === "" || /^\d{4}-\d{2}-\d{2}$/.test(t)) onDay(t); }} />;
}

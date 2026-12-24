/* One provider's key. It can be typed or removed here, never read back. */
import { useId, useState } from "react";

export interface Secret { label: string; set: boolean; source: string | null; hint: string | null; elsewhere?: { note: string } | null }

export function KeyRow({ name, s, value, onChange, onRemove }: { name: string; s: Secret; value: string; onChange: (v: string) => void; onRemove: () => void }) {
  const id = useId(), [asking, setAsking] = useState(false);
  return (
    <div className="set-key">
      <label htmlFor={id}>{s.label}</label>
      <input id={id} type="password" autoComplete="off" spellCheck={false} value={value} onChange={(e) => onChange(e.target.value)} placeholder={s.set ? `stored${s.hint ? `, ${s.hint}` : ""}` : s.elsewhere ? "not set in this copy" : "not set"} />
      {s.set && s.source !== "environment variable" && !asking && <button type="button" className="lnk quiet" onClick={() => setAsking(true)}>Remove</button>}
      {s.set && s.source === "environment variable" && <span className="note">from the environment</span>}
      {asking && <span className="note warn" role="alert">Remove the stored key? <button type="button" className="lnk" onClick={() => { setAsking(false); onRemove(); }}>Remove it</button> <button type="button" className="lnk quiet" onClick={() => setAsking(false)}>Keep it</button></span>}
      {!s.set && s.elsewhere && <p className="note warn" data-testid={`elsewhere-${name}`}>{s.elsewhere.note}</p>}
    </div>
  );
}

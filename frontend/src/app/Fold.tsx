import { useState, type ReactNode } from "react";

/** A part further down that opens in place. It is drawn when first opened: charts measure themselves then. `plain`: its content is
    of the present design; without it the parts taken from the older pages get their own styles. */
export function Fold({ q, children, testid, open: initial = false, plain = false }: { q: ReactNode; children: ReactNode; testid?: string; open?: boolean; plain?: boolean }) {
  const [open, setOpen] = useState(initial);
  const [seen, setSeen] = useState(initial);
  return (
    <details className="fold" open={open} data-testid={testid} onToggle={(e) => { const o = (e.currentTarget as HTMLDetailsElement).open; setOpen(o); if (o) setSeen(true); }}>
      <summary>{q}</summary>
      {seen && <div className={plain ? undefined : "v8 v12 fold-in"}>{children}</div>}
    </details>
  );
}

import { useEffect, useRef, useState, type ReactNode } from "react";
import { useLocation } from "react-router-dom";

/** A part further down that opens in place. It is drawn when first opened: charts measure themselves then. `plain`: its content is
    of the present design; without it the parts taken from the older pages get their own styles. `id`: the part a link may lead to
    (/page#id); it is then open and in view. */
export function Fold({ q, children, testid, open: first = false, plain = false, id }: { q: ReactNode; children: ReactNode; testid?: string; open?: boolean; plain?: boolean; id?: string }) {
  const { hash } = useLocation(), here = !!id && hash === `#${id}`, initial = first || here;
  const box = useRef<HTMLDetailsElement>(null);
  const [open, setOpen] = useState(initial);
  const [seen, setSeen] = useState(initial);
  useEffect(() => { if (here) { setOpen(true); setSeen(true); box.current?.scrollIntoView({ block: "start" }); } }, [here]);
  return (
    <details ref={box} id={id} className="fold" open={open} data-testid={testid} onToggle={(e) => { const o = (e.currentTarget as HTMLDetailsElement).open; setOpen(o); if (o) setSeen(true); }}>
      <summary>{q}</summary>
      {seen && <div className={plain ? undefined : "v8 v12 fold-in"}>{children}</div>}
    </details>
  );
}

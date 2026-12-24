/* Choosing backtests to set side by side: the nearest ones first, then the library, newest first. */
import { useMemo, useState } from "react";
import { refId, useEntries, type Entry } from "@/pages/v12/api";
import { when } from "@/pages/v12/format";
import { typedQuestion } from "../plan/edit";

export interface Near { e: Entry; why: string }

export function Picker({ own, near = [], start, most = 12, go, label, futures }: {
  /** ids already on the page: kept, shown ticked when `start` names them */
  own: string[]; near?: Near[]; start: string[]; most?: number; go: (ids: string[]) => void; label: (n: number) => string;
  /** futures are set beside futures, options beside options; left out: not known yet, so everything is offered */
  futures?: boolean;
}) {
  const q = useEntries({ kind: "backtest", limit: 80 });
  const list = useMemo(() => {
    const rows: Near[] = [...near, ...(q.data?.entries ?? []).filter((e) => e.status === "confirmed" && (futures === undefined || (e.asset_class === "future") === futures)).map((e) => ({ e, why: "" }))];
    const seen = new Set<string>();
    return rows.filter(({ e }) => { const id = refId(e.ref); if (seen.has(id) || (own.length === 1 && id === own[0])) return false; seen.add(id); return true; });
  }, [near, q.data, own, futures]);
  const [picked, setPicked] = useState<string[]>(start);
  const [find, setFind] = useState("");
  const words = find.trim().toLowerCase();
  const shown = list.filter(({ e }) => !words || `${e.title} ${(e as any).question ?? ""} ${e.subtitle ?? ""} ${refId(e.ref)}`.toLowerCase().includes(words));
  const room = most - (own.length === 1 ? 1 : 0);
  return (
    <>
      {list.length > 8 && <input className="find" type="search" value={find} onChange={(e) => setFind(e.target.value)} placeholder="Find a backtest" aria-label="Find a backtest" />}
      {q.isError ? <p className="note warn" role="alert">{(q.error as Error).message}</p> : !list.length ? <p className="note">{q.isLoading ? "Reading the library…" : "There is no other backtest yet. Change this one and run it again, then compare the two."}</p> : (
        <ul className="cmp-list">
          {shown.map(({ e, why }) => {
            const id = refId(e.ref), on = picked.includes(id);
            return (
              <li key={id}>
                <label>
                  <input type="checkbox" checked={on} disabled={!on && picked.length >= room} data-testid="compare-pick" onChange={(x) => setPicked((p) => (x.target.checked ? [...p, id] : p.filter((r) => r !== id)))} />
                  <span>{e.title || typedQuestion((e as any).question)}<small>{[why, e.subtitle, when(e.created)].filter(Boolean).join(" · ")}</small></span>
                </label>
              </li>
            );
          })}
        </ul>
      )}
      <div className="chg-do"><button className="btn2 main" onClick={() => go(picked)} disabled={picked.length < (own.length === 1 ? 1 : 2)} data-testid="compare-go">{label(picked.length)}</button>
        {picked.length >= room && <span>Twelve is the most that fit side by side.</span>}</div>
    </>
  );
}

/* Choosing backtests, or questions of how often, to set side by side: the nearest ones first, then the library, newest first. */
import { useMemo, useState } from "react";
import { refId, useEntries, type Entry } from "@/pages/v12/api";
import { when } from "@/pages/v12/format";
import { typedQuestion } from "../plan/edit";

export interface Near { e: Entry; why: string }
export interface Here { id: string; letter: string; title: string }

/** What can be ticked: the ones on the page, also when one made no trade or is older than the list reaches, then the nearest ones and the rest of the library. */
export function offered(here: Here[], near: Near[], entries: Entry[], own: string[], futures?: boolean, studies = false): Near[] {
  const stored = new Map(entries.map((e) => [refId(e.ref), e])), seen = new Set<string>();
  const rows: Near[] = [...here.map((s) => ({ e: stored.get(s.id) ?? ({ ref: `result:${s.id}`, title: s.title } as Entry), why: `${s.letter} on this page` })), ...near,
    ...entries.filter((e) => (e.status === "confirmed" || e.status === "empty") && (studies ? e.counts_days : futures === undefined || (e.asset_class === "future") === futures)).map((e) => ({ e, why: "" }))];
  return rows.filter(({ e }) => { const id = refId(e.ref); if (seen.has(id) || (own.length === 1 && id === own[0])) return false; seen.add(id); return true; });
}

export function Picker({ own, here, near = [], start, most = 12, go, label, futures, studies = false }: {
  /** ids already on the page: kept, shown ticked when `start` names them; `here`: with their letters and names, where the page holds several */
  own: string[]; here?: Here[]; near?: Near[]; start: string[]; most?: number; go: (ids: string[]) => void; label: (n: number) => string;
  /** futures are set beside futures, options beside options; left out: not known yet, so everything is offered */
  futures?: boolean;
  /** questions of how often, held against each other by the days they counted; otherwise backtests */
  studies?: boolean;
}) {
  const q = useEntries({ kind: studies ? "study" : "backtest", limit: 80 }), one = studies ? "question of how often" : "backtest";
  const list = useMemo(() => offered(here ?? [], near, q.data?.entries ?? [], own, futures, studies), [here, near, q.data, own, futures, studies]);
  const [picked, setPicked] = useState<string[]>(start);
  const [find, setFind] = useState("");
  const words = find.trim().toLowerCase();
  const shown = list.filter(({ e }) => !words || `${e.title} ${(e as any).question ?? ""} ${e.subtitle ?? ""} ${refId(e.ref)}`.toLowerCase().includes(words));
  const room = most - (own.length === 1 ? 1 : 0);
  return (
    <>
      {list.length > 8 && <input className="find" type="search" value={find} onChange={(e) => setFind(e.target.value)} placeholder={studies ? "Find a question" : "Find a backtest"} aria-label={studies ? "Find a question" : "Find a backtest"} />}
      {q.isError ? <p className="note warn" role="alert">{(q.error as Error).message}</p> : !list.length ? <p className="note">{q.isLoading ? "Reading the library…" : `There is no other ${one} yet. Change this one and run it again, then compare the two.`}</p> : (
        <ul className="cmp-list">
          {shown.map(({ e, why }) => {
            const id = refId(e.ref), on = picked.includes(id);
            return (
              <li key={id}>
                <label>
                  {/* of two questions the one ticked last takes the place of the first; with twelve backtests on the page nothing is taken off by itself */}
                  <input type="checkbox" checked={on} disabled={!studies && !on && picked.length >= room} data-testid="compare-pick" onChange={(x) => setPicked((p) => (x.target.checked ? [...p, id].slice(-room) : p.filter((r) => r !== id)))} />
                  <span>{e.title || typedQuestion((e as any).question)}<small>{[why, e.subtitle, e.created && when(e.created)].filter(Boolean).join(" · ")}</small></span>
                </label>
              </li>
            );
          })}
        </ul>
      )}
      {q.isLoading && list.length > 0 && <p className="note" aria-busy>Reading the rest of the library…</p>}
      <div className="chg-do"><button className="btn2 main" onClick={() => go(picked)} disabled={picked.length < (own.length === 1 ? 1 : 2)} data-testid="compare-go">{label(picked.length)}</button>
        {!studies && picked.length >= room && <span>Twelve is the most that fit side by side.</span>}</div>
    </>
  );
}

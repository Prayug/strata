/* A long list with one row open: the left half of a result. Up and down move the open row, Home and End go to the ends, and
   the arrows of the header order it. Only the rows on screen are drawn. */
import { useVirtualizer } from "@tanstack/react-virtual";
import { useEffect, useId, useRef, type ReactNode } from "react";
import { flip, type Dir, type Sort } from "./desk";

export interface Col<R> { key: string; label: ReactNode; width: string; right?: boolean; sort?: { key: string; first: Dir }; cell: (r: R) => ReactNode; title?: (r: R) => string | undefined; hint?: string }

export const ROW = 31;
const HEAD = 44;

export function List<R>({ rows, cols, id, open, onOpen, onEnter, sort, onSort, label, testid, rowTestid, empty, height }: {
  rows: R[]; cols: Col<R>[]; id: (r: R) => string; open: string | null; onOpen: (r: R) => void; sort: Sort; onSort: (s: Sort) => void;
  label: string; testid?: string; rowTestid?: string; empty: ReactNode; height: number;
  /** Enter, or a double click: for a list whose open row is shown somewhere else */
  onEnter?: (r: R) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const base = useId();
  const virt = useVirtualizer({ count: rows.length, getScrollElement: () => box.current, estimateSize: () => ROW, overscan: 12, scrollMargin: HEAD, scrollPaddingStart: HEAD });
  const at = open === null ? -1 : rows.findIndex((r) => id(r) === open);
  const grid = cols.map((c) => c.width).join(" ");
  // the open row stays in view when it is moved to from outside (the chart, the arrows, an address)
  useEffect(() => { if (at >= 0) virt.scrollToIndex(at, { align: "auto" }); }, [at]); // eslint-disable-line react-hooks/exhaustive-deps

  const go = (i: number) => { const r = rows[Math.max(0, Math.min(rows.length - 1, i))]; if (r) onOpen(r); };
  const keys = (e: React.KeyboardEvent) => {
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    if (e.key === "Enter" && onEnter && at >= 0) { e.preventDefault(); return onEnter(rows[at]); }
    const page = Math.max(1, Math.floor(((box.current?.clientHeight ?? 300) - HEAD) / ROW) - 1);
    const to = { ArrowDown: at + 1, ArrowUp: at < 0 ? 0 : at - 1, PageDown: at + page, PageUp: at - page, Home: 0, End: rows.length - 1 }[e.key];
    if (to === undefined) return;
    e.preventDefault();
    go(to);
  };
  const head = (
    <div className="lst-head" role="row" style={{ gridTemplateColumns: grid }}>
      {cols.map((c) => (
        <span key={c.key} role="columnheader" className={c.right ? "r" : undefined} title={c.hint}
          aria-sort={!c.sort ? undefined : sort.key !== c.sort.key ? "none" : sort.dir === "down" ? "descending" : "ascending"}>
          {c.sort ? (
            <button onClick={() => onSort(flip(sort, c.sort!.key, c.sort!.first))} data-testid={`sort-${c.key}`}
              aria-label={`Order by ${typeof c.label === "string" ? c.label : c.key}${sort.key === c.sort.key ? `, now ${sort.dir === "down" ? "largest or newest first" : "smallest or oldest first"}` : ""}`}>
              {c.label}<i aria-hidden>{sort.key === c.sort.key ? (sort.dir === "down" ? "↓" : "↑") : ""}</i>
            </button>
          ) : c.label}
        </span>
      ))}
    </div>
  );
  return (
    <div className="lst" data-testid={testid}>
      {rows.length === 0 ? <>{head}<div className="lst-none">{empty}</div></> : (
        <div ref={box} className="lst-box" style={{ height }} role="grid" tabIndex={0} aria-label={label} aria-rowcount={rows.length + 1}
          aria-activedescendant={at >= 0 ? `${base}-${at}` : undefined} onKeyDown={keys}>
          {head}
          <div style={{ height: virt.getTotalSize(), position: "relative" }} role="presentation">
            {virt.getVirtualItems().map((it) => {
              const r = rows[it.index], on = it.index === at;
              return (
                <div key={it.key} id={`${base}-${it.index}`} role="row" aria-rowindex={it.index + 2} aria-selected={on} className="lst-row" data-testid={rowTestid}
                  style={{ gridTemplateColumns: grid, transform: `translateY(${it.start - HEAD}px)`, height: ROW }} onClick={() => onOpen(r)} onDoubleClick={onEnter ? () => onEnter(r) : undefined}>
                  {cols.map((c) => <span role="gridcell" key={c.key} className={c.right ? "r" : undefined} title={c.title?.(r)}>{c.cell(r)}</span>)}
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}

/** Previous and next in the list, beside the title of what is open. */
export function Step({ at, of, onGo, one }: { at: number; of: number; onGo: (i: number) => void; one: string }) {
  if (of < 2 || at < 0) return null;
  return (
    <span className="step">
      <button onClick={() => onGo(at - 1)} disabled={at <= 0} aria-label={`Previous ${one} in the list`} data-testid="open-prev">←</button>
      <span className="tab">{(at + 1).toLocaleString("en-US")} of {of.toLocaleString("en-US")}</span>
      <button onClick={() => onGo(at + 1)} disabled={at >= of - 1} aria-label={`Next ${one} in the list`} data-testid="open-next">→</button>
    </span>
  );
}

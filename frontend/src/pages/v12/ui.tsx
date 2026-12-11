/* The building blocks every V12 page shares (DESIGN.md, "Look").
   Page        the root: classes "v8 v12", the 1100px column; <Prose> inside it keeps text to 760px
   Section     a heading written as the question it answers, one sentence, then the content (64px apart)
   Hero        the one big figure of a page
   Figures     a row of at most three plain figures (more are dropped, with a console warning)
   Sheet       the side sheet (.v8-sheet / .v8-scrim); closes on Escape and on the scrim; full width below 760px
   TableToggle a chart with its table twin and the quiet "Show as table" switch
   Table       a plain table (tabular figures, scrolls sideways and down inside its own box)
   Empty, Problem, Loading (keeps what it wraps on screen at 60% opacity while new data loads)
   EntryRow    one line of research (home page and library); an out-of-date record says so quietly (`stale`)
   StaleNote   on a result page: one sentence saying the record is out of date, why, and how to calculate it again */
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { Link, useNavigate } from "react-router-dom";
import { X } from "lucide-react";
import { trapTab } from "@/lib/focus";
import type { Entry, Stale } from "./api";
import { isSimulatedSymbol, KIND_WORD, staleLevel3, staleLine3, when } from "./format";

const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(" ");

export function Page({ children, testid, className }: { children: ReactNode; testid?: string; className?: string }) {
  return (
    <div className={cx("v8 v12 v12-page", className)} data-testid={testid}>
      <div className="v12-wrap">{children}</div>
    </div>
  );
}

/** Text that should stay within the 760px reading column (charts and tables may use the whole 1100px). */
export function Prose({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cx("v12-prose", className)}>{children}</div>;
}

export function Section({ q, lede, children, id, testid, ruled }: { q: ReactNode; lede?: ReactNode; children?: ReactNode; id?: string; testid?: string; ruled?: boolean }) {
  return (
    <section className={cx("v12-section", ruled && "ruled")} id={id} data-testid={testid}>
      <h2>{q}</h2>
      {lede && <p className="v12-lede">{lede}</p>}
      {children !== undefined && children !== null && <div className="v12-body">{children}</div>}
    </section>
  );
}

export type Tone = "gain" | "loss" | null | undefined;

/** The one big figure: e.g. value "50.9%", label "of 2,720 sessions went the way the first candle pointed". */
export function Hero({ value, label, tone, testid }: { value: ReactNode; label?: ReactNode; tone?: Tone; testid?: string }) {
  return (
    <div className="v12-hero" data-testid={testid}>
      <span className={cx("v", tone || undefined)}>{value}</span>
      {label && <span className="l">{label}</span>}
    </div>
  );
}

export interface FigureItem { value: ReactNode; label: ReactNode; tone?: Tone; key?: string }
/** At most three figures in one row; a figure shown in the Hero must not be repeated here. */
export function Figures({ items, testid }: { items: FigureItem[]; testid?: string }) {
  if (items.length > 3 && import.meta.env.DEV) console.warn("Figures: at most three figures in a row; the rest are not shown.");
  return (
    <div className="v12-figures" data-testid={testid}>
      {items.slice(0, 3).map((f, i) => (
        <div className="v12-figure" key={f.key ?? i}>
          <span className={cx("v", f.tone || undefined)}>{f.value}</span>
          <span className="l">{f.label}</span>
        </div>
      ))}
    </div>
  );
}

/** The side sheet. Rendered into document.body; Escape or a click on the scrim calls onClose. */
export function Sheet({ title, onClose, children, testid, aside }: { title: ReactNode; onClose: () => void; children: ReactNode; testid?: string; aside?: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  const body = useRef<HTMLDivElement>(null);
  const titleId = useId();
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    // the body is what scrolls: focused, PageDown, Space and the arrow keys scroll the sheet (round r1 #333)
    (body.current ?? ref.current)?.focus();
    const h = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        close.current();
      }
      // Tab stays inside the sheet while it is open (users r2 B4: it went on to the hidden page behind it)
      trapTab(ref.current, e);
    };
    window.addEventListener("keydown", h);
    return () => {
      window.removeEventListener("keydown", h);
      // back to what opened the sheet, if it is still on the page (a row of a list that re-rendered may have gone)
      if (before && before.isConnected) before.focus?.();
    };
  }, []);
  return createPortal(
    <>
      <div className="v8-scrim" onClick={() => close.current()} />
      <div ref={ref} className="v8-sheet v8 v12 v12-sheet" role="dialog" aria-modal="true" aria-labelledby={titleId} tabIndex={-1} data-testid={testid} style={{ outline: "none" }}>
        <header>
          <h2 id={titleId}>{title}</h2>
          {aside}
          <button className="v12-quiet" onClick={() => close.current()} aria-label="Close"><X size={17} /></button>
        </header>
        <div ref={body} className="v12-sheet-body" tabIndex={-1} style={{ outline: "none" }}>{children}</div>
      </div>
    </>,
    document.body,
  );
}

/** A chart and its table twin. The switch is under the chart: "Show as table" / "Show as chart". */
export function TableToggle({ chart, table, testid, initial = "chart" }: { chart: ReactNode; table: ReactNode; testid?: string; initial?: "chart" | "table" }) {
  const [show, setShow] = useState<"chart" | "table">(initial);
  return (
    <div data-testid={testid}>
      {show === "chart" ? chart : table}
      <div className="v12-twin-switch">
        <button className="v12-quiet" onClick={() => setShow(show === "chart" ? "table" : "chart")} aria-pressed={show === "table"} data-testid="table-toggle">
          {show === "chart" ? "Show as table" : "Show as chart"}
        </button>
      </div>
    </div>
  );
}

export interface Column<R> { key: string; label: ReactNode; right?: boolean; render?: (row: R) => ReactNode }
/** A plain table. `maxHeight` makes it scroll inside its own box (headers stay). */
export function Table<R extends Record<string, any>>({ columns, rows, maxHeight = 360, rowKey, testid, highlight, label }: {
  columns: Column<R>[]; rows: R[]; maxHeight?: number | null; rowKey?: (r: R, i: number) => string | number; testid?: string;
  /** rows to mark (e.g. the minutes of an entry and an exit): drawn emphasised; the box opens scrolled to the first of them */
  highlight?: (r: R) => boolean;
  /** what the table is, for a screen reader; a box that scrolls can then be focused and paged with the keyboard (round r1 #280) */
  label?: string;
}) {
  const box = useRef<HTMLDivElement>(null);
  const first = highlight ? rows.findIndex(highlight) : -1;
  useEffect(() => {
    const el = box.current;
    if (!el || first < 0 || !maxHeight) return;
    const tr = el.querySelectorAll("tbody tr")[first] as HTMLElement | undefined;
    const head = (el.querySelector("thead") as HTMLElement | null)?.offsetHeight ?? 0;
    // scroll inside the box only (scrollIntoView would also move the page or the sheet around it); two rows of context above
    if (tr) el.scrollTop = Math.max(0, tr.offsetTop - head - 2 * tr.offsetHeight);
  }, [first, maxHeight]);
  const scrolls = !!maxHeight;
  return (
    <div ref={box} className="v12-tbox" style={maxHeight ? { maxHeight } : undefined} data-testid={testid}
      tabIndex={scrolls ? 0 : undefined} role={scrolls ? "region" : undefined} aria-label={scrolls ? (label ?? "Table") : undefined}>
      <table className="v12-table">
        <thead>
          <tr>{columns.map((c) => <th key={c.key} className={c.right ? "r" : undefined}>{c.label}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={rowKey ? rowKey(r, i) : i} className={highlight?.(r) ? "v12-row-mark" : undefined}>
              {columns.map((c) => <td key={c.key} className={c.right ? "r" : undefined}>{c.render ? c.render(r) : r[c.key]}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Empty({ children, testid }: { children: ReactNode; testid?: string }) {
  return <p className="v12-empty" data-testid={testid ?? "empty"}>{children}</p>;
}

/** What went wrong and what to do, in one plain sentence. Give `error` (its message is used) or children. */
export function Problem({ error, children, what, testid }: { error?: unknown; children?: ReactNode; what?: ReactNode; testid?: string }) {
  let msg: ReactNode = children ?? (error instanceof Error ? error.message : error ? String(error) : "Something went wrong.");
  if (typeof msg === "string" && what && !/[.!?]$/.test(msg.trim())) msg = `${msg.trim()}.`;
  if (typeof msg === "string") msg = msg.charAt(0).toUpperCase() + msg.slice(1);
  return (
    <p className="v12-problem" data-testid={testid ?? "problem"} role="status">
      {msg}{what ? <> {what}</> : null}
    </p>
  );
}

/** While `loading`, what it wraps stays on screen at 60% opacity. With nothing to show yet, one quiet line. */
export function Loading({ loading, children, text = "Loading…" }: { loading: boolean; children?: ReactNode; text?: ReactNode }) {
  if (loading && (children === undefined || children === null || children === false)) return <p className="v12-empty" aria-busy="true">{text}</p>;
  return <div className={loading ? "v12-loading" : "v12-ready"} aria-busy={loading || undefined}>{children}</div>;
}

const WITHHELD = "Not confirmed: the result is withheld, so no figures are shown.";

/** A usable staleness value (V13 contract), or null: absent, null, or not the expected shape all mean "nothing to say". */
export function staleOf(x: unknown): Stale | null {
  if (!x || typeof x !== "object") return null;
  const s = x as Partial<Stale>;
  const reasons = Array.isArray(s.reasons) ? s.reasons.filter((r): r is string => typeof r === "string" && r.trim() !== "") : [];
  return { engine: typeof s.engine === "string" ? s.engine : null, current: typeof s.current === "string" ? s.current : "", reasons, can_rerun: s.can_rerun === true };
}

/** "Calculated by engine 7.1.0; the engine is now 7.2.0." (or that the engine was not recorded), then the server's reasons. */
export function staleWords(st: Stale): string {
  const engine = st.engine && st.current && st.engine !== st.current
    ? `It was calculated by engine ${st.engine}; the engine is now ${st.current}.`
    : !st.engine && st.current
      // the server's reason already says the engine was not recorded (and which engines that means): not said twice
      ? (st.reasons.some((r) => r.startsWith("No engine version was recorded")) ? `The engine is now ${st.current}.`
        : `The engine that calculated it was not recorded; the engine is now ${st.current}.`)
      : "";
  // the server's first reason restates the engine versions ("It was calculated by engine X; the current engine is Y."): said once
  const reasons = st.reasons.filter((r) => !(engine && /^It was calculated by engine \S+; the current engine is \S+?\.?$/.test(r.trim())))
    .map((r) => (/[.!?]$/.test(r.trim()) ? r.trim() : `${r.trim()}.`));
  return [engine, ...reasons].filter(Boolean).join(" ");
}

/** On a result page when the stored record is out of date: one plain sentence first (why, in general terms), the way to
    calculate it again, then every one of the server's reasons, in its words, under "What changed" (B1 of the r1 triage: all
    ten people read the engine-version paragraph as noise; nothing is dropped, it is one click away). Running again stores a
    new result beside this one; this one is never changed. Renders nothing when `stale` is null or absent. */
export function StaleNote({ stale, testid }: { stale: unknown; testid?: string }) {
  const nav = useNavigate();
  const st = staleOf(stale);
  if (!st) return null;
  const again = () => {
    // the result page's own "Change and run again" section, when it has one: open it unchanged; otherwise ask again
    const sec = document.querySelector('[data-testid="run-again"]');
    if (sec) {
      sec.scrollIntoView({ behavior: "smooth", block: "start" });
      const open = sec.querySelector<HTMLElement>('[data-testid="run-again-open"] > button');
      if (open && open.getAttribute("aria-expanded") !== "true") open.click();
    } else nav("/");
  };
  // "an older version" only when that is so: an engine that differs, or one that was not recorded (before engines were stamped)
  const older = !st.engine || (!!st.current && st.engine !== st.current);
  const words = staleWords(st);
  const level = staleLevel3(stale);
  return (
    <div className="v12-stale" role="note" data-testid={testid ?? "stale-note"}>
      {/* one line by the server's stale.level (C-3, users r2 B1); the general sentence only when the server sent no level */}
      {/* final walk (C-C): "data" = no correction applies, but sessions were stored after its period's last one (no end date) */}
      {level === "affected" ? "This result may change: a correction made since applies to it."
        : level === "data" ? "This result may change: sessions were stored after it was made."
        : level === "older" ? "This result was made with an earlier engine; no known correction applies to it." : "This result may be out of date."}{" "}
      {level ? null : older ? "It was calculated by an older version of Strata, so its figures may differ now. " : "What it was calculated from has changed since, so its figures may differ now. "}
      {st.can_rerun ? (
        <>
          Running it again calculates it with the current version and data and saves the new result beside this one, which is kept as it is.{" "}
          <button className="v12-action" onClick={again} data-testid="stale-run-again">Run it again</button>
        </>
      ) : "It cannot be calculated again here, so it is kept as it was."}
      {words && (
        <details className="v12-stale-why" data-testid="stale-why">
          <summary>What changed</summary>
          <p>{words}</p>
        </details>
      )}
    </div>
  );
}

/** One line of research: the question (serif), the headline (small, muted), then when and what kind.
    A withheld result shows no headline figures, only that it is withheld. `check` adds a checkbox in front. */
export function EntryRow({ e, fresh, check, testid }: { e: Entry; fresh?: boolean; check?: { checked: boolean; onChange: (v: boolean) => void; label: string } | null; testid?: string }) {
  const headline = e.status === "withheld" ? WITHHELD : e.headline;
  const st = staleOf(e.stale);
  const body = (
    <>
      <span>
        <span className="q">{e.title || "(no question recorded)"}{fresh && <span className="fresh">new</span>}</span>
        {/* the server's words for what tells this result apart from its closest sibling (same question, other plan) */}
        {e.subtitle && <span className="sub" data-testid="entry-subtitle">{e.subtitle}</span>}
        {headline && <span className="h">{headline}</span>}
      </span>
      <span className="m">
        {when(e.created)}<span className="k">{KIND_WORD[e.kind] ?? e.kind}</span>
        {st && <span className="st" title={staleWords(st)} data-testid="entry-stale" data-level={staleLevel3(e.stale) ?? ""}>{staleLine3(e.stale)}<span className="sr-only">. What changed: {staleWords(st)}</span></span>}
        {isSimulatedSymbol(e.symbol) && <span className="k" data-testid="entry-simulated">SIMULATED market, not history</span>}
      </span>
    </>
  );
  if (check !== undefined) {
    return (
      <div className={cx("v12-row with-check", fresh && "is-new")} data-testid={testid ?? "entry"}>
        {check ? <input type="checkbox" checked={check.checked} onChange={(ev) => check.onChange(ev.target.checked)} aria-label={check.label} data-testid="compare-check" /> : <span />}
        <Link to={e.href} style={{ textDecoration: "none", color: "inherit", display: "contents" }}>{body}</Link>
      </div>
    );
  }
  return <Link to={e.href} className={cx("v12-row", fresh && "is-new")} data-testid={testid ?? "entry"}>{body}</Link>;
}

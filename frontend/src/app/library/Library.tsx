/* The library (/library): every saved answer, newest first, kept together with what was made in the same sitting. The search, the
   filters and the ticks are in the address, so Back, a reload and quitting bring the same list back. A result's row says what came
   out, not what was typed; what was typed is found by the search all the same. */
import { useEffect, useMemo, useRef, type KeyboardEvent } from "react";
import { Link, useNavigate, useNavigationType } from "react-router-dom";
import { Failed } from "@/components/common";
import { refId, useEntries, useLibraryLive, type Entry, type EntryKind, type Group } from "@/pages/v12/api";
import { int, isSimulatedSymbol, makerWords, plural, whenRange, whenShort } from "@/pages/v12/format";
import { staleOf, staleWords } from "@/pages/v12/ui";
import { useChoice } from "../choice";
import { AGE, CAN_CHANGE, levelOf, staleLine, type Level } from "../stale";
import "./library.css";

const KINDS: [EntryKind | "", string, string][] = [["", "All", "all"], ["study", "Odds", "studies"], ["backtest", "Backtests", "backtests"], ["practice", "Practice", "practice"], ["conversation", "Conversations", "conversations"]];
export const KIND: Record<string, string> = { study: "Odds", backtest: "Backtest", practice: "Practice", conversation: "Conversation", notebook: "Notebook", run: "Older run" };
/** what Strata calculated of its own accord, on a page of its own */
const BY: Record<string, string> = { check: "by Check the numbers", follow: "for an idea you follow" };
const MOST = 12, PAGE = 500;
const ID = /^[0-9a-f]{12}$/;

/** Only a backtest that was confirmed can stand in a comparison, also as one that made no trade. */
export const comparable = (e: Entry) => e.kind === "backtest" && (e.status === "confirmed" || e.status === "empty") && e.ref.startsWith("result:");

/** What a filter offers, with the chosen value kept in it when nothing found has it. */
const offered = (all: string[], chosen: string) => (chosen && !all.includes(chosen) ? [...all, chosen] : all);

function Head({ g, shown }: { g: Group; shown: number }) {
  const many = shown < g.count ? `${int(shown)} of ${int(g.count)} shown` : plural(g.count, g.how === "conversation" ? "entry" : "result", g.how === "conversation" ? "entries" : undefined);
  return (
    <header className="lib-h">
      <Link to={`/i/${g.id}`} data-testid="group-link">{g.how === "time" ? whenRange(g.started, g.ended) : g.title || g.label}</Link>
      <span>{g.how === "time" ? many : `${many} · ${whenRange(g.started, g.ended)}`}</span>
    </header>
  );
}

/** What was typed for a result that stands alone, when its own title does not already say it. */
const typed = (g: Group, e: Entry) => { const s = (g.how === "time" ? "" : g.title || "").trim(); return s && s !== (e.title || "").trim() ? s : null; };

function Row({ e, asked, twin, fresh, ticked, tick, full }: { e: Entry; asked?: string | null; twin: boolean; fresh: boolean; ticked: boolean; tick: ((on: boolean) => void) | null; full: boolean }) {
  const old = staleOf(e.stale), sim = isSimulatedSymbol(e.symbol);
  // calculated again since: that is what there is to say of the older one, no longer that it may change
  const again = e.newer && (e.newer.status === "confirmed" || e.newer.status === "empty") ? e.newer.text : null;
  const line = e.status === "withheld" ? "Withheld: its two calculations did not agree, so no figures are shown." : e.figure || e.headline;
  return (
    <div className="lib-row" data-testid="entry" data-kind={e.kind} data-fresh={fresh || undefined}>
      {tick ? <input type="checkbox" checked={ticked} disabled={!ticked && full} onChange={(x) => tick(x.target.checked)} aria-label={`Compare: ${e.title}`} title={!ticked && full ? "Twelve is the most that fit side by side" : "Tick two or more to compare them"} data-testid="compare-check" /> : <span />}
      <Link to={e.href} className="lib-what">
        {asked && <span className="lib-asked" data-testid="entry-asked">{asked}</span>}
        <b>{e.title || "(no question recorded)"}</b>
        {twin && e.subtitle && <em data-testid="entry-subtitle">{e.subtitle}</em>}
        {line && <span className="lib-line">{line}</span>}
        {sim && <span className="lib-mark" data-testid="entry-simulated">Simulated market ({e.symbol}), not history</span>}
        {old && <span className="lib-mark" title={staleWords(old)} data-testid="entry-stale" data-level={levelOf(e.stale) ?? ""} data-again={again ? "" : undefined}>{again ?? staleLine(e.stale)}<span className="sr-only">{again ? "" : "."} What changed: {staleWords(old)}</span></span>}
      </Link>
      <span className="lib-kind">{KIND[e.kind] ?? e.kind}<small data-testid="entry-maker">{BY[e.made_by ?? ""] ?? makerWords(e.source).replace(/^made /, "")}</small></span>
      <time dateTime={e.created}>{fresh ? "new" : whenShort(e.created)}</time>
    </div>
  );
}

/** Up and Down go from entry to entry, and from the search box into the list; Return opens the entry as any link does. */
function walk(e: KeyboardEvent<HTMLDivElement>) {
  if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
  const t = e.target as HTMLElement;
  if (t.tagName === "SELECT") return;
  const links = [...e.currentTarget.querySelectorAll<HTMLElement>(".lib-what")];
  const at = links.indexOf(t.closest(".lib-row")?.querySelector<HTMLElement>(".lib-what") ?? t);
  const next = e.key === "ArrowDown" ? links[at + 1] : at > 0 ? links[at - 1] : e.currentTarget.querySelector<HTMLElement>(".find-in");
  if (!next) return;
  e.preventDefault();
  next.focus();
  next.closest(".lib-row")?.scrollIntoView({ block: "nearest" });
}

export default function Library() {
  const nav = useNavigate();
  const { params, set, later } = useChoice();
  const q = params.get("q") ?? "", kind = (params.get("kind") ?? "") as EntryKind | "";
  const symbol = params.get("symbol") ?? "", maker = params.get("by") ?? "", old = params.get("state") ?? "";
  const picked = (params.get("pick") ?? "").split(",").filter((s) => ID.test(s));
  const pick = (ids: string[]) => set({ pick: ids.join(",") });
  // the filters are the server's: it looks through everything that is saved, not only through what is listed here
  const pages = Math.min(20, Math.max(1, Number(params.get("pages")) || 1));
  const entries = useEntries({ q, kind, symbol, by: maker, state: old, limit: PAGE * pages });
  const fresh = useLibraryLive();
  const list = useMemo(() => entries.data?.entries ?? [], [entries.data]);
  const symbols = entries.data?.offers?.symbols ?? [], makers = entries.data?.offers?.makers ?? [], ages = entries.data?.offers?.states ?? [];
  const groups = useMemo(() => {
    const by = new Map<string, Entry[]>();
    for (const e of list) by.set(e.group, [...(by.get(e.group) ?? []), e]);
    const of = new Map((entries.data?.groups ?? []).map((g) => [g.id, g]));
    return [...by].map(([id, es]) => ({ id, g: of.get(id), es }));
  }, [list, entries.data]);
  // what tells two entries of the same title apart is said only where there are two
  const named = useMemo(() => { const n = new Map<string, number>(); for (const e of list) n.set(e.title, (n.get(e.title) ?? 0) + 1); return n; }, [list]);
  const find = useRef<HTMLInputElement>(null), came = useNavigationType();
  useEffect(() => { if (came === "PUSH") find.current?.focus({ preventScroll: true }); }, []);   // eslint-disable-line react-hooks/exhaustive-deps -- on arriving only; Back keeps its place

  const narrowed = !!(symbol || maker || old), asked = q.trim();
  const total = entries.data?.total ?? 0, found = entries.data?.found ?? total;
  return (
    <div className="pg lib" data-testid="library" onKeyDown={walk}>
      <h1 className="pg-h">Library</h1>
      <p className="pg-sub">Every answer saved on this Mac, yours and Claude’s. What the research lab tried by itself is kept apart, under <Link to="/discover">Lab findings</Link>.{" "}
        {ages.some((s) => CAN_CHANGE.includes(s)) && <><Link to="/check" data-testid="library-check">Check the numbers</Link> calculates those again that may have changed.</>}</p>

      <div className="find-bar">
        <input ref={find} className="find-in" type="search" value={q} onChange={(e) => later({ q: e.target.value, pages: null })} placeholder="Search by question, symbol, figure or result id" aria-label="Search the library" data-testid="library-search" />
        <div className="find-by" data-testid="library-filters">
          <div className="opts" role="group" aria-label="What to show">
            {KINDS.map(([k, label, id]) => <button key={id} aria-pressed={kind === k} onClick={() => set({ kind: k, pages: null })} data-testid={`filter-${id}`}>{label}</button>)}
          </div>
          {(symbols.length > 1 || symbol) && (
            <select value={symbol} onChange={(e) => set({ symbol: e.target.value, pages: null })} aria-label="Symbol" data-testid="filter-symbol">
              <option value="">Any symbol</option>
              {offered(symbols, symbol).map((s) => <option key={s} value={s}>{isSimulatedSymbol(s) ? `${s} (simulated)` : s}</option>)}
            </select>
          )}
          {(makers.length > 1 || maker) && (
            <select value={maker} onChange={(e) => set({ by: e.target.value, pages: null })} aria-label="Who made it" data-testid="filter-maker">
              <option value="">Made by anyone</option>
              {offered(makers, maker).map((m) => <option key={m} value={m}>{makerWords(m).replace(/^./, (c) => c.toUpperCase())}</option>)}
            </select>
          )}
          {(ages.some((a) => a !== "current") || old) && (
            <select value={old} onChange={(e) => set({ state: e.target.value, pages: null })} aria-label="Up to date or not" data-testid="filter-stale">
              <option value="">Up to date or not</option>
              {offered(ages, old).map((a) => <option key={a} value={a}>{(AGE[a as Level] ?? a).replace(/^./, (c) => c.toUpperCase())}</option>)}
            </select>
          )}
          {(narrowed || kind || asked) && <button className="lnk quiet" onClick={() => set({ q: "", kind: "", symbol: "", by: "", state: "", pages: null })} data-testid="filter-clear">Show everything</button>}
          <span className="find-do">
            {picked.length > 0 ? <>
              <button className="lnk quiet" onClick={() => pick([])}>Clear {plural(picked.length, "tick")}</button>
              <button className="btn2 main" disabled={picked.length < 2 || picked.length > MOST} onClick={() => nav(`/compare?ids=${picked.join(",")}`)} data-testid="compare-picked">{picked.length < 2 ? "Tick one more to compare" : `Compare ${picked.length}`}</button>
            </> : <span data-testid="library-count">{entries.isSuccess ? (total < found ? `${int(total)} of ${int(found)}` : plural(total, "entry", "entries")) : ""}</span>}
          </span>
        </div>
      </div>

      {entries.isError ? <Failed what="The library could not be read." error={entries.error} again={() => entries.refetch()} />
        : entries.isLoading ? <p className="find-none" role="status">Reading the library…</p>
        : !list.length ? (
          <div className="find-none" data-testid="library-empty">
            {asked || kind || narrowed ? <p>Nothing here matches{asked ? <> “{asked}”</> : ""}. {kind === "conversation" && !asked && !narrowed ? "A question you ask Claude becomes a conversation." : "Try fewer words, or show everything."}</p>
              : <p>Nothing has been saved yet. Run a ready question, or type your own, under <Link to="/">Ask</Link>. Every answer is kept here.</p>}
          </div>
        ) : (
          <div className="lib-list" aria-busy={entries.isPlaceholderData || undefined}>
            {groups.map(({ id, g, es }) => {
              const alone = !!g && g.count === 1 && es.length === 1;   // one answer needs no heading that says the same again
              return <section key={id} data-testid="library-group" data-alone={alone || undefined}>
                {g && !alone && <Head g={g} shown={es.length} />}
                {es.map((e) => {
                  const rid = refId(e.ref);
                  return <Row key={e.ref} e={e} asked={alone ? typed(g, e) : null} twin={(named.get(e.title) ?? 0) > 1} fresh={fresh.has(e.ref)} full={picked.length >= MOST} ticked={picked.includes(rid)}
                    tick={comparable(e) ? (on) => pick(on ? [...picked.filter((x) => x !== rid), rid] : picked.filter((x) => x !== rid)) : null} />;
                })}
              </section>;
            })}
            {!asked && !narrowed && (entries.data?.earlier_looks ?? 0) > 0 && <p className="find-none" data-testid="library-looks">{plural(entries.data!.earlier_looks!, "result")} of earlier looks at ideas you follow {entries.data!.earlier_looks === 1 ? "is" : "are"} not listed. The days they counted are under <Link to="/forward">Forward tests</Link>.</p>}
            {list.length < total && <p className="find-none" data-testid="library-more">The newest {int(list.length)} of {int(total)} are listed. <button className="lnk" onClick={() => set({ pages: String(pages + 1) })}>List {int(Math.min(PAGE, total - list.length))} more</button></p>}
          </div>
        )}
      {asked && entries.isSuccess && <p className="find-none"><Link to={`/discover?q=${encodeURIComponent(asked)}`} data-testid="search-lab">Look for “{asked}” in what the lab tried</Link></p>}
    </div>
  );
}

/* The research library (route /library): every saved result, conversation, notebook and finished run, searchable as
   you type, grouped the way they were made (one Claude Code session, one conversation, or, for results that recorded
   nothing about where they came from, by time). Backtests can be ticked and compared (2 to 12). Up to 500 lines. */
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { refId, useEntries, useLibraryLive, type Entry, type EntryKind, type Group } from "./api";
import { int, isSimulatedSymbol, KIND_WORD, makerWords, MAKER_WORDS, plural, staleLevel3, staleLine3, when, whenRange } from "./format";
import { Empty, Loading, Page, Problem, staleOf, staleWords } from "./ui";
import "./library.css";

const FILTERS: { kind: EntryKind | ""; label: string }[] = [
  { kind: "", label: "All" },
  { kind: "study", label: "Studies" },
  { kind: "backtest", label: "Backtests" },
  { kind: "conversation", label: "Conversations" },
];

// users r2 B9: a group's provenance in plain words ("made by the assistant"), not the names of programs ("the MCP server")
const SOURCE_WORDS: Record<string, string> = { ...MAKER_WORDS, not_recorded: "where these came from was not recorded" };
const cap = (s: string) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);

/** How a group was made and where it came from: the server's note; for a group not made by time, also when. */
function noteWords(g: Group, first: Entry | undefined): string {
  // the server's note names the programs ("Made in one Claude Code session, through the MCP server"): the plain words go
  // first, the server's note stays after them (users r2 B9)
  const plain = cap(SOURCE_WORDS[first?.source ?? g.source] ?? "");
  if (g.note) return g.how === "time" ? [plain, g.note].filter(Boolean).join(" · ") : `${plain ? `${plain} · ` : ""}${g.note} ${whenRange(g.started, g.ended)}.`;
  return [whenRange(g.started, g.ended), plain].filter(Boolean).join(" · ");
}

/** "37 results" (or "3 of 37 shown" when a search or a filter shows part of the group). */
function countWords(g: Group, es: Entry[]): string {
  const results = es.every((e) => e.kind === "study" || e.kind === "backtest");
  if (es.length < g.count) return `${int(es.length)} of ${int(g.count)} shown`;
  return results ? plural(g.count, "result") : plural(g.count, "entry", "entries");
}

const NO_CONVERSATION = "No conversation with Claude Code has been saved yet: a question asked on the first page appears here.";

const compareable = (e: Entry) => e.kind === "backtest" && e.status === "confirmed" && e.ref.startsWith("result:");

/* users r2 B9, B1, A7: the Library's own row. Like ui.tsx EntryRow (the home page's), plus: the whole title (never cut
   mid-word), who made it in plain words, a SIMULATED marker on a run over the developer sandbox's symbols, and one line saying
   how out of date it is by the server's `stale.level` (C-3) with the server's sentences one hover or one screen-reader
   phrase away (the result's own page has them under "What changed"). Every word comes from the entry the server sent. */
function LibraryRow({ e, fresh, check }: { e: Entry; fresh: boolean; check: { checked: boolean; onChange: (v: boolean) => void; label: string } | null }) {
  const st = staleOf(e.stale);
  const sim = isSimulatedSymbol(e.symbol);
  const headline = e.status === "withheld" ? "Not confirmed: the result is withheld, so no figures are shown." : e.headline;
  const body = (
    <>
      <span>
        <span className="q">{e.title || "(no question recorded)"}{fresh && <span className="fresh">new</span>}</span>
        {e.subtitle && <span className="sub" data-testid="entry-subtitle">{e.subtitle}</span>}
        {headline && <span className="h">{headline}</span>}
        {sim && <span className="lib-sim" data-testid="entry-simulated">SIMULATED market ({e.symbol}), not history</span>}
      </span>
      <span className="m">
        {when(e.created)}<span className="k">{KIND_WORD[e.kind] ?? e.kind}{e.symbol && !sim ? ` · ${e.symbol}` : ""}</span>
        <span className="k lib-maker" data-testid="entry-maker">{makerWords(e.source)}</span>
        {st && (
          <span className={`st lib-stale ${staleLevel3(e.stale) ?? "unknown"}`} title={staleWords(st)} data-testid="entry-stale" data-level={staleLevel3(e.stale) ?? ""}>
            {staleLine3(e.stale)}<span className="sr-only">. What changed: {staleWords(st)}</span>
          </span>
        )}
      </span>
    </>
  );
  return (
    <div className={`v12-row with-check lib-row${fresh ? " is-new" : ""}`} data-testid="entry">
      {check ? <input type="checkbox" checked={check.checked} onChange={(ev) => check.onChange(ev.target.checked)} aria-label={check.label} data-testid="compare-check" /> : <span />}
      <Link to={e.href} style={{ textDecoration: "none", color: "inherit", display: "contents" }}>{body}</Link>
    </div>
  );
}

/** The choices of a filter: the values the loaded entries carry, most frequent first ("" = any). */
function choices(list: Entry[], key: (e: Entry) => string | null): string[] {
  const n = new Map<string, number>();
  for (const e of list) { const k = key(e); if (k) n.set(k, (n.get(k) ?? 0) + 1); }
  return [...n.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).map(([k]) => k);
}
// final walk (C-C, C-D): "current" only for an entry that carries no `stale` at all (an older run that its own page calls out of
// date carries one from the server, so "not out of date" never lists it); "data" = no correction, but sessions were stored since
const staleKey = (e: Entry): string | null => (staleOf(e.stale) ? staleLevel3(e.stale) ?? "unknown" : "current");
const STALE_CHOICE: Record<string, string> = {
  current: "no", affected: "may change (a correction applies)", data: "may change (new data)", older: "earlier engine, no known correction",
  unknown: "may be out of date",
};

export function Library() {
  const nav = useNavigate();
  const [q, setQ] = useState("");
  const [qd, setQd] = useState("");
  const [kind, setKind] = useState<EntryKind | "">("");
  // "Add or remove" on a comparison opens the library with its backtests ticked (?pick=a,b); Compare then goes back to it
  const [sp] = useSearchParams();
  const [picked, setPicked] = useState<string[]>(() => (sp.get("pick") || "").split(",").map((s) => s.trim()).filter((s) => /^[0-9a-f]{12}$/.test(s)));
  // users r2 B9/B1: filters on fields every entry already carries (symbol, source, stale); applied to the loaded entries
  const [sym, setSym] = useState("");
  const [maker, setMaker] = useState("");
  const [age, setAge] = useState("");
  useEffect(() => {
    const h = setTimeout(() => setQd(q), 180);
    return () => clearTimeout(h);
  }, [q]);
  const entries = useEntries({ q: qd, kind, limit: 500 });
  const fresh = useLibraryLive();
  const all = entries.data?.entries ?? [];
  const symbols = useMemo(() => choices(all, (e) => e.symbol), [entries.data]); // eslint-disable-line react-hooks/exhaustive-deps
  const makers = useMemo(() => choices(all, (e) => e.source), [entries.data]); // eslint-disable-line react-hooks/exhaustive-deps
  const ages = useMemo(() => choices(all, staleKey), [entries.data]); // eslint-disable-line react-hooks/exhaustive-deps
  const narrowed = !!(sym || maker || age);
  const list = useMemo(
    () => all.filter((e) => (!sym || e.symbol === sym) && (!maker || e.source === maker) && (!age || staleKey(e) === age)),
    [entries.data, sym, maker, age], // eslint-disable-line react-hooks/exhaustive-deps
  );

  const groups = useMemo(() => {
    const meta = new Map((entries.data?.groups ?? []).map((g) => [g.id, g]));
    const order: string[] = [];
    const by = new Map<string, Entry[]>();
    for (const e of list) {
      if (!by.has(e.group)) { by.set(e.group, []); order.push(e.group); }
      by.get(e.group)!.push(e);
    }
    return order.map((id) => ({ id, group: meta.get(id) ?? null, entries: by.get(id)! }));
  }, [entries.data, list]); // eslint-disable-line react-hooks/exhaustive-deps

  const toggle = (id: string, on: boolean) => setPicked((p) => (on ? (p.includes(id) ? p : [...p, id]) : p.filter((x) => x !== id)));
  const tooMany = picked.length > 12;

  return (
    <Page testid="library" className="v12-lib">
      <h1 className="v12-title">Research</h1>
      <p className="lede mt-2 v12-prose">Every result saved so far, newest first, grouped the way it was made.</p>

      <div className="mt-8" style={{ position: "sticky", top: 0, zIndex: 3, background: "var(--ink-0)", paddingBottom: 10 }}>
        <input className="v12-search v12-prose" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search questions, headlines, symbols, ids" aria-label="Search the research" data-testid="library-search" />
        <div className="mt-3 flex flex-wrap items-baseline justify-between gap-x-6 gap-y-2">
          <div className="v12-toggles" role="group" aria-label="What to show">
            {FILTERS.map((f) => (
              <button key={f.label} aria-pressed={kind === f.kind} onClick={() => setKind(f.kind)} data-testid={`filter-${f.label.toLowerCase()}`}>{f.label}</button>
            ))}
          </div>
          <div className="lib-filters flex flex-wrap items-baseline gap-x-4 gap-y-2 text-[13px]" data-testid="library-filters">
            <label>Symbol{" "}
              <select value={sym} onChange={(e) => setSym(e.target.value)} data-testid="filter-symbol">
                <option value="">any</option>
                {symbols.map((s) => <option key={s} value={s}>{isSimulatedSymbol(s) ? `${s} (simulated)` : s}</option>)}
              </select>
            </label>
            <label>Made{" "}
              <select value={maker} onChange={(e) => setMaker(e.target.value)} data-testid="filter-maker">
                <option value="">by anyone</option>
                {makers.map((m) => <option key={m} value={m}>{makerWords(m).replace(/^made /, "")}</option>)}
              </select>
            </label>
            {ages.some((a) => a !== "current") && (
              <label>Out of date{" "}
                <select value={age} onChange={(e) => setAge(e.target.value)} data-testid="filter-stale">
                  <option value="">any</option>
                  {ages.map((a) => <option key={a} value={a}>{STALE_CHOICE[a] ?? a}</option>)}
                </select>
              </label>
            )}
            {narrowed && <button className="v12-quiet" onClick={() => { setSym(""); setMaker(""); setAge(""); }} data-testid="filter-clear">Clear the filters</button>}
          </div>
          <div className="flex items-baseline gap-4 text-[13px]">
            {picked.length > 0 && <button className="v12-quiet" onClick={() => setPicked([])}>Clear the ticks</button>}
            {picked.length >= 2 && (
              <button className="v12-action" disabled={tooMany} onClick={() => nav(`/compare?ids=${picked.join(",")}`)} data-testid="compare-picked">
                Compare ({picked.length})
              </button>
            )}
            {tooMany && <span className="mute">At most twelve can be compared.</span>}
          </div>
        </div>
      </div>

      {entries.data && (
        <p className="tiny mute mt-2" data-testid="library-count">
          {entries.data.total > list.length ? `Showing ${int(list.length)} of ${int(entries.data.total)}.` : `${plural(list.length, "entry", "entries")}.`}
          {narrowed ? ` Filtered by ${[sym && `symbol ${sym}`, maker && makerWords(maker).replace(/^made /, "made "), age && (age === "current" ? "not out of date" : `out of date: ${STALE_CHOICE[age] ?? age}`)].filter(Boolean).join(", ")}${entries.data.total > all.length ? ` (among the ${int(all.length)} newest)` : ""}.` : ""}
          {qd.trim() ? ` Matching “${qd.trim()}”.` : ""}
          {/* only backtests can be compared, so only their rows carry a tick box: say what it is for */}
          {list.some(compareable) ? " The tick box in front of a backtest selects it: tick two or more to compare them." : ""}
        </p>
      )}
      {entries.isError && <div className="mt-6"><Problem error={entries.error} what="Try again in a moment; if it stays, the server log says why." /></div>}

      <Loading loading={entries.isLoading || entries.isPlaceholderData} text="Reading the research library…">
        {entries.isSuccess && list.length === 0 && (
          <div className="mt-8"><Empty>{!qd.trim() && kind === "conversation" ? NO_CONVERSATION : qd.trim() || kind || narrowed ? "Nothing matches. Try fewer words or another filter." : "Nothing has been researched yet. Ask a question on the first page."}</Empty></div>
        )}
        {groups.map(({ id, group, entries: es }) => (
          <section className="v12-group" key={id} data-testid="library-group">
            <header>
              <Link to={`/i/${id}`} data-testid="group-link">{group?.title || group?.label || "Results"}</Link>
              {group && <span className="v12-group-count"> {countWords(group, es)}</span>}
              {group && <div className="s">{noteWords(group, es[0])}</div>}
            </header>
            <div className="v12-rows">
              {es.map((e) => {
                const can = compareable(e);
                const id = refId(e.ref);
                return (
                  <LibraryRow key={e.ref} e={e} fresh={fresh.has(e.ref)}
                    check={can ? { checked: picked.includes(id), onChange: (v) => toggle(id, v), label: `Compare: ${e.title}` } : null} />
                );
              })}
            </div>
          </section>
        ))}
      </Loading>
    </Page>
  );
}

export default Library;

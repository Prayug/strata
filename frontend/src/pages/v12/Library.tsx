/* The research library (route /library): every saved result, conversation, notebook and finished run, searchable as
   you type, grouped the way they were made (one Claude Code session, one conversation, or, for results that recorded
   nothing about where they came from, by time). Backtests can be ticked and compared (2 to 12). Up to 500 lines. */
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { refId, useEntries, useLibraryLive, type Entry, type EntryKind, type Group } from "./api";
import { int, plural, whenRange } from "./format";
import { Empty, EntryRow, Loading, Page, Problem } from "./ui";

const FILTERS: { kind: EntryKind | ""; label: string }[] = [
  { kind: "", label: "All" },
  { kind: "study", label: "Studies" },
  { kind: "backtest", label: "Backtests" },
  { kind: "conversation", label: "Conversations" },
];

const SOURCE_WORDS: Record<string, string> = {
  claude_code: "Claude Code, through the MCP server",
  website: "asked on this website",
  command_line: "run from the command line",
  older_notebook: "an older notebook of this website",
  older_run: "an older run of this website",
  not_recorded: "where these came from was not recorded",
};

/** How a group was made and where it came from: the server's note; for a group not made by time, also when. */
function noteWords(g: Group, first: Entry | undefined): string {
  if (g.note) return g.how === "time" ? g.note : `${g.note} ${whenRange(g.started, g.ended)}.`;
  const src = first?.source_label || SOURCE_WORDS[g.source] || "";
  return [whenRange(g.started, g.ended), src].filter(Boolean).join(" · ");
}

/** "37 results" (or "3 of 37 shown" when a search or a filter shows part of the group). */
function countWords(g: Group, es: Entry[]): string {
  const results = es.every((e) => e.kind === "study" || e.kind === "backtest");
  if (es.length < g.count) return `${int(es.length)} of ${int(g.count)} shown`;
  return results ? plural(g.count, "result") : plural(g.count, "entry", "entries");
}

const NO_CONVERSATION = "No conversation with Claude Code has been saved yet: a question asked on the first page appears here.";

const compareable = (e: Entry) => e.kind === "backtest" && e.status === "confirmed" && e.ref.startsWith("result:");

export function Library() {
  const nav = useNavigate();
  const [q, setQ] = useState("");
  const [qd, setQd] = useState("");
  const [kind, setKind] = useState<EntryKind | "">("");
  const [picked, setPicked] = useState<string[]>([]);
  useEffect(() => {
    const h = setTimeout(() => setQd(q), 180);
    return () => clearTimeout(h);
  }, [q]);
  const entries = useEntries({ q: qd, kind, limit: 500 });
  const fresh = useLibraryLive();
  const list = entries.data?.entries ?? [];

  const groups = useMemo(() => {
    const meta = new Map((entries.data?.groups ?? []).map((g) => [g.id, g]));
    const order: string[] = [];
    const by = new Map<string, Entry[]>();
    for (const e of list) {
      if (!by.has(e.group)) { by.set(e.group, []); order.push(e.group); }
      by.get(e.group)!.push(e);
    }
    return order.map((id) => ({ id, group: meta.get(id) ?? null, entries: by.get(id)! }));
  }, [entries.data]); // eslint-disable-line react-hooks/exhaustive-deps

  const toggle = (id: string, on: boolean) => setPicked((p) => (on ? (p.includes(id) ? p : [...p, id]) : p.filter((x) => x !== id)));
  const tooMany = picked.length > 12;

  return (
    <Page testid="library">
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
          {qd.trim() ? ` Matching “${qd.trim()}”.` : ""}
          {/* only backtests can be compared, so only their rows carry a tick box: say what it is for */}
          {list.some(compareable) ? " The tick box in front of a backtest selects it: tick two or more to compare them." : ""}
        </p>
      )}
      {entries.isError && <div className="mt-6"><Problem error={entries.error} what="Try again in a moment; if it stays, the server log says why." /></div>}

      <Loading loading={entries.isLoading || entries.isPlaceholderData} text="Reading the research library…">
        {entries.isSuccess && list.length === 0 && (
          <div className="mt-8"><Empty>{!qd.trim() && kind === "conversation" ? NO_CONVERSATION : qd.trim() || kind ? "Nothing matches. Try fewer words or another filter." : "Nothing has been researched yet. Ask a question on the first page."}</Empty></div>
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
                  <EntryRow key={e.ref} e={e} fresh={fresh.has(e.ref)}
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

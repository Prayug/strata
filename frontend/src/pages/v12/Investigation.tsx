/* An investigation (route /i/:gid): the results of one group of the library (CONTRACT C "Group"), in the order they were
   made. A short title (the time it was made, or the conversation's first question) with the number of results beside it,
   one quiet line saying how the group was made, and, when the group holds backtests that share a symbol and a period and
   differ in their rule, one link to compare them at one cost setting (the server chooses the set: library.comparison_offer).
   Then every entry under the question it answered (a question repeated by consecutive results is shown once): a result as
   a ResultCard, a conversation or an older notebook or run as one line.
   Two requests: the group (fast: the titles and questions show at once) and the cards of all its results together.
   It follows the library stream (useLibraryLive refreshes the group and its cards on each new or changed result), so
   research that an assistant is doing right now in a terminal appears here as each result is saved. */
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useParams } from "react-router-dom";
import { refId, useGroup, useGroupCards, useLibraryLive, type Entry } from "./api";
import { plural, whenRange } from "./format";
import ResultCard from "./ResultCard";
import { Empty, EntryRow, Loading, Page, Problem } from "./ui";

const isResult = (e: Entry) => e.ref.startsWith("result:") && (e.kind === "study" || e.kind === "backtest");

/** "37 results", "37 results, 1 other entry", "16 older runs", "1 notebook". */
function countWords(entries: Entry[], results: number): string {
  const others = entries.length - results;
  if (results) return plural(results, "result") + (others ? `, ${plural(others, "other entry", "other entries")}` : "");
  const kinds = new Set(entries.map((e) => e.kind));
  if (kinds.size === 1 && kinds.has("run")) return plural(others, "older run");
  if (kinds.size === 1 && kinds.has("notebook")) return plural(others, "notebook");
  if (kinds.size === 1 && kinds.has("conversation")) return plural(others, "conversation");
  return plural(others, "entry", "entries");
}

/** Mounts its children when they come within reach of the screen, and keeps them (charts are only drawn when needed). */
function WhenNear({ children, minHeight = 260 }: { children: ReactNode; minHeight?: number }) {
  const ref = useRef<HTMLDivElement>(null);
  const [near, setNear] = useState(typeof IntersectionObserver === "undefined");
  useEffect(() => {
    if (near || !ref.current) return;
    const io = new IntersectionObserver((es) => { if (es.some((e) => e.isIntersecting)) setNear(true); }, { rootMargin: "900px 0px" });
    io.observe(ref.current);
    return () => io.disconnect();
  }, [near]);
  return <div ref={ref} style={near ? undefined : { minHeight }}>{near ? children : null}</div>;
}

export default function Investigation() {
  const { gid } = useParams();
  const g = useGroup(gid);
  const c = useGroupCards(gid);
  const fresh = useLibraryLive();
  // the cards' answer carries the group too, and may be the newer of the two after a refresh
  const group = c.data?.group ?? g.data?.group;
  const entries = (c.data ?? g.data)?.entries ?? [];
  const results = entries.filter(isResult);
  const offer = c.data?.offer ?? null;
  const cards = c.data?.cards;

  return (
    <Page testid="investigation">
      {g.isError && !c.data && (
        <Problem error={g.error}
          what={<>Open the <Link className="v12-action" to="/library">library</Link> and choose the investigation again.</>} />
      )}
      <Loading loading={g.isLoading && !c.data} text="Reading the investigation…">
        {group && (
          <>
            <div className="v12-prose">
              <h1 className="v12-title" data-testid="investigation-label">
                {group.title || group.label}
                <span className="v12-inv-count"> {countWords(entries, results.length)}</span>
              </h1>
              <p className="v12-inv-meta" data-testid="investigation-meta">
                {group.note || ""}
                {group.how !== "time" && group.started ? ` ${whenRange(group.started, group.ended)}.` : ""}
              </p>
              {offer && (
                <p className="v12-inv-compare" data-testid="investigation-compare">
                  <Link className="v12-action" to={`/compare?ids=${offer.ids.join(",")}`}>Compare {offer.what}</Link>
                  {offer.note && <span className="mute"> {offer.note}</span>}
                </p>
              )}
            </div>

            {c.isError && (
              <div className="mt-6">
                <Problem error={c.error} what="The answers could not be read; each result still opens on its own." />
              </div>
            )}
            {entries.length === 0 && <Empty>This investigation holds nothing yet. Results appear here as they are saved.</Empty>}
            <div className="v12-inv-list">
              {entries.map((e, i) => {
                const q = (e.title || "").trim();
                const prevQ = i > 0 ? (entries[i - 1].title || "").trim() : null;
                const showQ = isResult(e) && q !== prevQ;
                const isFresh = fresh.has(e.ref);
                const id = refId(e.ref);
                return (
                  <div key={e.ref} className={isFresh ? "v12-inv-item is-new" : "v12-inv-item"} data-testid="investigation-entry">
                    {showQ && (
                      <h2 className="v12-inv-q" data-testid="investigation-question">
                        {q || "(no question recorded)"}{isFresh && <span className="fresh">new</span>}
                      </h2>
                    )}
                    {!isResult(e)
                      ? <div className="v12-rows"><EntryRow e={e} fresh={isFresh} /></div>
                      : cards
                        ? <WhenNear><ResultCard id={id} card={cards[id] ?? null} /></WhenNear>
                        : c.isError
                          ? <p className="v12-card-line">
                              <Link className="v12-action v12-card-open" to={`/r/${id}`} data-testid="card-open">Open</Link>
                            </p>
                          : <p className="v12-empty" aria-busy="true">Reading the answer…</p>}
                  </div>
                );
              })}
            </div>
          </>
        )}
      </Loading>
    </Page>
  );
}

export { Investigation };

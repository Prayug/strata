/* Several backtests side by side (route /compare?ids=a,b,c; 2 to 12; GET /api/lib/compare through useCompare).

   The owner's usual case is a handful of strategies, each perhaps under several cost settings. The page reads top down:
   a title sentence; when one strategy traded on far fewer sessions than the others and so limits the sessions all of
   them share, one line that says so with a button to leave it out; the strategies as toggles (a colour key, its name, what it
   does in a few words and, when the server says, where it comes from: original or run again, engine, day). The colours go to
   the switched-on strategies in the order of the ids, and the ones switched off are kept in the address (?off=). Switching a strategy off asks the server again for
   the ones left (each set once; answers are cached), so the common sessions, the table, the pairs and every chart are
   worked out again for them. One switch between "only the sessions all of them traded" and "each strategy's own full
   history" that every figure below follows; then the cumulative profit, a plain table, the effect of costs, the paired
   comparisons, the sessions that made the difference, what single trades made, month by month, and the comparison's own
   cautions. Every figure is the server's (CompareView); this page only chooses which to show. Fewer than two usable
   results, or a withheld one among them: one sentence and a link to the library. */
import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useCompare, useResult, useTrades, type CostQuery, type Scope } from "./api";
import { MonthGrid } from "./charts/MonthGrid";
import { TimeSeries } from "./charts/TimeSeries";
import type { CandleMark } from "./charts/Candles";
import { Costs } from "./compare/Costs";
import { Name, Pairs, type Strat } from "./compare/Pairs";
import { SharedHistogram } from "./compare/SharedHistogram";
import { colourSlots, nyUnix, orient, originWords, readOff, sameOnText, shortNames, type CmpView } from "./compare/util";
import { date as fmtDate, dateRange, int, month as fmtMonth, money, moneySigned, moneyTrade, pct } from "./format";
import SessionSheet from "./SessionSheet";
import { seriesColor } from "./theme";
import { Empty, Loading, Page, Problem, Prose, Section, Table, TableToggle, type Column } from "./ui";
import "./compare.css";

/** The server's subtitle of a compared result ("" when it has none). */
const subOf = (it: { subtitle?: string } | undefined) => (it?.subtitle ?? "").trim();

type ScopeKey = "common" | "full";
const MIN_COMMON = 20;

export default function Compare() {
  const [sp, setSp] = useSearchParams();
  const key = sp.get("ids") || "";
  const ids = useMemo(() => key.split(",").map((s) => s.trim()).filter(Boolean), [key]);
  const [costs, setCosts] = useState<CostQuery | null>(null);
  // the strategies switched off are kept in the address (?off=a,b), so a link or a reload shows the same comparison
  const offKey = sp.get("off");
  const off = useMemo(() => readOff(ids, offKey), [ids, offKey]);
  const activeIds = useMemo(() => ids.filter((i) => !off.has(i)), [ids, off]);
  // every strategy named, at the costs it was run at: its name, its plan in words and what limits the common sessions
  const base = useCompare(ids, null);
  // the strategies switched on, at the chosen costs (the same query as `base` when nothing is changed)
  const c = useCompare(activeIds, costs);
  const bv = base.data as CmpView | undefined;
  const v = (activeIds.length >= 2 ? c.data : undefined) as CmpView | undefined;
  const toggle = (id: string) => setSp((prev) => {
    const p = new URLSearchParams(prev);
    const n = readOff(ids, p.get("off"));
    if (n.has(id)) n.delete(id); else n.add(id);
    const list = ids.filter((i) => n.has(i));
    if (list.length) p.set("off", list.join(",")); else p.delete("off");
    return p;
  }, { replace: true });

  const back = <Link to="/library" className="v12-action">Open the library</Link>;
  if (ids.length < 2 || ids.length > 12) {
    return (
      <Page testid="compare">
        <h1 className="v12-title">Comparison</h1>
        <div className="mt-6"><Empty>{ids.length < 2 ? "A comparison needs at least two backtests; tick two to twelve in the library." : `${int(ids.length)} backtests were named; at most twelve can be compared at once.`} {back}</Empty></div>
      </Page>
    );
  }
  const err = base.isError ? base.error : c.isError && activeIds.length >= 2 ? c.error : null;
  return (
    <Page testid="compare">
      {err && (!bv || !v) && (
        <>
          <h1 className="v12-title">Comparison</h1>
          <div className="mt-6">
            <Problem error={err} what={<>{costs ? <><button className="v12-action" onClick={() => setCosts(null)}>Show them at the costs they were run at</button> or </> : null}{back}</>} />
          </div>
        </>
      )}
      {!bv && !err && <Loading loading text="Setting the backtests side by side…" />}
      {bv && (
        <CompareBody bv={bv} v={v} busy={c.isFetching && (c.isPlaceholderData || !c.data)} ids={ids} off={off} toggle={toggle}
          costs={costs} setCosts={setCosts} />
      )}
    </Page>
  );
}

function CompareBody({ bv, v, busy, ids, off, toggle, costs, setCosts }: {
  bv: CmpView; v: CmpView | undefined; busy: boolean; ids: string[]; off: Set<string>; toggle: (id: string) => void;
  costs: CostQuery | null; setCosts: (c: CostQuery | null) => void;
}) {
  // a name fixed to each result (from the answer for all of them); the colours go to the switched-on results in the order of
  // the ids, so that whichever eight are on are drawn (a colour fixed to the place in the ids left 9-12 undrawn even when
  // only four were on); a switched-off result has no colour
  const all: Strat[] = useMemo(() => {
    const fallback = shortNames(bv.items.map((i) => i.label || i.id));
    const slots = colourSlots(ids, off);
    return bv.items.map((it, k) => ({ id: it.id, name: it.name || fallback[k], color: seriesColor(slots.get(it.id) ?? -1), what: it.what }));
  }, [bv.items, ids, off]);
  const byId = useMemo(() => new Map(all.map((s) => [s.id, s])), [all]);
  const names = useMemo(() => Object.fromEntries(all.map((s) => [s.id, s.name])), [all]);
  // the strategies of the answer on screen (while a new set loads, the previous one stays, dimmed)
  const strats: Strat[] = useMemo(() => (v?.items ?? []).map((i) => byId.get(i.id)).filter((s): s is Strat => !!s), [v, byId]);
  const drawn = strats.filter((s) => s.color);

  const [scopeKey, setScopeKey] = useState<ScopeKey | null>(null);
  const scope: ScopeKey = v ? scopeKey ?? (v.scopes.common.sessions >= MIN_COMMON ? "common" : "full") : "common";
  const sc: Scope | undefined = v?.scopes[scope];
  const fig = (id: string) => sc?.items[id];

  const [pick, setPick] = useState<[string, string] | null>(null);
  const word = bv.sets?.strategies?.length === 0 && bv.sets?.costs?.length > 0 ? "backtests" : "strategies";
  // the switched-on results past the last colour (a switched-off one is not drawn because it is off, not for want of a colour)
  const beyond = all.filter((s) => !off.has(s.id) && !s.color).length;
  const origin = useMemo(() => Object.fromEntries(bv.items.map((it) => [it.id, originWords(it, bv.items, names, fmtDate)])), [bv.items, names]);
  const uncommon = (v?.uncommon ?? []).filter((u) => u && u.sessions > 0);
  const over = scope === "common" ? "over the sessions all of them traded" : "over each strategy's own sessions";

  // the strategy that limits the common sessions: of the ones switched on, else the one left out of all of them
  const lim = v?.common_limit ?? null;
  const baseLim = bv.common_limit ?? null;
  const limitLine = lim && byId.get(lim.id) ? (
    <p className="cmp-limit" data-testid="common-limit">
      {lim.text} <button className="v12-action" onClick={() => toggle(lim.id)} data-testid="leave-out">Leave {names[lim.id]} out</button>
    </p>
  ) : baseLim && off.has(baseLim.id) ? (
    <p className="cmp-limit" data-testid="common-limit">
      {names[baseLim.id]} is left out. With it, all {int(all.length)} shared only {int(baseLim.common)}{" "}
      session{baseLim.common === 1 ? "" : "s"}.{" "}
      <button className="v12-action" onClick={() => toggle(baseLim.id)} data-testid="put-back">Put {names[baseLim.id]} back</button>
    </p>
  ) : null;

  return (
    <>
      {/* 1. the title sentence, what limits the common sessions, and the strategies as toggles */}
      <h1 className="v12-title" data-testid="compare-title">
        {v && sc
          ? <>
              {int(strats.length)} {word} over {int(sc.sessions)} {scope === "common" ? "common sessions" : "sessions in all"}
              {sc.sessions ? `, ${dateRange(sc.first, sc.last)}` : ""}
            </>
          : <>{int(all.length - off.size)} of {int(all.length)} {word} switched on</>}
      </h1>
      {/* C-4: what the sessions only one of them traded made, in the server's words, directly under the headline */}
      {v && (v.uncommon_words || uncommon.length > 0) && (
        <div className="cmp-uncommon" data-testid="cmp-uncommon">
          {v.uncommon_words && <p className="cmp-uncommon-words" data-testid="cmp-uncommon-words">{v.uncommon_words}</p>}
          {uncommon.length > 0 && (
            <ul data-testid="cmp-uncommon-list">
              {uncommon.map((u) => (
                <li key={u.id}>
                  {byId.get(u.id) ? <Name s={byId.get(u.id)!} /> : <span>{u.label}</span>}
                  {/* with more than two compared, the server's sessions are those not all the others traded, not ones only it traded */}
                  <span className="mute"> on {int(u.sessions)} session{u.sessions === 1 ? "" : "s"} {(v.items?.length ?? 0) > 2 ? "not all the others traded" : "only it traded"}: </span>
                  <span className="tab">{moneySigned(u.net, true)}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
      {limitLine}
      <div className="cmp-strats mt-6" role="group" aria-label="Strategies compared" data-testid="strategy-toggles">
        {all.map((s) => {
          const on = !off.has(s.id);
          return (
            <button key={s.id} className={on ? "on" : "off"} aria-pressed={on} onClick={() => toggle(s.id)}
              title={`${bv.items.find((i) => i.id === s.id)?.label ?? s.name}${subOf(bv.items.find((i) => i.id === s.id)) ? `\n${subOf(bv.items.find((i) => i.id === s.id))}` : ""}\n${on ? "Click to leave it out" : "Click to put it back"}`}
              data-testid="strategy-toggle">
              <span className="k">
                {s.color
                  ? <span className="v12-key sq"
                      style={{ background: on ? s.color : "transparent", boxShadow: on ? undefined : `inset 0 0 0 1px ${s.color}` }} />
                  : <span className="v12-key sq cmp-nokey" />}
                <span className="n">{s.name}</span>
              </span>
              {s.what && <span className="w">{s.what}</span>}
              {origin[s.id] && <span className="w cmp-origin" data-testid="strategy-origin">{origin[s.id]}</span>}
            </button>
          );
        })}
        {/* the library ticks these again (?pick=) and its Compare button comes back here with the new set */}
        <Link to={`/library?pick=${encodeURIComponent(ids.join(","))}`} className="v12-action cmp-addremove" data-testid="add-or-remove">Add or remove</Link>
      </div>
      <p className="v12-chart-note">
        Click a strategy to leave it out or put it back; everything below is worked out again for the ones switched on.
      </p>
      {beyond > 0 && <p className="v12-chart-note" data-testid="cmp-beyond">Only eight lines can be told apart: the last {int(beyond)} switched on appear in the tables, not in the charts. Switch some off to draw them.</p>}

      {ids.length - off.size < 2 ? (
        <div className="mt-8"><Empty>Switch on at least two strategies to compare them.</Empty></div>
      ) : !v || !sc ? (
        <div className="mt-8"><Loading loading text="Setting the strategies switched on side by side…" /></div>
      ) : (
        <Loading loading={busy}>
          {/* 2. one switch for the whole page */}
          <div className="mt-8" data-testid="scope-switch">
            <div className="v12-toggles" role="group" aria-label="Which sessions">
              <button aria-pressed={scope === "common"} disabled={v.scopes.common.sessions === 0} onClick={() => setScopeKey("common")} data-testid="scope-common">Only the sessions all of them traded</button>
              <button aria-pressed={scope === "full"} onClick={() => setScopeKey("full")} data-testid="scope-full">Each strategy's own full history</button>
            </div>
            <p className="v12-lede cmp-what">
              {sc.what}
              {scopeKey === null && scope === "full" && ` Only ${int(v.scopes.common.sessions)} session${v.scopes.common.sessions === 1 ? " is" : "s are"} shared by all of them, too few to start with.`}
            </p>
          </div>

          {/* 3. cumulative profit */}
          <Section q="Which made or lost the most?" lede={`Profit after costs added up session by session, ${over}.`} testid="cmp-equity">
            {drawn.length ? (
              <TimeSeries kind="money" zeroLine includeZero toScale testid="equity-chart"
                series={drawn.map((s) => ({ id: s.id, name: s.name, color: s.color!, points: fig(s.id)?.equity ?? [] }))} />
            ) : <Empty>None of the strategies switched on can be drawn.</Empty>}
            {/* five strategies and four lines: say which lie on one another, and why */}
            {/* a group with a member not drawn (switched off, or past the last colour) is said for the members that are */}
            {scope === "common" && (v.same_on_common ?? []).map((s) => [s, sameOnText(s, (i) => drawn.some((d) => d.id === i))] as const)
              .filter(([, text]) => !!text).map(([s, text]) => (
                <p key={s.ids.join(",")} className="v12-chart-note" data-testid="cmp-same">{text}</p>
              ))}
          </Section>

          {/* 4. side by side */}
          <Section q="Side by side" lede={`One row a strategy, ${over}. Click a heading to sort by it.`} testid="cmp-table">
            <SideBySide strats={strats} fig={fig} />
          </Section>

          {/* 5. costs */}
          <Section q="Do the costs decide it?" lede="Choose other costs to see every figure on this page again at them, recalculated from the recorded prices." testid="cmp-costs">
            <Costs v={v} scope={scope} strats={drawn} names={names} costs={costs} setCosts={setCosts} />
          </Section>

          {/* 6. pairs */}
          <Section q="Is one really better than another?" testid="cmp-pairs"
            lede="A strategy whose own average trade is clearly above zero has not, by that alone, been shown to beat another strategy. That takes a comparison of the two on the same sessions, which is what follows.">
            <p className="v12-chart-note" style={{ marginTop: 0, marginBottom: 16 }} data-testid="pairs-scope">
              {scope === "common"
                ? "Unlike the figures above, each pair is compared on every session both of its two strategies traded "
                  + "(the number is in its sentence), not only on the sessions all of them traded."
                : "These are not full histories: each pair is compared only on the sessions both of its two strategies traded "
                  + "(the number is in its sentence), the like-for-like way to set two strategies side by side."}
            </p>
            <Pairs pairs={v.pairs} strats={strats} picked={pick} onPick={(x, y, go) => { setPick([x, y]); if (go) requestAnimationFrame(() => document.getElementById("cmp-sessions")?.scrollIntoView({ behavior: "smooth", block: "start" })); }} />
          </Section>

          {/* 7. sessions */}
          <SessionsThatMattered v={v} strats={strats} pick={pick} setPick={setPick} uncommonShown={!!v.uncommon_words || uncommon.length > 0} />

          {/* 8. single trades, then month by month */}
          <Section q="What did single trades make?" lede={`How many trades made or lost each amount, one chart a strategy on the same range of amounts (each with its own count scale), ${over}.`} testid="cmp-hist">
            <Histograms strats={drawn} fig={fig} />
          </Section>
          <Section q="Month by month" lede={`Profit after costs of each month, ${over}.`} testid="cmp-months">
            <Months strats={strats.length > 4 ? strats : drawn} fig={fig} grid={strats.length <= 4} />
          </Section>

          {/* 9. notes */}
          <Section q="What to keep in mind" ruled testid="cmp-notes">
            <Prose>
              {v.notes.length ? <ul className="cmp-notes">{v.notes.map((n, i) => <li key={i}>{n}</li>)}</ul> : <p className="v12-empty">The comparison recorded no cautions.</p>}
            </Prose>
          </Section>
        </Loading>
      )}

      {/* 10. links */}
      <Section q="Each result on its own" ruled testid="cmp-links">
        <ul className="cmp-links">
          {bv.items.map((it) => (
            <li key={it.id}><Name s={byId.get(it.id)!} /> <Link to={`/r/${it.id}`} className="v12-action">{it.label}</Link>
              {/* what tells this result from its closest sibling, in the server's words (two strategies can share a label) */}
              {subOf(it) && <span className="v12r-subtitle" style={{ display: "block" }} data-testid="compare-subtitle">{subOf(it)}</span>}
              {origin[it.id] && <span className="v12r-subtitle cmp-origin" style={{ display: "block" }} data-testid="compare-origin">{origin[it.id]}</span>}</li>
          ))}
        </ul>
      </Section>
    </>
  );
}

/* ------------------------------------------------------------------------------------------------ 4. the table */
type SortKey = "trades" | "before_costs" | "costs" | "net" | "win_rate_percent" | "average" | "best" | "worst" | "max_drawdown_dollars";
const COLS: { key: SortKey; label: string; title?: string; fmt: (x: number | null | undefined) => string }[] = [
  { key: "trades", label: "Trades", fmt: int },
  { key: "before_costs", label: "Before costs", title: "Profit before costs", fmt: money },
  { key: "costs", label: "Costs", fmt: money },
  { key: "net", label: "After costs", title: "Profit after costs", fmt: money },
  { key: "win_rate_percent", label: "Profitable", title: "Share of trades that made money", fmt: (x) => pct(x) },
  { key: "average", label: "Average trade", fmt: moneyTrade },
  { key: "best", label: "Best trade", fmt: moneyTrade },
  { key: "worst", label: "Worst trade", fmt: moneyTrade },
  { key: "max_drawdown_dollars", label: "Largest fall", title: "Largest fall from a peak (max drawdown)", fmt: money },
];

function SideBySide({ strats, fig }: { strats: Strat[]; fig: (id: string) => Scope["items"][string] | undefined }) {
  const [sort, setSort] = useState<{ key: SortKey; desc: boolean } | null>(null);
  const rows = useMemo(() => {
    const r = strats.map((s, i) => ({ s, i, f: fig(s.id) }));
    if (!sort) return r;
    const val = (x: (typeof r)[number]) => (x.f?.[sort.key] ?? null) as number | null;
    return [...r].sort((a, b) => {
      const va = val(a), vb = val(b);
      if (va === null || vb === null) return va === null ? (vb === null ? a.i - b.i : 1) : -1;
      return sort.desc ? vb - va : va - vb;
    });
  }, [strats, fig, sort]);
  const head = (key: SortKey, label: string, title?: string) => (
    <button className="cmp-sort" onClick={() => setSort((s) => (s?.key === key ? { key, desc: !s.desc } : { key, desc: true }))} title={title}
      aria-label={`Sort by ${title ?? label}`} aria-sort={sort?.key === key ? (sort.desc ? "descending" : "ascending") : undefined}>
      {label}{sort?.key === key ? (sort.desc ? " ↓" : " ↑") : ""}
    </button>
  );
  const columns: Column<(typeof rows)[number]>[] = [
    {
      key: "s", label: "Strategy",
      render: (r) => <span className="cmp-who"><Name s={r.s} />{r.s.what && <span className="w">{r.s.what}</span>}</span>,
    },
    ...COLS.map((c) => ({
      key: c.key, label: head(c.key, c.label, c.title), right: true,
      render: (r: (typeof rows)[number]) => c.fmt(r.f?.[c.key] as number | null | undefined),
    })),
  ];
  return (
    <div className="cmp-sbs"><Table columns={columns} rows={rows} rowKey={(r) => r.s.id} maxHeight={null} testid="side-by-side" /></div>
  );
}

/* ------------------------------------------------------------------------------------------------ 7. the sessions */
function SessionsThatMattered({ v, strats, pick, setPick, uncommonShown }: {
  v: CmpView; strats: Strat[]; pick: [string, string] | null; setPick: (p: [string, string]) => void; uncommonShown: boolean;
}) {
  const ok = (id: string | undefined) => !!id && strats.some((s) => s.id === id);
  const x = pick && ok(pick[0]) ? pick[0] : strats[0]?.id;
  const y = pick && ok(pick[1]) && pick[1] !== x ? pick[1] : strats.find((s) => s.id !== x)?.id;
  const sx = strats.find((s) => s.id === x), sy = strats.find((s) => s.id === y);
  const o = x && y && x !== y ? orient(v.pairs, x, y) : null;
  const [open, setOpen] = useState<string | null>(null);
  useEffect(() => { setOpen(null); }, [x, y]);
  if (strats.length < 2 || !sx || !sy) return null;
  const choose = (which: 0 | 1, id: string) => {
    const nx = which === 0 ? id : x!, ny = which === 1 ? id : y!;
    if (nx === ny) setPick(which === 0 ? [nx, x!] : [y!, ny]);    // the same one on both sides: swap them
    else setPick([nx, ny]);
  };
  return (
    <Section q="Which sessions made the difference?" id="cmp-sessions" testid="cmp-sessions"
      lede="The ten sessions on which the two chosen strategies differed most. Click a session to see its minute candles.">
      <div className="cmp-pick">
        <select value={x} onChange={(e) => choose(0, e.target.value)} aria-label="First strategy" data-testid="pick-x">
          {strats.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
        </select>
        <span className="mute">against</span>
        <select value={y} onChange={(e) => choose(1, e.target.value)} aria-label="Second strategy" data-testid="pick-y">
          {strats.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
        </select>
      </div>
      {!o ? <Empty>These two have no comparison.</Empty> : !o.top.length ? <Empty>These two have no session in common.</Empty>
        : !o.xBetter && !o.yBetter ? (
          // the same on every shared session is not the same result: when their full histories' totals (the server's) differ,
          // the difference lies on sessions only one of them traded, and "no session made a difference" would hide it
          <Empty>{sameShared(v, sx, sy, uncommonShown)}</Empty>
        ) : (
        <div className="v12-tbox mt-4" data-testid="top-sessions">
          <table className="v12-table cmp-clickable">
            <thead>
              <tr>
                <th>Session</th>
                <th className="r"><Name s={sx} /></th>
                <th className="r"><Name s={sy} /></th>
                <th className="r">Difference</th>
              </tr>
            </thead>
            <tbody>
              {o.top.map((t) => (
                <tr key={t.date} tabIndex={0} role="button" aria-label={`Open ${fmtDate(t.date)}`} onClick={() => setOpen(t.date)}
                  onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setOpen(t.date); } }}>
                  <td>{fmtDate(t.date)}</td>
                  <td className="r">{moneySigned(t.x, true)}</td>
                  <td className="r">{moneySigned(t.y, true)}</td>
                  <td className="r">{moneySigned(t.difference, true)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {o && o.top.length > 0 && (o.xBetter > 0 || o.yBetter > 0) &&
        <p className="v12-chart-note">The difference is {sx.name} minus {sy.name}, over the sessions both traded.</p>}
      {open && <SessionFor date={open} x={sx} y={sy} onClose={() => setOpen(null)} />}
    </Section>
  );
}

/** The sentence for two results that made the same on every session both traded: whether that is all there is to it
    depends on their full histories, whose totals the server gave (v.scopes.full); this page only says which applies. */
function sameShared(v: CmpView, x: Strat, y: Strat, uncommonShown: boolean): string {
  const fx = v.scopes.full.items[x.id]?.net, fy = v.scopes.full.items[y.id]?.net;
  if (typeof fx !== "number" || typeof fy !== "number" || fx === fy) {
    return "These two made exactly the same on every session they both traded: no session made a difference.";
  }
  return `These two made exactly the same on every session they both traded, but not over each one's full history: ${x.name} made `
    + `${moneySigned(fx, true)} and ${y.name} ${moneySigned(fy, true)} after costs. The difference lies on sessions only one of them `
    + `traded${uncommonShown ? " (said under the title)" : ""}; switch to "Each strategy's own full history" to see them.`;
}

/** The session sheet for one date, with the entries and exits of the two strategies on it as marks. */
function SessionFor({ date, x, y, onClose }: { date: string; x: Strat; y: Strat; onClose: () => void }) {
  const r = useResult(x.id);
  const tx = useTrades(x.id), ty = useTrades(y.id);
  const { marks, words } = useMemo(() => {
    // One mark a moment: two strategies in (or out) at the same minute share one mark. The marks themselves say only "in" or
    // "out" and the time, and a mark close to an earlier one of its kind carries no text at all: long names drawn at the
    // marks ran over each other and off the chart's edge. Who did what is said in one line above the chart instead.
    const at = new Map<string, { t: number; kind: "entry" | "exit"; who: string[]; hhmm: string }>();
    const add = (t: number | null, kind: "entry" | "exit", who: string, hhmm: string) => {
      if (t === null) return;
      const k = `${kind}-${t}`;
      const m = at.get(k);
      if (m) { if (!m.who.includes(who)) m.who.push(who); } else at.set(k, { t, kind, who: [who], hhmm });
    };
    for (const [s, q] of [[x, tx], [y, ty]] as const) {
      for (const t of q.data?.rows ?? []) {
        if (t.date !== date) continue;
        add(nyUnix(t.date, t.entry_time), "entry", s.name, t.entry_time);
        if (t.exit_time > t.entry_time) add(nyUnix(t.date, t.exit_time), "exit", s.name, t.exit_time);
      }
    }
    const list = [...at.values()].sort((a, b) => a.t - b.t);
    const labelled: Partial<Record<"entry" | "exit", number>> = {};
    const marks = list.map((m): CandleMark => {
      const last = labelled[m.kind];
      const near = last !== undefined && m.t - last < MARK_APART;
      if (!near) labelled[m.kind] = m.t;
      return { t: m.t, kind: m.kind, label: near ? "" : `${m.kind === "entry" ? "in" : "out"} ${m.hhmm}` };
    });
    const said = (kind: "entry" | "exit") => list.filter((m) => m.kind === kind).map((m) => `${m.who.length > 1 ? "both" : m.who[0]} at ${m.hhmm}`);
    const ins = said("entry"), outs = said("exit");
    const words = [ins.length ? `Got in: ${ins.join(", ")}.` : "", outs.length ? `Got out: ${outs.join(", ")}.` : ""].filter(Boolean).join(" ");
    return { marks, words };
  }, [date, x, y, tx.data, ty.data]);
  const symbol = r.data?.symbol;
  if (r.isError || (r.data && !symbol)) return <SessionProblem onClose={onClose} />;
  if (!symbol) return null;
  return <SessionSheet symbol={symbol} date={date} marks={marks} note={words || undefined} onClose={onClose} />;
}

/** Two marks of one kind closer than this (seconds) would have their texts drawn over each other: only the first is labelled. */
const MARK_APART = 90 * 60;

function SessionProblem({ onClose }: { onClose: () => void }) {
  useEffect(() => { const t = setTimeout(onClose, 4000); return () => clearTimeout(t); }, [onClose]);
  return <p className="v12-problem">The instrument of this backtest could not be read, so the session cannot be drawn.</p>;
}

/* ------------------------------------------------------------------------------------------------ 8. trades and months */
function Histograms({ strats, fig }: { strats: Strat[]; fig: (id: string) => Scope["items"][string] | undefined }) {
  const hs = strats.map((s) => ({ s, h: fig(s.id)?.histogram })).filter((x) => x.h && x.h.counts?.length && x.h.edges?.length === x.h.counts.length + 1);
  if (!hs.length) return <Empty>There are no trades to count.</Empty>;
  const xMin = Math.min(...hs.map((x) => x.h!.edges[0]));
  const xMax = Math.max(...hs.map((x) => x.h!.edges[x.h!.edges.length - 1]));
  const rows = hs.flatMap(({ s, h }) => h!.counts.map((c, i) => ({ k: `${s.id}-${i}`, s, lo: h!.edges[i], hi: h!.edges[i + 1], c })));
  return (
    <TableToggle
      chart={
        <div className="cmp-multiples" data-testid="histograms">
          {hs.map(({ s, h }) => (
            <div key={s.id}>
              <div className="cmp-mtitle"><Name s={s} /><span className="mute tab"> · {int(fig(s.id)?.trades)} trades</span></div>
              <SharedHistogram edges={h!.edges} counts={h!.counts} xMin={xMin} xMax={xMax} />
            </div>
          ))}
        </div>
      }
      table={
        <Table rows={rows} rowKey={(r) => r.k} columns={[
          { key: "s", label: "Strategy", render: (r) => <Name s={r.s} /> },
          { key: "lo", label: "From", right: true, render: (r) => money(r.lo) },
          { key: "hi", label: "To", right: true, render: (r) => money(r.hi) },
          { key: "c", label: "Trades", right: true, render: (r) => int(r.c) },
        ]} />
      }
    />
  );
}

function Months({ strats, fig, grid }: { strats: Strat[]; fig: (id: string) => Scope["items"][string] | undefined; grid: boolean }) {
  if (!strats.length) return <Empty>There are no months to show.</Empty>;
  if (grid) {
    return (
      <div className="cmp-months">
        {strats.map((s) => (
          <div key={s.id}>
            <div className="cmp-mtitle"><Name s={s} /></div>
            <MonthGrid months={fig(s.id)?.monthly ?? []} />
          </div>
        ))}
      </div>
    );
  }
  const months = [...new Set(strats.flatMap((s) => (fig(s.id)?.monthly ?? []).map((m) => m.month)))].sort();
  const by = new Map(strats.map((s) => [s.id, new Map((fig(s.id)?.monthly ?? []).map((m) => [m.month, m.pnl]))]));
  const columns: Column<{ m: string }>[] = [
    { key: "m", label: "Month", render: (r) => fmtMonth(r.m) },
    ...strats.map((s) => ({
      key: s.id, label: <Name s={s} />, right: true,
      render: (r: { m: string }) => { const x = by.get(s.id)!.get(r.m); return x === undefined ? <span className="mute">no trades</span> : moneySigned(x); },
    })),
  ];
  return <Table columns={columns} rows={months.map((m) => ({ m }))} rowKey={(r) => r.m} maxHeight={480} testid="month-table" />;
}


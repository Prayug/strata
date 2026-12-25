/* Two to twelve backtests side by side (/compare?ids=a,b,c). The conclusion first; then one table, the money lines beside what
   other costs would have left; then any two of them day by day, with both trades of the open day on one chart. What is switched
   off, left out, compared or open lives in the address, so a link, a reload and Back show the same page. */
import { useMemo, useRef, useState, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "@/lib/api";
import type { ResultView } from "@/pages/v12/api";
import { MonthGrid } from "@/pages/v12/charts/MonthGrid";
import { TimeSeries } from "@/pages/v12/charts/TimeSeries";
import { SharedHistogram } from "../charts/SharedHistogram";
import { date as fmtDate, dateRange, int, listed, moneySigned, moneyWhole, pct, plural } from "@/pages/v12/format";
import { seriesColor } from "@/pages/v12/theme";
import { Fold } from "../Fold";
import { patch } from "../choice";
import { typedQuestion } from "../plan/edit";
import type { WhatIfView } from "../result/WhatIf";
import { useRun } from "../run";
import { Said } from "../Said";
import { levelOf, staleBecause } from "../stale";
import { costWords } from "../result/words";
import { colourOf, isStudies, running, shareDays, testedOn, useSideBySide, type Item, type SideBySide } from "./api";
import { PairDesk } from "./PairDesk";
import { Picker } from "./Picker";
import { Studies } from "./Studies";
import "../result/result.css";
import "./compare.css";

const list = (raw: string | null) => (raw ?? "").split(",").map((s) => s.trim()).filter(Boolean);
/** Whole dollars, with the sign: "-$9,818". */
export const signed = (x: number | null | undefined) => moneyWhole(x, true);
/** Cents where they matter, whole dollars from $1,000 up. */
export const short = (x: number | null | undefined) => (typeof x === "number" && Math.abs(x) < 1000 ? moneySigned(x, true) : signed(x));
export const tone = (x: number | null | undefined) => (typeof x !== "number" || Math.abs(x) < 0.005 ? undefined : x > 0 ? "up" : "down");
const SLIP = [0, 1, 3, 5, 10];

export interface Strat { id: string; letter: string; name: string; colour: string | null; on: boolean; title: string }

/** The colour and letter that stand for a strategy everywhere on the page. */
export function Tag({ s, name }: { s: Strat; name?: boolean }) {
  return <span className="tag"><i style={{ background: s.colour ?? "transparent", boxShadow: s.colour ? undefined : "inset 0 0 0 1px var(--mute)" }} aria-hidden /><b>{s.letter}</b>{name && <span>{s.name}</span>}</span>;
}

export default function ComparePage() {
  const [params, setParams] = useSearchParams();
  const set = (c: Record<string, string | null | undefined>) => setParams(patch(params, c), { replace: true });
  const ids = useMemo(() => [...new Set(list(params.get("ids")))], [params]);
  const off = useMemo(() => list(params.get("off")).filter((i) => ids.includes(i)), [params, ids]);
  const without = useMemo(() => list(params.get("without")), [params]);
  const raw = params.get("slippage"), slippage = raw !== null && SLIP.includes(Number(raw)) ? Number(raw) : null;
  const q = useSideBySide(ids, { off, without, slippage });
  const choosing = params.get("do") === "choose" || ids.length < 2 || ids.length > 12;
  const studies = isStudies(q.data) ? q.data : null, v = isStudies(q.data) ? undefined : q.data;
  // while other settings are being worked out, the figures on the page are still those of the settings before, and are described by them
  const last = useRef(slippage), waiting = q.isPlaceholderData;
  if (!waiting) last.current = slippage;
  const at = last.current;
  const strats = useMemo<Strat[]>(() => {
    const slots = colourOf(ids, off);
    return (v?.all ?? []).map((s) => ({ ...s, on: !off.includes(s.id), colour: seriesColor(slots.get(s.id) ?? -1) }));
  }, [v?.all, ids, off]);
  const choose = (
    <section className="acts-open" data-testid="panel-choose" aria-label="Which backtests">
      <Picker own={ids} here={v?.all} start={ids} futures={v?.all.length ? v.all[0].asset_class === "future" : undefined} go={(next) => setParams(patch(params, { ids: next.join(","), off: null, x: null, y: null, day: null, do: null }))} label={(n) => (n >= 2 ? `Compare the ${n}` : "Choose at least two")} />
    </section>
  );
  if (studies) {
    const pick = (next: string[]) => setParams(patch(params, { ids: next.join(","), show: null, find: null, sort: null, day: null, do: null }));
    return <Studies v={studies} choosing={choosing} toggle={() => set({ do: choosing ? null : "choose" })} choose={
      <section className="acts-open" data-testid="panel-choose" aria-label="Which questions"><Picker studies most={2} own={ids} here={studies.items.map((i) => ({ id: i.id, letter: i.who, title: i.title }))} start={ids} go={pick} label={(n) => (n >= 2 ? "Compare the two" : "Choose two")} /></section>} />;
  }
  if (ids.length < 2 || ids.length > 12) {
    return <div className="pg res" data-testid="compare"><h1 className="pg-h">Compare backtests</h1><p className="pg-sub">{ids.length > 12 ? `${ids.length} backtests were named, and twelve is the most that fit side by side.` : "Choose two to twelve backtests. You can switch them on and off afterwards."}</p>{choose}</div>;
  }
  if (q.isError && !v) {
    return <div className="pg res" data-testid="compare"><h1 className="pg-h">These cannot be compared</h1><p className="pg-sub" role="alert">{(q.error as Error).message}</p>{choose}</div>;
  }
  if (!v) return <div className="pg res" data-testid="compare"><p className="note" aria-busy>Setting the backtests side by side…</p></div>;
  const toggle = (id: string) => { const next = off.includes(id) ? off.filter((i) => i !== id) : [...off, id]; set({ off: next.join(",") }); };
  const enough = v.items.length >= 2, traded = v.items.filter((i) => i.trades > 0), own = traded.filter((i) => !i.recosted), dollars = traded.filter((i) => i.recosted).flatMap(perShare);
  const share = shareDays(v), same = params.get("days") === "same" && share;   // days "all" of them traded are only there when at least two did, and on one day at least
  return (
    <div className="pg res" data-testid="compare" aria-busy={q.isFetching || undefined}>
      <Head v={v} strats={strats} slippage={at} />
      <OutOfDate v={v} />
      <div className="acts">
        <div className="acts-row">
          <button className="btn2" aria-expanded={choosing} onClick={() => set({ do: choosing ? null : "choose" })} data-testid="add-or-remove">Add or remove</button>
          <Choice label="Which days" testid="scope" value={same ? "same" : "all"} onPick={(k) => set({ days: k === "same" ? "same" : null })} disabled={!share}
            options={[["all", "Every day each one traded"], ["same", share ? `Only ${sameDays(v, "all")}` : "Only the days all traded"]]} />
          {v.items.some((i) => i.recost.ok) && <Choice label="Slippage" testid="slippage" value={slippage === null ? "run" : String(slippage)} onPick={(k) => set({ slippage: k === "run" ? null : k })} disabled={!enough}
            options={[["run", "Costs as run"], ...SLIP.map((s): [string, string] => [String(s), `${s}%`])]} />}
        </div>
        {choosing && choose}
      </div>
      {q.isError && <p className="note warn" role="alert">{(q.error as Error).message}</p>}
      {without.length > 0 && (
        <p className="chosen" data-testid="without">Left out of everything here: {without.map((d, i) => <span key={d}>{i > 0 && ", "}<b>{fmtDate(d)}</b> <button className="lnk" onClick={() => set({ without: without.filter((x) => x !== d).join(",") })} aria-label={`Put ${fmtDate(d)} back`}>put it back</button></span>)}</p>
      )}
      {same && <p className="chosen" data-testid="scope-note">The table, the chart and the costs below count only {sameDays(v)}. The sentences above count every day each one traded.</p>}
      {waiting ? <p className="chosen" role="status" data-testid="working">Working it out for what you chose. Until then the figures here are those of the choice before.</p>
        : at !== null && enough && <p className="chosen" data-testid="recosted">{[`The same trades worked out again on paper at ${at}% slippage, each with its own commission${dollars.length ? `; ${listed(dollars)}` : ""}.`,
          own.length ? `Not possible for ${listed(own.map((i) => i.letter))}: shown at ${own.length > 1 ? "their" : "its"} own costs.` : "", "Not a new test."].filter(Boolean).join(" ")}</p>}
      {!enough ? <><Strategies v={v} strats={strats} scope="full" toggle={toggle} /><p className="note">Switch on at least two to compare them.</p></> : <Body v={v} strats={strats} toggle={toggle} scope={same ? "common" : "full"} slippage={at} />}
    </div>
  );
}

/** Slippage in dollars a share stays on top of every percentage, and a least slippage is kept at each: ["A pays its $0.05 a share on top"]. */
const perShare = (i: Item) => [
  ...(i.what_if?.asked.slippage_dollars ? [`${i.letter} pays its $${i.what_if.asked.slippage_dollars.toFixed(2)} a share on top`] : []),
  ...(i.what_if?.asked.slippage_at_least ? [`${i.letter} keeps its least slippage of $${i.what_if.asked.slippage_at_least} a share`] : [])];

function Choice({ label, options, value, onPick, testid, disabled }: { label: string; options: [string, string][]; value: string; onPick: (k: string) => void; testid: string; disabled?: boolean }) {
  return <div className="opts" role="group" aria-label={label}>{options.map(([k, words]) => <button key={k} aria-pressed={value === k} disabled={disabled} onClick={() => onPick(k)} data-testid={`${testid}-${k}`}>{words}</button>)}</div>;
}

function Head({ v, strats, slippage }: { v: SideBySide; strats: Strat[]; slippage: number | null }) {
  const symbols = [...new Set(v.all.map((s) => s.symbol))], costs = [...new Set(v.all.map((s) => costWords({ costs: s.costs_setting }) ?? ""))];
  const on = v.items.length;
  const top: (string | null)[] = [
    ...testedOn(v, dateRange, (n) => plural(n, "trading day")),
    slippage !== null ? `${slippage}% slippage` : costs.length === 1 ? costs[0] : "different costs", on < strats.length && on >= 2 ? `${on} of ${strats.length} switched on` : null,
  ];
  return (
    <header className="ans">
      <p className="ans-top"><b data-testid="compare-title">{plural(strats.length, "backtest")}{symbols.length === 1 ? ` on ${symbols[0]}` : `: ${symbols.join(", ")}`}</b>{top.filter(Boolean).map((x) => <span key={x}>{x}</span>)}</p>
      <h1 data-testid="compare-lead"><Said text={v.conclusion?.lead ?? "Switch on at least two of these."} /></h1>
      {v.conclusion?.second && <p className="ans-second" data-testid="compare-second"><Said text={v.conclusion.second} /></p>}
      {v.conclusion?.why && <p className="ans-why" data-testid="compare-why"><Said text={v.conclusion.why} /></p>}
    </header>
  );
}

/** The ones whose figures a correction or other stored prices may change, and one way to have all of them calculated afresh. */
function OutOfDate({ v }: { v: SideBySide }) {
  const run = useRun();
  const old = v.items.filter((i) => ["affected", "data"].includes(levelOf(i.stale) ?? ""));
  if (!old.length) return null;
  const why = [...new Set(old.map((i) => staleBecause(i.stale)))].map((w) => old.filter((i) => staleBecause(i.stale) === w));
  const again = async () => {
    const all = await Promise.all(v.all.map((s) => api.get<ResultView>(`/api/lib/results/${s.id}`)));
    return { plans: all.map((r) => r.plan), question: new Set(all.map((r) => typedQuestion(r.question))).size === 1 ? typedQuestion(all[0].question) : "" };
  };
  return (
    <div className="old" role="note" data-testid="compare-stale">
      <p>{why.map((xs) => `${listed(xs.map((i) => i.letter))} ${staleBecause(xs[0].stale, xs.length > 1)}.`).join(" ")} <span className="q">A new comparison opens beside this one.</span>{" "}
        <button className="lnk" disabled={run.running !== null} onClick={() => void run.start("again", again)} data-testid="compare-again">{run.running ? "Running them again…" : `Run ${v.all.length === 2 ? "both" : `all ${v.all.length}`} again`}</button></p>
      {run.error && <p role="alert">{run.error} Nothing was changed.</p>}
    </div>
  );
}

function Body({ v, strats, toggle, scope, slippage }: { v: SideBySide; strats: Strat[]; toggle: (id: string) => void; scope: "full" | "common"; slippage: number | null }) {
  const on = strats.filter((s) => s.on && v.items.some((i) => i.id === s.id && i.trades > 0)), drawn = on.filter((s) => s.colour);   // one without a trade has only its line in the table
  const same = useMemo(() => {
    const traded = v.items.filter((i) => i.trades > 0);
    return scope === "common" ? new Set(traded.length ? v.days.dates.filter((_, k) => traded.every((i) => v.days.state[i.id][k] === "t")) : []) : null;
  }, [v, scope]);
  const lines = useMemo(() => drawn.map((s) => ({ id: s.id, name: s.letter, color: s.colour!, points: running(v.days, s.id, same) })), [v, same, drawn.map((s) => s.id + s.colour).join()]); // eslint-disable-line react-hooks/exhaustive-deps
  const alike = (v.same_on_common ?? []).filter((x) => scope === "common" && x.ids.every((i) => drawn.some((d) => d.id === i)));
  return (
    <>
      <Strategies v={v} strats={strats} scope={scope} toggle={toggle} />
      <div className="two cmp-two">
        <div data-testid="cmp-equity">
          <div className="pane-h"><h2>Money made or lost, day by day</h2></div>
          {drawn.length > 0 && <div className="v12"><TimeSeries kind="money" zeroLine includeZero toScale height={286} testid="equity-chart" series={lines} /></div>}
          <p className="cap">After costs{scope === "common" ? `, on ${sameDays(v)}` : ", flat while a strategy waits"}.{on.length > drawn.length ? ` Eight lines can be told apart: ${on.filter((s) => !s.colour).map((s) => s.letter).join(", ")} are only in the tables. Switch some off to draw them.` : ""}{alike.map((x) => ` ${x.text}`).join("")}</p>
        </div>
        <Costs v={v} strats={on} scope={scope} slippage={slippage} />
      </div>
      {on.length >= 2 && <PairDesk v={v} strats={on} slippage={slippage} />}
      <div className="folds">
        <Fold q="Month by month" testid="cmp-months"><Months v={v} strats={on} scope={scope} /></Fold>
        <Fold q="How much single trades made or lost" testid="cmp-hist"><Spread v={v} strats={drawn} scope={scope} /></Fold>
        <Fold q="What to keep in mind" testid="cmp-notes"><ul className="keep">{v.notes.map((n, i) => <li key={i}>{n}</li>)}</ul></Fold>
      </div>
    </>
  );
}

/* ------------------------------------------------------------------------------------------------ the table */
type Key = "place" | "trades" | "net" | "before_costs" | "win_rate_percent" | "average" | "max_drawdown_dollars" | "best1" | "best3";
const COLS: { key: Key; label: string; hint?: string }[] = [
  { key: "trades", label: "Trades" }, { key: "net", label: "After costs" }, { key: "before_costs", label: "Before costs" }, { key: "win_rate_percent", label: "Won", hint: "Share of its trades that made money" }, { key: "average", label: "Average trade" },
  { key: "max_drawdown_dollars", label: "Largest fall", hint: "The most it fell from its best day (drawdown)" }, { key: "best1", label: "Without best", hint: "After costs, without its best trade" }, { key: "best3", label: "Without best 3", hint: "After costs, without its three best trades" },
];

function Strategies({ v, strats, scope, toggle }: { v: SideBySide; strats: Strat[]; scope: "full" | "common"; toggle: (id: string) => void }) {
  const [sort, setSort] = useState<{ key: Key; down: boolean }>({ key: "place", down: false });
  const items = new Map(v.items.map((i) => [i.id, i]));
  const at = (s: Strat, k: Key): number | null => {
    const it = items.get(s.id), f = v.scopes?.[scope]?.items[s.id] as any;
    if (!it || !f) return null;
    if (k === "best1" || k === "best3") return (f.what_if as WhatIfView | null)?.trades.find((t) => t.id === k)?.net ?? null;   // of these days, at these costs
    return f.trades ? f[k] ?? null : k === "trades" ? 0 : null;
  };
  const rows = [...strats].sort((a, b) => {
    if (sort.key === "place") return 0;
    const x = at(a, sort.key), y = at(b, sort.key);
    return x === null || y === null ? (x === null ? 1 : 0) - (y === null ? 1 : 0) : sort.down ? y - x : x - y;
  });
  const show = (s: Strat, k: Key): ReactNode => {
    const x = at(s, k);
    if (x === null) return <span className="q">—</span>;
    if (k === "trades") return int(x);
    if (k === "win_rate_percent") return pct(x);
    if (k === "max_drawdown_dollars") return signed(-x);
    if (k === "average") return <span className={tone(x)}>{moneySigned(x, true)}</span>;
    return <span className={tone(x)}>{signed(x)}</span>;
  };
  const fall = v.scopes?.[scope]?.fall;
  return (
    <div className="cmp-box" data-testid="side-by-side">
      <table className="cmp-tab">
        <thead><tr><th scope="col" className="who">Strategy</th>{COLS.map((c) => (
          <th scope="col" key={c.key} title={c.hint} aria-sort={sort.key === c.key ? (sort.down ? "descending" : "ascending") : undefined}>
            <button onClick={() => setSort((s) => (s.key !== c.key ? { key: c.key, down: true } : s.down ? { key: c.key, down: false } : { key: "place", down: false }))}>{c.label}<i aria-hidden>{sort.key === c.key ? (sort.down ? "↓" : "↑") : ""}</i></button>
          </th>))}</tr></thead>
        <tbody>
          {rows.map((s) => (
            <tr key={s.id} data-off={!s.on || undefined} data-testid="strategy">
              <th scope="row" className="who"><div className="one">
                <label><input type="checkbox" checked={s.on} onChange={() => toggle(s.id)} aria-label={`${s.letter}, ${s.name}`} data-testid="strategy-toggle" /><Tag s={s} /></label>
                <div><Link to={`/r/${s.id}`} title={s.title}>{s.name}</Link><Could it={items.get(s.id)} same={v.tested?.same !== false} /></div>
              </div></th>
              {COLS.map((c) => <td key={c.key} className={c.key === "net" ? "main" : undefined}>{show(s, c.key)}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
      {fall ? <p className="cap" data-testid="fall-note">{fall}</p> : null}
    </div>
  );
}

const times = (n: number) => (n === 1 ? "once" : `${int(n)} times`);

/** What each one was tested on, when it differs, why it made no trade, and the times it could not trade or its own limits kept it out. */
function Could({ it, same }: { it?: Item; same: boolean }) {
  if (!it) return null;
  const t = it.tested, c = it.could_not, h = it.held;
  const out = [!same && t.start && t.end ? `${dateRange(t.start, t.end)}, ${plural(t.sessions ?? 0, "day")}` : "",
    ...(it.none ? [`no trade: ${it.none}`] : [c.count ? `could not trade ${times(c.count)}` : "", h.count ? `its own limits kept it out ${times(h.count)}` : ""])].filter(Boolean);
  return out.length ? <small title={[...c.reasons, ...h.reasons].map((r) => `${r.words}: ${int(r.count)}`).join("\n") || undefined}>{out.join("; ")}</small> : null;
}

/* ------------------------------------------------------------------------------------------------ other costs */
/** "the 79 days all of them traded", with their letters when another of them made no trade at all. */
const sameDays = (v: SideBySide, all = "all of them") => {
  const traded = v.items.filter((i) => i.trades > 0);
  return `the ${plural(v.scopes.common.sessions, "day")} ${traded.length < v.items.length ? `${listed(traded.map((i) => i.letter))} ${traded.length === 2 ? "both" : "all"}` : all} traded`;
};
/** Said below the lower tables when only some days are looked at, so that they are not read as the whole run. */
const onThese = (v: SideBySide, scope: "full" | "common") => (scope === "common" ? `On ${sameDays(v)}. ` : "");

function Costs({ v, strats, scope, slippage }: { v: SideBySide; strats: Strat[]; scope: "full" | "common"; slippage: number | null }) {
  const items = new Map(v.items.map((i) => [i.id, i])), of = (id: string) => v.scopes[scope].items[id];
  const traded = strats.flatMap((s) => items.get(s.id) ?? []), none = traded.filter((i) => !of(i.id)?.what_if?.costs.length);
  const because = (i: Item) => of(i.id)?.what_if?.why_not ?? i.what_if?.why_not ?? "";
  if (!traded.length) return null;
  if (none.length === traded.length) return <Paid v={v} strats={strats} scope={scope} why={because(none[0]) || none[0].recost.why} />;
  const run = new Set(traded.map((i) => i.costs_setting.slippage_percent)), dollars = traded.flatMap(perShare);
  const missing = [...new Set(traded.map(because).filter(Boolean))].map((w) => `${listed(traded.filter((i) => because(i) === w).map((i) => i.letter))}: ${w}`);
  return (
    <div data-testid="cmp-costs">
      <div className="pane-h"><h2>What other costs would have left</h2></div>
      <div className="cmp-box"><table className="cmp-tab costs">
        <thead><tr><th scope="col" className="who" /><th scope="col" title="No commission and no slippage">No costs</th>{SLIP.map((s) => <th scope="col" key={s} data-run={(slippage ?? (run.size === 1 ? [...run][0] : null)) === s || undefined}>{s}%</th>)}</tr></thead>
        <tbody>
          {strats.map((s) => {
            const it = items.get(s.id), f = of(s.id);
            return (
              <tr key={s.id}>
                <th scope="row" className="who"><Tag s={s} /></th>
                <td><span className={tone(f?.before_costs)}>{signed(f?.before_costs)}</span></td>
                {SLIP.map((k) => { const x = f?.what_if?.costs.find((c) => c.slippage_percent === k)?.net; return <td key={k} data-run={(slippage ?? it?.costs_setting.slippage_percent) === k || undefined}><span className={tone(x)}>{signed(x)}</span></td>; })}
              </tr>
            );
          })}
        </tbody>
      </table></div>
      <p className="cap" data-testid="costs-note">{onThese(v, scope)}Slippage is how much worse than the recorded price each fill is taken to be. Commissions stay as run{dollars.length ? `, and ${listed(dollars)}` : ""}; “No costs” leaves all of it out. The same trades worked out again on paper, not new tests.{missing.length ? ` A dash means that it cannot be worked out on paper. ${missing.join(" ")}` : ""}</p>
    </div>
  );
}

/** Where no trade can be worked out again on paper: what each one paid, and why other costs need a new run. */
/** To the cent: a row is a sum, and in whole dollars -$8,465 and -$896 would stand beside -$9,362. */
function Paid({ v, strats, scope, why }: { v: SideBySide; strats: Strat[]; scope: "full" | "common"; why: string }) {
  return (
    <div data-testid="cmp-paid">
      <div className="pane-h"><h2>What costs took</h2></div>
      <div className="cmp-box"><table className="cmp-tab costs">
        <thead><tr><th scope="col" className="who" /><th scope="col">Before costs</th><th scope="col" title="Commissions and slippage">Costs</th><th scope="col">After costs</th></tr></thead>
        <tbody>
          {strats.map((s) => {
            const f = v.scopes[scope].items[s.id];
            return (
              <tr key={s.id}><th scope="row" className="who"><Tag s={s} /></th>
                <td><span className={tone(f?.before_costs)}>{moneySigned(f?.before_costs, true)}</span></td><td>{moneySigned(typeof f?.costs === "number" ? -f.costs : null, true)}</td>
                <td><span className={tone(f?.net)}>{moneySigned(f?.net, true)}</span></td></tr>
            );
          })}
        </tbody>
      </table></div>
      <p className="cap" data-testid="costs-note">{onThese(v, scope)}{why}</p>
    </div>
  );
}

/* ------------------------------------------------------------------------------------------------ further down */
function Months({ v, strats, scope }: { v: SideBySide; strats: Strat[]; scope: "full" | "common" }) {
  const of = (id: string) => v.scopes[scope].items[id]?.monthly ?? [];
  return (
    <>
      <div className="cmp-many wide">{strats.map((s) => <div key={s.id}><Tag s={s} name /><MonthGrid months={of(s.id)} table={false} /></div>)}</div>
      <p className="cap">{onThese(v, scope)}Profit after costs of the trades closed in each month. Green made money, red lost it.</p>
    </>
  );
}

function Spread({ v, strats, scope }: { v: SideBySide; strats: Strat[]; scope: "full" | "common" }) {
  const hs = strats.map((s) => ({ s, h: v.scopes[scope].items[s.id]?.histogram, n: v.scopes[scope].items[s.id]?.trades })).filter((x) => x.h?.counts?.length);
  if (!hs.length) return <p className="note">There are no trades to count.</p>;
  const lo = Math.min(...hs.map((x) => x.h!.edges[0])), hi = Math.max(...hs.map((x) => x.h!.edges[x.h!.edges.length - 1]));
  return <div className="cmp-many" data-testid="histograms">{hs.map(({ s, h, n }) => <div key={s.id}><Tag s={s} name /> <small className="q">{plural(n ?? 0, "trade")}</small><SharedHistogram edges={h!.edges} counts={h!.counts} xMin={lo} xMax={hi} /></div>)}</div>;
}


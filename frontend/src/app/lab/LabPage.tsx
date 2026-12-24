/* Lab findings (/discover): what a program tried by itself, and why nearly all of it failed. The conclusion first, then where the
   ideas ended and what later years did to the best of them, then every idea, found by its everyday name or the record's own code.
   One idea opens at ?finding=<id>, one investigation at ?investigation=<id>. The words for a verdict and its reasons are the
   server's (api/lab_words.py), so the page and an exported answer say the same. */
import { useEffect, useMemo, useState } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { Failed } from "@/components/common";
import { askClaudeCode } from "@/pages/v12/api";
import { duration, int, listed, plural, whenShort } from "@/pages/v12/format";
import { AskBox } from "../AskBox";
import { useChoice } from "../choice";
import { Tally } from "../Tally";
import { CLASSES, useFindings, useInvestigations, useSummary, type FindingRow, type Summary } from "./api";
import { Finding, LIST_KEPT } from "./Finding";
import { Investigation } from "./Investigation";
import { fig, foundBy } from "./words";
import "./lab.css";

/** What the assistant is told before the question, so that it works in the lab's bounded discovery mode. */
export const LAB_PREFIX =
  "Investigate this with Strata's research lab, in its bounded discovery mode: read the lab's guide, look in its findings whether this was tried before and say so " +
  "if it was, start an investigation within its limits, " +
  "pre-register each hypothesis family (hypothesis, mechanism, what would refute it) before running it, validate only a configuration whose development " +
  "figures already pass, conclude, and report the conclusion as the lab returns it. Do not spend a holdout. The question: ";

export default function LabPage() {
  const [params] = useSearchParams();
  const finding = params.get("finding"), inv = params.get("investigation");
  if (finding) return <Finding id={finding} />;
  if (inv) return <Investigation id={inv} />;
  return <Overview />;
}

const HELD = ["Awaiting prospective validation", "Survived historical validation"];
const years = (r: [string, string]) => (r[0].slice(0, 4) === r[1].slice(0, 4) ? r[0].slice(0, 4) : `${r[0].slice(0, 4)} to ${r[1].slice(0, 4)}`);

/** The conclusion in a sentence, from the counts alone. */
export function labLead(s: Summary): string {
  if (!s.configurations && !s.findings) return "The lab has not tried anything yet.";
  const held = HELD.reduce((n, c) => n + (s.by_class[c] ?? 0), 0);
  if (held) return `${int(held)} of the ${plural(s.findings, "idea")} the lab tried held up on years it had not seen.`;
  return `The lab tried ${plural(s.configurations, "rule")} and found none that holds up.`;
}
/** How the ideas were tested and where they ended. */
export function labSecond(s: Summary): string {
  if (!s.findings) return "";
  const n = (c: string) => s.by_class[c] ?? 0;
  const ends = [n("Rejected") && `${int(n("Rejected"))} did not hold up`, n("Inconclusive") && `${int(n("Inconclusive"))} could not be decided`, n("Exploratory") && `${int(n("Exploratory"))} ${n("Exploratory") === 1 ? "is" : "are"} worth another look`,
    n("Promising but unvalidated") && `${int(n("Promising but unvalidated"))} made money on later years too without being proven`].filter(Boolean) as string[];
  const list = listed(ends);
  return `The rules belong to ${plural(s.findings, "idea")}.${tested(s)}${list ? ` ${list[0].toUpperCase()}${list.slice(1)}.` : ""}`;
}
/** On which years the ideas were chosen and tried again. Those about options have periods of their own, shorter ones. */
function tested(s: Summary): string {
  const y = s.years, o = s.option_years, n = s.option_ideas ?? 0;
  if (!y) return "";
  const of = (x: NonNullable<Summary["years"]>) => `chosen on ${years(x.development)}, and the best were tried once more on ${years(x.validation)}`;
  if (!o || !n) return ` Each idea was ${of(y)}.`;
  if (n >= s.findings) return ` Each idea was ${of(o)}.`;
  return ` An idea about shares was ${of(y)}. The ${plural(n, "option idea")} rest${n === 1 ? "s" : ""} on less: chosen on ${years(o.development)}, tried once more on ${years(o.validation)}.`;
}

function Overview() {
  const summary = useSummary(), findings = useFindings();
  const s = summary.data, rows = findings.data?.findings ?? [];
  const { search } = useLocation();
  useEffect(() => { try { sessionStorage.setItem(LIST_KEPT, search); } catch { /* the way back shows the whole list */ } }, [search]);
  return (
    <div className="pg lab" data-testid="discover">
      <header>
        <h1 className="pg-h">Lab findings</h1>
        <p className="pg-sub">Rules a program searched through by itself on stored SPY, QQQ and IWM prices. What you asked yourself is in the <Link to="/library">Library</Link>.</p>
      </header>
      {summary.isError ? <Failed what="The lab’s record could not be read." error={summary.error} again={() => summary.refetch()} />
        : !s ? <p className="find-none" role="status">Reading what the lab has recorded…</p> : (
          <section className="lab-lead" data-testid="dv-summary">
            <p className="lead">{labLead(s)}</p>
            {labSecond(s) && <p className="second">{labSecond(s)}</p>}
            {s.findings > 0 && <p className="note" data-testid="dv-units-note">All figures are simulated trades on past prices, after costs, given per trade: 1 bp is $1 for every $10,000 traded{rows.some((r) => r.unit === "usd") ? "; option ideas are in dollars per trade" : ""}.</p>}
            {s.read_only && <p className="note" data-testid="dv-read-only-top">{!s.can_ask ? "This record can be read, not added to."
              : s.own?.findings ? `${s.own.findings === 1 ? "One of these ideas is" : `${int(s.own.findings)} of these ideas are`} your own. The others are a closed record that stays as it is.`
              : "This is a closed record that stays as it is. What you ask below is kept beside it."}</p>}
          </section>
        )}
      {findings.isError ? <Failed what="The list of ideas could not be read." error={findings.error} again={() => findings.refetch()} />
        : rows.length > 0 && <Ideas rows={rows} />}
      {s && <Investigate s={s} />}
      <Investigations />
    </div>
  );
}

const KINDS: [string, string, (r: FindingRow) => boolean][] = [
  ["own", "Your own ideas", (r) => !!r.own], ["share", "Share rules", (r) => r.unit !== "usd"], ["option", "Option plans", (r) => r.unit === "usd"], ["old", "Older options engine", (r) => !!r.old_engine],
];

function Ideas({ rows }: { rows: FindingRow[] }) {
  const { params, set, later } = useChoice();
  const q = params.get("q") ?? "", cls = params.get("class") ?? "", why = params.get("why") ?? "", kind = params.get("kind") ?? "";
  const list = useMemo(() => rows.filter((r) => (!cls || r.class === cls) && (!why || r.why?.[0]?.key === why) && (!kind || KINDS.find(([k]) => k === kind)?.[2](r)) && foundBy(q, r)), [rows, q, cls, why, kind]);
  const reasons = useMemo(() => {
    const by = new Map<string, { key: string; short: string; n: number }>();
    for (const r of rows) { const w = r.why?.[0]; if (w) by.set(w.key, { key: w.key, short: w.short, n: (by.get(w.key)?.n ?? 0) + 1 }); }
    return [...by.values()].sort((a, b) => b.n - a.n);
  }, [rows]);
  const asked = !!(q.trim() || cls || why || kind);
  return (
    <>
      <div className="find-bar lab-bar">
        <input className="find-in" type="search" value={q} onChange={(e) => later({ q: e.target.value })} placeholder="Find an idea: QQQ noise band, relative volume pair, iron fly" aria-label="Find an idea" data-testid="dv-search" />
        <div className="find-by">
          <select value={cls} onChange={(e) => set({ class: e.target.value })} aria-label="Verdict" data-testid="dv-class-filter">
            <option value="">Every verdict</option>
            {CLASSES.filter((c) => rows.some((r) => r.class === c) || c === cls).map((c) => <option key={c} value={c}>{rows.find((r) => r.class === c)?.verdict_words ?? c}</option>)}
          </select>
          <select value={why} onChange={(e) => set({ why: e.target.value })} aria-label="Reason" data-testid="dv-why-filter">
            <option value="">Every reason</option>
            {reasons.map((r) => <option key={r.key} value={r.key}>{r.short}</option>)}
          </select>
          <select value={kind} onChange={(e) => set({ kind: e.target.value })} aria-label="Kind of rule" data-testid="dv-kind-filter">
            <option value="">Every kind of rule</option>
            {KINDS.filter(([k, , is]) => k === kind || rows.some(is)).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
          </select>
          {asked && <button className="lnk quiet" onClick={() => set({ q: "", class: "", why: "", kind: "" })} data-testid="dv-clear">Show everything</button>}
          <span className="find-do" data-testid="dv-which">{list.length < rows.length ? `${int(list.length)} of ${int(rows.length)}` : plural(rows.length, "idea")}</span>
        </div>
      </div>
      {!q.trim() && <div className="lab-two">
        <figure>
          <figcaption className="cap">Where the ideas ended</figcaption>
          <Tally rows={reasons.map((r) => ({ key: r.key, label: r.short, n: r.n, hint: `${int(r.n)} of ${int(rows.length)} ideas` }))} on={why || null} onPick={(k) => set({ why: k ?? "" })} testid="dv-reasons" rowTestid="dv-reason" label="Why the ideas ended" />
        </figure>
        <Later rows={rows} />
      </div>}
      {list.length ? (
        <ol className="lab-rows" data-testid="dv-finding-rows">
          <li className="lab-row head" aria-hidden><span>Idea</span><span>Verdict</span><span>Chosen on</span><span>Later years</span></li>
          {list.map((r) => <Row key={r.id} r={r} />)}
        </ol>
      ) : <p className="find-none" data-testid="dv-findings-empty">No idea matches{q.trim() ? <> “{q.trim()}”</> : ""}. Try fewer words, or show everything.</p>}
    </>
  );
}

function Row({ r }: { r: FindingRow }) {
  const chosen = r.one_leg ? r.pair_dev_mean_bp : r.dev_mean ?? r.dev_mean_bp, n = r.one_leg ? r.pair_dev_trades : r.dev_trades;
  const later = r.one_leg ? null : r.val_mean ?? r.val_mean_bp, unit = r.unit ?? "bp";
  return (
    <li className="lab-row" data-testid="dv-finding-row" data-verdict={r.verdict}>
      <Link to={`/discover?finding=${encodeURIComponent(r.id)}`}>
        <span className="what"><b>{r.name || r.title}</b>{r.name && r.title !== r.name && <em>{r.title}</em>}
          {(r.also_recorded_as?.length ?? 0) > 0 && <small data-testid="dv-also">Recorded {int(r.also_recorded_as!.length + 1)} times</small>}</span>
        <span className="end" title={r.class}>{r.verdict_words ?? r.class}<small>{[r.own ? "yours" : "", r.why?.[0]?.short, r.synthetic_data ? "made-up prices" : ""].filter(Boolean).join(" · ")}</small></span>
        <span className="made"><span className="lab-h">Chosen on</span>{fig(chosen, unit, 2)}<small>{[n != null ? plural(n, "trade") : "", r.one_leg ? "the pair" : ""].filter(Boolean).join(", ")}</small></span>
        <span className="made"><span className="lab-h">Later</span>{later != null ? <>{fig(later, unit, 2)}<small>{r.val_trades != null ? plural(r.val_trades, "trade") : ""}</small></>
          : <span className="mute">{r.one_leg ? "in its notes" : r.validation === "refused" ? "refused" : r.validation === "ok" ? "on its page" : "not tried"}</span>}</span>
      </Link>
    </li>
  );
}

/** How many ideas ended for each reason; a bar narrows the list to them. */

/** What later years did to the ideas that were tried on them: each dot one idea, across what it made where it was chosen, up what it made afterwards. */
function Later({ rows }: { rows: FindingRow[] }) {
  const nav = useNavigate();
  const [at, setAt] = useState<string | null>(null);
  const dots = rows.filter((r) => !r.one_leg && r.unit !== "usd" && typeof r.dev_mean_bp === "number" && typeof r.val_mean_bp === "number")
    .map((r) => ({ r, x: r.dev_mean_bp as number, y: r.val_mean_bp as number }));
  if (dots.length < 3) return null;
  const W = 460, H = 250, L = 40, B = 34, T = 10, R = 12;
  const span = (v: number[]) => { const m = Math.max(5, ...v.map(Math.abs)); const step = [2, 5, 10, 20, 50, 100].find((k) => m / k <= 3) ?? 200; return { to: Math.ceil(m / step) * step, step }; };
  const xs = span(dots.map((d) => d.x)), ys = span(dots.map((d) => d.y)), x0 = Math.min(0, ...dots.map((d) => d.x)) < 0 ? -Math.ceil(-Math.min(...dots.map((d) => d.x)) / xs.step) * xs.step : 0;
  const px = (v: number) => L + ((v - x0) / (xs.to - x0)) * (W - L - R), py = (v: number) => T + ((ys.to - v) / (2 * ys.to)) * (H - T - B);
  const ticks = (from: number, to: number, step: number) => Array.from({ length: Math.round((to - from) / step) + 1 }, (_, i) => from + i * step);
  const kept = dots.filter((d) => d.x > 0 && d.y > 0).length, good = dots.filter((d) => d.x > 0).length;
  const on = dots.find((d) => d.r.id === at);
  const v = (n: number) => `${n > 0 ? "+" : n < 0 ? "−" : ""}${Math.abs(n)}`;
  return (
    <figure className="lab-later" data-testid="dv-later">
      <figcaption className="cap">What later years did to them (bp per trade)</figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${kept} of the ${good} ideas that made money where they were chosen also made money in later years. The list below holds every figure.`}>
        {ticks(-ys.to, ys.to, ys.step).map((t) => <g key={`y${t}`}><line x1={L} x2={W - R} y1={py(t)} y2={py(t)} className={t === 0 ? "zero" : "grid"} /><text x={L - 6} y={py(t) + 3.5} textAnchor="end">{v(t)}</text></g>)}
        {ticks(x0, xs.to, xs.step).map((t) => <text key={`x${t}`} x={px(t)} y={H - B + 15} textAnchor="middle">{v(t)}</text>)}
        <text x={(L + W - R) / 2} y={H - 4} textAnchor="middle" className="ax">Made in the years it was chosen on</text>
        <text x={L + 6} y={T + 10} className="ax">Made money later</text><text x={L + 6} y={H - B - 6} className="ax">Lost money later</text>
        {dots.map(({ r, x, y }) => (
          <g key={r.id} role="link" tabIndex={0} aria-label={`${r.name || r.title}: ${fig(x, "bp", 2)}, later ${fig(y, "bp", 2)}`} className={r.id === at ? "on" : undefined} onMouseEnter={() => setAt(r.id)} onMouseLeave={() => setAt(null)} onFocus={() => setAt(r.id)}
            onBlur={() => setAt(null)} onClick={() => nav(`/discover?finding=${encodeURIComponent(r.id)}`)} onKeyDown={(e) => { if (e.key === "Enter") nav(`/discover?finding=${encodeURIComponent(r.id)}`); }}>
            <circle cx={px(x)} cy={py(y)} r={12} fill="transparent" /><circle cx={px(x)} cy={py(y)} r={4.5} className={y > 0 ? "up" : "down"} />
          </g>
        ))}
      </svg>
      <p className="note" aria-live="polite">{on ? `${on.r.name || on.r.title}: ${fig(on.x, "bp", 2)} where it was chosen, ${fig(on.y, "bp", 2)} later. ${on.r.verdict_words}.`
        : `Of the ${int(good)} ideas here that made money where they were chosen, ${int(kept)} made money in later years too. Point at a dot for its name.`}</p>
    </figure>
  );
}

function Investigate({ s }: { s: Summary }) {
  const nav = useNavigate();
  const lim = s.investigation_limits?.defaults;
  return (
    <section className="lab-ask" data-testid="dv-investigate">
      <h2>Have the lab look into something</h2>
      {s.read_only && !s.can_ask ? (
        <div className="note" data-testid="dv-ask-read-only"><p>{s.read_only_help || "This record was put together from several teams’ records, so it can be read but nothing new can be added to it."}</p>
          <p>You can still ask Claude to test one idea as an ordinary study or backtest on <Link to="/">Home</Link>.</p></div>
      ) : <>
        <AskBox draft="lab" testid="dv-ask" placeholder="Do SPY’s opening-range breaks hold better after a quiet day?" onClaude={async (t, request) => { const r = await askClaudeCode(LAB_PREFIX + t, null, request); nav(`/c/${r.conversation}`); }} />
        <p className="note">Claude writes the idea down before testing it{lim ? <>, tries at most {int(lim.configurations)} settings</> : null} and records every one, the failures too. It cannot use the final test years; only you can, on an idea’s own page.</p>
        {s.read_only && s.read_only_help && <p className="note" data-testid="dv-ask-own">{s.read_only_help}</p>}
      </>}
    </section>
  );
}

function Investigations() {
  const q = useInvestigations();
  const list = [...(q.data?.investigations ?? [])].sort((a, b) => (b.started ?? "").localeCompare(a.started ?? ""));
  if (q.isError) return <Failed what="The earlier investigations could not be read." error={q.error} again={() => q.refetch()} />;
  if (!list.length) return null;
  return (
    <section className="lab-inv" data-testid="dv-investigations">
      <h2>Asked from this app</h2>
      <ol>
        {list.map((i) => (
          <li key={i.id} data-testid="dv-investigation-row">
            <Link to={`/discover?investigation=${encodeURIComponent(i.id)}`}>{i.question || i.title}</Link>
            <small>{i.refused && !i.concluded ? <span data-testid="dv-investigation-refused">Written down, never tested: {i.refused}</span>
              : <>{plural(i.families, "idea")}, {plural(i.configurations ?? i.configurations_used, "setting")} tried{i.seconds_used ? ` in ${duration(i.seconds_used)}` : ""}. {ended(i.classes, i.concluded)}{i.synthetic ? " Made-up prices." : ""}</>}</small>
            <time dateTime={i.started}>{whenShort(i.started)}</time>
          </li>
        ))}
      </ol>
    </section>
  );
}

function ended(classes: Record<string, string> | null, concluded: boolean): string {
  if (!concluded) return "Not finished.";
  const v = Object.values(classes ?? {});
  if (!v.length) return "Finished with nothing tested.";
  const best = CLASSES.find((c) => v.includes(c));
  return best === "Rejected" ? "Nothing held up." : best === "Inconclusive" ? "Nothing could be decided." : `Best: ${best?.toLowerCase()}.`;
}

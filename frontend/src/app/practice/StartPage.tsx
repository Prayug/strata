/* Practice a hidden session: what it is, one line of settings, how many days are left that were never seen, and the sets decided before. */
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Failed } from "@/components/common";
import { ApiError } from "@/lib/api";
import { int, moneySigned, plural, whenShort } from "@/pages/v12/format";
import { FieldBox, pacific } from "../Fields";
import { useCheck, useJournal, useOptions, usePracticeActions, useStart, type Ask, type Check, type Options, type Order, type SetRow, type Settings } from "./api";
import "./practice.css";

const LAST = "strata.practice.rules";
const HAS_NUMBER: (keyof Settings)[] = ["warmup_minutes", "contracts", "stop_points", "target_points", "commission_per_side", "slippage_ticks"];
type Draft = Record<keyof Settings, string> & { count: string; order: Order; allow_repeats: boolean };

const draftOf = (s: Settings, count: number, order: Order): Draft => ({ ...(Object.fromEntries(Object.entries(s).map(([k, v]) => [k, v === null ? "" : String(v)])) as any), count: String(count), order, allow_repeats: false });
/** What is sent: an empty cost is left to the server (the instrument's own), anything that is no number is sent as typed and refused beside its field. */
export function askOf(d: Draft): Ask {
  const { count, order, allow_repeats, ...rest } = d;
  const settings = Object.fromEntries(Object.entries(rest).filter(([, v]) => v !== "").map(([k, v]) => [k, (HAS_NUMBER as string[]).includes(k) || k === "bar_minutes" ? (v.trim() !== "" && Number.isFinite(Number(v)) ? Number(v) : v) : v]));
  return { settings: settings as Partial<Settings>, count: Number(count) || 0, order, allow_repeats };
}

export default function StartPage() {
  const o = useOptions();
  return (
    <div className="pg prac-start" data-testid="practice">
      <h1 className="pg-h">Practice a hidden session</h1>
      <p className="pg-sub">You see one past session up to a moment, and not its date. Go long, go short or skip. Then watch what happened, minute by minute, with your stop and target in place. After the set you see whether your picks beat a coin flip.</p>
      {o.isError ? <Failed what="The practice page could not be read." error={o.error} again={() => o.refetch()} /> : !o.data ? <p className="find-none" role="status">Looking at the stored sessions…</p> : <Start o={o.data} />}
      <Journal />
    </div>
  );
}

function Start({ o }: { o: Options }) {
  const nav = useNavigate(), start = useStart();
  const [d, setD] = useState<Draft>(() => {
    const base = draftOf(o.defaults.settings, o.defaults.count, o.defaults.order);
    try { const kept = JSON.parse(localStorage.getItem(LAST) || "null"); return kept && typeof kept === "object" ? { ...base, ...kept, allow_repeats: false } : base; } catch { return base; }
  });
  const ask = useMemo(() => askOf(d), [d]);
  const rested = useSettled(ask);
  const check = useCheck(o.available ? rested : null);
  const c = check.data, fresh = JSON.stringify(rested) === JSON.stringify(ask) && !check.isPlaceholderData;
  useEffect(() => { if (c?.ok) try { localStorage.setItem(LAST, JSON.stringify(d)); } catch { /* not remembered */ } }, [c?.ok, d]);
  const set = (p: Partial<Draft>) => { start.reset(); setD((x) => ({ ...x, ...p })); };
  const session = o.sessions.find((s) => s.id === d.session) ?? o.sessions[0];
  const wrong = (field: string) => (fresh ? c?.problems.find((p) => p.field === field)?.message : undefined);
  // a contract has prices of its own size and a commission of its own: what was set for the last one is not carried over
  const market = (symbol: string) => set({ symbol, bar_minutes: String(o.symbols.find((s) => s.symbol === symbol)!.bar_minutes), commission_per_side: "" });
  const usual = fresh && d.commission_per_side === "" ? c?.settings?.commission_per_side ?? null : null;
  const unfinished = o.unfinished[0];
  const go = () => start.mutate(ask, { onSuccess: (s) => nav(`/practice/${s.id}`) });
  if (!o.available) {
    return (
      <section className="prac-none" data-testid="practice-none">
        <p>{o.why_not}</p>
        <p><Link className="btn2" to="/futures">Open Futures</Link></p>
      </section>
    );
  }
  const box = (k: keyof Settings, label: string, type: "time" | "int" | "points" | "dollars" | "number", after?: string, note?: string | null, placeholder?: string) => (
    <FieldBox label={label} type={type} placeholder={placeholder} before={type === "dollars" ? "$" : undefined} after={after} value={d[k]} onChange={(v) => set({ [k]: v } as Partial<Draft>)} testid={`practice-${k}`} dataPath={k} problem={!!wrong(k)} note={wrong(k) ?? note ?? undefined} />
  );
  return (
    <>
      {unfinished && (
        <section className="prac-go" data-testid="practice-unfinished">
          <p><b>{unfinished.title}</b><span>{unfinished.decided} of {unfinished.count} decided{o.unfinished.length > 1 ? `. ${plural(o.unfinished.length - 1, "more set")} waits below` : ""}</span></p>
          <span className="prac-go-do">
            <EndSet key={unfinished.id} id={unfinished.id} decided={unfinished.decided} count={unfinished.count} />
            <Link className="btn2 main" to={`/practice/${unfinished.id}`} data-testid="practice-resume">Carry on</Link>
          </span>
        </section>
      )}
      <section className="prac-new">
        <div className="flds">
          <FieldBox label="Market" type="choice" value={d.symbol} onChange={market} choices={o.symbols.map((s) => [s.symbol, `${s.symbol}, ${s.name}`])} testid="practice-symbol" problem={!!(wrong("symbol") ?? wrong("bar_minutes"))} note={wrong("symbol") ?? wrong("bar_minutes")} />
          <FieldBox label="Session" type="choice" value={d.session} onChange={(v) => { const s = o.sessions.find((x) => x.id === v)!; set({ session: s.id, at: s.at, warmup_minutes: String(s.warmup_minutes), flat_at: s.flat_at }); }} choices={o.sessions.map((s) => [s.id, s.name])} testid="practice-session" />
          <FieldBox label="How many days" type="choice" value={d.count} onChange={(v) => set({ count: v })} choices={[["5", "5"], ["10", "10"]]} testid="practice-count" problem={!!wrong("count")} note={wrong("count")} />
          <button className={unfinished ? "btn2" : "btn2 main"} disabled={start.isPending || !fresh || !c?.ok} onClick={go} data-testid="practice-start">{start.isPending ? "Drawing the days…" : "Start"}</button>
        </div>
        <Left c={c} order={d.order} repeats={d.allow_repeats} failed={check.isError ? (check.error as Error).message : null} />
        {start.isError && <p className="note warn" role="alert" data-testid="practice-refused">{(start.error as ApiError).message}</p>}
        <details className="more" open={!!c && fresh && c.problems.some((p) => !["count", "symbol", "bar_minutes", "session"].includes(p.field))} data-testid="practice-rules">
          <summary>Stop, target, clock and costs</summary>
          <div className="flds">
            {box("at", "You decide at", "time", undefined, `${session.zone_name}${session.id === "new_york" ? `, ${pacific(d.at) ?? ""}` : ""}`)}
            {box("warmup_minutes", "You see before it", "int", "minutes", c?.longest_warmup ? `At most ${int(c.longest_warmup)}` : null)}
            {box("stop_points", "Stop", "points", "points")}
            {box("target_points", "Target", "points", "points")}
            {box("flat_at", "Out at the latest", "time", undefined, session.zone_name)}
            {box("contracts", "Contracts", "int")}
            {box("commission_per_side", "Commission", "dollars", "a side", usual !== null ? `The usual for one ${d.symbol}` : "For each contract", usual !== null ? String(usual) : undefined)}
            {box("slippage_ticks", "Slippage", "number", "ticks", "Each market order")}
            <FieldBox label="Order of the days" type="choice" value={d.order} onChange={(v) => set({ order: v as Order })} choices={[["random", "Mixed"], ["in_a_row", "One after the other"]]} testid="practice-order" note={d.order === "in_a_row" ? "The only way to test your account rules at the end." : "Single days, drawn by chance."} />
            <FieldBox label="Days you have seen" type="choice" value={d.allow_repeats ? "yes" : "no"} onChange={(v) => set({ allow_repeats: v === "yes" })} choices={[["no", "Leave out"], ["yes", "Allow, and mark them"]]} testid="practice-repeats" />
          </div>
          <p className="more"><button className="lnk quiet" onClick={() => set(draftOf(o.defaults.settings, o.defaults.count, o.defaults.order))} data-testid="practice-defaults">Back to the usual rules</button></p>
        </details>
        {c?.money && <p className="note" data-testid="practice-money">{c.money.words}</p>}
      </section>
    </>
  );
}

/** The way out of a set that will not be finished: asked once more, because its open days then stay undecided. */
function EndSet({ id, decided, count }: { id: string; decided: number; count: number }) {
  const [sure, ask] = useState(false), { stop } = usePracticeActions(id);
  if (stop.isError) return <span className="note warn" role="alert">{(stop.error as Error).message}</span>;
  if (!sure) return <button className="lnk quiet" onClick={() => ask(true)} data-testid="practice-end">End it early</button>;
  return (
    <span className="prac-end" role="group" aria-label="End this set early" data-testid="practice-end-ask">
      <span>{decided ? `Your ${plural(decided, "decision")} ${decided === 1 ? "stays" : "stay"}. ` : ""}The other {count - decided === 1 ? "day stays" : `${count - decided} stay`} hidden and can come again.</span>
      <button className="btn2" disabled={stop.isPending} onClick={() => stop.mutate()} data-testid="practice-end-yes">End the set</button>
      <button className="lnk quiet" onClick={() => ask(false)}>Keep it</button>
    </span>
  );
}

/** The last value that stood still for a moment: the days are counted once a change is typed, not for every letter of it. */
function useSettled<T>(value: T, ms = 220): T {
  const [kept, keep] = useState(value);
  useEffect(() => { const t = setTimeout(() => keep(value), ms); return () => clearTimeout(t); }, [value, ms]);
  return kept;
}

/** How many days are left, and why the others are not. */
function Left({ c, order, repeats, failed }: { c: Check | undefined; order: Order; repeats: boolean; failed: string | null }) {
  if (failed) return <p className="note warn" role="alert">{failed}</p>;
  if (!c) return <p className="note" role="status">Counting the days…</p>;
  if (!c.dates) return null;
  const t = c.dates, out = t.left_out.reduce((n, x) => n + x.count, 0);
  return (
    <div className="prac-left" data-testid="practice-dates">
      <p><b>{int(repeats ? t.eligible : t.unseen)}</b> {repeats ? `${t.eligible === 1 ? "day" : "days"} can be drawn` : `${t.unseen === 1 ? "day" : "days"} you have not seen`}{order === "in_a_row" && t.runs !== null ? `, ${plural(t.runs, "place")} to start` : ""}.
        {t.seen + t.partly_seen > 0 && !repeats ? ` ${int(t.seen)} decided before${t.partly_seen ? `, ${int(t.partly_seen)} seen in part` : ""}.` : ""}</p>
      {out > 0 && (
        <details className="more"><summary>{int(out)} of the {int(t.stored)} stored days cannot be used</summary>
          <ul>{t.left_out.map((x) => <li key={x.reason}><b>{int(x.count)}</b> {x.words}</li>)}</ul>
          <p className="note">This is decided only from which minutes are stored, never from what the prices did.</p>
        </details>
      )}
      {c.series_words && <p className="note">{c.series_words}</p>}
    </div>
  );
}

const STATE: Record<SetRow["state"], string> = { in_progress: "Not finished", finished: "Finished", stopped: "Ended early" };

function Journal() {
  const q = useJournal(), nav = useNavigate();
  if (q.isError) return <Failed what="The earlier sets could not be read." error={q.error} again={() => q.refetch()} />;
  if (!q.data?.sets.length) return null;
  return (
    <section className="prac-journal" data-testid="practice-journal">
      <h2>Your sets</h2>
      <table>
        <thead><tr><th>Set</th><th className="r">Traded</th><th className="r">You</th><th className="r">Coin flip</th><th className="r">When</th></tr></thead>
        <tbody>{q.data.sets.map((s) => (
          <tr key={s.id} data-testid="practice-set" data-set={s.id} onClick={() => nav(`/practice/${s.id}`)}>
            <td><Link to={`/practice/${s.id}`} onClick={(e) => e.stopPropagation()}>{s.title}</Link>{s.state !== "finished" && <small>{STATE[s.state]}: {s.decided} of {s.count} decided</small>}</td>
            <td className="r">{s.traded}<small>{s.skipped ? `${s.skipped} skipped` : ""}</small></td>
            <td className="r" data-tone={(s.net ?? 0) > 0 ? "up" : (s.net ?? 0) < 0 ? "down" : undefined}>{s.net === null || !s.traded ? "–" : moneySigned(s.net)}</td>
            <td className="r">{s.coin_net === null || !s.traded ? "–" : moneySigned(s.coin_net)}</td>
            <td className="r">{whenShort(s.created)}</td>
          </tr>
        ))}</tbody>
      </table>
      <p className="note">After costs. The coin flip is the average of long and short on the days you traded.</p>
    </section>
  );
}

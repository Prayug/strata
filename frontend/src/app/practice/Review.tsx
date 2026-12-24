/* A finished set (or one that was ended early): the three questions, each with its own answer, then every day to open again. */
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Failed } from "@/components/common";
import { ApiError } from "@/lib/api";
import { date as longDate, int, moneySigned } from "@/pages/v12/format";
import { useRuleSets } from "../account/api";
import { EMPTY, fromRules, keepLast, lastRules, readSize, toRules, type Form } from "../account/form";
import { RulesForm } from "../account/RulesForm";
import { Fold } from "../Fold";
import { useAccountAnswer, useReview, useStart, type AccountAnswer, type PracticeSet, type Review, type RoundFact } from "./api";
import { CoinChart } from "../charts/CoinChart";
import "../account/account.css";
import "./practice.css";

const tone = (v: number | null | undefined) => (v ? (v > 0 ? "up" : "down") : undefined);
const CHOICE: Record<string, string> = { long: "Long", short: "Short", skip: "Skipped" };

export function ReviewPage({ set }: { set: PracticeSet }) {
  const q = useReview(set.id, set.rounds.length > 0, set.rounds.length);
  return (
    <div className="pg prac-review" data-testid="practice-review">
      <p className="lab-back"><Link to="/practice">All practice sets</Link></p>
      <h1 className="prac-name">{set.title}</h1>
      {!set.rounds.length ? <p className="lead">This set was ended before a decision.</p> : q.isError ? <Failed what="The review could not be calculated." error={q.error} again={() => q.refetch()} /> : !q.data ? <p className="find-none" role="status">Working out the coin flips…</p> : <Body set={set} r={q.data} />}
    </div>
  );
}

function Body({ set, r }: { set: PracticeSet; r: Review }) {
  const d = r.direction, k = r.skipping;
  return (
    <>
      <section className="prac-answer">
        <p className="lead" data-testid="review-lead">{d.lead}</p>
        {d.limits && <p className="note" data-testid="review-limits">{d.limits}</p>}
        <Again set={set} />
      </section>

      <section data-testid="review-direction">
        <h2>Did you pick better directions?</h2>
        {d.totals && d.coin ? (
          <div className="prac-two">
            <div>
              <p>{d.second}</p>
              <table className="prac-sums">
                <tbody>
                  {([["You", d.totals.yours], ["Always long", d.totals.long], ["Always short", d.totals.short], ["Coin flip, on average", d.totals.coin]] as [string, number][]).map(([name, v]) => (
                    <tr key={name} data-own={name === "You" || undefined}><th scope="row">{name}</th><td className="r" data-tone={tone(v)}>{moneySigned(v)}</td></tr>
                  ))}
                </tbody>
              </table>
              <p className="note">All four on the same {int(d.n)} {d.n === 1 ? "day" : "days"}, with the same stop, target and costs.</p>
              {d.difference && <Fold q="How far luck alone goes" plain><p className="note">{d.difference.method}</p></Fold>}
            </div>
            <CoinChart bins={d.coin.drawn.bins} of={d.coin.drawn.sets} what="coin-flip sets" title={`Where ${int(d.coin.drawn.sets)} sets of coin flips on the same days end`}
              marks={[["You", d.totals.yours], ["long", d.totals.long], ["short", d.totals.short]]} />
          </div>
        ) : null}
      </section>

      <section data-testid="review-skipping">
        <h2>Did skipping help?</h2>
        <p>{[k.lead, k.second].filter(Boolean).join(" ")}</p>
        {k.limits && k.skipped > 0 && <p className="note">{k.limits}</p>}
        {k.skipped > 0 && (
          <table className="prac-sums four">
            <thead><tr><th>If every trade were</th><th className="r">All {int(k.offered)} days</th><th className="r">Only the days you traded</th><th className="r">Skipping did</th></tr></thead>
            <tbody>{k.policies.map((p) => <tr key={p.id}><th scope="row">{p.id === "coin" ? "a coin flip" : p.id}</th><td className="r">{moneySigned(p.every_date)}</td><td className="r">{moneySigned(p.chosen_dates)}</td><td className="r" data-tone={tone(p.effect)}>{moneySigned(p.effect)}</td></tr>)}</tbody>
          </table>
        )}
      </section>

      <section data-testid="review-account">
        <h2>Would it survive your account rules?</h2>
        <Account set={set} />
      </section>

      <section data-testid="review-days">
        <h2>Every day</h2>
        <Days set={set} r={r} />
      </section>
      {set.drawn && <Drawn set={set} />}
    </>
  );
}

/** One press for the next set: the same rules, new hidden days. */
function Again({ set }: { set: PracticeSet }) {
  const nav = useNavigate(), start = useStart();
  return (
    <p className="prac-again">
      <button className="btn2 main" disabled={start.isPending || start.isSuccess} data-testid="practice-again"
        onClick={() => start.mutate({ settings: set.settings, count: set.count, order: set.order, allow_repeats: set.allow_repeats }, { onSuccess: (s) => nav(`/practice/${s.id}`) })}>{start.isPending || start.isSuccess ? "Drawing the days…" : `${set.count === 5 ? "Five" : set.count === 10 ? "Ten" : int(set.count)} more, same rules`}</button>
      <Link className="lnk quiet" to="/practice">Change the rules</Link>
      {start.isError && <span className="note warn" role="alert">{(start.error as ApiError).message}</span>}
    </p>
  );
}

const IN_ONE_BAR = "stop and target in one bar, stop counted";
/** What the owner's limits did on one day alone. */
const limitsOf = (x: NonNullable<AccountAnswer["days"]>[number]) => {
  const daily = x.would_break_daily_limit ? "Daily loss limit reached" : null;
  if (x.would_use_up_drawdown) return "Drawdown used up";
  if (x.drawdown_cannot_be_told) return `${daily ? `${daily}. ` : ""}Drawdown: cannot be told`;
  return daily ?? (x.would_break_daily_limit === null && x.would_use_up_drawdown === null ? "No such limit" : "Kept");
};

function Days({ set, r }: { set: PracticeSet; r: Review }) {
  const nav = useNavigate();
  const other = new Map(r.direction.pairs.map((p) => [p.n, p])), passed = new Map(r.skipping.skipped_dates.map((p) => [p.n, p]));
  const flag = (x: RoundFact) => (x.n === r.best && r.traded > 1 ? "Best" : x.n === r.worst && r.traded > 1 ? "Worst" : x.n === r.biggest_missed ? "Most missed" : null);
  return (
    <table className="prac-days">
      <thead><tr><th>Day</th><th>You</th><th className="r">Your result</th><th className="r">The other side</th><th /></tr></thead>
      <tbody>{set.rounds.map((x) => {
        const p = other.get(x.n), s = passed.get(x.n), rest = x.unknown.filter((side) => side !== x.choice);
        return (
          <tr key={x.n} onClick={() => nav(`/practice/${set.id}/${x.n}`)} data-testid="review-day" data-round={x.n}>
            <td><Link to={`/practice/${set.id}/${x.n}`} onClick={(e) => e.stopPropagation()}>{longDate(x.date)}</Link>{x.repeat && <small>seen before</small>}</td>
            <td>{x.choice ? CHOICE[x.choice] : "–"}</td>
            <td className="r" data-tone={x.choice === "skip" ? undefined : tone(x.net)}>{x.status === "no_result" ? "no result" : x.choice === "skip" ? "$0" : moneySigned(x.net)}{x.unknown.includes(x.choice as "long") && <small>{IN_ONE_BAR}</small>}</td>
            <td className="r">{p ? moneySigned(p.other) : s ? <>long {moneySigned(s.long)}, short {moneySigned(s.short)}</> : "–"}
              {rest.length > 0 && <small>{x.choice === "skip" ? `${rest.length === 2 ? "both" : rest[0]}: ` : ""}{IN_ONE_BAR}</small>}</td>
            <td className="r"><small>{flag(x)}</small></td>
          </tr>
        );
      })}</tbody>
    </table>
  );
}

function Drawn({ set }: { set: PracticeSet }) {
  const d = set.drawn!, out: { date: string; words?: string; reason?: string }[] = Array.isArray(d.left_out) ? d.left_out : [];
  return (
    <Fold q="How the days were drawn" plain testid="review-drawn">
      <p className="note">{d.words} That was before anything was shown, and it never looked at their prices, only at which minutes are stored.{d.seed != null && ` The seed was ${d.seed}. The same days come out of it again only while the same days can be used as then; days you have seen are left out unless you allow them.`}</p>
      {out.length > 0 && <p className="note">Left out: {out.map((x) => `${longDate(x.date)} (${(x.words ?? x.reason ?? "").replace(/\.$/, "").toLowerCase()})`).join("; ")}.</p>}
      {set.state === "stopped" && <p className="note">The days you did not decide stay hidden and can come again.</p>}
    </Fold>
  );
}

/* ------------------------------------------------------------------------------------------------ account rules */
function Account({ set }: { set: PracticeSet }) {
  const sets = useRuleSets();
  const first = lastRules() ?? sets.data?.saved[0]?.rules ?? sets.data?.examples[0]?.rules;
  const [form, setForm] = useState<Form | null>(null);
  const f = form ?? (first ? fromRules(first) : EMPTY);
  const [size, setSize] = useState("1"), [asked, setAsked] = useState<{ rules: Record<string, unknown>; size: number } | null>(null);
  const q = useAccountAnswer(set.id, asked), n = readSize(size);
  const now = JSON.stringify({ rules: toRules(f), size: n }), old = !!asked && JSON.stringify(asked) !== now;
  const go = () => { if (n === null) return; const rules = toRules(f); keepLast(rules); setAsked({ rules, size: n }); };
  if (!sets.data && !sets.isError) return <p className="note" role="status">Reading your rules…</p>;
  return (
    <div className="prac-rules">
      {q.data && <Answer a={q.data} old={old || q.isPlaceholderData} />}
      {q.isError && <p className="note warn" role="alert">{(q.error as Error).message}</p>}
      <RulesForm form={f} set={setForm} />
      <p className="set-do">
        <button className="btn2" disabled={q.isFetching || n === null || (!!asked && !old)} onClick={go} data-testid="practice-account-run">{q.isFetching ? "Following the account…" : asked ? "Use these rules" : "Check these rules"}</button>
        <label className="prac-size">Size <input value={size} onChange={(e) => setSize(e.target.value)} inputMode="decimal" aria-invalid={n === null || undefined} data-testid="practice-account-size" /> times {int(set.settings.contracts)} {set.settings.contracts === 1 ? "contract" : "contracts"}</label>
      </p>
    </div>
  );
}

function Answer({ a, old }: { a: AccountAnswer; old: boolean }) {
  return (
    <div className="prac-acct" data-old={old || undefined} data-testid="practice-account-answer">
      {old && <p className="note warn">These are still the figures of the rules before.</p>}
      <p><b>{a.lead}</b> {a.second}</p>
      {a.continuous && a.path && a.path.length > 0 && (
        <table className="prac-days">
          <thead><tr><th>Day</th><th className="r">Balance at the end</th><th className="r">It ends the account below</th></tr></thead>
          <tbody>{a.path.map((p) => <tr key={p.date}><td>{longDate(p.date)}{!p.traded && <small>no trade</small>}</td><td className="r">{plain(p.balance)}</td><td className="r">{p.threshold === null ? "–" : plain(p.threshold)}</td></tr>)}</tbody>
        </table>
      )}
      {!a.continuous && a.days && a.days.length > 0 && (
        <table className="prac-days">
          <thead><tr><th>Day</th><th className="r">Result</th><th className="r">Worst moment</th><th>Your limits, that day alone</th></tr></thead>
          <tbody>{a.days.map((x) => <tr key={x.n}><td>{longDate(x.date)}</td><td className="r" data-tone={tone(x.net)}>{moneySigned(x.net)}</td><td className="r">{moneySigned(x.worst_open)}</td>
            <td>{limitsOf(x)}</td></tr>)}</tbody>
        </table>
      )}
      {a.limits && <p className="note">{a.limits}</p>}
    </div>
  );
}
const plain = (x: number) => `$${x.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

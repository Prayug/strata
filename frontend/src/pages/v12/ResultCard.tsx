/* One result in a few lines, for an investigation (and anywhere a result is shown under its question).
   Props {id, card?, compact?}: an investigation hands over the card it got for the whole group in one request
   (useGroupCards); without `card` the card is asked for on its own (GET /api/lib/results/{id}/card).
   The question is shown by the page above the card. The card shows the answer, then at most one small picture, then "Open":
     a study      its figure ("50.9%" with "1,385 of 2,720 sessions") and the view model's one or two short sentences;
                  never the wording of what was counted (that is on the result's own page). The picture is one bar per
                  group or measure when there are three or more and the sentences do not already say each, or the spread
                  of a value measure, or one share year by year; otherwise none.
     a backtest   the answer sentence, one supporting line, and the account over the tested period.
   Compact: the answer and the link only. A withheld result shows why it is withheld and no figure.
   Titled: the card says which question it answers; one of several backtests run at once says the name it was given there
   instead ("A 1%"), because all of them carry the same question.
   Every figure and sentence is the server's (library.card_of over the stored record); nothing is calculated here. */
import { memo, useMemo } from "react";
import { Link } from "react-router-dom";
import { useCard, type Card } from "./api";
import Bars, { type BarItem } from "./charts/Bars";
import { Histogram } from "./charts/Histogram";
import { TimeSeries, type TSSeries } from "./charts/TimeSeries";
import { T } from "./theme";
import { levelOf, staleLine } from "@/app/stale";
import { isSimulatedSymbol } from "./format";
import { staleOf, staleWords } from "./ui";
import "./library.css";

/** Users r2 B1 (C-3) and A7: under a card's title, one line saying how out of date the stored result is, by the server's
    `stale.level` (absent: "May be out of date"), with the server's sentences behind "What changed"; and a SIMULATED marker
    when it was run on the developer sandbox's symbols. The card the server sends carries `stale` (library.card). */
function CardMarks({ c }: { c: Card }) {
  const raw = (c as Card & { stale?: unknown }).stale;
  const st = staleOf(raw);
  const sim = isSimulatedSymbol(c.symbol);
  if (!st && !sim) return null;
  const words = st ? staleWords(st) : "";
  return (
    <>
      {sim && <p><span className="card-sim" data-testid="card-simulated">SIMULATED market ({c.symbol}), not history</span></p>}
      {st && (
        <p className={`card-stale ${levelOf(raw)}`} data-testid="card-stale" data-level={levelOf(raw) ?? ""}>
          {staleLine(raw)}.{" "}
          {words && <details data-testid="card-stale-why"><summary>What changed</summary><p>{words}</p></details>}
        </p>
      )}
    </>
  );
}

function Picture({ p }: { p: NonNullable<Card["picture"]> }) {
  const bars = useMemo<BarItem[]>(
    () => (p.type === "bars" ? p.items.map((b, i) => ({ ...b, key: `b${i}`, color: T.neutral })) : []),
    [p],
  );
  const series = useMemo<TSSeries[]>(
    () => (p.type === "equity" ? [{ id: "account", name: "Account", color: T.neutral, points: p.points }] : []),
    [p],
  );
  return (
    <div className="v12-card-pic">
      <p className="v12-card-cap">{p.caption}</p>
      {p.type === "bars" && (
        <Bars items={bars} min={0} max={100} valueLabel="Share of sessions" testid="card-bars"
          orientation={p.orientation ?? "horizontal"} reference={p.reference ?? null} height={p.orientation === "vertical" ? 220 : undefined} />
      )}
      {p.type === "histogram" && (
        <Histogram edges={p.edges} counts={p.counts} kind="number" valueKind={p.value_kind} one="session" many="sessions" signed={false} testid="card-histogram" />
      )}
      {p.type === "equity" && <TimeSeries series={series} kind="money" wash height={200} testid="card-equity" />}
    </div>
  );
}

function CardBody({ c, compact, titled }: { c: Card; compact?: boolean; titled?: boolean }) {
  const open = <Link className="v12-action v12-card-open" to={`/r/${c.id}`} data-testid="card-open">Open</Link>;
  // one of several backtests run at once: they share their question, so the name it was given there is its title
  const title = c.batch?.label || c.title || c.question;
  // a backtest that made no trade (status "empty": every check passed) is no withheld result: `why` is its own headline
  if ((c.status as string) === "empty") {
    return (
      <div className={compact ? "v12-card compact" : "v12-card"} data-testid="result-card" data-status="empty">
        {titled && title && <p className="v12-card-title" data-testid="card-title">{title}</p>}
        {titled && c.subtitle && <p className="v12r-subtitle" data-testid="card-subtitle">{c.subtitle}</p>}
        <CardMarks c={c} />
        <p className="v12-card-why" data-testid="card-empty">No trades: {c.why || "no session met the entry conditions."} {open}</p>
      </div>
    );
  }
  if (c.status !== "confirmed") {
    return (
      <div className={compact ? "v12-card compact" : "v12-card"} data-testid="result-card" data-status="withheld">
        {titled && title && <p className="v12-card-title" data-testid="card-title">{title}</p>}
        {titled && c.subtitle && <p className="v12r-subtitle" data-testid="card-subtitle">{c.subtitle}</p>}
        <CardMarks c={c} />
        <p className="v12-card-why" data-testid="card-withheld">
          Withheld, so no figures are shown: {c.why || "a check of this result failed."} {open}
        </p>
      </div>
    );
  }
  const a = c.answer;
  const sentences = a.short.length ? a.short : a.lead ? [a.lead] : [];
  return (
    <div className={compact ? "v12-card compact" : "v12-card"} data-testid="result-card" data-kind={c.kind}>
      {titled && title && <p className={c.batch?.label ? "v12-card-title named" : "v12-card-title"} data-testid="card-title">{title}</p>}
        {titled && c.subtitle && <p className="v12r-subtitle" data-testid="card-subtitle">{c.subtitle}</p>}
      <CardMarks c={c} />
      {a.figure && (
        <p className="v12-card-hero" data-testid="card-figure">
          <span className="v">{a.figure.value}</span> <span className="c">{a.figure.caption}</span>
        </p>
      )}
      {sentences.length > 0 && (
        <div className={a.figure ? "v12-card-short" : undefined} data-testid="card-lead">
          {sentences.map((s, i) => <p key={i} className={compact ? "v12-card-lead compact" : "v12-card-lead"}>{s}</p>)}
        </div>
      )}
      {!compact && c.line && <p className="v12-card-sub" data-testid="card-line">{c.line}</p>}
      {!compact && c.picture && <Picture p={c.picture} />}
      <div className="v12-card-line">{open}</div>
    </div>
  );
}

/** `titled`: the card says which question it answers (a page that shows several results under one question asks for it). */
function ResultCardInner({ id, card, compact, titled }: { id: string; card?: Card | null; compact?: boolean; titled?: boolean }) {
  const r = useCard(id, !card);
  const c = card ?? r.data;
  if (c) return <CardBody c={c} compact={compact} titled={titled} />;
  const open = <Link className="v12-action v12-card-open" to={`/r/${id}`} data-testid="card-open">Open</Link>;
  if (r.isError) {
    const msg = r.error instanceof Error ? r.error.message : "";
    return (
      <div className="v12-card" data-testid="result-card">
        <p className="v12-problem" data-testid="card-missing">
          This result could not be read{msg ? ` (${msg.replace(/\.$/, "")})` : ""}. {open}
        </p>
      </div>
    );
  }
  return <div className="v12-card" data-testid="result-card"><p className="v12-empty" aria-busy="true">Reading the result…</p></div>;
}

/** Memoised: a card re-draws only when its id, its form or its data change. */
const ResultCard = memo(ResultCardInner);
export default ResultCard;
export { ResultCard };

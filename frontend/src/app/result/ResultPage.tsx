/* One result (/r/:id): the answer, what can be done with it, its charts, every day or trade behind it, and further down exactly
   what was calculated and where it came from. A withheld result never shows a figure, not even as raw text. */
import { Link, Navigate, useParams } from "react-router-dom";
import { ApiError } from "@/lib/api";
import { useResult, type ResultView } from "@/pages/v12/api";
import { int, makerWords, when } from "@/pages/v12/format";
import MissingPrices from "@/pages/v12/MissingPrices";
import { ResultBoundary } from "@/pages/results/ResultBoundary";
import FuturesResult from "@/pages/v13/FuturesResult";
import { useLabPageOf } from "@/pages/v13/discover/api";
import { Actions, Fold } from "./Actions";
import { Answer, entryHref } from "./Answer";
import { BacktestBody } from "./BacktestBody";
import { StudyBody } from "./StudyBody";
import "./result.css";

const hasDigit = (s: string | null | undefined) => !!s && /\d/.test(s);
const cap = (s: string) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);

export default function ResultPage() {
  const { id } = useParams();
  const q = useResult(id);
  const missing = q.isError && q.error instanceof ApiError && (q.error.status === 404 || q.error.status === 422);
  const lab = useLabPageOf(id, missing);   // a lab id (a finding, an investigation) has a page of its own
  if (missing && lab.data) return <Navigate replace to={lab.data} />;
  const v = q.data;
  return (
    <div className="pg res" data-testid="result">
      {missing ? (!lab.isFetching && (
        <div data-testid="result-missing">
          <h1 className="pg-h">There is no result called {id}</h1>
          <p className="pg-sub">It may have been made on another computer, or the link was cut short. Every saved result is in <Link to="/library">the library</Link>, which can also be searched by id.</p>
        </div>
      )) : q.isError ? (
        <div role="alert"><h1 className="pg-h">This result could not be read</h1><p className="pg-sub">{(q.error as Error).message} <button className="lnk" onClick={() => q.refetch()}>Try again</button></p></div>
      ) : !v ? <p className="note" aria-busy>Reading the result…</p> : (
        <ResultBoundary key={v.id} id={v.id} raw={`/api/lib/results/${encodeURIComponent(v.id)}`} back={{ href: "/library", label: "Open the library" }}>
          <Answer v={v} />
          <Actions v={v} />
          <Body v={v} />
          <Below v={v} />
        </ResultBoundary>
      )}
    </div>
  );
}

function Body({ v }: { v: ResultView }) {
  if (v.status !== "confirmed" && (v as any).asset_class !== "future") return <Withheld v={v} />;
  if ((v as any).asset_class === "future") return <div className="v8 v12 fold-in shown"><FuturesResult view={v as any} /></div>;
  return v.kind === "study" ? <StudyBody v={v} /> : <BacktestBody v={v} />;
}

/** Why no figure is shown, and what can be done about it. */
function Withheld({ v }: { v: ResultView }) {
  const c = v.coverage ?? v.backtest?.coverage ?? null;
  const missing = v.kind === "backtest" && !!c && c.pairs_missing > 0;
  const seen = new Set<string>();
  const failed = (v.check?.failed ?? []).filter((f) => {
    if (!f.name || hasDigit(f.name) || seen.has(f.name) || (missing && f.name === "coverage")) return false;
    seen.add(f.name);
    return true;
  });
  return (
    <div className="withheld" data-testid="withheld">
      {!missing && <p>Every result is calculated twice, by two separate programs. When they do not agree, or a check on the trades fails, the figures are kept back rather than shown with a warning.</p>}
      {failed.length > 0 && <ul>{failed.map((f) => <li key={f.name}>{cap(f.name)}{f.detail && !hasDigit(f.detail) ? `: ${f.detail}` : ""}</li>)}</ul>}
      {(v.notes ?? []).filter((n) => !hasDigit(n)).map((n) => <p key={n}>{n}</p>)}
      {missing && <div className="v8 v12"><MissingPrices id={v.id} /></div>}
    </div>
  );
}

/** Exactly what was calculated, and where it came from. */
function Below({ v }: { v: ResultView }) {
  const line = v.check?.line ?? "";
  const n = v.neighbours, asked = v.asked_again ?? [];
  const parts = v.parts ?? [], given = v.assumptions ?? [], rules = v.conventions ?? [], notes = v.status === "confirmed" ? v.notes ?? [] : [];
  const links: [string, { ref: string; href: string; title: string }[]][] = [
    ["Before this", n?.previous ? [n.previous] : []], ["After this", n?.next ? [n.next] : []], ["Built on", n?.uses ?? []], ["Used by", n?.used_by ?? []],
  ];
  return (
    <div className="folds">
      <Fold q="Exactly what was calculated" testid="calculated">
        <div className="exact">
          {v.reading && <p>{v.reading}</p>}
          {parts.length > 0 && <dl className="parts" data-testid="parts">{parts.map((p, i) => <div key={i}><dt>{cap(p.role || p.path)}</dt><dd>{cap(p.text)}</dd></div>)}</dl>}
          {given.length > 0 && <><h3>Taken as given</h3><ul>{given.map((a, i) => <li key={i}>{cap(a)}</li>)}</ul></>}
          {rules.length > 0 && <><h3>How prices and days are counted</h3><ul>{rules.map((a, i) => <li key={i}>{a}</li>)}</ul></>}
          {v.kind === "backtest" && notes.length > 0 && <><h3>Notes from the calculation</h3><ul>{notes.map((a, i) => <li key={i}>{a}</li>)}</ul></>}
          <details className="more" data-testid="plan-json"><summary>The plan as text</summary><pre>{JSON.stringify(v.plan ?? {}, null, 2)}</pre></details>
        </div>
      </Fold>
      <Fold q="Where this came from" testid="provenance">
        <div className="exact">
          <p>{v.source && v.source !== "not_recorded" ? cap(makerWords(v.source)) : "Who made it was not recorded"}, {when(v.created)}{v.engine_version ? `, calculation version ${v.engine_version}` : ""}. Its id is <code data-testid="result-id">{v.id}</code>.</p>
          {asked.length > 0 && <p data-testid="asked-again">The same question was asked again {asked.length === 1 ? "once" : `${int(asked.length)} times`} since, last on {when(asked[asked.length - 1].created)}, and answered from this saved result.</p>}
          {n?.group && <p data-testid="group-link">{n.group.how === "time" ? "Saved within half an hour of " : "Part of "}<Link to={`/i/${n.group.id}`}>{n.group.how === "time" ? `${Math.max(0, n.group.count - 1)} other${n.group.count === 2 ? "" : "s"}` : n.group.title ?? n.group.label}</Link>.</p>}
          <dl className="parts">{links.filter(([, es]) => es.length).map(([k, es]) => <div key={k}><dt>{k}</dt><dd>{es.map((e) => <Link key={e.ref} to={entryHref(e as any)}>{e.title || e.ref}</Link>)}</dd></div>)}</dl>
        </div>
      </Fold>
      {line && <p className="checked" data-testid="check-line">{/^(checked|not)\b/i.test(line) ? line : `Checked: ${line}`}</p>}
    </div>
  );
}

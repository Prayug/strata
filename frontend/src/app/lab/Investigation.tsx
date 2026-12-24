/* One investigation asked from the app (/discover?investigation=<id>), as its own record says: the question, the conclusion as the lab
   wrote it, then each idea with what was written down before the test, its settings and the finding it produced. */
import { Link } from "react-router-dom";
import { Failed } from "@/components/common";
import { Prose, Section, Empty } from "@/pages/v12/ui";
import { int, plural, when, duration } from "@/pages/v12/format";
import { useInvestigation, type InvestigationFull } from "./api";
import { listAddress } from "./Finding";
import { axisWords, axisValue, pval } from "./words";

export function Investigation({ id }: { id: string }) {
  const q = useInvestigation(id);
  return (
    <div className="pg lab" data-testid="discover-investigation">
      <p className="lab-back"><Link to={listAddress()}>All lab findings</Link></p>
      {q.isError ? <Failed what="This investigation could not be read." error={q.error} again={() => q.refetch()} /> : !q.data ? <p className="find-none" role="status">Reading the investigation…</p> : <Body d={q.data} />}
    </div>
  );
}

function Body({ d }: { d: InvestigationFull }) {
  const b = d.budget ?? {};
  const intact = d.record?.intact;
  const findingOf = (name: string) => d.conclusion?.findings?.find((f) => f === `${d.id}-${name}`);
  return (
    <>
      <header>
        <h1 className="pg-h">{d.question || d.title}</h1>
        <p className="pg-sub">Asked {when(d.started)}</p>
        {d.synthetic && <p className="lab-synth">Tested on made-up prices: its figures describe no market.</p>}
      </header>
      <section className="lab-lead">
        <p className="lead" data-testid="dv-inv-answer">
          {d.conclusion ? firstLines(d.conclusion.summary)
            : d.refused ? <span data-testid="dv-inv-refused">Refused: {d.refused.reason ?? "no reason was recorded"}.{d.refused.time ? ` Recorded ${when(d.refused.time)}.` : ""} Nothing was evaluated, so there are no figures.</span>
            : "Not concluded yet: its families are recorded below, but no finding has been written."}
        </p>
        <p className="note">
          Used {plural(b.configurations_used ?? 0, "evaluation")} of the {int(d.limits?.configurations)} allowed{d.evaluated ? ` (${plural(d.evaluated.configurations, "distinct configuration")}: a configuration evaluated again, or on validation, counts once more)` : ""}, {plural(d.families.length, "family", "families")} of {int(d.limits?.families)},
          {" "}{duration(b.seconds_used)} of {duration(d.limits?.seconds)} of calculation. {plural(d.candidates.length, "candidate")} taken to validation; {plural(d.holdouts.length, "holdout")} spent.
          {" "}Its own record (append-only, hash-chained) {intact === true ? "checks intact" : intact === false ? "does NOT check intact" : "was not checked"}.
        </p>
      </section>
      <div className="v8 v12">

      <Section q="What did it try?" ruled testid="dv-inv-families">
        {d.refused?.families.length ? (
          <div data-testid="dv-inv-preregistered">
            {d.refused.families.map((f, i) => (
              <div className="dv-family" key={`${f.name}-${i}`}>
                <h3>{f.name}<span className="mute"> · refused, not run</span></h3>
                <Prose>
                  <p>{f.hypothesis}</p>
                  <p className="dv-small"><b>Why it might work:</b> {f.mechanism} <b>What would refute it:</b> {f.refutation}</p>
                  <p className="dv-small">Pre-registered {when(f.time)}; refused because {f.reason}.</p>
                  <details className="dv-details"><summary>The rule and grid as they were asked for</summary><pre>{JSON.stringify({ base: f.base, grid: f.grid }, null, 1)}</pre></details>
                </Prose>
              </div>
            ))}
          </div>
        ) : null}
        {!d.families.length ? (d.refused?.families.length ? null : <Empty>No hypothesis family was run in this investigation.</Empty>) : d.families.map((f) => {
          const fid = findingOf(f.name);
          const fp: any = f.family_p;
          const spa = typeof fp === "number" ? fp : fp?.spa_p;
          return (
            <div className="dv-family" key={f.name} data-testid="dv-inv-family">
              <h3>{f.name}{d.conclusion?.classes?.[f.name] ? <span className="mute"> · {d.conclusion.classes[f.name]}</span> : null}</h3>
              <Prose>
                <p>{f.hypothesis}</p>
                <p className="dv-small"><b>Why it might work:</b> {f.mechanism} <b>What would refute it:</b> {f.refutation}</p>
                <p className="dv-small">
                  {plural(f.configurations ?? 0, "configuration")} ({int(f.positive_after_costs)} positive after costs on development{f.invalid ? `, ${int(f.invalid)} not valid` : ""}) over{" "}
                  {Object.entries(f.axes ?? {}).map(([k, v]) => `${axisWords(k, f.base)} ${(v as unknown[]).map((x) => axisValue(k, x)).join(" / ")}`).join("; ")}.
                  {spa != null ? ` Family-wise chance of a best this good by luck of the search: ${pval(spa)}.` : ""}
                  {f.centre ? ` Reported configuration: ${f.centre.which ?? "its centre"}.` : ""}
                </p>
                {fid ? <p><Link className="v12-action" to={`/discover?finding=${encodeURIComponent(fid)}`}>The finding and its full record</Link></p> : <p className="dv-small">No finding was written for this family.</p>}
              </Prose>
            </div>
          );
        })}
      </Section>

      {d.conclusion && (
        <Section q="What did the lab conclude, word for word?">
          <Prose><pre className="dv-pre" data-testid="dv-inv-summary">{d.conclusion.summary}</pre></Prose>
        </Section>
      )}
      </div>
    </>
  );
}

/** The summary's first line is the counts; the closing lines say what remains. The page leads with the closing judgement. */
function firstLines(s: string): string {
  const lines = s.split("\n").filter(Boolean);
  const tail = lines.filter((l) => /^(Nothing remains|What remains)/.test(l));
  return (tail[0] ?? lines[0] ?? "").trim();
}

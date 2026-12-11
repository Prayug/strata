// V13 /discover?investigation=<id>: one bounded investigation as its own record says: the question, the budget used, the
// conclusion as the lab wrote it, then each hypothesis family with its pre-registration, its grid and the finding it produced.
import { Link } from "react-router-dom";
import { Page, Prose, Section, Problem, Loading, Empty } from "@/pages/v12/ui";
import { int, plural, when, duration } from "@/pages/v12/format";
import { useInvestigation, type InvestigationFull } from "./api";
import { axisWords, axisValue, pval } from "./words";

export function InvestigationView({ id }: { id: string }) {
  const q = useInvestigation(id);
  return (
    <Page testid="discover-investigation">
      <p className="dv-back"><Link to="/discover">← Everything the lab has tried</Link></p>
      {q.isError ? <Problem error={q.error} what="Go back to the list and open another investigation." />
        : <Loading loading={q.isLoading} text="Reading the investigation's record…">{q.data && <Body d={q.data} />}</Loading>}
    </Page>
  );
}

function Body({ d }: { d: InvestigationFull }) {
  const b = d.budget ?? {};
  const intact = d.record?.intact;
  const findingOf = (name: string) => d.conclusion?.findings?.find((f) => f === `${d.id}-${name}`);
  return (
    <>
      <Prose>
        <div className="kicker mb-3">Investigation · {when(d.started)}{d.synthetic ? " · synthetic data" : ""}</div>
        <h1 className="display dv-h1">{d.question || d.title}</h1>
        {d.synthetic && <p className="dv-synth">This investigation ran on SYNTHETIC bars: none of its figures describe a market.</p>}
        <p className="lede mt-4" data-testid="dv-inv-answer">
          {d.conclusion ? firstLines(d.conclusion.summary)
            : d.refused ? <span data-testid="dv-inv-refused">Refused: {d.refused.reason ?? "no reason was recorded"}.{d.refused.time ? ` Recorded ${when(d.refused.time)}.` : ""} Nothing was evaluated, so there are no figures.</span>
            : "Not concluded yet: its families are recorded below, but no finding has been written."}
        </p>
        <p className="dv-small">
          Used {plural(b.configurations_used ?? 0, "evaluation")} of the {int(d.limits?.configurations)} allowed{d.evaluated ? ` (${plural(d.evaluated.configurations, "distinct configuration")}: a configuration evaluated again, or on validation, counts once more)` : ""}, {plural(d.families.length, "family", "families")} of {int(d.limits?.families)},
          {" "}{duration(b.seconds_used)} of {duration(d.limits?.seconds)} of calculation. {plural(d.candidates.length, "candidate")} taken to validation; {plural(d.holdouts.length, "holdout")} spent.
          {" "}Its own record (append-only, hash-chained) {intact === true ? "checks intact" : intact === false ? "does NOT check intact" : "was not checked"}.
        </p>
      </Prose>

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
    </>
  );
}

/** The summary's first line is the counts; the closing lines say what remains. The page leads with the closing judgement. */
function firstLines(s: string): string {
  const lines = s.split("\n").filter(Boolean);
  const tail = lines.filter((l) => /^(Nothing remains|What remains)/.test(l));
  return (tail[0] ?? lines[0] ?? "").trim();
}

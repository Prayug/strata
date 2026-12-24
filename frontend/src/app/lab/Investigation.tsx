/* One investigation asked from the app (/discover?investigation=<id>): the question, how its ideas ended, then each idea with what was
   written down before its test. The lab's own words and its budget stand in the parts that open. */
import { Link } from "react-router-dom";
import { Failed } from "@/components/common";
import { duration, int, plural, when } from "@/pages/v12/format";
import { Fold } from "../Fold";
import { useInvestigation, type InvestigationFull, type Verdict } from "./api";
import { listAddress } from "./Finding";
import { axisValue, axisWords, pval } from "./words";

const WAYS: [Verdict, string, string][] = [
  ["held", "held up on years it had not seen", "held up on years they had not seen"],
  ["promising", "made money on later years too, which is no proof yet", "made money on later years too, which is no proof yet"],
  ["lead", "is worth another look and nothing more", "are worth another look and nothing more"],
  ["open", "could not be decided", "could not be decided"],
  ["failed", "did not hold up", "did not hold up"],
];

/** The investigation in one sentence, from how each idea ended. */
export function answered(families: { verdict: Verdict | null }[]): string {
  const tried = families.filter((f) => f.verdict), n = tried.length;
  if (!n) return "None of its ideas has been judged yet.";
  const parts = WAYS.map(([k, one, more]) => ({ c: tried.filter((f) => f.verdict === k).length, one, more })).filter((x) => x.c);
  if (parts.length === 1) return n === 1 ? `The one idea it tried ${parts[0].one}.` : `All ${n} ideas it tried ${parts[0].more}.`.replace("All 2 ideas", "Both ideas");
  return `It tried ${n} ideas: ${parts.map((x) => `${x.c} ${x.c === 1 ? x.one : x.more}`).join("; ")}.`;
}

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
  const b = d.budget ?? {}, intact = d.record?.intact, refused = d.refused;
  const findingOf = (name: string) => d.conclusion?.findings?.find((f) => f === `${d.id}-${name}`);
  return (
    <>
      <header>
        <h1 className="lab-name">{d.question || d.title}</h1>
        <p className="note">Asked {when(d.started)}</p>
        {d.synthetic && <p className="lab-synth">Tested on made-up prices: its figures describe no market.</p>}
      </header>
      <section className="lab-lead">
        <p className="lead" data-testid="dv-inv-answer">
          {d.conclusion ? answered(d.families) : refused ? <span data-testid="dv-inv-refused">It was refused: {refused.reason ?? "no reason was recorded"}.</span> : "It has not finished: no idea has been judged yet."}
        </p>
        {refused && !d.conclusion && <p className="second">Nothing was tested, so there are no figures.{refused.time ? ` Refused ${when(refused.time)}.` : ""}</p>}
        {d.conclusion && <p className="second">This is what past prices did after the lab’s costs. It is not a forecast.{d.holdouts.length === 0 ? " The last years, kept aside, were not looked at." : ""}</p>}
      </section>
      <section className="lab-inv" data-testid="dv-inv-families">
        <h2>{refused?.families.length ? "What was written down" : "What it tried"}</h2>
        {refused?.families.map((f, i) => (
          <article className="lab-idea" key={`${f.name}-${i}`} data-testid="dv-inv-preregistered">
            <h3>{f.hypothesis}</h3><p className="end">Refused, not tested</p>
            <Before mechanism={f.mechanism} refutation={f.refutation} />
            <p className="note">Written down {when(f.time)}. Refused because {f.reason}.</p>
            <details className="more"><summary>The rule and its settings as they were asked for</summary><pre className="dv-pre">{JSON.stringify({ base: f.base, grid: f.grid }, null, 1)}</pre></details>
          </article>
        ))}
        {!d.families.length && !refused?.families.length && <p className="find-none">No idea was tested in this investigation.</p>}
        {d.families.map((f) => {
          const fid = findingOf(f.name), p: any = f.family_p, luck = typeof p === "number" ? p : p?.spa_p;
          const settings = Object.entries(f.axes ?? {}).map(([k, v]) => `${axisWords(k, f.base)} ${(v as unknown[]).map((x) => axisValue(k, x)).join(" / ")}`).join("; ");
          return (
            <article className="lab-idea" key={f.name} data-testid="dv-inv-family" data-verdict={f.verdict ?? "none"}>
              <h3>{f.hypothesis}</h3><p className="end">{f.verdict_words}</p>
              <Before mechanism={f.mechanism} refutation={f.refutation} />
              <p className="note">
                {plural(f.configurations ?? 0, "setting")} tried{settings ? `: ${settings}` : ""}. {int(f.positive_after_costs)} made money after costs on the years it was built on{f.invalid ? `; ${int(f.invalid)} could not be tested` : ""}.
                {luck != null ? ` Chance that the best of so many tries looks this good by luck: ${pval(luck)}.` : ""}
              </p>
              {fid && <p className="more"><Link to={`/discover?finding=${encodeURIComponent(fid)}`}>Its result, with every figure</Link></p>}
            </article>
          );
        })}
      </section>
      <Fold q="How much was searched, and whether the record is whole" plain>
        <p className="note">
          {plural(b.configurations_used ?? 0, "evaluation")} of the {int(d.limits?.configurations)} allowed{d.evaluated ? ` (${plural(d.evaluated.configurations, "different setting")}; one tested again, or on later years, counts again)` : ""}, {plural(d.families.length, "idea")} of {int(d.limits?.families)},
          {" "}{duration(b.seconds_used)} of {duration(d.limits?.seconds)} of calculation. {plural(d.candidates.length, "idea")} went on to later years; the years kept aside were opened {d.holdouts.length === 0 ? "for none" : `for ${int(d.holdouts.length)}`}.
        </p>
        <p className="note">Its record can only be added to, and each entry is sealed by the one after it. {intact === true ? "Checked now: nothing in it was changed." : intact === false ? <b className="warn">Checked now: something in it was changed afterwards.</b> : "It was not checked."}</p>
      </Fold>
      {d.conclusion && <Fold q="The lab’s own conclusion, word for word" plain><pre className="dv-pre" data-testid="dv-inv-summary">{d.conclusion.summary}</pre></Fold>}
    </>
  );
}

/** What was written down before the test, so that the result could not choose its own reasons. */
const Before = ({ mechanism, refutation }: { mechanism: string; refutation: string }) => (
  <p className="note">Written down before the test. Why it might work: {lower(mechanism)} What would refute it: {lower(refutation)}</p>
);
const lower = (s: string) => (/^[A-Z][a-z]/.test(s) ? s[0].toLowerCase() + s.slice(1) : s);

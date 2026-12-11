// V13 /discover?finding=<id>: one finding of the research lab in full. The answer first (its class and why), then what supports it
// (each split side by side, years, costs, the family's neighbourhood, the search behind it), then what limits it.
import { useState } from "react";
import { Link } from "react-router-dom";
import { Page, Prose, Section, Problem, Loading, Table, type Column } from "@/pages/v12/ui";
import { Bars } from "@/pages/v12/charts/Bars";
import { TimeSeries } from "@/pages/v12/charts/TimeSeries";
import { seriesColor, T, alpha } from "@/pages/v12/theme";
import { int, share, num, dateRange, when, plural } from "@/pages/v12/format";
import { useFinding, useRerun, useSpendHoldout, type FindingFull, type SplitFigures, type Heatmap, type RerunOutcome } from "./api";
import { bp, bpRange, fig, figRange, pval, per10k, ruleWords, axisWords, axisValue, SPLIT_WORD, trades } from "./words";

const LEG = "Figures shown are one leg: everything in this section is the leg the team's finding names, not the market-neutral pair (the harness cannot evaluate the pair; its own figures are in the first table of “How did it do on each part of the history?” and in the reasons). ";

/** What would move a finding of each class, in the protocol's own terms (LAB_PROTOCOL.md, "Classes"). */
const NEXT: Record<string, string> = {
  Rejected: "Nothing in this record: a rejected idea stays rejected. A new hypothesis with a different mechanism would be a new family, tested from the start.",
  Inconclusive: "More trades on development (at least 100), or a family whose best configuration passes the family-wise correction. Searching the same family harder does not help: every configuration tried is counted.",
  Exploratory: "Passing the neighbourhood rule (a plateau, not a spike) and staying positive at doubled costs, then a registered candidate evaluated once on validation.",
  "Promising but unvalidated": "Its one holdout evaluation: the same sign, with an interval that includes the validation estimate. The holdout can be spent once, below.",
  "Survived historical validation": "Only time: a frozen candidate tracked on sessions after 10 December 2026, which no one has seen.",
  "Awaiting prospective validation": "The prospective record as it accumulates on sessions after 10 December 2026.",
};

export function FindingView({ id }: { id: string }) {
  const q = useFinding(id);
  // final walk D9: the list keeps its filter and search in the address and its place in the tab's storage when a finding is opened
  // (Discover.tsx, key "strata.discover.list"); this link goes back to that same address, where the list gives the place back
  let back = "/discover";
  try { const s = JSON.parse(sessionStorage.getItem("strata.discover.list") ?? "{}").search; if (typeof s === "string" && s.startsWith("?") && !s.includes("finding=")) back += s; } catch { /* storage refused: the whole list */ }
  return (
    <Page testid="discover-finding">
      <p className="dv-back"><Link to={back} data-testid="dv-back">← Everything the lab has tried</Link></p>
      {q.isError ? <Problem error={q.error} what="Go back to the list and open another finding, or check that Strata's engine is running." />
        : <Loading loading={q.isLoading} text="Reading the finding and its figures…">{q.data && <Body f={q.data} />}</Loading>}
    </Page>
  );
}

function Body({ f }: { f: FindingFull }) {
  const r = f.record;
  const dev = f.splits.find((s) => s.split === "development");
  const val = f.splits.find((s) => s.split === "validation");
  const ho = f.splits.find((s) => s.split === "holdout");
  const synthetic = !!r.synthetic_data || String(dev?.data_fingerprint ?? "").startsWith("synthetic:");
  const reasons: string[] = r.classification_reasons ?? [];
  // contract C-A: every figure in its own unit, as the server gives it (an options plan's figures are dollars per trade)
  const unit = f.unit ?? dev?.unit ?? "bp";
  const usdUnit = unit === "usd";
  return (
    <>
      <Prose>
        <div className="kicker mb-3">{r.classification}{f.reversed_in_validation ? <b data-testid="dv-reversed"> · reversed in validation</b> : null} · {r.investigation ? "from an investigation" : `${r.family}${r.team ? ` · ${r.team}` : ""}`}</div>
        <h1 className="display dv-h1">{r.hypothesis}</h1>
        <p className="dv-small">The hypothesis as its family registered it before the test; the one configuration these figures belong to is under “The rule” below.</p>
        {synthetic && <p className="dv-synth" data-testid="dv-synthetic">This finding was calculated on SYNTHETIC bars: its figures describe no market.</p>}
        {f.pair && <PairNote f={f} />}
        {f.listed?.merged_into && <p className="dv-small" data-testid="dv-merged-into">The list shows this finding as one row with{" "}
          <Link className="v12-action" to={`/discover?finding=${encodeURIComponent(f.listed.merged_into)}`}>{f.listed.merged_into}</Link>: both record the same
          configuration on each part of the history, with the same class and the same figures.</p>}
        {!f.listed?.merged_into && (f.listed?.also_recorded_as.length ?? 0) > 0 && <p className="dv-small" data-testid="dv-also-recorded">Also recorded as{" "}
          {f.listed!.also_recorded_as.map((x, i) => <span key={x}>{i ? ", " : ""}<Link className="v12-action" to={`/discover?finding=${encodeURIComponent(x)}`}>{x}</Link></span>)}{" "}
          (the same configuration and figures, listed as this one row).</p>}
        <p className="lede mt-4" data-testid="dv-answer">
          {r.classification}{reasons.length ? `, because ${reasons.map(tidyReason).join("; ")}` : ""}.{" "}
          {f.pair?.development && <>On development the pair{f.pair.pair ? ` (${f.pair.pair})` : ""} made {bp(f.pair.development.mean_bp)} per trade after costs over {trades(f.pair.development.trades)}, 95% interval {bpRange(f.pair.development.ci)}; the leg whose figures follow:{" "}</>}
          {dev && <>On development{dev.first && dev.last ? ` (${dateRange(dev.first, dev.last)}${dev.period_basis === "protocol_split" ? ", the split's bounds" : ""})` : ""} {f.pair ? "the one leg" : "the rule"} made {fig(dev.mean ?? dev.mean_bp, unit)} per trade after costs over {trades(dev.trades)}, 95% interval {figRange(dev.ci ?? dev.ci_bp, unit)}.</>}{" "}
          {val ? <>On validation it made {fig(val.mean ?? val.mean_bp, unit)} per trade over {trades(val.trades)} (interval {figRange(val.ci ?? val.ci_bp, unit)}).</>
            : f.validation === "refused" ? <span data-testid="dv-validation-refused">Its validation was attempted and refused before it produced a figure: {f.validation_reason ?? "the record gives no reason"}.</span>
            : <>It was not taken to validation.</>}{" "}
          {ho ? <>On its one holdout evaluation: {fig(ho.mean ?? ho.mean_bp, unit)} over {trades(ho.trades)}.</> : null}
        </p>
        <p className="dv-small" data-testid="dv-unit">{usdUnit
          ? "This is an options plan: its figures are dollars of net profit per trade, after the plan's commissions and slippage, from the plan engine's own backtest of each part of the history. "
          : "Figures are basis points of the amount traded, after the protocol's costs: 1 bp is $1 per $10,000. "}These are simulated trades on recorded history; this is what the recorded history did under these rules, not a forecast.</p>
        {/* recheck D: an options finding's record carries the share engine's standard text (bar fills, bp of notional, 2x/4x, no overnight
            position), which is not how an options plan is filled or charged: it is named for what it is, not shown as this plan's */}
        {r.execution_assumptions && usdUnit && <p className="dv-small" data-testid="dv-execution">{OPTIONS_EXECUTION_WORDS}</p>}
        {r.execution_assumptions && !usdUnit && <p className="dv-small" data-testid="dv-execution"><b>How trades are filled and what they cost.</b> {r.execution_assumptions}
          {r.rules && (!r.rules.kind || r.rules.kind === "intraday") ? " Fills are at recorded bar prices (an open, a stop or target level, the last close), not at a bid or an ask, so the cost per side is the whole allowance for the spread, commission and slippage: nothing else is charged." : ""}</p>}
      </Prose>

      <Section q="What was the idea, exactly?" ruled>
        <Prose>
          <p><b>Why it might work.</b> {r.mechanism || "No mechanism was recorded."}</p>
          {r.refutation && <p><b>What would refute it</b> (written before the test). {r.refutation}</p>}
          {f.pair ? <p data-testid="dv-pair-rule"><b>The rule.</b> A market-neutral pair{f.pair.pair ? ` of ${f.pair.pair.split("-").join(" and ")}` : ""}: two registered legs traded as one strategy{f.pair.leg_ids?.length ? ` (the legs' evaluations ${f.pair.leg_ids.join(" and ")})` : ""}.
            The leg whose figures are in the sections below: {ruleWords(r.rules)}</p>
            : <p><b>The rule.</b> {ruleWords(r.rules)}</p>}
          <details className="dv-details"><summary>The rule as the lab stores it</summary><pre>{JSON.stringify(r.rules, null, 1)}</pre></details>
          {r.investigation && <p className="dv-small">From the investigation <Link className="v12-action" to={`/discover?investigation=${encodeURIComponent(r.investigation)}`}>{r.investigation_title || r.investigation}</Link>.</p>}
        </Prose>
      </Section>

      <Section q="How did it do on each part of the history?" lede="Development is where the rule was chosen; validation was seen once, after it was registered; the holdout is evaluated at most once, by your decision." testid="dv-splits">
        {f.pair && <PairTable f={f} />}
        {f.pair && <Prose><p className="dv-small" data-testid="dv-leg-caption"><b>One leg, not the pair.</b> {LEG}</p></Prose>}
        {usdUnit ? <OptionsSplitTable splits={f.splits} /> : <SplitTable splits={f.splits} />}
        <Prose><p className="dv-small">{usdUnit
          ? "For an options plan the record holds no figure against the market's drift, no random-entry placebo and no doubled or quadrupled costs in this form; the interval and the p-value are the plan engine's own (Student's t over the trades)."
          : drift(dev, val)}</p></Prose>
      </Section>

      {f.charts.per_year.length > 0 && (
        <Section q="Was it the same every year?" lede={(f.pair ? LEG : "") + yearsLede(f)} testid="dv-years">
          <Bars kind="number" signed valueLabel={`Mean per trade (${usdUnit ? "$" : "bp"})`} format={(v) => fig(v, unit)}
            items={f.charts.per_year.map((y) => ({ key: `${y.split}-${y.year}`, label: `${y.year} · ${SPLIT_WORD[y.split] ?? y.split} · ${trades(y.trades)}`, value: y.mean_bp }))} />
        </Section>
      )}

      {f.charts.cumulative.length > 0 && (
        <Section q="How did the result build up?" lede={`${f.pair ? LEG : ""}The running total of net ${usdUnit ? "dollars" : "basis points"} over ${f.charts.cumulative.map((c) => `${int(c.sessions)} ${c.split} sessions`).join(" and ")} (a session without a trade adds nothing). Each part of the history starts from zero.`} testid="dv-cumulative">
          {/* users r2 A15: a series without a session calendar carries session numbers, which a time axis reads as seconds after
              1 January 1970 ("31 Dec 1969, 19:08"); only dated series are drawn, and the others are said in words */}
          {f.charts.cumulative.some((c) => c.x_kind === "date") && (
            <TimeSeries kind="number" format={(v) => fig(v, unit, 0)} axisFormat={(v) => num(v, 0)} zeroLine xLabel="Session date"
              series={f.charts.cumulative.map((c, i) => ({ c, i })).filter(({ c }) => c.x_kind === "date").map(({ c, i }) => ({ id: c.split, name: SPLIT_WORD[c.split] ?? c.split, color: seriesColor(i) ?? T.neutral,
                                                            points: c.x.map((x, j) => [x, (c.y ?? c.y_bp ?? [])[j]] as [string | number, number]) }))} />
          )}
          {f.charts.cumulative.filter((c) => c.x_kind !== "date").map((c) => (
            <Prose key={c.split}><p className="dv-small" data-testid="dv-cumulative-undated">{SPLIT_WORD[c.split] ?? c.split}: no session calendar is stored with this record, so its running total is not drawn against dates; over its {int(c.sessions)} sessions it ended at {fig((c.y ?? c.y_bp ?? []).at(-1), c.unit ?? unit, 0)}.</p></Prose>
          ))}
        </Section>
      )}

      <Section q="Does it survive worse execution?" testid="dv-costs" lede={f.pair ? LEG : undefined}>
        <Prose>
          {usdUnit ? <p data-testid="dv-costs-options">The record holds no doubled- or quadrupled-cost evaluation of this options plan in the form this page shows, so this section has no figures.</p>
            : dev ? <p>At the protocol's costs it made {bp(dev.mean_bp)} per trade on development; at doubled costs {bp(dev.mean_bp_2x)}; at four times the costs {bp(dev.mean_bp_4x)}.
            {val ? <> On validation: {bp(val.mean_bp)}, {bp(val.mean_bp_2x)} and {bp(val.mean_bp_4x)}.</> : null}
            {" "}{typeof dev.mean_bp_2x !== "number" ? "" : dev.mean_bp_2x > 0 ? "It stays positive at doubled costs on development." : "It does not stay positive at doubled costs on development, so it cannot be more than exploratory."}
            {dev.mean_bp_optimistic != null && dev.mean_bp_optimistic !== dev.mean_bp ? <> If every bar that touched both stop and target had reached the target first, development would read {bp(dev.mean_bp_optimistic)} (the recorded figure assumes the stop).</> : null}</p>
            : <p>No development figures are recorded for this finding.</p>}
        </Prose>
      </Section>

      <Section q="Is it a plateau or a spike?" lede={(f.pair ? LEG : "") + stabLede(r, f)} testid="dv-heat">
        {f.charts.heatmap ? <HeatTable h={f.charts.heatmap} rules={r.rules} /> : <Prose><p className="dv-small" data-testid="dv-no-map">{NO_MAP[f.charts.heatmap_missing ?? "layout"] ?? NO_MAP.layout}</p></Prose>}
      </Section>

      <Section q="How much searching was behind it?" testid="dv-search">
        <Prose><p>{searchWords(r, f.search)}</p></Prose>
      </Section>

      <Section q="What could be wrong with it?" testid="dv-objections">
        <Prose>
          {(r.failure_modes ?? []).length > 0 ? <ul className="dv-list">{(r.failure_modes as string[]).map((m, i) => <li key={i}>{m}</li>)}</ul> : <p>No failure modes were recorded.</p>}
          {r.reviewer_assessment && <p><b>The review</b> (as the reviewer wrote it at the time; its counts and p-values are the ones it was shown then, and may differ from the figures above, which come from the record as it stands). {r.reviewer_assessment}</p>}
          <p className="dv-small">{r.limitations}</p>
        </Prose>
      </Section>

      <Section q="Why this class, and what would change it?" testid="dv-why">
        <Prose>
          <p>{r.classification}{reasons.length ? `: ${reasons.map(tidyReason).join("; ")}.` : "."}</p>
          <NextSteps f={f} />
        </Prose>
      </Section>

      <Rerun f={f} />
      <Holdout f={f} />

      <Section q="Under what assumptions?">
        <Prose><p className="dv-small">{usdUnit && r.execution_assumptions ? OPTIONS_EXECUTION_WORDS : r.execution_assumptions}</p>
          <p className="dv-small">Recorded {when(r.written)}. Data fingerprint {dev?.data_fingerprint ?? "—"}.{f.rerun?.available === false ? "" : " “Run it again” above reproduces it from this page."}</p>
          {r.reproduce && <details className="dv-details"><summary>For developers: the command recorded with it</summary>
            <p className="dv-small">Its folder is where the finding was first written and may no longer exist on this Mac.</p><pre>{r.reproduce}</pre></details>}</Prose>
      </Section>
    </>
  );
}

/** A market-neutral pair: the class was applied by hand to the pair (reasons[0]); the figures attached to the finding are one leg's.
 * The pair's own figures from the record, where it has them, so the reader is not left with the leg's. */
function PairNote({ f }: { f: FindingFull }) {
  const p = f.pair!;
  const d = p.development;
  return (
    <div className="dv-synth" data-testid="dv-pair">
      <p><b>Figures shown are one leg.</b> This idea is a market-neutral pair{p.pair ? ` (${p.pair})` : ""}: two registered legs traded as one strategy. The lab's harness classifies each leg
        as a directional rule and cannot classify the pair, so the class above was applied by hand from the legs' recorded results. The development and validation figures on this page are
        the leg the team's finding names, not the pair's.</p>
      {d ? <p data-testid="dv-pair-figures">The pair itself, from the record: on development {bp(d.mean_bp)} per trade over {trades(d.trades)}{d.ci ? `, 95% interval ${bpRange(d.ci)}` : ""}{d.p != null ? `, p ${pval(d.p)}` : ""};
        at doubled costs {bp(p.mean_bp_2x)}, at four times {bp(p.mean_bp_4x)}{p.placebo ? `; random-entry placebo p ${pval(p.placebo.p)}` : ""}. The record holds no validation figure of the pair in this form; the reasons below give it in words.</p>
        : <p>The record holds no figures of the pair in a form this page can show; the reasons below give them in words.</p>}
    </div>
  );
}

/** users r2 A15: the pair is the finding, so its own figures (the record's `sensitivity.pair_*`, served as `pair`) are the first table;
 * the leg's figures follow, labelled as one leg. Only what the record holds: it has no validation figure of the pair in this form. */
function PairTable({ f }: { f: FindingFull }) {
  const p = f.pair!;
  const d = p.development;
  if (!d) return <Prose><p data-testid="dv-pair-table-none">The record holds no figures of the pair in a form this page can show; the reasons below give them in words.</p></Prose>;
  type Row = { what: string; development: string };
  const rows: Row[] = [
    { what: "Trades", development: int(d.trades) },
    { what: "Net per trade, after costs", development: bp(d.mean_bp, 2) },
    { what: "95% interval", development: bpRange(d.ci, 2) },
    { what: "Chance of a mean this high if the true mean were zero", development: pval(d.p) },
    { what: "Share of random-entry draws at least as good", development: p.placebo ? pval(p.placebo.p) : "not run" },
    { what: "Random entries at the same times: their mean", development: p.placebo ? bp(p.placebo.mean_bp, 2) : "not run" },
    { what: "At doubled costs", development: bp(p.mean_bp_2x, 2) },
    { what: "At four times the costs", development: bp(p.mean_bp_4x, 2) },
    { what: "Winning trades", development: share(d.win) },
    { what: "Worst day (bp of the amount traded)", development: bp(d.worst_day_bp, 0) },
    { what: "Deepest fall from a peak (sum of per-trade bp)", development: d.max_dd_bp == null ? "—" : `${num(d.max_dd_bp, 0)} bp` },
  ];
  const cols: Column<Row>[] = [{ key: "what", label: "" }, { key: "development", label: "The pair · development", right: true }];
  return (
    <>
      <Prose><p className="dv-small"><b>The pair{p.pair ? ` (${p.pair})` : ""}, as the record holds it.</b> Its development figures only: the record holds no validation figure of the pair in this form (the reasons below give it in words).</p></Prose>
      <Table columns={cols} rows={rows} maxHeight={null} rowKey={(r) => r.what} testid="dv-pair-table" />
    </>
  );
}

/** classify writes p-values unrounded ("p = 0.16998300169983002"); the page writes them as pval does. */
const tidyReason = (s: string) => s.replace(/(p\s*=\s*)(\d\.\d{4,})/g, (_, a, b) => `${a}${pval(Number(b))}`).trim().replace(/^\(([\s\S]*)\)$/, "$1").replace(/\.+$/, ""); // joined with "; " and closed with one full stop

function SplitTable({ splits }: { splits: SplitFigures[] }) {
  if (!splits.length) return <Prose><p>No evaluation of this finding is recorded with figures.</p></Prose>;
  type Row = { what: string } & Record<string, string>;
  const row = (what: string, fn: (s: SplitFigures) => string): Row => ({ what, ...Object.fromEntries(splits.map((s) => [s.split, fn(s)])) }) as Row;
  const rows: Row[] = [
    row("Period", (s) => (s.first && s.last ? `${dateRange(s.first, s.last)}${s.period_basis === "protocol_split" ? " (the split's bounds)" : ""}` : "—")),
    row("Trades", (s) => int(s.trades)),
    row("Net per trade, after costs", (s) => bp(s.mean_bp, 2)),
    row("95% interval (session-clustered)", (s) => bpRange(s.ci_bp, 2)),
    row("Chance of a mean this high if the true mean were zero", (s) => pval(s.p_one_sided)),
    row("Above the market's drift (same holding window, all sessions)", (s) => bp(s.excess_mean_bp, 2)),
    row("Interval of the excess", (s) => bpRange(s.excess_ci_bp, 2)),
    row("Random entries at the same times: their mean", (s) => (s.placebo ? bp(s.placebo.mean_bp, 2) : "not run")),
    row("Share of random-entry draws at least as good", (s) => (s.placebo ? pval(s.placebo.p) : "not run")),
    row("At doubled costs", (s) => bp(s.mean_bp_2x, 2)),
    row("At four times the costs", (s) => bp(s.mean_bp_4x, 2)),
    row("Winning trades", (s) => share(s.win_rate)),
    row("Worst day (bp of the amount traded)", (s) => bp(s.worst_day_bp, 0)),
    row("Deepest fall from a peak (sum of per-trade bp, not % of an account)", (s) => (s.max_drawdown_bp == null ? "—" : `${num(s.max_drawdown_bp, 0)} bp`)),
    row("Per $10,000 traded", (s) => per10k(s.mean_bp)),
    row("Evaluation", (s) => s.evaluation),
  ];
  const cols: Column<Row>[] = [{ key: "what", label: "" }, ...splits.map((s) => ({ key: s.split, label: SPLIT_WORD[s.split] ?? s.split, right: true }))];
  return <div className="dv-split-wrap"><Table columns={cols} rows={rows} maxHeight={null} rowKey={(r) => r.what} testid="dv-split-table" /></div>;
}

/** An options plan's splits (contract C-A): dollars per trade, each from the record's own backtest (the plan engine's figures). */
function OptionsSplitTable({ splits }: { splits: SplitFigures[] }) {
  if (!splits.length) return <Prose><p>No evaluation of this finding is recorded with figures.</p></Prose>;
  type Row = { what: string } & Record<string, string>;
  const row = (what: string, fn: (s: SplitFigures) => string): Row => ({ what, ...Object.fromEntries(splits.map((s) => [s.split, fn(s)])) }) as Row;
  const rows: Row[] = [
    row("Period", (s) => (s.first && s.last ? `${dateRange(s.first, s.last)}${s.period_basis === "protocol_split" ? " (the split's bounds)" : ""}` : "—")),
    row("Trades", (s) => int(s.trades)),
    row("Net per trade, after costs", (s) => fig(s.mean, "usd")),
    row("95% interval (Student's t over the trades)", (s) => figRange(s.ci, "usd")),
    row("Chance of a mean this far from zero if the true mean were zero (two-sided)", (s) => pval(s.p_value)),
    row("Net over the part of the history", (s) => fig(s.net_total, "usd")),
    row("Winning trades", (s) => share(s.win_rate)),
    row("Worst trade", (s) => fig(s.worst, "usd")),
    row("Deepest fall from a peak", (s) => (s.max_drawdown == null ? "—" : fig(-Math.abs(s.max_drawdown), "usd"))),
    row("Evaluation", (s) => s.evaluation),
  ];
  const cols: Column<Row>[] = [{ key: "what", label: "" }, ...splits.map((s) => ({ key: s.split, label: SPLIT_WORD[s.split] ?? s.split, right: true }))];
  return <div className="dv-split-wrap"><Table columns={cols} rows={rows} maxHeight={null} rowKey={(r) => r.what} testid="dv-split-table" /></div>;
}

/** What would move this finding, each line only where the record's own figures make it true (V13 fix9: a finding of 1,050 development
 * trades was told "More trades on development (at least 100)"). What the record cannot decide is left out. */
function NextSteps({ f }: { f: FindingFull }) {
  const r = f.record;
  const cls: string = r.classification;
  const dev = f.splits.find((s) => s.split === "development");
  if (cls !== "Inconclusive" && cls !== "Exploratory") return <p data-testid="dv-next">{NEXT[cls] ?? ""}</p>;
  const items: string[] = [];
  if (cls === "Inconclusive") {
    if (typeof dev?.trades === "number" && dev.trades < 100) items.push(`more trades on development (it has ${int(dev.trades)}; the protocol asks for at least 100)`);
    const fw = f.search?.family_wise_now;
    // the class rule reads this configuration's own family-wise adjusted p (lab_api._family_wise_now); the family best's SPA otherwise
    if (fw && typeof fw.own_p === "number") {
      if (fw.own_p >= fw.level) items.push(`passing the family-wise correction (this configuration's adjusted p is ${pval(fw.own_p)} over the family's configurations as the registry holds them now; the protocol asks below ${fw.level})`);
    } else if (fw && typeof fw.spa_p === "number" && fw.spa_p >= fw.level) items.push(`a family whose best configuration passes the family-wise correction (this family's is ${pval(fw.spa_p)}; the protocol asks below ${fw.level})`);
    if (dev && !dev.placebo && dev.unit !== "usd") items.push("a random-entry placebo run on development (it was not run for this evaluation, which caps it at Inconclusive)");
  } else {
    const st = f.charts.stability_now;
    const rec = r.sensitivity?.stability;
    const stable = typeof rec?.stable === "boolean" ? rec.stable : typeof st?.stable === "boolean" ? st.stable : null;
    if (!f.pair && stable === false) items.push("passing the neighbourhood rule (a plateau, not a spike)");
    const twoX = f.pair ? f.pair.mean_bp_2x : dev?.mean_bp_2x;
    if (typeof twoX === "number" && twoX <= 0) items.push(`staying positive at doubled costs (on development it made ${bp(twoX)} there)`);
    if (f.validation !== "ok") items.push("then a registered candidate evaluated once on validation");
  }
  if (!items.length) return <p data-testid="dv-next">The record's own figures do not show what would move it: the reasons above say what holds it in this class.</p>;
  const tail = cls === "Inconclusive" ? " Searching the same family harder does not help: every configuration tried is counted." : "";
  return <p data-testid="dv-next">What would move it, from its own figures: {items.join("; ")}.{tail}</p>;
}

function drift(dev?: SplitFigures, val?: SplitFigures): string {
  if (!dev) return "";
  const pl = dev.placebo;
  const a = `Against the drift: on development the rule was ${bp(dev.excess_mean_bp)} per trade above simply holding for the same minutes on every session (interval ${bpRange(dev.excess_ci_bp)}).`;
  const b = pl ? ` Against luck: ${pval(pl.p)} of ${int(pl.draws)} random-entry draws at the same times of day did at least as well (their mean ${bp(pl.mean_bp)}).`
    : " The random-entry placebo was not run for this evaluation, so the protocol caps it at Inconclusive.";
  const c = val ? ` On validation the excess was ${bp(val.excess_mean_bp)}.` : "";
  return a + b + c;
}

function yearsLede(f: FindingFull): string {
  const by = (s: string) => f.charts.per_year.filter((y) => y.split === s);
  const pos = (s: string) => by(s).filter((y) => (y.mean_bp ?? 0) > 0).length;
  const parts = ["development", "validation", "holdout"].filter((s) => by(s).length).map((s) => `${pos(s)} of ${by(s).length} ${s} years positive`);
  return `Mean net per trade in each calendar year: ${parts.join(", ")}.`;
}

/** Why there is no map, by the server's reason (lab_api._no_map). */
const NO_MAP: Record<string, string> = {
  options: "No map: this is an options plan, and the lab lays out neighbourhood maps only for share rules.",
  single_configuration: "No map: a single configuration was tested, so it has no neighbours to compare.",
  custom_not_in_grid: "No map: this rule's signal was written as code by a research team, and this configuration is not part of a grid the record holds, so its neighbours cannot be laid out here. The figures above do not depend on the map.",
  not_in_grid: "No map: this configuration is not part of a recorded grid, so it has no recorded neighbours to lay out.",
  custom_layout: "No map: this rule's signal was written as code by a research team, and its recorded grid cannot be laid out as a table here. The figures above do not depend on the map.",
  layout: "No map: the family's grid has fewer than two settings that vary, or cannot be laid out as a table here.",
  no_rules: "No map: the finding records no rule.",
};

export function stabLede(r: Record<string, any>, f?: Pick<FindingFull, "charts">): string {
  if ((r.configurations_tested_family ?? 0) <= 1) return "A single configuration was tested: there are no neighbours, so the protocol's plateau rule cannot be applied to it.";
  const rec = r.sensitivity?.stability;
  const corr = r.sensitivity?.stability_corrected;
  const now = f?.charts.stability_now;
  const map = f?.charts.heatmap ? " The table is development's net per trade across two axes of the family's grid, the other settings held at this configuration's; the outlined cell is this configuration." : "";
  // users r2 D10: "— times their median" when the server could not form the ratio, and "2 times ... the rule allows 2" called not a
  // plateau (a ratio just above 2 rounded to 2, or a losing configuration). The ratio is written to three decimals, a missing one is
  // said in words, and the rule is stated whole: own result above zero, at least two neighbours, 60% positive, at most 2 times
  // a median at or below zero has no meaningful multiple (−9.94 over −4.14 is "2.401 times"): the rule's ratio test fails there
  const ratio = (st: any) => typeof st.own_over_median === "number" && !(typeof st.neighbour_median_bp === "number" && st.neighbour_median_bp <= 0)
    ? `its own result${typeof st.own_mean_bp === "number" ? ` (${bp(st.own_mean_bp, 2)})` : ""} is ${num(st.own_over_median, 3)} times their median${typeof st.neighbour_median_bp === "number" ? ` (${bp(st.neighbour_median_bp, 2)})` : ""}`
    : `its own result${typeof st.own_mean_bp === "number" ? ` (${bp(st.own_mean_bp, 2)})` : ""} cannot be written as a multiple of their median${typeof st.neighbour_median_bp === "number" ? ` (${bp(st.neighbour_median_bp, 2)}), which is not above zero` : ""}`;
  const rule = (st: any, whose: string) => `${st.stable ? `A plateau by ${whose}` : `Not a plateau by ${whose}`}: ${typeof st.share_positive === "number" ? share(st.share_positive, 0) : "—"} of its ${int(st.neighbours)} one-step neighbours were positive after costs, and ${ratio(st)}. The rule asks for all of: its own result above zero, at least 2 neighbours, at least 60% of them positive, and its own result at most 2 times their median.`;
  const nowOk = !!now && now.stable != null;
  let head: string;
  if (rec && typeof rec.share_positive === "number") head = rule(rec, "the protocol's rule");
  else if (rec && rec.detail) {  // a team's own neighbourhood rule (its own fields), stated as the team's
    const d = rec.detail;
    head = `${rec.stable ? "A plateau" : "Not a plateau"} by the research team's own neighbourhood rule (${rec.rule ?? "not described"})` +
      (typeof d.share_pos === "number" ? `: ${share(d.share_pos, 0)} of its neighbours positive, its own ${bp(d.own)} against their median ${bp(d.nb_median)}.` : ".");
  } else if (nowOk) head = rule(now, "the protocol's rule, applied by this server to the recorded development rows");
  else head = `The neighbourhood of this configuration was not recorded${now?.reason ? `, and the protocol's rule cannot be applied from the record: ${now.reason}` : ""}.`;
  // the record's corrected value is None when the process that wrote it could not lay out a team's custom signal; the server applies
  // the same rule to the same recorded rows (strata.lab.robust reads rows only) and says what it found, or that it could not
  let fix = "";
  if (corr && corr.stable == null && (rec || nowOk)) {  // without either, the sentence above already says the rule cannot be applied
    fix = nowOk && head.indexOf("applied by this server") < 0
      ? ` The record's corrected check says “${corr.reason ?? "not applied"}”; applied here to the same recorded rows, the protocol's rule gives ${now!.stable ? "a plateau" : "not a plateau"}: ${typeof now!.share_positive === "number" ? share(now!.share_positive, 0) : "—"} of ${int(now!.neighbours ?? 0)} neighbours positive, and ${ratio(now)}.`
      : nowOk ? "" : ` The protocol's own rule was not applied to it (“${corr.reason ?? "not applied"}”), and this server cannot apply it either: ${now?.reason ?? "the configuration is not part of a recorded grid"}.`;
  }
  return head + fix + map;
}

/** The counts and the family-wise chance figure from one source, the registry as it is now (the server's `search`); what the finding
 * recorded when it was written, which its reasons and its review quote, follows labelled as such when it differs. */
function searchWords(r: Record<string, any>, now?: FindingFull["search"]): string {
  const fw = r.sensitivity?.family_test ?? r.sensitivity?.family_wise;
  const spaThen = typeof fw === "number" ? fw : fw?.spa_p ?? null;
  // evidence.family_p is the configuration's own adjusted p in records written after the review's H4 change and the family best's SPA
  // before it; nothing in a record says which, so it is called "the family-wise p-value it recorded" and only when no SPA was stored
  const pThen: number | null = spaThen == null ? r.evidence?.family_p ?? null : null;
  const pos = r.sensitivity?.positive_after_costs;
  const fwNow = now?.family_wise_now;
  const head = now
    ? `The registry holds ${plural(now.family_now ?? 0, "distinct configuration")} tried in this finding's family and ${plural(now.program_now, "distinct configuration")} in the whole program (the same counts as the page's headline).` +
      (fwNow && fwNow.spa_p != null ? ` Over the family's ${plural(fwNow.trials ?? 0, "development evaluation")}, the chance that its best configuration looks this good only through the luck of the search (Hansen's SPA) is ${pval(fwNow.spa_p)}${fwNow.own_p != null ? `, and this configuration's own family-wise adjusted p is ${pval(fwNow.own_p)}` : ""}; the protocol asks below ${fwNow.level}.` : "")
    : "";
  const thenDiffers = !now || now.family_now !== r.configurations_tested_family || now.program_now !== r.configurations_tested_program ||
    (spaThen != null && fwNow?.spa_p != null && Math.abs(spaThen - fwNow.spa_p) >= 0.005) ||
    (pThen != null && fwNow != null && [fwNow.spa_p, fwNow.own_p].every((x) => x == null || Math.abs(pThen - x) >= 0.005));
  const then = thenDiffers
    ? ` When this finding was written its family had tried ${plural(r.configurations_tested_family ?? 0, "configuration")} and the whole program ${plural(r.configurations_tested_program ?? 0, "configuration")}` +
      (spaThen != null ? `, the family-wise SPA figure was ${pval(spaThen)}` : "") + (pThen != null ? `, the family-wise p-value it recorded ${pval(pThen)}` : "") + `: the reasons and the review on this page quote those figures, as they stood then (later work adds to the registry).`
    : now ? " The finding recorded the same figures when it was written; any other count or SPA figure quoted in its reasons or its review is as its author wrote it then (a team's own grid, or the record at that time)." : "";
  return head + then + (pos ? ` ${pos} configurations of the family were positive after costs.` : "") +
    (r.evidence?.val_p_bh != null ? ` Its validation p-value, corrected for every candidate the program put forward (Benjamini-Hochberg), is ${pval(r.evidence.val_p_bh)}.` : "");
}

function HeatTable({ h, rules }: { h: Heatmap; rules: any }) {
  const flat = h.z.flat().filter((v): v is number => typeof v === "number");
  const top = Math.max(1, ...flat.map((v) => Math.abs(v)));
  const mk = h.marked as any;
  const isMarked = (xv: unknown, yv: unknown) => (h.y ? mk && mk.x === xv && mk.y === yv : mk === xv);
  return (
    <div className="v12-tbox dv-heat" data-testid="dv-heatmap">
      <table className="v12-table">
        <caption className="sr-only">Development net per trade (bp) by {axisWords(h.x, rules)}{h.y ? ` and ${axisWords(h.y, rules)}` : ""}</caption>
        <thead><tr><th scope="col">{h.y ? `${axisWords(h.y, rules)} ↓ · ${axisWords(h.x, rules)} →` : axisWords(h.x, rules)}</th>{h.x_values.map((x, i) => <th scope="col" key={i} className="r">{axisValue(h.x, x)}</th>)}</tr></thead>
        <tbody>
          {h.z.map((row, j) => (
            <tr key={j}>
              <th scope="row">{h.y ? axisValue(h.y, h.y_values[j]) : "net per trade"}</th>
              {row.map((v, i) => {
                const c = typeof v === "number" ? alpha(v >= 0 ? T.gain : T.loss, 0.12 + 0.5 * Math.min(1, Math.abs(v) / top)) : "transparent";
                const m = isMarked(h.x_values[i], h.y ? h.y_values[j] : undefined);
                return <td key={i} className={`r${m ? " dv-marked" : ""}`} style={{ background: c }} aria-label={m ? `${bp(v, 2)}, this configuration` : undefined}>{v == null ? "—" : bp(v, 1)}</td>;
              })}
            </tr>
          ))}
        </tbody>
      </table>
      {h.fixed && Object.keys(h.fixed).length > 0 && <p className="dv-small">Held fixed: {Object.entries(h.fixed).map(([k, v]) => `${axisWords(k, rules)} ${axisValue(k, v)}`).join(", ")}.</p>}
    </div>
  );
}

/** "Run it again": runs only where the server would evaluate and record (f.rerun). A request that could not run (a refusal, a failed
 * request) is said as "could not be run again", never as a failed reproduction (V13 fix9: a 405 read "Not everything reproduced"). */
function Rerun({ f }: { f: FindingFull }) {
  const run = useRerun();
  const ids = f.splits.filter((s) => s.split !== "holdout").map((s) => s.evaluation);
  const st = f.rerun ?? { available: true, reason: null, detail: null };
  const ran = (run.data ?? []).filter((x) => x.result);
  const failed = (run.data ?? []).filter((x) => !x.result);
  const why = st.reason === "read_only"
    ? `It cannot be run again here, and nothing is run: a rerun is recorded as a new evaluation, and this research record is read-only: ${st.detail ?? "it can be read but not added to"}.`
    : st.reason === "options" ? "It cannot be run again from this page: an options plan is reproduced with the plan engine (the result it records), not by the lab's rerun."
    : st.reason === "no_evaluation" ? "There is no recorded evaluation with figures to run again." : "";
  return (
    <Section q="Does it reproduce?" lede={st.available
      ? "Evaluates the same rule again on the same stored history and compares every figure and every session's result. Each rerun is recorded in this research record as one more evaluation; a holdout is never run again."
      : "A rerun evaluates the same rule again on the same stored history and compares every figure and every session's result."} testid="dv-rerun">
      <Prose>
        {!st.available && <p data-testid="dv-rerun-unavailable">{why}</p>}
        <button className="v12-action" onClick={() => run.mutate(ids)} disabled={!st.available || run.isPending || !ids.length} data-testid="dv-rerun-button">
          {run.isPending ? "Evaluating again…" : "Run it again"}
        </button>
        {run.data && (
          <div className="mt-3" data-testid="dv-rerun-result" role="status">
            <p>{rerunHead(ran, failed)}</p>
            <ul className="dv-list">
              {run.data.map((x: RerunOutcome) => (
                <li key={x.id}>{x.error ? `${x.id}: could not be run again (${x.error}); nothing was compared.` : x.result && (
                  `${x.id} → ${x.result.new_id}: ${x.result.figures_identical ? "the same figures" : `figures differ (${Object.entries(x.result.figures).filter(([, v]) => v[0] !== v[1]).map(([k]) => k).join(", ")})`}, ` +
                  `${x.result.vectors_identical ? "the same result in every session" : "session results differ"}; ${x.result.same_data ? "same data" : "the data changed since"}; ` +
                  `${x.result.same_code ? "same lab code" : "the lab's code has changed since (its fingerprint covers every lab file)"}; ${num(x.result.seconds, 2)} s.`)}</li>
              ))}
            </ul>
          </div>
        )}
      </Prose>
    </Section>
  );
}

function rerunHead(ran: RerunOutcome[], failed: RerunOutcome[]): string {
  const repro = ran.filter((x) => x.result?.reproduced).length;
  if (!ran.length) return "It could not be run again, so nothing was compared; see below.";
  const a = repro === ran.length ? `Ran again: every figure and every session's result reproduced (${plural(ran.length, "evaluation")}).`
    : `Ran again: ${repro} of ${plural(ran.length, "evaluation")} reproduced every figure and session; see below.`;
  return failed.length ? `${a} ${plural(failed.length, "other evaluation")} could not be run again; see below.` : a;
}

function Holdout({ f }: { f: FindingFull }) {
  const r = f.record;
  const spend = useSpendHoldout(r.id);
  const [understood, setUnderstood] = useState(false);
  const ho = f.splits.find((s) => s.split === "holdout");
  let body;
  if (ho || r.holdout) {
    body = <p data-testid="dv-holdout-spent">The holdout of this candidate was evaluated once ({r.holdout_status ?? `evaluation ${ho?.evaluation}`}). It made {bp(ho?.mean_bp)} per trade over {trades(ho?.trades)}, interval {bpRange(ho?.ci_bp)}. It is not evaluated again.</p>;
  } else if (!f.holdout.available) {
    body = <p data-testid="dv-holdout-closed">{!f.holdout.candidate && !r.candidate
      ? "This finding has no registered candidate, so there is nothing that could be frozen and evaluated on the holdout."
      : `This finding is ${r.classification}, so it is not waiting for a holdout evaluation: the holdout is offered only for one that is Promising but unvalidated (it passed validation). Spending it here would also spend the holdout of every later candidate of the same family.`}</p>;
  } else if (spend.data) {
    body = <p data-testid="dv-holdout-result" role="status">Evaluated once. The class went from {spend.data.class_before} to {spend.data.class}{spend.data.reasons?.length ? `: ${spend.data.reasons.map(tidyReason).join("; ")}` : ""}. The figures above now include the holdout.</p>;
  } else {
    body = (
      <div data-testid="dv-holdout-offer">
        <p>The holdout (sessions from 2025 to 10 December 2026) has not been used by this program. Evaluating it is the last test history can give this candidate:
          it is done once. Afterwards the candidate is frozen and can never be tuned again; any changed version is a new candidate whose holdout is already spent.</p>
        <label className="dv-check"><input type="checkbox" checked={understood} onChange={(e) => setUnderstood(e.target.checked)} data-testid="dv-holdout-understood" />
          {" "}I understand this is done once and cannot be undone.</label>
        <p className="mt-3"><button className="v12-action" disabled={!understood || spend.isPending} onClick={() => f.holdout.confirm && spend.mutate(f.holdout.confirm)} data-testid="dv-holdout-spend">
          {spend.isPending ? "Evaluating the holdout…" : "Evaluate the holdout once"}</button></p>
        {spend.isError && <Problem error={spend.error} what="Nothing was spent unless the message says otherwise." />}
      </div>
    );
  }
  return <Section q="What about the holdout?" testid="dv-holdout"><Prose>{body}</Prose></Section>;
}

/** Recheck D: what an options finding's `execution_assumptions` is (the share rules' standard text, copied into every record). */
const OPTIONS_EXECUTION_WORDS =
  "The record also carries the share rules' standard text on fills and costs, which does not describe an options plan; an options plan is charged its own commissions and slippage.";

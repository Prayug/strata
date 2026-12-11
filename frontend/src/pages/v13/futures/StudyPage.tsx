// V13: the body of a futures study's page: the measure against its baseline with its intervals, the measure's table, the trade
// dates left out (by reason, with examples), and the rows behind it; any row or date opens the bars of that trade date.
import { Fragment, useState } from "react";
import { Prose, Section, Table, Empty, type Column } from "@/pages/v12/ui";
import { Bars } from "@/pages/v12/charts/Bars";
import { date as fmtDate, int, num, pct, plural } from "@/pages/v12/format";
import { SESSION_WORD, unix, type FResult } from "./api";
import { DaySheet } from "./DaySheet";
import { CalculatedSection, LEFT_OUT_WORD, SampleSection, level, useMyZone, zoneClock, zoneWord } from "./common";

const words = (k: string) => k.replace(/_/g, " ").replace(/\bpercent\b/, "%").replace(/\bny\b/, "New York");
const groupWord = (k: string) => SESSION_WORD[k] ?? (/^\d+(\.\d+)?$/.test(k) ? `${k} points` : k === "all" ? "All" : words(k).replace(/^./, (c) => c.toUpperCase()));

/** The point estimate an interval belongs to: "a:b" is figures[b][a]; "a" is figures.all.a, else figures.a. */
function estimate(fig: Record<string, any>, key: string): number | null {
  const [a, b] = key.split(":");
  const v = b !== undefined ? fig?.[b]?.[a] : fig?.all?.[a] ?? fig?.[a];
  return typeof v === "number" ? v : null;
}

function cell(v: unknown): string {
  if (typeof v === "number") return num(v, 2);
  if (v === null || v === undefined) return "—";
  if (Array.isArray(v)) return v.map((x) => groupWord(String(x))).join(", ");
  if (typeof v === "object") return "…";
  return String(v);
}

// the measure each baseline the server gives belongs to (its figure key); a key not listed here is drawn across every bar, as before
const BASELINE_OF: Record<string, string> = { driftless_continuation_percent: "continuation_percent", break_even_percent: "target_first_percent" };

function IntervalSection({ r }: { r: FResult }) {
  const iv = Object.entries(r.intervals ?? {}).filter(([, v]) => Array.isArray(v)) as [string, [number, number]][];
  const base = r.baseline ? Object.entries(r.baseline).find(([k, v]) => k !== "words" && typeof v === "number") : undefined;
  if (!iv.length && !base) return null;
  const isPct = iv.every(([k]) => k.includes("percent"));
  // users r2 A14: a baseline belongs to one measure (the driftless continuation share is not a baseline for "broken" or "reversal"):
  // the hairline is drawn only when every bar is that measure; otherwise the bars of that measure carry it in their note and the
  // others none. A baseline whose measure is not named here keeps the hairline (as before)
  const owner = base ? BASELINE_OF[base[0]] : undefined;
  const ownsAll = !owner || iv.every(([k]) => k.split(":")[0] === owner);
  const items = iv.map(([k, [lo, hi]]) => {
    const [a, b] = k.split(":");
    const mine = base && owner && !ownsAll && a === owner ? `; baseline ${pct(base[1] as number)}` : "";
    return { key: k, label: b !== undefined ? `${groupWord(b)}: ${words(a)}` : words(a), value: estimate(r.figures ?? {}, k),
             note: `95% interval ${isPct ? pct(lo) : num(lo, 1)} to ${isPct ? pct(hi) : num(hi, 1)}${mine}` };
  });
  return (
    <Section q="How sure is it, and against what?" testid="futures-interval"
      lede={base ? `The baseline is ${pct(base[1] as number)}: ${r.baseline?.words ?? words(base[0])}. Each interval comes from resampling whole blocks of trade dates.`
        // a withheld driftless baseline (value null, words "not given: ...") is not "no baseline applies": say why (review F3)
        : r.baseline?.words ? `No baseline is given: ${String(r.baseline.words).replace(/^not given: /, "")}. Each interval comes from resampling whole blocks of trade dates.`
        : "No baseline applies to this measure. Each interval comes from resampling whole blocks of trade dates."}>
      {items.length > 0 && (
        <Bars items={items} kind={isPct ? "percent" : "number"} signed={!isPct && items.some((i) => (i.value ?? 0) < 0)}
          reference={base && isPct && ownsAll ? { value: base[1] as number, label: "baseline" } : null} valueLabel="Measured" testid="futures-interval-bars" />
      )}
      {items.length > 0 && (
        <ul className="v12-plainlist" style={{ marginTop: 12 }} data-testid="futures-intervals">
          {items.map((i) => <li key={i.key}>{i.label.replace(/^./, (c) => c.toUpperCase())}: {i.value === null ? "—" : isPct ? pct(i.value) : num(i.value, 2)}, {i.note}.</li>)}
        </ul>
      )}
    </Section>
  );
}

function FiguresSection({ r }: { r: FResult }) {
  const f = r.figures ?? {};
  const groups = Object.entries(f).filter(([, v]) => v && typeof v === "object" && !Array.isArray(v) && Object.values(v).some((x) => typeof x === "number"));
  const flat = Object.entries(f).filter(([, v]) => typeof v === "number" || Array.isArray(v));
  if (groups.length) {
    const fields = [...new Set(groups.flatMap(([, v]) => Object.entries(v as object).filter(([, x]) => typeof x === "number").map(([k]) => k)))];
    const rows = groups.map(([g, v]) => ({ group: g, ...(v as object) }));
    const cols: Column<Record<string, any>>[] = [{ key: "group", label: "", render: (x) => groupWord(x.group) }, ...fields.map((k) => ({ key: k, label: words(k), right: true, render: (x: any) => cell(x[k]) }))];
    return (
      <Section q="What did the measure find?" testid="futures-figures" lede={`The measure's figures for each ${r.measure === "sessions" ? "session" : "group"}, as calculated.${fields.some((k) => k.endsWith("_low")) ? " Columns marked low and high are the bounds when one bar held both outcomes." : ""}`}>
        <Table columns={cols} rows={rows} maxHeight={null} rowKey={(x) => x.group} testid="futures-figures-table" />
        {flat.length > 0 && <dl className="v12-numbers" style={{ marginTop: 16 }}>{flat.map(([k, v]) => <Fragment key={k}><dt>{words(k)}</dt><dd>{cell(v)}</dd></Fragment>)}</dl>}
      </Section>
    );
  }
  return (
    <Section q="What did the measure find?" testid="futures-figures">
      <dl className="v12-numbers" data-testid="futures-figures-list">{flat.map(([k, v]) => <Fragment key={k}><dt>{words(k)}</dt><dd>{cell(v)}</dd></Fragment>)}</dl>
    </Section>
  );
}

function LeftOutSection({ r, open }: { r: FResult; open: (d: string) => void }) {
  const lo = Object.entries(r.left_out ?? {}).filter(([, n]) => n > 0);
  if (!lo.length) return <Section q="Was anything left out?" testid="futures-left-out" lede="Nothing: every trade date in the period was used." />;
  return (
    <Section q="What was left out, and why?" testid="futures-left-out"
      lede={`${int(r.trade_dates?.used)} of ${int(r.trade_dates?.in_period)} trade dates were used. The counts are of what was left out (dates, entries or bars, as the measure counts).`}>
      <Prose>
        <ul className="v12-plainlist">
          {lo.map(([k, n]) => (
            <li key={k}>
              {/* F-308: "1: no bar ..." read as a list number; the count is said as a count */}
              {LEFT_OUT_WORD[k] ?? words(k)}: {n === 1 ? "once" : `${int(n)} times`}.{" "}
              {(r.left_out_examples?.[k] ?? []).length > 0 && <span className="ex">For example {(r.left_out_examples![k]).map((d, i) => (
                <span key={d}>{i ? ", " : ""}<button className="fut-link" onClick={() => open(d)}>{fmtDate(d)}</button></span>))}.</span>}
            </li>
          ))}
        </ul>
      </Prose>
    </Section>
  );
}

function RowsSection({ r, open }: { r: FResult; open: (row: Record<string, any>) => void }) {
  const rows = r.rows ?? [];
  const mine = useMyZone();
  if (!rows.length) return <Section q="Which observations are behind it?" testid="futures-rows"><Empty>The study stored no rows.</Empty></Section>;
  const keys = Object.keys(rows[0]).filter((k) => k !== "trade_date" && k !== "time");
  const shown = rows.slice(0, 1000);
  const cols: Column<Record<string, any>>[] = [
    { key: "trade_date", label: "Trade date", render: (x) => <button className="fut-link" onClick={() => open(x)}>{fmtDate(x.trade_date)}</button> },
    ...(rows[0].time ? [{ key: "time", label: "New York", render: (x: any) => zoneClock(x.time, "America/New_York") }] : []),
    // your clock, a display setting (users r1 #70, #156); the entries themselves were found in the zone the plan names
    ...(rows[0].time && mine !== "America/New_York" ? [{ key: "time_mine", label: zoneWord(mine), render: (x: any) => zoneClock(x.time, mine) }] : []),
    ...keys.map((k) => ({ key: k, label: k.endsWith("_time") ? `${words(k)} (New York)` : words(k), right: typeof rows[0][k] === "number", render: (x: any) => (k.endsWith("_time") && x[k] ? new Date(x[k]).toLocaleTimeString("en-GB", { timeZone: "America/New_York", hour: "2-digit", minute: "2-digit" }) : cell(x[k])) })),
  ];
  return (
    <Section q="Which observations are behind it?" testid="futures-rows"
      lede={`${plural(r.rows_total ?? rows.length, "row")}${shown.length < (r.rows_total ?? 0) ? `, the first ${int(shown.length)} listed` : ""}. Choose a trade date to see its bars.`}>
      <Table columns={cols} rows={shown} maxHeight={440} testid="futures-rows-table" />
    </Section>
  );
}

export function StudyPage({ r }: { r: FResult }) {
  const [row, setRow] = useState<Record<string, any> | null>(null);
  const markers = row?.time ? [{ t: unix(row.time), label: row.entry != null ? `entry ${level(row.entry)}` : "moment", price: row.entry ?? null, kind: "entry" }] : [];
  const lines = row ? [
    ...(row.target_price != null ? [{ price: row.target_price, label: "target" }] : []),
    ...(row.stop_price != null ? [{ price: row.stop_price, label: "stop" }] : []),
    ...(row.level != null ? [{ price: row.level, label: "level" }] : []),
    ...(r.measure === "opening_range" && row.high != null ? [{ price: row.high, label: "range high" }, { price: row.low, label: "range low" }] : []),
  ] : [];
  return (
    <>
      <IntervalSection r={r} />
      <FiguresSection r={r} />
      <LeftOutSection r={r} open={(d) => setRow({ trade_date: d })} />
      <RowsSection r={r} open={setRow} />
      <SampleSection r={r} />
      <CalculatedSection r={r} />
      {row && (
        // F-193: a "both sides" study has a long and a short row on each date; the sheet names the side of the row that was chosen,
        // and its levels are that row's own (each row carries its own target and stop)
        <DaySheet rid={r.result_id} day={row.trade_date} onClose={() => setRow(null)} markers={markers} lines={lines}
          title={`${fmtDate(row.trade_date)}${row.side ? `, ${String(row.side)} side` : ""}`}>
          {row.outcome || row.window || row.side ? (
            <p className="v12-under" data-testid="futures-day-words">
              {row.side ? `${String(row.side).replace(/^./, (c) => c.toUpperCase())}${row.entry != null ? ` from ${level(row.entry)}` : ""}`
                + `${row.target_price != null ? `, target ${level(row.target_price)}` : ""}${row.stop_price != null ? `, stop ${level(row.stop_price)}` : ""}. ` : ""}
              {row.window ? `${groupWord(row.window)}. ` : ""}{row.outcome ? `Outcome: ${words(String(row.outcome))}.` : ""}
            </p>
          ) : null}
        </DaySheet>
      )}
    </>
  );
}

export default StudyPage;

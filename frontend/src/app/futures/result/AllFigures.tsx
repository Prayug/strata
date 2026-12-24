/* Every number a futures study worked out, as one table: for a kind of study this page has no picture for, and under the picture for the others. */
import { Fragment } from "react";
import { num } from "@/pages/v12/format";
import { Section, Table, type Column } from "@/pages/v12/ui";
import { partWord, SESSION_WORD, type FResult } from "../api";

const words = (k: string) => k.replace(/_/g, " ").replace(/\bpercent\b/, "%").replace(/\bny\b/, "New York");
const groupWord = (k: string) => (k in SESSION_WORD || / to /.test(k) ? partWord(k) : null) ?? (/^\d+(\.\d+)?$/.test(k) ? `${k} points` : k === "all" ? "All" : words(k).replace(/^./, (c) => c.toUpperCase()));

function cell(v: unknown): string {
  if (typeof v === "number") return num(v, 2);
  if (v === null || v === undefined) return "—";
  if (Array.isArray(v)) return v.map((x) => groupWord(String(x))).join(", ");
  return typeof v === "object" ? "…" : String(v);
}

/** The parts of a day, one row each, in the order of the day: what a column of them is called, and its decimals. */
const PART: Record<string, [string, number]> = { start_new_york: ["From (New York)", 0], dates: ["Days", 0], mean_range: ["High to low, points", 1], mean_abs_change: ["Change either way, points", 1], mean_volume: ["Contracts traded", 0],
  next_bucket_correlation: ["Link with the next change", 2], reversal_percent: ["Turned round next", 1] };

function Parts({ rows }: { rows: Record<string, any>[] }) {
  const known = Object.keys(PART).filter((k) => k in rows[0]), cols = known.length > 1 ? known : Object.keys(rows[0]);
  const say = (k: string, v: unknown) => (typeof v !== "number" || !PART[k] ? cell(v) : `${v.toLocaleString("en-US", { minimumFractionDigits: PART[k][1], maximumFractionDigits: PART[k][1] })}${/percent$/.test(k) ? "%" : ""}`);
  return <Table columns={cols.map((k, i) => ({ key: k, label: PART[k]?.[0] ?? words(k), right: i > 0, render: (x: Record<string, any>) => say(k, x[k]) }))}
    rows={"bucket" in rows[0] ? [...rows].sort((a, b) => a.bucket - b.bucket) : rows} maxHeight={null} testid="futures-figures-parts" />;
}
const isParts = (v: unknown): v is Record<string, any>[] => Array.isArray(v) && v.length > 0 && v.every((x) => x && typeof x === "object" && !Array.isArray(x));

export function AllFigures({ r }: { r: FResult }) {
  const f = r.figures ?? {};
  const groups = Object.entries(f).filter(([, v]) => v && typeof v === "object" && !Array.isArray(v) && Object.values(v).some((x) => typeof x === "number"));
  const parts = Object.values(f).filter(isParts), flat = Object.entries(f).filter(([, v]) => typeof v === "number" || (Array.isArray(v) && !isParts(v)));
  const list = <>{flat.map(([k, v]) => <Fragment key={k}><dt>{words(k)}</dt><dd>{cell(v)}</dd></Fragment>)}</>;
  if (!groups.length) {
    return <Section q="What did the measure find?" testid="futures-figures">
      {parts.map((p, i) => <Parts key={i} rows={p} />)}{flat.length > 0 && <dl className="v12-numbers" data-testid="futures-figures-list">{list}</dl>}
    </Section>;
  }
  const fields = [...new Set(groups.flatMap(([, v]) => Object.entries(v as object).filter(([, x]) => typeof x === "number").map(([k]) => k)))];
  const cols: Column<Record<string, any>>[] = [{ key: "group", label: "", render: (x) => groupWord(x.group) },
    ...fields.map((k) => ({ key: k, label: words(k), right: true, render: (x: any) => cell(x[k]) }))];
  return (
    <Section q="What did the measure find?" testid="futures-figures"
      lede={`The measure's figures for each ${r.measure === "sessions" ? "session" : "group"}, as calculated.${fields.some((k) => k.endsWith("_low")) ? " Columns marked low and high are the bounds when the order inside a bar is not known." : ""}`}>
      <Table columns={cols} rows={groups.map(([g, v]) => ({ group: g, ...(v as object) }))} maxHeight={null} rowKey={(x) => x.group} testid="futures-figures-table" />
      {flat.length > 0 && <dl className="v12-numbers" style={{ marginTop: 16 }}>{list}</dl>}
    </Section>
  );
}

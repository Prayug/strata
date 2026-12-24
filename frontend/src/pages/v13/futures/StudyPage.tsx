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

function cell(v: unknown): string {
  if (typeof v === "number") return num(v, 2);
  if (v === null || v === undefined) return "—";
  if (Array.isArray(v)) return v.map((x) => groupWord(String(x))).join(", ");
  if (typeof v === "object") return "…";
  return String(v);
}

export function AllFigures({ r }: { r: FResult }) {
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


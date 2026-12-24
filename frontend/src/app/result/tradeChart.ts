/* What is drawn of one trade: the price of what it was about, each option's own trades, and when it was opened and closed. */
import type { TradeView } from "@/pages/v12/api";
import { nyUnix } from "@/pages/v12/StudyView";
import { optPrice } from "@/pages/v12/TradeSheet";
import type { DayMark, DayPane } from "../charts/DayChart";

const ok = (x: unknown): x is number => typeof x === "number" && Number.isFinite(x);

export function marksOf(v: TradeView, who = ""): DayMark[] {
  const cs = v.contracts ?? [], u = v.underlying, day = v.row.date.slice(0, 10);
  const say = (s: string) => (who ? `${who} ${s.charAt(0).toLowerCase()}${s.slice(1)}` : s);
  const inAt = cs.find((c) => c.entry && ok(c.entry.t))?.entry?.t ?? u?.marks?.find((m) => m.label === "entry")?.t;
  const outAt = Math.max(...cs.map((c) => (c.exit && ok(c.exit.t) ? c.exit.t : 0)), u?.marks?.find((m) => m.label === "exit")?.t ?? 0);
  const marks: DayMark[] = [];
  if (ok(inAt)) marks.push({ t: inAt, label: say(`In ${v.row.entry_time}`) });
  const wanted = /(?:(\d{4}-\d{2}-\d{2})[ T])?(\d{2}):(\d{2})$/.exec(v.exit?.requested_time ?? "");
  if (wanted && v.exit?.kind !== "on_time") {
    const t = nyUnix(wanted[1] ?? day, +wanted[2] * 60 + +wanted[3]);
    if (ok(t) && Math.abs(t - outAt) > 60) marks.push({ t, label: say(`Planned ${wanted[2]}:${wanted[3]}`) });
  }
  if (outAt) marks.push({ t: outAt, label: say(`Out ${/(\d{2}:\d{2})$/.exec(v.row.exit_time ?? "")?.[1] ?? ""}`) });
  return marks;
}

export function underlyingPane(v: TradeView, height: number): DayPane {
  const u = v.underlying, spot = (label: string) => u?.marks?.find((m) => m.label === label);
  return {
    id: "u", name: u?.symbol || "The underlying", bars: (u?.bars ?? []) as DayPane["bars"], height,
    points: [spot("entry"), spot("exit")].filter((m) => !!m && ok(m.price)).map((m) => ({ t: m!.t, price: m!.price as number })),
    empty: "No one-minute prices of the underlying are stored for this day.",
  };
}

export const contractPanes = (v: TradeView, height: number, who = "", most = 4): DayPane[] =>
  (v.contracts ?? []).slice(0, most).map((c, i): DayPane => ({
    id: `${who}c${i}`, name: `${who ? `${who}: ` : ""}${c.label.replace(/ exp \d{4}-\d{2}-\d{2}$/, "")}, its own trades`, bars: (c.bars ?? []) as DayPane["bars"], height, fmt: optPrice,
    points: [c.entry, c.exit].filter((e) => !!e && ok(e.t) && ok(e.filled)).map((e) => ({ t: e!.t as number, price: e!.filled as number })),
  }));

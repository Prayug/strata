/* The small lines of a conversation, in words. */
import type { FiguresCheck, Usage } from "@/pages/v12/api";
import { duration, int } from "@/pages/v12/format";
import type { ShownStep } from "./live";

const WINDOWS: Record<string, string> = { five_hour: "five-hour", seven_day: "seven-day", seven_day_opus: "seven-day Opus", seven_day_sonnet: "seven-day Sonnet" };

/** "6:00 PM" today, "8 Dec, 6:00 PM" on another day, in this computer's own time. */
function clock(iso: string | null | undefined, withDay = false): string | null {
  const d = iso ? new Date(iso) : null;
  if (!d || !Number.isFinite(d.getTime())) return null;
  const time = d.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
  return !withDay && d.toDateString() === new Date().toDateString() ? time : `${d.getDate()} ${d.toLocaleString("en-US", { month: "short" })}, ${time}`;
}

/** What Claude Code last said of the plan's allowance: "42% of this plan's five-hour allowance used; resets 6:00 PM." Under an answer
    of an earlier day (`asOf`, when it was asked) it is said to have been so then. */
export function usageLine(u: Usage | null | undefined, asOf?: string | null): string | null {
  if (!u) return null;
  const at = asOf ? new Date(asOf) : null;
  const past = !!at && Number.isFinite(at.getTime()) && at.toDateString() !== new Date().toDateString();
  const said: string[] = [];
  for (const w of u.windows ?? []) {
    if (typeof w?.percent !== "number" || !Number.isFinite(w.percent)) continue;
    const back = clock(w.resets, past), what = `${Math.round(w.percent)}% of ${said.length ? "the" : "this plan's"} ${WINDOWS[w.name] ?? w.name.replace(/_/g, " ")} allowance`;
    said.push(past ? `${what} was used${back ? ` (it was to reset ${back})` : ""}` : `${what} used${back ? `; resets ${back}` : ""}`);
  }
  if (u.status === "rejected" && !said.length) said.push(past ? "the plan's usage limit had been reached" : "The plan's usage limit has been reached");
  if (u.extra_usage) said.push(past ? "usage beyond the plan was being used" : "Usage beyond the plan is being used");
  if (!said.length) return null;
  return past ? `When this was answered (${clock(asOf, true)}): ${said.join("; ")}.` : `${said.join(". ")}.`;
}

/** "Opus 5.6" for "claude-opus-5-6"; any other name as it was given. */
export function modelName(model: string): string {
  const m = /^(?:claude-)?([a-z]+)(?:-(\d+)(?:-(\d{1,2}))?)?(?:-\d{8})?$/.exec(model);
  return m ? [m[1].charAt(0).toUpperCase() + m[1].slice(1), m[2] && [m[2], m[3]].filter(Boolean).join(".")].filter(Boolean).join(" ") : model;
}

/** How far a step that runs several tests has come: the engine's own words, or "3 of 15 backtests finished". */
export function stepSaid(s: ShownStep): string | null {
  if (s.said) return s.said;
  if (!s.total || typeof s.done !== "number") return null;
  return `${int(s.done)} of ${int(s.total)} ${/backtest/i.test(s.tool) ? "backtests" : "tests"} finished`;
}
export function stepState(s: ShownStep): string {
  const said = stepSaid(s);
  if (s.status === "running") return said ?? "running";
  if (s.status === "failed") return said ? `failed, ${said}` : "failed";
  return [said, typeof s.seconds === "number" ? duration(s.seconds) : null].filter(Boolean).join(", ") || "done";
}

/** The rule the figures are checked by now (ai/figures.py); a stored answer keeps what an earlier one found, and the page says so. */
const RULE = 3;
const some = (xs: (string | undefined | null)[] | undefined) => (xs ?? []).filter((x): x is string => !!x && !!x.trim());

/** A figure and what the results hold instead: of a limit ("more than 50%") the number itself, of a figure said of the wrong one of two opposites its side. */
interface Instead { figure: string; held: string }
export type CheckOfFigures = FiguresCheck & { side?: Instead[]; opposite?: Instead[] };
const SIDES: Record<string, [string, string]> = {
  won: ["what won", "what lost"], up: ["higher", "lower"], on: ["what went on", "what turned back"], call: ["the calls", "the puts"], long: ["the long side", "the short side"], target: ["the target", "the stop"],
  high: ["the high", "the low"], broke: ["what broke out", "what stayed inside"],
};
const OTHER: Record<string, string> = { lost: "won", down: "up", back: "on", put: "call", short: "long", stop: "target", low: "high", held: "broke" };
/** "346: the results hold this for what lost, not for what won." */
function sideWords({ figure, held }: Instead): string {
  const [a, b] = SIDES[held] ?? [...(SIDES[OTHER[held]] ?? ["the opposite", "this"])].reverse();
  return `${figure}: the results hold this for ${a}, not for ${b}.`;
}

export interface Checked { ok: string | null; warn: { id: string; text: string }[]; open: string | null }
/** What the check of an answer's figures found: what stands in a result, what does not, and what it did not look at. It says that a figure
    stands there, with its sign and on its side, never that it is stated of the right thing. */
export function checkWords(fc: CheckOfFigures | null | undefined, rule: number | undefined): Checked {
  const out: Checked = { ok: null, warn: [], open: null };
  if (!fc) return out;
  const withheld = some(fc.withheld), sign = some(fc.sign).filter((x) => !withheld.includes(x));
  const side = (fc.side ?? []).filter((x) => x?.figure && x.held), opposite = (fc.opposite ?? []).filter((x) => x?.figure && x.held);
  const named = [...withheld, ...sign, ...side.map((x) => x.figure), ...opposite.map((x) => x.figure)];
  const missing = some(fc.not_found).filter((x) => !named.includes(x));
  const it = (xs: string[], one: string, more: string) => (xs.length === 1 ? one : more);
  if (sign.length) out.warn.push({ id: "sign", text: `${sign.join(", ")}: the results hold ${it(sign, "this figure", "these figures")} with the opposite sign. A gain is written as a loss, or a loss as a gain.` });
  if (side.length) out.warn.push({ id: "side", text: side.map((x) => `“${x.figure}” does not fit: the results hold ${x.held}.`).join(" ") });
  if (opposite.length) out.warn.push({ id: "opposite", text: opposite.map(sideWords).join(" ") });
  if (missing.length) out.warn.push({ id: "missing", text: `${missing.join(", ")}: in no calculated result. Claude worked ${it(missing, "it", "them")} out, or wrote ${it(missing, "it", "them")} down without a calculation.` });
  if (withheld.length) out.warn.push({ id: "withheld", text: `${withheld.join(", ")}: from a withheld result, which failed a check and has no confirmed figures.` });
  if (fc.chart) out.warn.push({ id: "chart", text: `Claude is given numbers and has seen no chart, but it writes: “${fc.chart}”` });
  const open = some(fc.not_checked);
  if (!named.length && !missing.length) {
    if (fc.checked) out.ok = fc.checked === 1 ? `${open.length ? "One" : "The one"} figure in this answer was found in a calculated result.` : `${open.length ? "" : "All "}${int(fc.checked)} figures in this answer were found in the calculated results.`;
  } else if (fc.in?.some((x) => x.figures.length)) out.ok = "The other figures were found in the calculated results.";
  out.open = [open.length ? `Not checked: ${open.map((x) => `“${x}”`).join(", ")}.` : "", (rule ?? 0) < RULE && fc.checked ? "They were checked by an earlier rule, which could miss a figure said the wrong way round." : ""].filter(Boolean).join(" ") || null;
  return out;
}

const LEAD = 150;
/** An answer's first sentence, when it is short enough to stand as its conclusion, and the text after it. */
export function conclusionOf(text: string): { lead: string; rest: string } | null {
  const t = text.replace(/\r\n?/g, "\n").trimStart();
  const block = t.split(/\n\s*\n/, 1)[0];
  const para = block.split(/\n(?=\s*(?:[-*+]|\d+[.)]|#|>|\||```))/, 1)[0];   // a list or a table may follow without a blank line
  if (/^\s*(?:[-*+]\s|\d+[.)]\s|#|>|\||```|~~~)/.test(para)) return null;
  // a sentence ends at a mark that is followed by a space and by something a sentence begins with; "vs. the", "10 a.m. and" and "2.5" do not end one
  for (const m of para.matchAll(/[.!?](?:\*\*|["”’)*_])*(?=\s+(?:\*\*|["“‘(*_])*[A-Z0-9$+-]|\s*$)/g)) {
    const lead = para.slice(0, m.index + m[0].length);
    if (/(?:\b(?:vs|approx|e\.g|i\.e|etc|no|Mr|Dr|St|Inc|U\.S|a\.m|p\.m|cf|ca))\.$/i.test(lead) && lead.length < para.trimEnd().length) continue;
    if ((lead.match(/\*\*/g)?.length ?? 0) % 2 || (lead.match(/`/g)?.length ?? 0) % 2) continue;    // it would cut a bold or a code in two
    return lead.replace(/\s+/g, " ").length <= LEAD ? { lead: lead.trim(), rest: t.slice(lead.length).trimStart() } : null;
  }
  return null;
}

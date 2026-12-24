/* A question about futures typed in plain English, read without an assistant: as one of the Futures page's own forms with its fields filled in, or not
   at all. What is understood is taken out of the text piece by piece; when a number or a word with a meaning of its own is left over, the question
   was not understood and nothing is asked. What the question leaves open stands at the form's own default, which the answer says. The plan is the
   form's (planOf), so a question typed and the same one put together from the fields are one calculation. */
import { add, askedOf, barSizes, defaultsOf, NY, symbolsOf, unread, type FormId, type Values } from "./forms";
import type { Overview } from "./api";
import type { Plan } from "../plan/send";

const N = "(\\d+(?:\\.\\d+)?)", PTS = "(?:[- ]?(?:points?|pts?))?";
const ZONES: [string, string][] = [["new york|ny|eastern|et|est|edt", NY], ["pacific|pt|pst|pdt|los angeles|la", "America/Los_Angeles"], ["london", "Europe/London"], ["tokyo", "Asia/Tokyo"]];
const TIME = `(?:(\\d{1,2}):(\\d\\d)(?: ?(am|pm))?|(\\d{1,2}) ?(am|pm)|the (open|close))(?: (${ZONES.map(([z]) => z).join("|")}))?(?: time)?\\b`;
const COUNT: Record<string, string> = { one: "1", two: "2", three: "3", five: "5", ten: "10", fifteen: "15", thirty: "30", sixty: "60" };
const DAYS: [string, RegExp][] = [["mon", /\bmon(?:days?)?\b/], ["tue", /\btues?(?:days?)?\b/], ["wed", /\bwed(?:nesdays?)?\b/], ["thu", /\bthu(?:rs(?:days?)?)?\b/], ["fri", /\bfri(?:days?)?\b/]];

/** Words that say nothing the plan would have to know. One that is not here, and was not taken for something, makes the question unread. */
const FILL = new Set(("a an the it its this that these those my me i we you us in on of for from to at by with and or then so is are was were be been has have had do does did will would could can what how which much many often " +
  "frequently likely usually historically please show tell give find test try check run see let make makes made making using use take takes taking trade trades trading buy buying go goes going gone went move moves moved moving hit hits " +
  "reach reaches reached get gets price points point pts entry entries enter entering entered futures future contract contracts history historical odds chance chances probability percent percentage time times day days date dates " +
  "session sessions every each per there between always only first").split(" "));
const FILL_SESSIONS = new Set("versus vs against compare compared comparison more most less bigger biggest larger largest wider widest range ranges reverse reverses reversed reversal reversals they other one far".split(" "));

const plain = (q: string) => ` ${q.toLowerCase().replace(/[−–—]/g, "-").replace(/(\d),(?=\d{3}\b)/g, "$1").replace(/['’]s\b/g, "").replace(/[a-z]+/g, (w) => (w in COUNT && w !== "one" ? COUNT[w] : w))
  .replace(/[?!;"“”()]|,(?!\d)|[.:](?!\d)/g, " ").replace(/\s+/g, " ").trim()} `;

interface Clock { at: string; zone: string | null }
/** A time as written; without am or pm, in 24 hours. Null for one no clock shows. */
function clockOf(m: (string | undefined)[]): Clock | null {
  const [h1, min, half1, h2, half2, word, zone] = m, half = half1 ?? half2;
  if (word) return zone ? null : { at: word === "open" ? "09:30" : "16:00", zone: NY };
  let h = Number(h1 ?? h2);
  if (half ? h < 1 || h > 12 : h > 23) return null;
  if (half) h = (h % 12) + (half === "pm" ? 12 : 0);
  if (Number(min ?? 0) > 59) return null;
  return { at: `${String(h).padStart(2, "0")}:${min ?? "00"}`, zone: zone ? ZONES.find(([z]) => z.split("|").includes(zone))![1] : null };
}
/** New York and the Pacific coast change their clocks together; London and Tokyo do not, so an end given on theirs cannot be put on New York's. */
const inNewYork = (c: Clock): string | null => (c.zone === null || c.zone === NY ? c.at : c.zone === "America/Los_Angeles" ? add(c.at, 180) : null);

export interface ReadFutures { form: FormId; values: Values }

/** The plan a typed question is, or null when it was not understood to its last word. */
export function futuresPlan(question: string, o: Overview | undefined, symbol?: string): Plan | null {
  const r = readFutures(question, o, symbol);
  return r && askedOf(r.form, r.values, o!);
}

/** Whether a question is about futures, understood or not: it names a contract that Strata knows, or futures or one of their sessions. */
export const aboutFutures = (question: string, o: Overview | undefined) =>
  /\b(?:futures?|globex|asian?|london)\b/i.test(question) || (o?.instruments ?? []).some((i) => new RegExp(`\\b${i.root}\\b`).test(question));

/** Questions that are read here, one of each kind, on the contracts that are stored. */
export function ownExamples(o: Overview): string[] {
  const all = symbolsOf(o).filter((s) => !s.from).map((s) => s.root), first = all.includes("NQ") ? "NQ" : all[0], second = all.includes("ES") ? "ES" : first;
  return first ? [`When ${first} breaks above the Asia high, how often does it go 50 points further before it falls back to the Asia low?`,
    `Go long or short ${first} by a coin flip at 06:30 Pacific, with a 20-point stop and a 40-point target, flat by 16:00 New York.`, `Which session moves ${second} more, Asia or London?`] : [];
}

/** `symbol`: the contract meant when none is named (on the Futures page, the one chosen there). */
export function readFutures(question: string, o: Overview | undefined, symbol?: string): ReadFutures | null {
  if (!o) return null;
  let t = plain(question);
  const take = (re: RegExp | string): string[] | null => {
    const m = new RegExp(re).exec(t);
    if (!m) return null;
    t = `${t.slice(0, m.index)} ${t.slice(m.index + m[0].length)}`.replace(/\s+/g, " ");
    return m.slice(1);
  };
  const named = symbolsOf(o).map((s) => s.root).filter((r) => new RegExp(`\\b${r.toLowerCase()}\\b`).test(t));
  if (named.length > 1 || (!named.length && !symbol)) return null;
  const root = named[0] ?? symbol!;
  while (take(`\\b${root.toLowerCase()}\\b`));
  const got: Values = {};
  const done = (form: FormId, more = new Set<string>()): ReadFutures | null => {
    if (t.trim().split(" ").some((w) => w && !FILL.has(w) && !more.has(w))) return null;
    const sizes = barSizes(o, root).map(String);
    if (got.bars && !sizes.includes(got.bars)) return null;
    const values = { ...defaultsOf(form, o), symbol: root, ...(sizes.length ? { bars: sizes[0] } : {}), ...got };
    return Object.keys(unread(form, values)).length ? null : { form, values };
  };

  // the days and the bars asked: the same for every form
  const iso = "(\\d{4}-\\d\\d-\\d\\d)";
  const span = take(`\\b(?:from|between) ${iso} (?:to|and|until) ${iso}\\b`), since = span ? null : take(`\\bsince ${iso}\\b`), one = span || since ? null : take(`\\bon ${iso}\\b`);
  if (span) { got.from = span[0]; got.to = span[1]; } else if (since) got.from = since[0]; else if (one) got.from = got.to = one[0];
  const bars = take("\\b(?:on |with |using )?(\\d+|one)[- ]minute (?:bars?|candles?)\\b");
  if (bars) got.bars = COUNT[bars[0]] ?? bars[0];
  const days = DAYS.filter(([, re]) => take(re)).map(([k]) => k);
  if (days.length) got.days = days.join(",");

  if (/\b(?:break|breaks|breakout|breakouts|broke|broken|breaking|opening range)\b/.test(t)) {
    take(/\bwithout looking inside (?:a|the|any) bar(?: to pick (?:the|a) winning side)?\b/);          // what the study does by itself: a bar that shows both is said to
    const mins = take("\\b(?:the )?(?:first (\\d+) minutes?|(\\d+)[- ]minute opening range)(?: from 09:30)?\\b");
    if (mins) got.mins = mins[0] ?? mins[1]; else if (!take(/\b(?:the )?opening range\b/)) {
      const s = take(/\b(?:the )?(asian?|london)(?: sessions?)?(?: (?:range|(high|low)))?\b/);
      if (!s) return null;
      got.range = s[0].startsWith("asia") ? "asia" : "london";
      if (s[1]) got.breaks = s[1];
    }
    const side = got.breaks ? null : take(/\b(?:either (?:end|side)|both (?:ends|sides)|(?:the )?(high|low)|(above)|(below))(?: of)?\b/);
    if (side && (side[0] || side[1] || side[2])) got.breaks = side[0] ?? (side[1] ? "high" : "low");
    const back = take(new RegExp(`\\bbefore it (?:is|falls|goes|comes) back (?:at|to) (?:the )?(?:(other (?:end|side))|(middle|midpoint)|(asian?|london) (high|low))\\b`));
    if (back) {
      if (back[2] && ((back[2].startsWith("asia") ? "asia" : "london") !== got.range || !got.breaks || got.breaks === back[3])) return null;   // "breaks the high … back to the high" is another question
      got.back = back[1] ? "midpoint" : "opposite_extreme";
    }
    const on = take(`\\b(?:goes? (?:on )?|continues? )?${N}${PTS} (?:further|more|on)\\b`);
    if (on) got.go = on[0];
    const until = take(`\\b(?:until|by|watched until) ${TIME}`), c = until && clockOf(until);
    if (until) { const ny = c && inNewYork(c); if (!ny) return null; got.until = ny; }
    take(/\b(?:when|after|if)\b/);
    while (take(/\b(?:break(?:s|out|outs|ing)?|broken?|above|below|out)\b/));
    return done("break");
  }

  const trade = /\b(?:stop|target)\b/.test(t), pair = /\bbefore\b/.test(t);
  if (!trade && !pair) {
    const seen: string[] = [];
    if (take(/\b(?:asian?|tokyo)\b/)) seen.push("asia");
    if (take(/\b(?:london|europe(?:an)?)\b/)) seen.push("london");
    const m = take(/\b(?:new york|ny|us) morning\b/), a = take(/\b(?:new york|ny|us) afternoon\b/);
    if (m) seen.push("ny_morning");
    if (a) seen.push("ny_afternoon");
    if (!m && !a && take(/\b(?:new york|ny|us)\b/)) seen.push("ny_morning", "ny_afternoon");
    if (!seen.length) return null;
    got.windows = seen.join(",");
    return done("sessions", FILL_SESSIONS);
  }

  // when: "from 09:30 to 16:00 New York" is one phrase, and the city at its end is that of both times
  const both = take(`\\b(?:from|between) ${TIME} (?:to|until|and) ${TIME}`);
  let at = both && clockOf(both.slice(0, 7)), until = both && clockOf(both.slice(7));
  if (both) { if (!at || !until) return null; if (at.zone === null) at.zone = until.zone; } else {
    const u = take(`\\b(?:and )?(?:(?:be )?(?:flat|out|closed?|exit(?:ed|ing)?|sold)(?: by| at)?|until|till?|by|to) ${TIME}`);
    if (u) { until = clockOf(u); if (!until) return null; }
    const e = take(`\\b(?:(?:from|at|after|starting(?: at)?|in at|enter(?:ed|ing)? at|entry at) )?${TIME}`);
    if (e) { at = clockOf(e); if (!at) return null; }
  }
  if (at) { got.at = at.at; if (at.zone) got.clock = at.zone; }
  if (until) { const ny = inNewYork(until); if (!ny) return null; got.until = ny; }

  // which way
  const long = take(/\b(?:(?:go |going )?long or short(?: (?:at random|by a coin flip))?|(?:at )?random(?:ly)?(?: (?:long or short|direction|side))?|(?:the side chosen )?(?:by )?(?:a )?coin[- ]flip|always (?:long|short)|both (?:sides|ways)|long and short(?: each by itself)?|(?<!how )(?:go |going )?(?:long|short))\b/);
  // read again from what was typed: `take` gives groups, and this phrase is one of a few whole words
  if (long) {
    const p = plain(question);
    if (/\b(?:random|randomly|coin[- ]flip)\b/.test(p)) got.side = "random";
    else if (/\b(?:both (?:sides|ways)|long and short)\b/.test(p)) got.side = "both";
    else got.side = /\bshort\b/.test(p) ? "short" : "long";
    if ((got.side === "long" || got.side === "short") && /\blong\b/.test(p) && /\bshort\b/.test(p)) return null;
    if (got.side === "random") while (take(/\b(?:the side chosen )?(?:by )?(?:a )?(?:coin[- ]flip|random(?:ly)?|long or short)\b/));
  }
  const seed = take(/\b(?:with |using )?(?:the )?seed (\d+)\b/);
  if (seed) got.seed = seed[0];
  take(/\b(?:one|1|a single) (?:entry|trade) (?:per|a|each|every) (?:date|day|session)\b|\bonce (?:a|per|each|every) (?:day|date|session)\b/);

  const up = `(?:\\+ ?${N}${PTS}|up ${N}${PTS}|${N}${PTS} up)`, down = `(?:- ?${N}${PTS}|down ${N}${PTS}|${N}${PTS} down)`, then = " before (?:it (?:goes?|is|falls?|drops?|rises?) )?(?:going |falling |dropping |rising )?";
  const first = (xs: string[]) => xs.find((x) => x !== undefined)!;
  const rise = take(` ${up}${then}${down}\\b`), fall = rise ? null : take(` ${down}${then}${up}\\b`), way = rise ?? fall;
  const either = way ? null : take(`\\b${N}${PTS} one way${then}${N}${PTS} the other\\b`);
  if (way || either) {
    const side = rise ? "long" : fall ? "short" : got.side ?? "both";
    if (got.side && got.side !== side) return null;                                                       // "go short: +40 before -20" says two things
    got.side = side;
    got.target = way ? first(way.slice(0, 3)) : either![0]; got.stop = way ? first(way.slice(3)) : either![1];
    if (trade) return null;
    return done("first");
  }
  if (!trade) return null;

  const raced = take(`\\b${N}${PTS} (?:profit )?target before (?:a |an |the |its )?${N}${PTS} stop(?:[- ]loss)?\\b`);
  if (raced) { got.target = raced[0]; got.stop = raced[1]; return got.side ? done("first") : null; }     // which of the two comes first depends on the side
  const level = (word: string) => { const m = take(`\\b${N}${PTS} ${word}\\b|\\b${word} (?:of |at |is )?${N}${PTS}\\b`); return m ? first(m) : null; };
  got.stop = level("stop(?:[- ]loss)?") ?? ""; got.target = level("(?:profit )?target") ?? "";
  if (!got.side || got.side === "both" || /\b(?:how often|odds|chances?|probability|before)\b/.test(t)) return null;            // how often is the other form's question
  const fee = take(`\\$ ?${N} (?:(?:in |of )?commissions? )?(?:per|a|each) (?:side|way|contract)(?: (?:per|a|each) (?:side|way))?(?: (?:in |of )?commissions?)?`);
  if (fee) got.fee = fee[0];
  const slip = take(/\b(\d+|one|no) ticks?(?: of)? slippage\b/);
  if (slip) got.slip = slip[0] === "no" ? "0" : COUNT[slip[0]] ?? slip[0];
  const size = take(/\b(\d+|one) contracts?\b/);
  if (size) got.contracts = COUNT[size[0]] ?? size[0];
  return done("test");
}

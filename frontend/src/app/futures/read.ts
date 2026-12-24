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
const DAYS = ["mon", "tue", "wed", "thu", "fri"], DAY = "(mon(?:days?)?|tues?(?:days?)?|wed(?:nesdays?)?|thu(?:rs(?:days?)?)?|fri(?:days?)?)", dayIn = (w: string) => DAYS.indexOf(w.slice(0, 3));
const STOP = "(?:protective )?stop", GOAL = "(?:profit )?target";

/** Words that say nothing the plan would have to know. One that is not here, and was not taken for something, makes the question unread. */
const FILL = new Set(("a an the it its this that these those my me i we you in on of for from to at by with and or so is are was were be been has have had do does did will would could can what how which much many often " +
  "frequently likely usually historically please show tell give find test try check run see let make makes made making using use take takes taking trade trades trading go goes going gone went move moves moved moving hit hits " +
  "reach reaches reached get gets price points point pts entry entries enter entering entered futures future contract contracts history historical odds chance chances probability percent percentage time times day days date dates " +
  "session sessions every each per there between always only").split(" "));
const FILL_SESSIONS = new Set("versus vs against than compare compared comparison more most less bigger biggest larger largest wider widest range ranges reverse reverses reversed reversal reversals they one far".split(" "));

const plain = (q: string) => ` ${q.replace(/\bU\.?S\b\.?/g, "New York").toLowerCase().replace(/[−–—]/g, "-").replace(/\b(tell|show|give|let) us\b/g, "$1").replace(/\bus (?=(?:cash |day )?(?:sessions?|morning|afternoon|hours)\b)/g, "new york ").replace(/(\d) ?([ap])\. ?m\b\.?/g, "$1 $2m").replace(/\btake[- ]profit\b|\btp\b/g, "target").replace(/\bstop[- ]?loss\b|\bsl\b/g, "stop").replace(/\bnoon\b/g, "12:00").replace(/(\d),(?=\d{3}\b)/g, "$1").replace(/['’]s\b/g, "").replace(/[a-z]+/g, (w) => (w in COUNT && w !== "one" ? COUNT[w] : w))
  .replace(/[?!;"“”()/]|,(?!\d)|[.:](?!\d)/g, " ").replace(/\s+/g, " ").trim()} `;

/** `word`: "the open" or "the close", which are New York's whoever says them. */
interface Clock { at: string; zone: string | null; loose?: boolean; word?: boolean }
/** A time as written; without am or pm, in 24 hours. Null for one no clock shows. `loose`: "2:30" is written by some for the night and by some for the afternoon. */
function clockOf(m: (string | undefined)[]): Clock | null {
  const [h1, min, half1, h2, half2, word, zone] = m, half = half1 ?? half2;
  if (word) return zone ? null : { at: word === "open" ? "09:30" : "16:00", zone: NY, word: true };
  let h = Number(h1 ?? h2);
  if (half ? h < 1 || h > 12 : h > 23) return null;
  if (half) h = (h % 12) + (half === "pm" ? 12 : 0);
  if (Number(min ?? 0) > 59) return null;
  return { at: `${String(h).padStart(2, "0")}:${min ?? "00"}`, zone: zone ? ZONES.find(([z]) => z.split("|").includes(zone))![1] : null, loose: !half && h1?.length === 1 && h >= 1 && h <= 5 };
}
/** New York and the Pacific coast change their clocks together; London and Tokyo do not, so an end given on theirs cannot be put on New York's. */
const inNewYork = (c: Clock): string | null => (c.zone === null || c.zone === NY ? c.at : c.zone === "America/Los_Angeles" ? add(c.at, 180) : null);
/** Settings can say that a time without a city is meant on the asker's own clock: Pacific stays Pacific, the two between are put on New York's. */
const OWN: Record<string, (at: string) => Partial<Clock>> = { "America/Los_Angeles": () => ({ zone: "America/Los_Angeles" }), "America/Denver": (at) => ({ at: add(at, 120), zone: NY }), "America/Chicago": (at) => ({ at: add(at, 60), zone: NY }) };
const asMeant = (c: Clock | null, other: Clock | null, own: string | null | undefined): Clock | null => (c && own && OWN[own] && !c.zone && !c.loose && (!other?.zone || other.word) ? { ...c, ...OWN[own](c.at) } : c);
const CITY = "(asian?|tokyo|london|europe(?:an)?|new york|ny)";
/** The entry, and the end on New York's clock. A city named beside one of two times is that of both; "9:30 to 4:00" ends in the afternoon, of the clock it is meant on.
    Null when a time can be read in two ways, or the end falls after the close of trading only because of the city it was given with the other. */
function hoursOf(start: Clock | null, stop: Clock | null, own?: string | null): { at: Clock | null; until: string | null } | null {
  if (start?.loose || (stop?.loose && start && (start.at < "06:00" || start.at >= "13:00"))) return null;
  const last = stop?.loose ? { ...stop, at: add(stop.at, 720), loose: false } : stop;
  const at = asMeant(start, last, own), until = asMeant(last, start, own), mine = !!until && until.zone !== last!.zone;
  const zone = until && (until.zone ?? at?.zone ?? null), carried = !!until && until.zone !== zone, from = at && { ...at, zone: at.zone ?? until?.zone ?? null };
  const end = until && { ...until, zone }, ny = end && inNewYork(end);
  if (end && (!ny || ((carried || mine) && ny > "17:00"))) return null;
  if (from && ny && from.zone !== at!.zone && !((inNewYork(from) ?? "24:00") < ny)) return null;
  return { at: from, until: ny };
}
/** Minutes of "30 minutes", "hour", "2 hours" or "half hour" as SPAN takes them. */
const SPAN = "(?:(\\d+)[- ]minutes?|(half[- ](?:an )?hour)|(\\d+) hours|(hour))";
const minutesOf = (m: (string | undefined)[]) => (m[0] ? Number(m[0]) : m[1] ? 30 : m[2] ? 60 * Number(m[2]) : 60);

export interface ReadFutures { form: FormId; values: Values }

/** The plan a typed question is, or null when it was not understood to its last word. */
export function futuresPlan(question: string, o: Overview | undefined, symbol?: string): Plan | null {
  const r = readFutures(question, o, symbol);
  return r && askedOf(r.form, r.values, o!);
}

/** Whether a question is about futures, understood or not: it names a contract that Strata knows, or futures or one of their sessions. */
export const aboutFutures = (question: string, o: Overview | undefined) =>
  /\b(?:futures?|globex|asian?|london)\b/i.test(question) || (o?.instruments ?? []).some((i) => new RegExp(`\\b${i.root}(?:s|\\d!?|[FGHJKMNQUVXZ]\\d{1,4})?(?![\\w&])`).test(question));

/** Questions that are read here, one of each kind, on the contracts that are stored. */
/** What the empty box suggests: a question that every reader of it understands. */
export const ASK_LIKE = "Go long NQ at 06:30 Pacific with a 20-point stop and a 40-point target";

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
  if ([...(span ?? []), ...(since ?? []), ...(one ?? [])].some((d) => Number.isNaN(Date.parse(d)) || new Date(d).toISOString().slice(0, 10) !== d)) return null;
  if (span) { got.from = span[0]; got.to = span[1]; } else if (since) got.from = since[0]; else if (one) got.from = got.to = one[0];
  const candle = take("\\b(?:the )?(?:first|opening) (\\d+|one)[- ]minute (?:bar|candle)\\b");                        // the first minutes of the day, not a size of bar
  const bars = take("\\b(?:on |with |using )?(\\d+|one)[- ]minute (?:bars?|candles?)\\b");
  if (bars) got.bars = COUNT[bars[0]] ?? bars[0];
  if (new RegExp(`\\b(?:other|first|second|third|fourth|last|next|1st|2nd|3rd|4th) ${DAY}\\b`).test(t)) return null;    // one of them, not all
  const days = new Set<number>();
  for (let r = take(`\\bbetween ${DAY} and ${DAY}\\b`) ?? take(`\\b(?:from )?${DAY} ?(?:to|through|thru|until|till?|-) ?${DAY}\\b`); r; r = take(`\\b(?:from )?${DAY} ?(?:to|through|thru|until|till?|-) ?${DAY}\\b`)) {
    const [a, b] = r.map(dayIn);
    if (a >= b) return null;
    for (let i = a; i <= b; i++) days.add(i);
  }
  for (let r = take(`\\b${DAY}\\b`); r; r = take(`\\b${DAY}\\b`)) days.add(dayIn(r[0]));
  take(/\b(?:on )?(?:all |every )?week ?days?\b/);
  if (days.size && days.size < 5) got.days = DAYS.filter((_, i) => days.has(i)).join(",");

  if (/\b(?:break|breaks|breakout|breakouts|broke|broken|breaking|opening range)\b/.test(t)) {
    take(/\bwithout looking inside (?:a|the|any) bar(?: to pick (?:the|a) winning side)?\b/);          // what the study does by itself: a bar that shows both is said to
    // the study follows the first end that breaks, from the end of the first minutes on, over a distance that is given
    if (/\bboth\b|\bhow (?:far|many points)\b|\b(?:in|during|within) (?:the )?first\b/.test(t)) return null;
    const early = take(`\\b(?:the )?first ${SPAN}(?: from 09:30)?\\b`), wide = take("\\b(?:the )?(\\d+)[- ]minute opening range\\b"), mins = [early && String(minutesOf(early)), wide?.[0], candle && (COUNT[candle[0]] ?? candle[0])].filter(Boolean) as string[];
    if (mins.length > 1) return null;
    if (mins.length) { got.mins = mins[0]; take(/\b(?:the )?opening range\b/); } else if (!take(/\b(?:the )?opening range\b/)) {
      const s = take(/\b(?:the )?(asian?|london)(?: sessions?)?(?: (?:range|(high|low)))?\b/);
      if (!s) return null;
      got.range = s[0].startsWith("asia") ? "asia" : "london";
      if (s[1]) got.breaks = s[1];
    }
    const either = take(/\b(?:either (?:end|side)|above or below|below or above)(?: of)?\b/), side = got.breaks || either ? null : take(/\b(?:the )?(high|low)(?: of)?\b/);
    if (side) got.breaks = side[0];
    const back = take(new RegExp(`\\bbefore it (?:is|falls|goes|comes) back (?:at|to) (?:the )?(?:(other (?:end|side))|(middle|midpoint)|(asian?|london) (high|low))\\b`));
    if (back) {
      if (back[2] && ((back[2].startsWith("asia") ? "asia" : "london") !== got.range || !got.breaks || got.breaks === back[3])) return null;   // "breaks the high … back to the high" is another question
      got.back = back[1] ? "midpoint" : "opposite_extreme";
    }
    const on = take(`\\b(?:goes? (?:on )?|continues? )?${N}${PTS} (?:further|more|on)\\b`);
    if (on) got.go = on[0];
    const until = take(`\\b(?:until|by|watched until) ${TIME}`), c = until && clockOf(until);
    if (until) { const h = c && !(c.loose && got.range) && hoursOf(null, c, o?.own_clock); if (!h) return null; got.until = h.until!; }
    const way = [take(/\babove\b/) && "high", take(/\bbelow\b/) && "low"].filter(Boolean) as string[];
    if (way.length > 1 || (way.length && (either || (got.breaks && got.breaks !== way[0])))) return null;                      // below the high, above the low: another question
    if (way.length) got.breaks = way[0];
    take(/\b(?:when|after|if)\b/);
    while (take(/\b(?:break(?:s|out|outs|ing)?|broken?|out)\b/));
    return done("break");
  }

  if (candle) return null;
  const pair = /\bbefore\b/.test(t), trade = /\b(?:stop|target)\b/.test(t) || (!pair && /(?<!\bhow )\b(?:long|short|buy|sell|random(?:ly)?|coin[- ]flip)\b/.test(t));
  if (!trade && !pair) {
    // how far each session moves, and how often one turns against the one before: "how often" anything else is another question
    if (/\bhow often\b/.test(t) && !/\brevers/.test(t)) return null;
    const turns = new RegExp(`\\b${CITY}(?: (morning|afternoon))?\\b.*\\brevers\\w*\\b.*\\b${CITY}(?: (morning|afternoon))?\\b`).exec(t), place = (city: string, half?: string) => (city[0] === "a" || city[0] === "t" ? 0 : city[0] === "l" || city[0] === "e" ? 1 : half === "morning" ? 2 : half ? 3 : 2.5);
    if (turns && place(turns[1], turns[2]) <= place(turns[3], turns[4])) return null;                        // a session can only turn against one that came before it
    const seen: string[] = [];
    const halves = take(/\b(?:new york|ny) (?:morning|afternoon) (?:or|and|versus|vs|against|than|to) (?:in )?(?:the )?(?:(?:new york|ny) )?(?:morning|afternoon)\b/);
    if (halves) seen.push("ny_morning", "ny_afternoon");
    if (take(/\b(?:asian?|tokyo)\b/)) seen.push("asia");
    if (take(/\b(?:london|europe(?:an)?)\b/)) seen.push("london");
    const m = take(/\b(?:new york|ny) morning\b/), a = take(/\b(?:new york|ny) afternoon\b/);
    if (m) seen.push("ny_morning");
    if (a) seen.push("ny_afternoon");
    if (!halves && !m && !a && take(/\b(?:new york|ny)\b/)) seen.push("ny_morning", "ny_afternoon");
    if (!seen.length) return null;
    if (!/\bother (?:than|day|week|session)\b/.test(t)) take(/\b(?:the|each) other\b/);                       // "how often does one turn against the other"
    got.windows = ["asia", "london", "ny_morning", "ny_afternoon"].filter((k) => seen.includes(k)).join(",");
    return done("sessions", FILL_SESSIONS);
  }

  // when: "from 09:30 to 16:00 New York" is one phrase, and the city at its end is that of both times
  const both = take(`\\b(?:from|between) ${TIME} (?:to|until|and) ${TIME}`), bought = /\bbuy\b/.test(t);
  let at = both && clockOf(both.slice(0, 7)), until = both && clockOf(both.slice(7));
  if (both) { if (!at || !until) return null; } else {
    const u = take(`\\b(?:and )?(?:(?:be )?(?:flat|out|closed?|exit(?:ed|ing)?|sold${bought ? "|sell(?: it)?" : ""})(?: by| at)?|until|till?|by|to) ${TIME}`);
    if (u) { until = clockOf(u); if (!until) return null; }
    const e = take(`\\b(?:(?:from|at|after|starting(?: at)?|in at|enter(?:ed|ing)? at|entry at) )?${TIME}`);
    if (e) { at = clockOf(e); if (!at) return null; }
  }
  const early = take(`\\b(?:in|during|within|over) the first ${SPAN}\\b(?: of (?:the )?(?:day|session|trading(?: day)?))?`);
  if (early) { if (at || until) return null; at = { at: "09:30", zone: NY }; until = { at: add("09:30", minutesOf(early)), zone: NY }; }
  const hours = hoursOf(at, until, o?.own_clock);
  if (!hours) return null;
  if (hours.at) { got.at = hours.at.at; if (hours.at.zone) got.clock = hours.at.zone; }
  if (hours.until) got.until = hours.until;

  // which way
  const long = take(/\b(?:(?:go |going )?long or short(?: (?:at random|by a coin flip))?|(?:at )?random(?:ly)?(?: (?:long or short|direction|side))?|(?:the side chosen )?(?:by )?(?:a )?coin[- ]flip|always (?:long|short)|both (?:sides|ways)|long and short(?: each by itself)?|(?<!how )(?:go |going )?(?:long|short))\b/);
  // read again from what was typed: `take` gives groups, and this phrase is one of a few whole words
  if (long) {
    const p = plain(question);
    if (/\b(?:random|randomly|coin[- ]flip)\b/.test(p)) got.side = "random";
    else if (/\b(?:both (?:sides|ways)|long and short)\b/.test(p)) got.side = "both";
    else got.side = /\bshort\b/.test(p) ? "short" : "long";
    if ((got.side === "long" || got.side === "short") && /\blong\b/.test(p) && /\bshort\b/.test(p)) return null;
    // chance picks the side here, never the time; and "long at random" says two things
    if (got.side === "random" && (/\brandom(?:ly)?(?: \w+)? (?:times?|entry|entries|enter(?:ed|ing)?|moments?|minutes?|hours?|days?|dates?|bars?|points?)\b/.test(p) || /\b(?:long|short)\b/.test(p.replace(/\b(?:long|short) (?:or|and) (?:long|short)\b/g, "")))) return null;
    if (got.side === "random") while (take(/\b(?:the side chosen )?(?:by )?(?:a )?(?:coin[- ]flip|random(?:ly)?|long or short)\b/));
  }
  const deal = /\bsell short\b/.test(t) ? (take(/\bsell short\b/), "short") : take(/\bbuy\b/) ? "long" : take(/\bsell\b/) ? "short" : null;   // "buy … and sell at 11:30" was read above
  if (deal) { if (got.side && got.side !== deal) return null; got.side = deal; }
  const seed = take(/\b(?:with |using )?(?:the )?seed (\d+)\b/);
  if (seed) got.seed = seed[0];
  take(/\b(?:one|1|a single) (?:entry|trade) (?:per|a|each|every) (?:date|day|session)\b|\bonce (?:a|per|each|every) (?:day|date|session)\b/);
  take(/\bwhat if (?:i|we|you)\b|\bwhich (?:one )?(?:comes|came|is (?:hit|reached)) first\b/);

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
  if (got.side === "both" || /\b(?:how often|odds|chances?|probability|before)\b/.test(t)) return null;            // how often is the other form's question
  if (take(/\b(?:before|without|no|zero) (?:any )?costs\b/)) { got.fee = "0"; got.slip = "0"; }
  if (take(/\b(?:without|no|zero) commissions?\b/)) got.fee = "0";
  if (take(/\b(?:without|no|zero) slippage\b/)) got.slip = "0";
  const fee = take(`(?:\\bcommissions?(?: of| at| is)? )?\\$ ?${N}((?: (?:in|of|commissions?|per|an?|each|contract|side|way|round[- ]?(?:trip|turn)))+)\\b`);
  if (fee) {
    const whole = /\bround/.test(fee[1]);
    if (whole === /\b(?:side|way)\b/.test(fee[1])) return null;                                          // "$4.50 per contract" does not say whether that is one way or both
    got.fee = whole ? String(Number(fee[0]) / 2) : fee[0];
  }
  const slip = take(/\b(?:(\d+|one|no) ticks?(?: of)? slippage|slippage(?: of)? (\d+|one) ticks?)(?: (?:per|a|each) (?:side|way))?\b/), ticks = slip?.[0] ?? slip?.[1];
  if (ticks) got.slip = ticks === "no" ? "0" : COUNT[ticks] ?? ticks;
  const size = take(/\b(\d+|one) contracts?\b/);
  if (size) got.contracts = COUNT[size[0]] ?? size[0];
  // the number of a level stands before its word or after it ("a 20-point stop", "stop 20"), so one between the two words could be either's: a reading
  // counts when each word has a number of its own, and only when there is a single one
  const placed = (word: string) => (new RegExp(`\\b${word}\\b`).test(t) ? [`\\b${N}${PTS} ${word}\\b`, `\\b${word} (?:(?:of|is) )?${N}${PTS}\\b`, `\\b${word} at ${N}[- ]?(?:points?|pts?)\\b`].flatMap((re) => {
    const m = new RegExp(re).exec(t);
    return m ? [{ n: m[1], number: m.index + m[0].indexOf(m[1]), from: m.index, to: m.index + m[0].length }] : [];
  }) : [null]);
  const readings = placed(STOP).flatMap((stop) => placed(GOAL).map((goal) => ({ stop, goal }))).filter(({ stop, goal }) => !stop || !goal || (stop.number !== goal.number && (stop.to <= goal.from || goal.to <= stop.from)));
  if (readings.length !== 1) return null;
  const { stop, goal } = readings[0];
  got.stop = stop?.n ?? ""; got.target = goal?.n ?? "";
  for (const x of [stop, goal].filter((x) => x !== null).sort((a, b) => b.from - a.from)) t = `${t.slice(0, x.from)} ${t.slice(x.to)}`;
  if (!got.side) return null;
  return done("test");
}

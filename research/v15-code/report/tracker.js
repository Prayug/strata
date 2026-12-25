/* The script of TRACKING.html. It keeps what the owner types, checks it, works out the score, saves and reads the CSV file. It contacts nothing and knows no broker.
   tracker.py puts this text into the page. The text of the function "scoring" is part of the fingerprint of every rule: change one letter in it and every fingerprint changes. */
(function () {
"use strict";
const d = document, root = d.documentElement, MIN = 60000, DAY = 86400000, MINUS = "\u2212";
const one = (s, e) => (e || d).querySelector(s), all = (s, e) => Array.from((e || d).querySelectorAll(s));

/* ------------------------------------------------------------------ the score */
function scoring(rule, trades, others, count) {
  // The only place where a result is worked out. trades, others: [{k, q, p1, p2, d, late}] with both prices, in order of date. count: {missed, open}: planned days that are over and have no result.
  const T = [0, 12.706205, 4.302653, 3.182446, 2.776445, 2.570582, 2.446912, 2.364624, 2.306004, 2.262157, 2.228139], Z = 1.959963985;
  const t95 = f => f < T.length ? T[f] : Z + (Z ** 3 + Z) / (4 * f) + (5 * Z ** 5 + 16 * Z ** 3 + 3 * Z) / (96 * f ** 2) + (3 * Z ** 7 + 19 * Z ** 5 + 17 * Z ** 3 - 15 * Z) / (384 * f ** 3) + (79 * Z ** 9 + 776 * Z ** 7 + 1482 * Z ** 5 - 1920 * Z ** 3 - 945 * Z) / (92160 * f ** 4);
  const total = v => v.reduce((a, b) => a + b, 0), mean = v => total(v) / v.length;
  const spread = v => { const m = mean(v); return Math.sqrt(total(v.map(x => (x - m) ** 2)) / (v.length - 1)); };
  const describe = v => {
    const n = v.length, m = n ? mean(v) : null, se = n > 1 ? spread(v) / Math.sqrt(n) : null, w = se === null ? null : se * t95(n - 1);
    return { n, mean: m, se, low: w === null ? null : m - w, high: w === null ? null : m + w, sum: total(v) };
  };
  const result = e => {
    const q = rule.quotes.find(x => x.id === e.q), a = Number(e.p1), b = Number(e.p2), paid = Number(e.d || 0), sell = q.first === "sell";
    const gross = (sell ? (a - b) / b : (b + paid - a) / a) * 10000, net = gross - q.cost_bp;
    return { k: e.k, q: e.q, late: !!e.late, gross, cost: q.cost_bp, net, dollars: q.contract ? net / 10000 * (sell ? b : a) * q.contract : null };
  };
  const line = (L, n) => typeof L === "number" ? L : (L.fixed || 0) + (L.per_trade || 0) * n + (L.per_root_trade || 0) * Math.sqrt(n);
  const limit = s => "below" in s ? s.below : "at_most" in s ? s.at_most : s.above;
  const broken = (s, v, n) => v !== null && v !== undefined && ("below" in s ? v < line(s.below, n) : "at_most" in s ? v <= line(s.at_most, n) : v > line(s.above, n));
  const rest = others.map(result), group = k => rule.comparison && rule.comparison.match === "all" ? "all" : String(new Date(k + "T00:00:00Z").getUTCDay());
  const compare = rows => {
    // each trade before costs against the mean of the comparison days of its weekday; the standard error takes in the scatter of both kinds of days
    const by = {}, share = {}; rest.forEach(r => { const w = group(r.k); (by[w] = by[w] || []).push(r.gross); });
    const used = rows.filter(r => by[group(r.k)]); if (used.length < 2 || rest.length < 2) return null;
    used.forEach(r => { const w = group(r.k); share[w] = (share[w] || 0) + 1 / used.length; });
    const own = used.map(r => r.gross), diff = mean(used.map(r => r.gross - mean(by[group(r.k)])));
    const se = Math.sqrt(spread(own) ** 2 / used.length + spread(rest.map(r => r.gross)) ** 2 * total(Object.keys(share).map(w => share[w] ** 2 / by[w].length)));
    return { n: used.length, days: rest.length, trades: mean(own), others: mean(rest.map(r => r.gross)), diff, se, low: diff - Z * se, high: diff + Z * se };
  };
  const rows = trades.map(result), sums = []; let run = 0, stop = null;
  for (let i = 0; i < rows.length && !stop; i++) {
    const n = i + 1; run += rows[i].net; sums.push(run); const sofar = describe(rows.slice(0, n).map(r => r.net));
    for (const s of rule.stopping) {
      if (stop || s.measure === "missed_share" || !(s.when === "each" ? n >= (s.from || 1) : n === rule.minimum_sample)) continue;
      const c = s.measure === "difference" ? compare(rows.slice(0, n)) : null, v = { sum: run, mean: sofar.mean, upper: sofar.high, lower: sofar.low, difference: c && c.diff }[s.measure];
      if (broken(s, v, n)) stop = { n, k: rows[i].k, words: s.words, measure: s.measure, value: v, limit: line(limit(s), n), then: s.then };
    }
  }
  const counted = rows.slice(0, sums.length), ended = rows.length + count.missed + count.open, share = ended ? (count.missed + count.open) / ended : 0;
  const lost = rule.stopping.find(s => s.measure === "missed_share" && ended >= (s.from || 1) && broken(s, share, ended)) || null, money = counted.filter(r => r.dollars !== null);
  const state = stop ? stop.then : lost ? lost.then : !counted.length ? "none" : !(counted.length >= rule.minimum_sample) ? "early" : "alive";
  return { state, stop, lost, share, ended, rows: counted, after: rows.length - counted.length, sums, all: describe(counted.map(r => r.net)), before: describe(counted.map(r => r.gross)),
    timely: describe(counted.filter(r => !r.late).map(r => r.net)), compare: compare(counted), typed: rest.length, dollars: { n: money.length, sum: total(money.map(r => r.dollars)) } };
}

/* ------------------------------------------------------------------ fingerprints (SHA-256) */
function sha256(text) {
  const b = new TextEncoder().encode(text), n = b.length, size = ((n + 8 >> 6) + 1) * 64, m = new Uint8Array(size), H = [], K = [], w = new Int32Array(64), rot = (x, k) => x >>> k | x << 32 - k;
  m.set(b); m[n] = 128; new DataView(m.buffer).setUint32(size - 4, n * 8 >>> 0); new DataView(m.buffer).setUint32(size - 8, Math.floor(n / 536870912));
  for (let p = 2; K.length < 64; p++) { let prime = true; for (let f = 2; f * f <= p; f++) if (p % f === 0) prime = false; if (prime) { if (H.length < 8) H.push(Math.sqrt(p) % 1 * 4294967296 | 0); K.push(Math.cbrt(p) % 1 * 4294967296 | 0); } }
  const view = new DataView(m.buffer);
  for (let o = 0; o < size; o += 64) {
    for (let i = 0; i < 64; i++) w[i] = i < 16 ? view.getInt32(o + 4 * i) : (rot(w[i - 2], 17) ^ rot(w[i - 2], 19) ^ w[i - 2] >>> 10) + w[i - 7] + (rot(w[i - 15], 7) ^ rot(w[i - 15], 18) ^ w[i - 15] >>> 3) + w[i - 16] | 0;
    let [a, c, e, g, h, j, k, l] = H;
    for (let i = 0; i < 64; i++) { const x = l + (rot(h, 6) ^ rot(h, 11) ^ rot(h, 25)) + (h & j ^ ~h & k) + K[i] + w[i] | 0, y = (rot(a, 2) ^ rot(a, 13) ^ rot(a, 22)) + (a & c ^ a & e ^ c & e) | 0; l = k; k = j; j = h; h = g + x | 0; g = e; e = c; c = a; a = x + y | 0; }
    [a, c, e, g, h, j, k, l].forEach((v, i) => { H[i] = H[i] + v | 0; });
  }
  return H.map(v => (v >>> 0).toString(16).padStart(8, "0")).join("");
}

/* ------------------------------------------------------------------ the frozen plan */
const th = one("#theme"), modes = ["", "light", "dark"], words = [": as this Mac", ": light", ": dark"]; let look_ = 0; th.addEventListener("click", () => { look_ = (look_ + 1) % 3; if (modes[look_]) root.setAttribute("data-theme", modes[look_]); else root.removeAttribute("data-theme"); one("span", th).textContent = words[look_]; });
const planBox = one("#plan"); if (!planBox) return;
const plan = JSON.parse(planBox.textContent), draft = plan.status !== "frozen", trouble = [];
const code = v => [0, 4, 8].map(i => v.slice(i, i + 4)).join("-").toUpperCase();
const rules = plan.rules.map(p => {
  const R = JSON.parse(p.frozen); R.v = p.version.slice(0, 12); R.box = one("#r-" + R.id); R.form = null; R.others = R.others || [];
  if (sha256(p.frozen) !== p.version || sha256(scoring.toString()) !== R.scoring_code) trouble.push("The plan of \u201c" + R.name + "\u201d does not match its fingerprint. This page was changed after it was made: do not use it.");
  else if (all("[data-f]", R.box).some(e => { const v = e.getAttribute("data-f").split(".").reduce((o, k) => o == null ? o : o[k], R); return v == null || String(v) !== e.textContent; })) trouble.push("A text or a date of \u201c" + R.name + "\u201d was changed on this page after it was made. Do not use it.");
  return R;
});
const blocked = trouble.length > 0;
if (!rules.length) return;                                                                            // nothing to follow: a page to read, nothing to type

/* ------------------------------------------------------------------ time */
const zone = "America/Los_Angeles", clockF = new Intl.DateTimeFormat("en-US", { timeZone: zone, weekday: "short", day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit", hour12: true }), dayF = new Intl.DateTimeFormat("en-US", { timeZone: zone, year: "numeric", month: "2-digit", day: "2-digit" });
const bits = (f, ms) => { const o = {}; f.formatToParts(new Date(ms)).forEach(p => { o[p.type] = p.value; }); return o; };
const pacific = ms => { const o = bits(clockF, ms); return o.weekday + " " + o.day + " " + o.month + " " + o.year + ", " + o.hour + ":" + o.minute + " " + o.dayPeriod.toLowerCase(); };
const dayNo = ms => { const o = bits(dayF, ms); return Date.UTC(+o.year, +o.month - 1, +o.day) / DAY; };
const inDays = n => n === 0 ? "today" : n === 1 ? "tomorrow" : n === -1 ? "yesterday" : n > 0 ? "in " + n + " days" : -n + " days ago";
const timeOf = s => s.slice(s.indexOf(", ") + 2), dateOf = s => s.slice(0, s.indexOf(", "));
if (rules.some(R => R.trades.concat(R.others).some(t => pacific(t.a * MIN) !== t.ap || pacific(t.b * MIN) !== t.bp))) trouble.push("This browser\u2019s table of time zones differs from the one this page was made with. Pacific times on this page may be an hour off: check them before relying on them.");

/* ------------------------------------------------------------------ small tools for the page */
function el(tag, at, ...kids) {
  const e = d.createElement(tag); for (const k in at || {}) { const v = at[k]; if (k === "on") for (const n in v) e.addEventListener(n, v[n]); else if (v === true) e.setAttribute(k, ""); else if (v !== false && v != null) e.setAttribute(k, v); }
  kids.flat().forEach(c => { if (c != null && c !== false) e.append(c); }); return e;
}
const svg = (tag, at, ...kids) => { const e = d.createElementNS("http://www.w3.org/2000/svg", tag); for (const k in at || {}) e.setAttribute(k, at[k]); kids.forEach(c => e.append(c)); return e; };
const ICON = { ok: '<circle cx="8" cy="8" r="8" fill="var(--k)"/><path d="M4.6 8.4l2.3 2.3 4.5-5" fill="none" stroke="#fff" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/>', no: '<circle cx="8" cy="8" r="7" fill="none" stroke="var(--k)" stroke-width="1.8"/><path d="M5.3 5.3l5.4 5.4M10.7 5.3l-5.4 5.4" stroke="var(--k)" stroke-width="1.8" stroke-linecap="round"/>', half: '<circle cx="8" cy="8" r="7" fill="none" stroke="var(--k)" stroke-width="1.8"/><path d="M8 1a7 7 0 0 1 0 14z" fill="var(--k)"/>', ask: '<circle cx="8" cy="8" r="7" fill="none" stroke="var(--k)" stroke-width="1.8" stroke-dasharray="2.6 2.2"/><circle cx="8" cy="8" r="1.7" fill="var(--k)"/>' };
function chip(icon, colour, words) { const s = svg("svg", { viewBox: "0 0 16 16", "aria-hidden": "true" }); s.innerHTML = ICON[icon]; return el("span", { class: "chip", style: "--k:var(" + colour + ")" }, s, el("span", {}, words)); }
const num = (v, n = 1, plain = false) => { if (v === null || v === undefined || !isFinite(v)) return "none yet"; const s = Math.abs(v).toLocaleString("en-US", { minimumFractionDigits: n, maximumFractionDigits: n }), zero = !/[1-9]/.test(s); return (zero || plain && v > 0 ? "" : v < 0 ? MINUS : "+") + s; };
const dollars = v => (v < 0 && Math.round(v) !== 0 ? MINUS : Math.round(v) === 0 ? "" : "+") + "$" + Math.abs(Math.round(v)).toLocaleString("en-US");
const many = (n, a, b) => n + " " + (n === 1 ? a : b || a + "s");

/* ------------------------------------------------------------------ what was typed: lines are only ever added */
const FIELDS = ["r", "v", "c", "k", "do", "q", "p1", "p2", "d", "why", "t", "late", "old"], check = e => sha256(FIELDS.map(f => e[f] == null ? "" : String(e[f])).join("\u001f")).slice(0, 16);
function sound(e) {
  // a line counts only if its check number is right and if it could have been typed like that: not before its minute, with the right mark for late, with prices that are prices
  if (!e || check(e) !== e.x || !(Date.parse(e.t) > 0)) return false; const R = rules.find(x => x.id === e.r && x.v === e.v); if (!R) return true;
  const t = (e.c === "trade" ? R.trades : e.c === "other" ? R.others : []).find(x => x.k === e.k), at = Date.parse(e.t); if (!t || at < t.a * MIN || (e.late === "yes") !== isLate(t, at)) return false;
  if (e.do === "missed") return !!e.why && !e.p1 && !e.p2; const q = R.quotes.find(x => x.id === e.q), fits = s => /^\d+(\.\d+)?$/.test(s) && +s >= q.low && +s <= q.high;
  return e.do === "prices" && !!q && (t.s || {})[e.q] !== "closed" && fits(e.p1) && (e.p2 === "" || fits(e.p2) && at >= t.b * MIN) && (e.d === "" || R.distributions && /^\d*\.?\d+$/.test(e.d));
}
let book = { events: [], filed: [], file: "" }, keeps = false, damaged = 0, map = {};
function read() {
  let s; try { s = localStorage.getItem(plan.store); } catch (x) { return null; }
  if (!s) return null;
  try { const b = JSON.parse(s); if (b && Array.isArray(b.events)) { const good = b.events.filter(sound); damaged = b.events.length - good.length; return { events: good, filed: Array.isArray(b.filed) ? b.filed : [], file: b.file || "" }; } } catch (x) { /* falls through */ }
  try { localStorage.setItem(plan.store + "-damaged-" + Date.now(), s); localStorage.removeItem(plan.store); } catch (x) { /* nothing more to do */ }
  damaged = -1; return null;
}
function join(a, b) {
  const seen = {}, out = []; a.concat(b).forEach(e => { if (!seen[e.x]) { seen[e.x] = 1; out.push(e); } });
  return out.map((e, i) => [e, i]).sort((p, q) => p[0].t < q[0].t ? -1 : p[0].t > q[0].t ? 1 : p[1] - q[1]).map(p => p[0]);
}
function sync() {
  const s = read(); if (s) { book.events = join(s.events, book.events); book.filed = Array.from(new Set(s.filed.concat(book.filed))); if (s.file > book.file) book.file = s.file; } else if (book.events.length) write();              // the browser's store was emptied while the page is open: put everything back
  map = {}; book.events.forEach(e => { const k = e.r + "|" + e.v + "|" + e.c + "|" + e.k; (map[k] = map[k] || []).push(e); });
}
function write() { try { const s = JSON.stringify(book); localStorage.setItem(plan.store, s); keeps = localStorage.getItem(plan.store) === s; } catch (x) { keeps = false; } }
(function () { try { localStorage.setItem(plan.store + "-try", "1"); keeps = localStorage.getItem(plan.store + "-try") === "1"; localStorage.removeItem(plan.store + "-try"); } catch (x) { keeps = false; } })();
const seen = (function () { try { const k = plan.store + "-seen", old = JSON.parse(localStorage.getItem(k) || "null"), s = old && old.first ? { first: old.first, n: old.n + 1 } : { first: new Date().toISOString(), n: 1 }; localStorage.setItem(k, JSON.stringify(s)); return s; } catch (x) { return null; } })();
const typed = (R, c, k) => map[R.id + "|" + R.v + "|" + c + "|" + k] || [];
const isLate = (t, now) => dayNo(now) > dayNo(t.b * MIN) + 2;
function clockTrouble() {
  const now = Date.now(), last = book.events.reduce((m, e) => e.t > m ? e.t : m, "");
  if (now < plan.made * 1000 - 10 * MIN) return "This computer\u2019s clock says " + pacific(now) + ", but this page was made later than that. Set the clock right, then type again.";
  if (last && now < Date.parse(last) - 10 * MIN) return "This computer\u2019s clock says " + pacific(now) + ", but your last entry was typed at " + pacific(Date.parse(last)) + ". Set the clock right, then type again.";
  return "";
}
function add(R, c, t, what) {
  sync(); const h = typed(R, c, t.k), now = Date.now();
  const e = Object.assign({ r: R.id, v: R.v, c, k: t.k, do: "", q: "", p1: "", p2: "", d: "", why: "", t: new Date(now).toISOString(), late: isLate(t, now) ? "yes" : "", old: h.length ? h[h.length - 1].x : "" }, what);
  e.x = check(e); book.events.push(e); write(); sync();
}

/* ------------------------------------------------------------------ the state of one planned day */
const corrects = (a, b) => a.do !== b.do || a.do === "prices" && (a.q !== b.q || a.p1 !== b.p1 || a.p2 !== "" && (a.p2 !== b.p2 || a.d !== b.d));
function look(R, c, t, now) {
  const h = typed(R, c, t.k), e = h.length ? h[h.length - 1] : null, phase = now < t.a * MIN ? "future" : now < t.b * MIN ? "running" : "over";
  const state = e ? e.do === "missed" ? "missed" : e.p1 && e.p2 ? "done" : phase === "over" ? "half" : "first" : phase === "over" ? "empty" : phase;
  return { t, h, e, phase, state, stale: phase === "over" && isLate(t, now), corrected: h.some((x, i) => i > 0 && corrects(h[i - 1], x)) };
}
function survey(R, now) {
  const list = R.trades.map(t => look(R, "trade", t, now)), pick = L => ({ k: L.t.k, q: L.e.q, p1: L.e.p1, p2: L.e.p2, d: L.e.d, late: L.e.late });
  const rest = R.others.map(t => look(R, "other", t, now)).filter(L => L.state === "done");
  const missed = list.filter(L => L.state === "missed").length, noEntry = list.filter(L => L.phase === "over" && (L.state === "empty" || L.state === "half")), open = noEntry.filter(L => L.stale).length;
  const S = draft || blocked ? null : scoring(R, list.filter(L => L.state === "done").map(pick), rest.map(pick), { missed, open });
  return { list, S, missed, open, waiting: noEntry, due: list.filter(L => ["empty", "half", "running"].includes(L.state)), next: list.find(L => L.phase === "future"), running: list.find(L => L.phase === "running") };
}

function stoppedBefore(R) {
  // the state of the record just before every line that changed or filled in the past; the first one that said stop is named
  const mine = book.events.filter(e => e.r === R.id && e.v === R.v && e.c === "trade"); let top = "";
  for (let i = 0; i < mine.length; i++) {
    const e = mine[i], back = e.old || e.k < top; if (e.k > top) top = e.k; if (!back) continue; const last = {}; mine.slice(0, i).forEach(x => { last[x.k] = x; });
    const now = Date.parse(e.t), over = R.trades.filter(t => t.b * MIN <= now), done = over.filter(t => last[t.k] && last[t.k].p1 && last[t.k].p2).map(t => last[t.k]), missed = over.filter(t => last[t.k] && last[t.k].do === "missed").length;
    const S = scoring(R, done, [], { missed, open: over.filter(t => !(last[t.k] && (last[t.k].do === "missed" || last[t.k].p2)) && isLate(t, now)).length }); if (S.stop && S.stop.then === "stop" && S.stop.measure !== "difference") return { t: now, n: S.stop.n };
  }
  return null;
}

/* ------------------------------------------------------------------ one plain sentence */
function sentence(R, V, now) {
  const S = V.S, more = []; let icon, colour, say;
  if (blocked) return { icon: "no", colour: "--crit", say: "Do not use this page: it was changed after it was made.", more };
  if (draft) return { icon: "ask", colour: "--warn", say: "Not started. The plan is a draft.", more };
  if (S.state === "stop") {
    const m = { sum: ["The running sum was ", " bp", "the line stood at "], mean: ["The mean was ", " bp", "the limit is "], upper: ["The upper end of the range was ", " bp", "the limit is "], lower: ["The lower end of the range was ", " bp", "the limit is "], difference: ["The lead over the comparison days was ", " bp", "the limit is "] }[S.stop ? S.stop.measure : "sum"];
    say = S.stop ? "Stop. This rule is finished after " + many(S.stop.n, "trade") + "." : "Stop. Too many planned days are missing.";
    if (S.stop) more.push("Stopping rule: \u201c" + S.stop.words + "\u201d " + m[0] + num(S.stop.value) + m[1] + " after the trade of " + R.trades.find(t => t.k === S.stop.k).m + "; " + m[2] + num(S.stop.limit) + " bp." + (S.after ? " " + many(S.after, "later trade") + " not counted." : ""));
    icon = "no"; colour = "--crit";
  } else if (S.state === "void") { say = "Cannot be judged: " + Math.round(100 * S.share) + "% of the planned days are missed or have no entry."; more.push(S.lost.words); icon = "ask"; colour = "--serious"; }
  else if (S.state === "none") { say = V.waiting.length || V.missed ? "No trade with both prices yet (0 of " + R.minimum_sample + ")." : "Nothing to score yet."; icon = "ask"; colour = "--ref"; }
  else if (S.state === "early") { say = "Too early to say (" + S.all.n + " of " + R.minimum_sample + ")."; icon = "half"; colour = "--s1"; if (R.stopping.some(s => s.measure !== "missed_share" && s.when === "each")) more.push("No stopping line is crossed."); }
  else { say = "Still alive after " + many(S.all.n, "trade") + "."; icon = "ok"; colour = "--good"; more.push(S.all.low > 0 ? "The whole range of the mean lies above zero." : "The range of the mean still includes zero: luck is not ruled out."); }
  const was = S.state === "stop" ? null : stoppedBefore(R); if (was) { more.push("Mind: until " + pacific(was.t) + " this record said stop, after " + many(was.n, "trade") + ". A line typed then changed the past and took the stop away. The plan ends with the first stop."); icon = "no"; colour = "--serious"; }
  const open = V.waiting.length; if (open && S.state !== "stop") more.push(many(open, "past day has", "past days have") + " no result and no reason yet. Until that is filled in, the score may look better or worse than it is.");
  if (dayNo(now) >= Date.parse(R.review_date + "T00:00:00Z") / DAY) more.push("The review date (" + R.review_date + ") has come: read the plan again and judge it by its rules.");
  return { icon, colour, say, more };
}

/* ------------------------------------------------------------------ drawing */
let views = [];
function draw() {
  const now = Date.now(); sync(); views = rules.map(R => survey(R, now)); const cards = one("#cards"); cards.textContent = "";
  rules.forEach((R, i) => { const V = views[i], W = sentence(R, V, now); cards.append(card(R, V, W, now)); score(R, V, W); table(R, V, now); if (!R.form) waiting(R, V); log(R); const cmp = one("details.cmp", R.box); if (cmp && cmp.open) comparisons(R, now); });
  storage(); alarm();
}
function alarm() {
  const words = trouble.slice(); if (!draft && !blocked) { if (!keeps) words.push("This browser does not keep entries for this page (a private window, or storage is switched off). Save the CSV file before you close it."); const c = clockTrouble(); if (c) words.push(c); }
  if (damaged) words.push(damaged < 0 ? "What this browser had kept for this page could not be read. It was put aside. Read your newest CSV file back." : many(damaged, "kept line does", "kept lines do") + " not match the check number and " + (damaged === 1 ? "is" : "are") + " not counted. Read your newest CSV file back.");
  const a = one("#alarm"); a.hidden = !words.length; if (a.textContent !== words.join(" ")) a.textContent = words.join(" ");
}
function card(R, V, W, now) {
  const x = el("div", { class: "box card" }, el("h3", {}, el("a", { href: "#r-" + R.id }, R.name)), el("div", {}, chip(W.icon, W.colour, W.say)));
  const t = V.running || V.next;
  if (t) { const n = dayNo(t.t.a * MIN) - dayNo(now), same = dateOf(t.t.ap) === dateOf(t.t.bp);
    x.append(el("div", { class: "next" }, el("span", { class: "small" }, V.running ? "Running now" : V.list[0] === t ? "First planned day" : "Next planned day"), el("span", { class: "count" }, V.running ? "since " + timeOf(t.t.ap) + " Pacific" : inDays(n)),
      el("p", {}, dateOf(t.t.ap) + ", " + timeOf(t.t.ap) + " to " + (same ? "" : dateOf(t.t.bp) + ", ") + timeOf(t.t.bp) + " Pacific."), el("p", { class: "small" }, (R.where ? "That is " + t.t.m + R.where : "The end of " + t.t.m) + (t.t.n ? ", " + t.t.n : "") + "."))); }
  else x.append(el("p", { class: "next" }, "No planned day is left in this calendar."));
  if (!draft && !blocked && V.due.length) x.append(el("div", {}, el("button", { class: "btn main", type: "button", on: { click: () => open(R, "trade", V.due[0].t) } }, V.waiting.length > 1 ? "Type prices: " + V.waiting.length + " days waiting" : "Type prices")));
  return x;
}
function tile(value, label, small, two) { return el("div", { class: "fig-t" }, el("b", { class: two ? "two" : null }, value), el("span", {}, label), small ? el("small", {}, small) : null); }
function score(R, V, W) {
  const box = one(".score", R.box), S = V.S; box.textContent = ""; box.append(el("p", { class: "say" }, chip(W.icon, W.colour, W.say))); W.more.forEach(m => box.append(el("p", { class: "small" }, m)));
  const place = one(".chartbox", R.box);
  if (!S) { place.textContent = ""; if (!blocked) place.append(el("p", { class: "empty" }, "The score and the chart of the running sum will stand here.")); return; }
  const A = S.all, f = el("div", { class: "figs" });
  f.append(tile(A.n < R.minimum_sample ? A.n + " of " + R.minimum_sample : String(A.n), A.n === 1 ? "trade with both prices" : "trades with both prices", S.stop ? "counted up to the stop; the minimum sample is " + R.minimum_sample : A.n < R.minimum_sample ? R.minimum_sample + " are needed for a verdict" : "the minimum sample of " + R.minimum_sample + " is reached"), tile(String(V.missed + V.open), V.missed + V.open === 1 ? "missed day" : "missed days", V.open ? (V.open === V.missed + V.open ? "no entry" : V.open + " of them without any entry") : V.missed ? "with a reason" : "none so far"));
  f.append(tile(A.n ? num(A.mean) + " bp" : "none yet", "mean per trade after costs", A.se === null ? "standard error from the 2nd trade on" : "standard error " + num(A.se, 1, true) + " bp"), tile(A.low === null ? "none yet" : num(A.low) + " to " + num(A.high) + " bp", "range of the mean, 95%", null, true), tile(A.n ? num(A.sum, 0) + " bp" : "none yet", "running sum after costs"));
  if (R.quotes.some(q => q.contract)) f.append(tile(S.dollars.n ? dollars(S.dollars.sum) : "none yet", "one contract, before tax", S.dollars.n === A.n ? "all trades together" : S.dollars.n + " of " + A.n + " trades typed as future"));
  box.append(f); const late = A.n - S.timely.n;
  if (late) box.append(el("p", { class: "small" }, "Without the " + many(late, "trade") + " entered late: " + (S.timely.n ? "mean " + num(S.timely.mean) + " bp over " + many(S.timely.n, "trade") + "." : "nothing is left.")));
  if (R.comparison) box.append(el("p", { class: "small" }, S.compare ? "Comparison days: " + S.compare.days + " typed, on average " + num(S.compare.others) + " bp before costs. The trades made " + num(S.compare.trades) + " bp before costs. Difference " + num(S.compare.diff) + " bp, standard error " + num(S.compare.se, 1, true) + ", range " + num(S.compare.low) + " to " + num(S.compare.high) + " bp." : "Comparison days: " + S.typed + " typed. A comparison needs at least two trades and two of these days."));
  chart(R, S, place);
}

/* the running sum with its stopping lines */
const lineAt = (L, n) => typeof L === "number" ? L : (L.fixed || 0) + (L.per_trade || 0) * n + (L.per_root_trade || 0) * Math.sqrt(n);
function ticks(lo, hi, want) { const raw = (hi - lo) / want, p = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 2.5, 5, 10].map(k => k * p).find(s => s >= raw * 0.999), out = []; for (let v = Math.ceil(lo / step - 1e-9) * step; v <= hi + step * 1e-6; v += step) out.push(Math.abs(v) < step * 1e-6 ? 0 : v); return out; }
function chart(R, S, place) {
  const W = Math.max(280, place.clientWidth || 700), phone = W < 560, H = phone ? 210 : 250, L = 48, Rm = phone ? 12 : 118, top = 12, bottom = 28, N = Math.max(R.minimum_sample, S.sums.length, 10);
  const lines = R.stopping.filter(s => s.when === "each" && (s.measure === "sum" || s.measure === "mean")).map(s => { const v = "below" in s ? s.below : "at_most" in s ? s.at_most : s.above; return { from: s.from || 1, at: n => s.measure === "mean" ? n * lineAt(v, n) : lineAt(v, n) }; });
  const vals = [0].concat(S.sums); lines.forEach(q => { for (let n = q.from; n <= N; n++) vals.push(q.at(n)); }); let lo = Math.min(...vals), hi = Math.max(...vals); if (hi - lo < 40) { hi += 20; lo -= 20; } const pad = (hi - lo) * 0.06; lo -= pad; hi += pad;
  const X = n => L + (W - L - Rm) * n / N, Y = v => top + (H - top - bottom) * (hi - v) / (hi - lo), s = svg("svg", { class: "run", viewBox: "0 0 " + W + " " + H, height: H, tabindex: "0", role: "img", "aria-label": "Running sum after costs: " + (S.sums.length ? num(S.sums[S.sums.length - 1], 0) + " bp after " + many(S.sums.length, "trade") : "no trade yet") + ". The arrow keys move from trade to trade." });
  ticks(lo, hi, 5).forEach(v => { s.append(svg("line", { class: v === 0 ? "ax" : "gl", x1: L, x2: W - Rm, y1: Y(v), y2: Y(v) })); s.append(svg("text", { x: L - 7, y: Y(v) + 4, "text-anchor": "end" }, v === 0 ? "0" : (v < 0 ? MINUS : "+") + Math.abs(v).toLocaleString("en-US"))); });
  ticks(0, N, phone ? 4 : 8).filter(v => v % 1 === 0).forEach(v => s.append(svg("text", { x: X(v), y: H - 8, "text-anchor": "middle" }, String(v))));
  if (!phone) s.append(svg("text", { x: W - Rm + 7, y: H - 8 }, "trades"));
  if (R.minimum_sample <= N) { const x = X(R.minimum_sample), end = S.sums.length, right = x > W - Rm - 90 || end > R.minimum_sample && Y(S.sums[end - 1]) < top + 36; s.append(svg("line", { class: "gl", x1: x, x2: x, y1: top, y2: H - bottom })); s.append(svg("text", { class: "halo", x: right ? x - 5 : x + 5, y: top + 9, "text-anchor": right ? "end" : "start" }, "minimum sample")); }
  lines.forEach(q => { let p = ""; for (let n = q.from; n <= N; n++) p += (p ? "L" : "M") + X(n).toFixed(1) + " " + Y(q.at(n)).toFixed(1); s.append(svg("path", { class: "rl", d: p })); const y = Y(q.at(N)); if (!phone) s.append(svg("text", { x: W - Rm + 7, y: y + 4 }, "stopping line " + num(q.at(N), 0))); else s.append(svg("text", { class: "halo", x: X(q.from) + 3, y: Y(q.at(q.from)) - 6 }, "stopping line")); });
  const n = S.sums.length;
  if (n) {
    s.append(svg("path", { class: "l1", d: "M" + X(0).toFixed(1) + " " + Y(0).toFixed(1) + S.sums.map((v, i) => "L" + X(i + 1).toFixed(1) + " " + Y(v).toFixed(1)).join("") }));
    const y = Y(S.sums[n - 1]); s.append(svg("circle", { class: S.stop ? "dot x" : "dot", cx: X(n), cy: y, r: 5 })); const flip = X(n) > W - 90, near = lines.some(q => n >= q.from && Math.abs(Y(q.at(n)) - y) < 16), above = near ? (S.stop ? 20 : -12) : 4;
    s.append(svg("text", { class: "v halo", x: flip ? X(n) - 9 : X(n) + 10, y: y + above, "text-anchor": flip ? "end" : "start" }, num(S.sums[n - 1], 0) + " bp" + (S.stop ? ", stop" : "")));
  }
  const xh = svg("line", { class: "xh", y1: top, y2: H - bottom, visibility: "hidden" }); s.append(xh); let at = n;
  const put = i => { if (!n) return; at = Math.max(1, Math.min(n, i)); const r = S.rows[at - 1], b = s.getBoundingClientRect(), k = b.width / W, x = X(at); xh.setAttribute("x1", x); xh.setAttribute("x2", x); xh.setAttribute("visibility", "visible");
    tip("Trade " + at + ", " + R.trades.find(t => t.k === r.k).m, [[num(r.net) + " bp", "this trade after costs" + (r.late ? ", entered late" : "")], [num(S.sums[at - 1], 0) + " bp", "running sum"]].concat(lines.filter(q => at >= q.from).map(q => [num(q.at(at), 0) + " bp", "stopping line"])), b.left + x * k, b.top + Y(S.sums[at - 1]) * k); };
  s.addEventListener("pointermove", e => { const b = s.getBoundingClientRect(); put(Math.round(((e.clientX - b.left) / b.width * W - L) / (W - L - Rm) * N)); }); s.addEventListener("pointerdown", e => { const b = s.getBoundingClientRect(); put(Math.round(((e.clientX - b.left) / b.width * W - L) / (W - L - Rm) * N)); });
  const off = () => { xh.setAttribute("visibility", "hidden"); tipBox.hidden = true; }; s.addEventListener("pointerleave", off); s.addEventListener("blur", off); s.addEventListener("focus", () => { if (s.matches(":focus-visible")) put(at); }); s.addEventListener("keydown", e => { if (e.key === "ArrowLeft") put(at - 1); else if (e.key === "ArrowRight") put(at + 1); else if (e.key === "Escape") off(); else return; e.preventDefault(); });
  place.textContent = ""; place.append(el("figure", {}, el("figcaption", {}, el("b", {}, "Running sum after costs, in bp"), el("span", {}, (n ? "One step for each trade, in order of date." : "The line begins with the first trade.") + (lines.length ? " Dashed: the stopping line. Below it the rule is finished." : ""))), s));
}
const tipBox = el("div", { class: "tip", role: "status", hidden: true }); d.body.append(tipBox);
function tip(title, rows, x, y) { tipBox.textContent = ""; tipBox.append(el("div", {}, title)); rows.forEach(r => tipBox.append(el("div", {}, el("b", {}, r[0]), r[1]))); tipBox.hidden = false; const w = tipBox.offsetWidth, h = tipBox.offsetHeight; let left = x + 14, t = y - h - 12; if (left + w > root.clientWidth - 6) left = x - w - 14; if (left < 6) left = 6; if (t < 6) t = y + 16; tipBox.style.left = left + "px"; tipBox.style.top = t + "px"; }

/* the state column of the calendar */
function stateCell(R, c, L, S, now, next) {
  const n = dayNo(L.t.a * MIN) - dayNo(now), tags = [], button = (words) => draft || blocked ? null : el("button", { class: "btn small", type: "button", on: { click: () => open(R, c, L.t) } }, words); let say, act = null;
  if (L.phase === "future") return [next ? el("b", {}, inDays(n)) : el("span", { class: "muted" }, inDays(n))];
  if (L.state === "done") { const r = result(R, L.e); say = el("b", {}, num(r.net) + " bp"); act = button("Correct"); if (c === "other") say = el("b", {}, num(r.gross) + " bp"); if (L.e.late) tags.push("entered late"); if (L.corrected) tags.push("corrected"); if (S && S.stop && c === "trade" && L.t.k > S.stop.k) tags.push("after the stop, not counted"); }
  else if (L.state === "missed") { say = "missed: " + L.e.why; act = button("Prices after all"); if (L.e.late) tags.push("entered late"); if (L.corrected) tags.push("corrected"); }
  else if (L.state === "running" || L.state === "first") { say = el("b", {}, "running"); act = button(L.state === "first" ? "Correct" : "Type first price"); if (L.state === "first") tags.push("first price typed"); }
  else if (draft) say = el("span", { class: "muted" }, "past");
  else { say = el("b", {}, L.state === "half" ? "second price missing" : "no prices yet"); act = c === "trade" || L.state === "half" ? button("Type prices") : button("Type"); if (c === "trade" && L.stale) tags.push("counts as missed until filled in"); }
  return [say, tags.map(x => el("span", { class: "tag" }, x)), act ? el("div", {}, act) : null];
}
const result = (R, e) => scoring(R, [Object.assign({}, e, { late: "" })], [], { missed: 0, open: 0 }).rows[0];
function table(R, V, now) {
  const rows = all(".plan tr[data-k]", R.box).filter(r => !r.closest(".cmp")); rows.forEach((r, i) => { const L = V.list[i], next = V.running ? L === V.running : L === V.next; r.classList.toggle("is-next", next); const c = one(".st", r); c.textContent = ""; stateCell(R, "trade", L, V.S, now, next).flat().forEach(x => { if (x) c.append(x); }); });
  if (!R.shown) { R.shown = true; const k = one(".plan tr.is-next", R.box); if (k) all("details.cal", R.box).forEach(x => { if (!x.classList.contains("cmp") && !x.classList.contains("log")) x.open = x.contains(k); }); }
}
function comparisons(R, now) {
  const box = one(".cmpbox", R.box); box.textContent = ""; const b = el("tbody");
  R.others.forEach((t, i) => { const L = look(R, "other", t, now), shut = Object.keys(t.s || {}).map(q => el("small", { class: "shut" }, q + (t.s[q] === "closed" ? " is shut at one of the two times" : " may be shut (US holiday): check")));
    b.append(el("tr", { "data-k": t.k }, el("td", { class: "n" }, String(i + 1)), el("td", {}, el("b", {}, t.m), shut), el("td", {}, el("span", { class: "ft" }, el("i", {}, "from"), " " + t.ap), el("span", { class: "ft" }, el("i", {}, "to"), " " + t.bp)), el("td", { class: "st" }, stateCell(R, "other", L, null, now, false)))); });
  box.append(el("div", { class: "tw" }, el("table", { class: "plan" }, el("thead", {}, el("tr", {}, el("th", { class: "n" }, "No."), el("th", {}, R.column), el("th", {}, "Pacific time"), el("th", {}, "State"))), b)));
}
function log(R) {
  const box = one(".logbox", R.box), mine = book.events.filter(e => e.r === R.id && e.v === R.v), foreign = book.events.filter(e => e.r === R.id && e.v !== R.v), gone = {}; mine.forEach(e => { if (e.old) gone[e.old] = 1; }); const have = {}; mine.forEach(e => { have[e.x] = 1; });
  box.textContent = ""; one("summary", box.parentNode).textContent = "Everything typed so far for this rule (" + many(mine.length, "line") + ")";
  if (foreign.length) box.append(el("p", { class: "small" }, many(foreign.length, "line belongs", "lines belong") + " to another version of this rule (" + Array.from(new Set(foreign.map(e => code(e.v)))).join(", ") + "). They are kept and saved, but not counted here."));
  if (!mine.length) { box.append(el("p", { class: "empty" }, "Nothing yet. Every line typed will stand here with its time, corrections included.")); return; }
  const b = el("tbody"); mine.slice().reverse().forEach(e => { const t = (e.c === "trade" ? R.trades : R.others).find(x => x.k === e.k), put = x => gone[e.x] ? el("s", {}, x) : x, notes = [];
    if (e.old) notes.push(have[e.old] ? "replaces the line before it" : "the line it replaced is missing here"); if (gone[e.x]) notes.push("replaced later"); if (e.late) notes.push("entered late"); if (e.do === "prices" && e.why) notes.push("reason: " + e.why);
    b.append(el("tr", {}, el("td", {}, pacific(Date.parse(e.t))), el("td", {}, t ? t.m : e.k, e.c === "other" ? el("small", {}, "comparison day") : null), el("td", {}, put(e.do === "missed" ? "missed: " + e.why : e.q + ": " + e.p1 + (e.p2 ? " then " + e.p2 : ", second price still open") + (e.d ? ", distribution " + e.d : ""))), el("td", {}, el("small", {}, notes.join("; "))))); });
  box.append(el("div", { class: "tw" }, el("table", { class: "typed" }, el("thead", {}, el("tr", {}, el("th", {}, "Typed, Pacific time"), el("th", {}, "Planned day"), el("th", {}, "What was typed"), el("th", {}, "Remark"))), b)));
}

/* ------------------------------------------------------------------ typing prices */
function waiting(R, V) {
  const box = one("#e-" + R.id); box.textContent = "";
  if (blocked) return; if (draft) { box.append(el("p", { class: "empty" }, "Two prices for each planned day will be typed here, or the reason why there are none. This opens when the plan is frozen and the first day has come.")); return; }
  if (!V.due.length) { const n = V.next; box.append(el("p", { class: "empty" }, n ? "Nothing to type now. The next first price is due on " + n.t.ap + " Pacific." : "Nothing to type. No planned day is left.")); return; }
  const w = el("div", { class: "wait" }); V.due.slice(0, 12).forEach(L => w.append(el("button", { class: "btn", type: "button", on: { click: () => open(R, "trade", L.t) } }, dateOf(L.t.bp) + (L.state === "half" ? ": second price" : L.state === "running" ? ": running, first price" : "")))); if (V.due.length > 12) w.append(el("span", { class: "small" }, "and " + (V.due.length - 12) + " more in the list below"));
  box.append(el("p", {}, V.due.length === 1 ? "One day is waiting (Pacific date):" : V.due.length + " days are waiting. Choose one (Pacific dates):"), w);
}
function price(text, q) {
  let s = text.trim().replace(/[\s$]/g, ""); if (/^\d{1,3}(,\d{3})+(\.\d+)?$/.test(s)) s = s.replace(/,/g, ""); if (/^\d+,\d+$/.test(s)) return { bad: "Use a point for the decimals, not a comma." }; if (/^\.\d+$/.test(s)) s = "0" + s;
  if (!/^\d+(\.\d+)?$/.test(s)) return { bad: "\u201c" + text.trim().slice(0, 30) + "\u201d is not a price." }; const v = Number(s);
  if (v < q.low || v > q.high) { const k = [100, 1e4, 1e6, 0.01].find(f => v / f >= q.low && v / f <= q.high); return { bad: text.trim() + " cannot be a price in " + q.unit + (k ? ". Your screen seems to show it times " + k.toLocaleString("en-US") + ": type it as in the example " + q.example + "." : ", the example is " + q.example + ".") }; }
  return { s, v };
}
function open(R, c, t) {
  const now = Date.now(), L = look(R, c, t, now), box = one("#e-" + R.id), old = L.e && L.e.do === "prices" ? L.e : null, fix = L.state === "done" || L.state === "missed" || L.state === "first", mineLast = book.events.filter(e => e.r === R.id && e.q).pop();
  const shut = t.s || {}, usable = R.quotes.filter(q => shut[q.id] !== "closed"), firstQ = old ? old.q : mineLast && usable.some(q => q.id === mineLast.q) ? mineLast.q : (usable[0] || R.quotes[0]).id, id = "f-" + R.id;
  let sure = ""; R.form = t.k; box.textContent = "";
  const quote = () => { const r = one("input[type=radio]:checked", f); return R.quotes.find(q => q.id === (r ? r.value : firstQ)); };
  const f = el("form", { class: "form", novalidate: true, autocomplete: "off" }), head = el("h4", {}, (c === "other" ? "Comparison day: " : "") + t.m + R.where), pre = el("p", { class: "pre", role: "status" }), say = el("div", { role: "alert" });
  const lab = (n, open_, at) => { const i = el("input", { type: "text", inputmode: "decimal", id: id + n, spellcheck: "false", disabled: !open_ }), w = el("span"), h = el("small"); return { box: el("label", { for: id + n }, w, h, i), i, w, h, at }; };
  const p1 = lab("1", now >= t.a * MIN, t.ap), p2 = lab("2", now >= t.b * MIN, t.bp), paid = R.distributions ? lab("3", now >= t.b * MIN, "") : null, why = fix ? lab("4", true, "") : null;
  if (old) { p1.i.value = old.p1; p2.i.value = old.p2; if (paid) paid.i.value = old.d; } const half = L.state === "half"; if (half) p1.i.readOnly = true;
  if (paid) { paid.w.textContent = "Distribution, dollars a share"; paid.h.textContent = "Only if its ex-date lies after " + t.am.slice(0, t.am.indexOf(",")) + " and not after " + t.bm.slice(0, t.bm.indexOf(",")) + ". Usually none: leave it empty."; }
  if (why) { why.w.textContent = "Why is this changed?"; why.h.textContent = "The old entry stays on record."; why.i.removeAttribute("inputmode"); }
  const label = () => { const q = quote(), sell = q.first === "sell"; p1.w.textContent = (sell ? "Sold first" : "Bought first") + ", on paper"; p2.w.textContent = (sell ? "Bought back" : "Sold") + ", on paper"; [p1, p2].forEach(p => { p.h.textContent = p.i.disabled ? "opens " + p.at + " Pacific" : p.at + " Pacific" + (p === p1 ? " (" + t.am.split(", ")[1] + " " + R.place + ")" + (half ? ". On record since " + pacific(Date.parse(L.e.t)) + "; to change it, save first, then press Correct" : "") : " (" + t.bm.split(", ")[1] + " " + R.place + ")"); p.i.placeholder = "like " + q.example; }); };
  const show = () => { sure = ""; say.textContent = ""; const q = quote(), a = p1.i.value.trim() && price(p1.i.value, q), b = p2.i.value.trim() && price(p2.i.value, q), g = paid && paid.i.value.trim() ? paid.i.value.trim() : ""; [p1, p2].forEach((p, i) => { const r = i ? b : a; p.i.setAttribute("aria-invalid", r && r.bad ? "true" : "false"); });
    if (a && b && !a.bad && !b.bad && (!g || isFinite(Number(g)))) { const r = result(R, { k: t.k, q: q.id, p1: a.s, p2: b.s, d: g }); pre.textContent = c === "other" ? "Result: " + num(r.gross) + " bp before costs. Comparison days carry no costs." : "Result: " + num(r.gross) + " bp, less " + r.cost + " bp of cost: " + num(r.net) + " bp." + (r.dollars !== null ? " One contract, before tax: " + dollars(r.dollars) + "." : ""); }
    else pre.textContent = a && a.bad ? a.bad : b && b.bad ? b.bad : ""; };
  if (R.quotes.length > 1) f.append(head, el("fieldset", { class: "pick" }, el("legend", {}, "Which price do you type?"), R.quotes.map(q => el("label", {}, el("input", { type: "radio", name: id + "q", value: q.id, checked: q.id === firstQ, disabled: shut[q.id] === "closed" || half && q.id !== firstQ, on: { change: () => { label(); show(); } } }), q.name + (shut[q.id] === "closed" ? " (shut at one of the two times)" : "")))));
  else f.append(head);
  if (L.stale) f.append(el("p", { class: "small" }, "This day ended " + inDays(dayNo(t.b * MIN) - dayNo(now)) + ". What you type now is marked \u201centered late\u201d."));
  if (Object.values(shut).includes("check")) f.append(el("p", { class: "small" }, "Near a US holiday: check on the exchange\u2019s holiday calendar whether the future traded at both times."));
  f.append(el("div", { class: "fields" }, p1.box, p2.box, paid ? paid.box : null, why ? why.box : null), pre, say);
  const close = () => { R.form = null; draw(); }, fail = w => { say.textContent = ""; say.append(el("div", { class: "bad" }, w.map(x => el("p", {}, x)))); };
  const ready = () => { const k = clockTrouble(); if (k) { fail([k]); return false; } if (blocked) return false; if (Date.now() < t.a * MIN) { fail(["This day has not come yet: the first price is due on " + t.ap + " Pacific."]); return false; } if (why && !clean(why.i.value)) { fail(["Say in a few words why this entry is changed."]); why.i.focus(); return false; } return true; };
  const missBox = el("div", { hidden: true }), reasons = ["I was away", "I forgot", "No price to be had", "Market shut", "Computer or connection failed", "Calendar changed", "Another reason"], sel = el("select", { "aria-label": "Reason" }, reasons.map(r => el("option", {}, r))), word = el("input", { type: "text", "aria-label": "More about the reason", placeholder: "more, if you like", maxlength: "120" });
  missBox.append(el("div", { class: "fields" }, el("label", {}, "Why are there no prices?", sel), el("label", {}, "In your words", word)), el("div", { class: "btns" }, el("button", { class: "btn main", type: "button", on: { click: () => { if (!ready()) return; const w = clean(word.value); if (sel.value === "Another reason" && !w) { fail(["Write the reason in a few words."]); return; } add(R, c, t, { do: "missed", why: (sel.value === "Another reason" ? w : sel.value + (w ? ", " + w : "")) + (why ? " (changed: " + clean(why.i.value) + ")" : "") }); close(); } } }, "Save as missed")));
  const buttons = el("div", { class: "btns" }, el("button", { class: "btn main", type: "submit" }, "Save"), el("button", { class: "btn", type: "button", on: { click: () => { missBox.hidden = !missBox.hidden; } } }, "No prices: mark as missed"), el("button", { class: "btn", type: "button", on: { click: close } }, "Close"));
  if (L.state === "missed") one("button:nth-child(2)", buttons).remove(); if (c === "other") one("button:nth-child(2)", buttons) && one("button:nth-child(2)", buttons).remove();
  f.append(buttons, missBox);
  f.addEventListener("input", e => { if (e.target !== word) show(); });
  f.addEventListener("submit", e => {
    e.preventDefault(); const q = quote(), bad = [], ask = []; if (!ready()) return;
    const a = p1.i.value.trim() ? price(p1.i.value, q) : { bad: "The first price is missing." }, b = p2.i.value.trim() ? p2.i.disabled ? { bad: "The second price is not due before " + t.bp + " Pacific." } : price(p2.i.value, q) : { s: "" }; let g = paid ? paid.i.value.trim().replace(/[\s$]/g, "") : "";
    if (a.bad) bad.push(a.bad); if (b.bad) bad.push(b.bad); if (g && !/^\d*\.?\d+$/.test(g)) bad.push("The distribution is not a number."); if (g && Number(g) === 0) g = ""; if (!b.s && now >= t.b * MIN && c === "other") bad.push("The second price is missing."); if (shut[q.id] === "closed") bad.push(q.name + " did not trade at one of the two times.");
    if (old && old.q === q.id && old.p1 === a.s && old.p2 === b.s && old.d === g) bad.push("Nothing is changed."); if (g && Number(g) > 0.05 * a.v) bad.push("That distribution is more than 5% of the price.");
    if (bad.length) { fail(bad); return; }
    [["first", a], ["second", b]].forEach(([n, x]) => { if (x.s && Math.abs(x.v / q.step - Math.round(x.v / q.step)) > 1e-4) ask.push("The " + n + " price " + x.s + " does not fit the steps of " + q.step.toFixed(10).replace(/0+$/, "") + " in which it is quoted."); });
    if (b.s) { const r = result(R, { k: t.k, q: q.id, p1: a.s, p2: b.s, d: g }); if (Math.abs(r.gross) > (q.big_move_bp || 300)) ask.push("That is a move of " + num(Math.abs(r.gross) / 100, 1, true) + "% between the two prices. Is a digit wrong?"); if (a.v === b.v) ask.push("Both prices are the same."); }
    const key = JSON.stringify([q.id, a.s, b.s, g]); if (ask.length && sure !== key) { sure = key; say.textContent = ""; say.append(el("div", { class: "ask" }, ask.map(x => el("p", {}, x)), el("p", {}, "If it is right, press Save once more."))); return; }
    add(R, c, t, { do: "prices", q: q.id, p1: a.s, p2: b.s, d: g, why: why ? clean(why.i.value) : "" }); close();
  });
  label(); box.append(f); show(); const goal = [p1, p2].find(p => !p.i.disabled && !p.i.readOnly && !p.i.value) || p1; box.scrollIntoView({ block: "center" }); if (!goal.i.disabled) goal.i.focus({ preventScroll: true });
}
const clean = s => s.replace(/[\u0000-\u001f\u007f]+/g, " ").replace(/^[\s=+\-@]+/, "").trim().slice(0, 200);

/* ------------------------------------------------------------------ the CSV file */
const HEAD = ["rule", "version", "kind", "planned_date", "entry", "quote", "first_price", "second_price", "distribution", "reason", "typed_at_utc", "late", "replaces", "check", "typed_at_pacific", "first_side", "result_before_cost_bp", "result_after_cost_bp", "counts"], KIND = { trade: "trade", other: "comparison day" }, END = "END OF FILE";
const q1 = s => { s = String(s == null ? "" : s); return /[",\n\r]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s; };
function csvText() {
  const gone = {}; book.events.forEach(e => { if (e.old) gone[e.old] = 1; }); const out = [HEAD];
  book.events.forEach(e => { const R = rules.find(x => x.id === e.r && x.v === e.v), q = R && R.quotes.find(x => x.id === e.q), r = R && q && e.p1 && e.p2 ? result(R, e) : null;
    out.push([e.r, code(e.v), KIND[e.c] || e.c, e.k, e.do, e.q, e.p1, e.p2, e.d, e.why, e.t, e.late, e.old, e.x, pacific(Date.parse(e.t)), q ? q.first === "sell" ? "sold first" : "bought first" : "", r ? r.gross.toFixed(3) : "", r && e.c === "trade" ? r.net.toFixed(3) : "", gone[e.x] ? "no, replaced" : "yes"]); });
  out.push([END, book.events.length + " lines", "", "", "", "", "", "", "", "", new Date().toISOString(), "", "", sha256(book.events.map(e => e.x).join(",")).slice(0, 16)]);
  return out.map(r => r.map(q1).join(",")).join("\r\n") + "\r\n";
}
function parse(text) {
  const rows = []; let row = [], s = "", inq = false; text = text.replace(/^\ufeff/, ""); const sep = (text.split(/\r?\n/, 1)[0].match(/;/g) || []).length > 5 ? ";" : ",";
  for (let i = 0; i < text.length; i++) { const c = text[i]; if (inq) { if (c === '"') { if (text[i + 1] === '"') { s += '"'; i++; } else inq = false; } else s += c; } else if (c === '"') inq = true; else if (c === sep) { row.push(s); s = ""; } else if (c === "\n" || c === "\r") { if (c === "\r" && text[i + 1] === "\n") i++; row.push(s); rows.push(row); row = []; s = ""; } else s += c; }
  if (s || row.length) { row.push(s); rows.push(row); } return rows.filter(r => r.some(x => x.trim()));
}
function readText(text, name) {
  const say = (...w) => { const b = one("#fileword"); b.textContent = ""; w.flat().forEach(x => b.append(x instanceof Node ? x : el("p", {}, x))); }, rows = parse(text), head = (rows.shift() || []).map(x => x.trim()), at = {}; HEAD.forEach(h => { at[h] = head.indexOf(h); });
  const need = HEAD.slice(0, 14).filter(h => at[h] < 0); if (need.length) { say(name + " is not a file of this page. Nothing was read."); return; }
  sync(); const have = {}; book.events.forEach(e => { have[e.x] = 1; }); const good = [], bad = [], back = { trade: "trade", "comparison day": "other" }; let end = null, known = 0; const names = ["r", "v", "c", "k", "do", "q", "p1", "p2", "d", "why", "t", "late", "old", "x"];
  rows.forEach((r, i) => { const g = {}; names.forEach((n, j) => { g[n] = r[at[HEAD[j]]] || ""; }); if (g.r === END) { end = g; return; } g.c = back[g.c] || g.c; g.v = g.v.replace(/-/g, "").toLowerCase(); if (!sound(g)) { bad.push([i + 2, g]); return; } if (have[g.x]) known++; else { have[g.x] = 1; good.push(g); } g.seen = 1; });
  const read_ = rows.filter(r => r[at.rule] !== END).length, whole = end && end.v === read_ + " lines" && !bad.length && sha256(rows.filter(r => r[at.rule] !== END).map(r => r[at.check]).join(",")).slice(0, 16) === end.x;
  good.forEach(e => { delete e.seen; }); book.events = join(book.events, good); book.filed = Array.from(new Set(book.filed.concat(rows.map(r => r[at.check]).filter(x => have[x])))); write(); draw();
  const w = [good.length ? "Read back from " + name + ": " + many(good.length, "line") + " added" + (known ? ", " + known + " already here" : "") + "." : known ? "Everything in " + name + " was already here (" + many(known, "line") + ")." : "No usable line in " + name + "."];
  if (!end) w.push("The end of the file is missing: rows may have been cut off."); if (bad.length || end && !whole) w.push(bad.length ? many(bad.length, "row does", "rows do") + " not match the check number or the planned times (row " + bad.slice(0, 8).map(b => b[0]).join(", ") + "). Something changed the file outside this page, for example a spreadsheet program. Not read." : "The file does not hold the number of rows it was saved with: rows were removed or added outside this page.");
  const others = good.filter(e => !rules.some(R => R.id === e.r && R.v === e.v)).length; if (others) w.push(many(others, "line belongs", "lines belong") + " to another version of a rule. Kept, but not counted.");
  if (bad.length && !draft) w.push(el("button", { class: "btn", type: "button", on: { click: () => { const n = takeOver(bad.map(b => b[1])); say(many(n, "row") + " taken over as new lines typed today, marked \u201cfrom a changed file\u201d. " + (bad.length - n ? many(bad.length - n, "row") + " could not be understood." : "")); draw(); } } }, "Take these rows over, marked as changed"));
  say(w);
}
function takeOver(rows) {
  let n = 0; const day = s => { s = s.trim(); let m = /^(\d{4})-(\d{1,2})-(\d{1,2})/.exec(s); if (m) return m[1] + "-" + m[2].padStart(2, "0") + "-" + m[3].padStart(2, "0"); m = /^(\d{1,2})\/(\d{1,2})\/(\d{2,4})$/.exec(s); return m ? (m[3].length === 2 ? "20" + m[3] : m[3]) + "-" + m[1].padStart(2, "0") + "-" + m[2].padStart(2, "0") : ""; };
  rows.forEach(g => { const R = rules.find(x => x.id === g.r && x.v === g.v), k = day(g.k), t = R && (g.c === "other" ? R.others : R.trades).find(x => x.k === k); if (!t || Date.now() < t.a * MIN) return; const q = R.quotes.find(x => x.id === g.q), h = typed(R, g.c, k), last = h[h.length - 1];
    if (g.do === "missed") { if (last) return; add(R, g.c, t, { do: "missed", why: "from a changed file: " + clean(g.why) }); n++; return; }
    const a = q && price(g.p1, q), b = q && g.p2 ? price(g.p2, q) : { s: "" }; if (!a || a.bad || b.bad || b.s && Date.now() < t.b * MIN || last && last.p1 === a.s && last.p2 === b.s) return; add(R, g.c, t, { do: "prices", q: q.id, p1: a.s, p2: b.s, d: /^\d*\.?\d+$/.test(g.d) ? g.d : "", why: "from a changed file" }); n++; });
  return n;
}
function storage() {
  const box = one("#storestate"), n = book.events.length, left = book.events.filter(e => !book.filed.includes(e.x)).length, off = draft || blocked || !n; ["#savecsv", "#copycsv"].forEach(s => { one(s).disabled = off; }); one("#readcsv").disabled = draft || blocked; box.textContent = "";
  if (draft) box.append("Nothing can be typed yet, so there is nothing to save."); else if (!n) box.append("Nothing typed yet in this browser. If you have a saved file, read it back.");
  else box.append(el("b", {}, left ? many(left, "line is", "lines are") + " in no file yet." : book.file ? "Every line has gone into a file." : "Every line came from the file you read back."), " " + many(n, "line") + " in this browser. " + (book.file ? "Last file made " + pacific(Date.parse(book.file)) + " Pacific." : "This browser has made no file yet."));
  one("#memory").textContent = !seen || !keeps ? "Memory check: this browser does not remember anything for this page." : seen.n === 1 ? "Memory check: this browser opens this page for the first time. Close the page and open it again: this line then says since when the browser remembers it." : "Memory check: this browser has remembered this page since " + pacific(Date.parse(seen.first)) + " Pacific (opened " + seen.n + " times). If that date ever jumps forward, its memory was wiped: read your newest file back.";
  one("#csvtext").value = off ? "" : csvText();
}
function filed() { book.filed = book.events.map(e => e.x); book.file = new Date().toISOString(); write(); storage(); }
one("#savecsv").addEventListener("click", () => {
  sync(); const o = bits(dayF, Date.now()), h = new Date(), name = "paper_tracking_" + o.year + "-" + o.month + "-" + o.day + "_" + String(h.getHours()).padStart(2, "0") + String(h.getMinutes()).padStart(2, "0") + ".csv", url = URL.createObjectURL(new Blob(["\ufeff" + csvText()], { type: "text/csv;charset=utf-8" })), a = el("a", { href: url, download: name });
  d.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 120000); filed(); const b = one("#fileword"); b.textContent = ""; b.append(el("p", {}, "The browser was asked to save " + name + ". Look into your Downloads folder whether it is there."));
});
one("#copycsv").addEventListener("click", () => { const t = one("#csvtext"); t.focus(); t.select(); let ok = false; try { ok = d.execCommand("copy"); } catch (x) { ok = false; } one("#copycsv").textContent = ok ? "Copied" : "Press Command and C"; if (ok) filed(); setTimeout(() => { one("#copycsv").textContent = "Copy the text"; }, 4000); });
one("#readcsv").addEventListener("click", () => one("#file").click());
one("#file").addEventListener("change", () => { const x = one("#file"), f = x.files[0]; if (!f) return; const r = new FileReader(); r.onload = () => { readText(String(r.result), f.name); x.value = ""; }; r.onerror = () => { one("#fileword").textContent = "The file could not be opened."; }; r.readAsText(f); });

/* ------------------------------------------------------------------ start */
rules.forEach(R => { const c = one("details.cmp", R.box); if (c) c.addEventListener("toggle", () => { if (c.open) comparisons(R, Date.now()); }); });
window.addEventListener("storage", e => { if (e.key === plan.store) draw(); }); d.addEventListener("visibilitychange", () => { if (!d.hidden) draw(); }); setInterval(draw, 30000);
let wide = root.clientWidth; window.addEventListener("resize", () => { if (root.clientWidth !== wide) { wide = root.clientWidth; draw(); } }); window.addEventListener("scroll", () => { tipBox.hidden = true; }, { passive: true });
draw(); if (!draft && !blocked) { if (book.events.length && !read()) write(); }
})();

"""Builds the owner's report, one HTML file that needs nothing else, from the files in research/V15/results.

    v15run build.py                                 results/  ->  research/V15/V15_REPORT.html
    v15run build.py --results DIR --out FILE        a test build; anything but the real results folder is stamped TEST DATA

This program holds no conclusion and no figure. It prints what the files say and marks each figure with the file, row and column it came from, so that
check.py can compare them. A missing file never stops it: the section says "Not done tonight" and the file is named at the foot of the page.

THE FILES (columns in any order; capital letters and spaces do not matter; columns nobody expected are printed at the end; an empty cell prints a dash)
Written by export.py: families.csv, register.csv, counts.json, main_tests.json, basket/{days,members}.csv, slate.csv, candidates/<folder>/{days,trades,neighbours,costs,delays,extra}.csv, {stats,examples,card}.json.
card.json is only a draft and is never written twice: complete it by hand. Its keys: instrument, contract_and_roll, time_frame, session, clock_exchange, clock_pacific,
inputs_and_formula, threshold, stay_flat_when, order_and_fill, stop_or_defined_risk, exit, flat_time, costs, size, suspension_rule, biggest_counterexample,
what_would_prove_it_wrong. What is missing is named on the page.
Their headings and one example row, only needed to repair one by hand ("..." = and so on; an example row leaves cells out):
  families.csv          family,desk,market,horizon,mechanism,first_date,last_date,configs,days,primary_net,primary_excess,unit,p_net,p_excess,family_p,programme_p,gate_failed,stage,reason,...
                        gap_fade,openers,US stock index funds,Within one day,Dealers who ...,2016-01-04,2021-12-31,9,812,-0.42,-0.31,bp of gross notional per session,0.61,0.58,0.74,0.99,
                        loses money after costs,rejected,The main rule loses money after costs.
                        dev_stage: what the development years alone say. stage: rejected, insufficient_evidence, exploratory, development_pass, replicated, failed_validation, validated, consistent (passed, but a close relative was known to have done
                        well in those years: set it through overrides.csv, also as status in slate.csv), failed_final or final (confirmed by the final years)
  register.csv          id,family,kind,spec,days,net,excess,x2,x4,p_net,p_excess,family_p,programme_p,split,verdict,unit,time
                        dev-5514-1fcc,gap_fade,primary,"{""k"": 1.0}",812,-0.42,-0.31,-1.4,-3.5,0.61,0.58,0.74,0.99,development,loses money after costs,bp of gross notional per session,2026-12-24T23:20:55
  slate.csv             rank,family,folder,name,rule,trial_ids,status,unit,dev_x1,dev_x2,dev_x4,dev_per_trade,dev_per_day,...,val_x1,val_x2,val_x4,...,gates_passed,gates_failed,strongest_objection
                        1,gap_fade,gap_fade,Fade the opening gap in SPY,Sell ...,dev-5514-1fcc; val-5514-9bc9,failed_validation,bp per traded day,2.1,1.2,-0.7,2.1,1.4,...,-0.3,-1.2,-3.1,...,
  days.csv              date,split,eligible,traded,gross,cost,net,bench,excess          2019-03-04,development,1,1,6.2,1.0,5.2,0.4,4.8
  trades.csv            split,session,instrument,side,size,entry_date,entry_time,entry_price,exit_date,exit_time,exit_price,exit_reason,gross,cost,net
                        development,2019-03-04,SPY,short,1.0,2019-03-04,09:31,100.00,2019-03-04,12:00,99.815,clock,18.5,1.0,17.5
  costs.csv             split,multiple,net                             development,2,1.2            (multiple 0, 1, 2, 4)
  delays.csv            split,delay_minutes,net                        development,1,0.9
  neighbours.csv        parameter,value,net,excess,chosen,id           k,1.2,1.7,0.8,0,dev-77aa-0c1d
  extra.csv             check,result,note                              Without the ten largest gaps,+0.4 bp,Half of the result came from ten days
  counts.json           {"families_registered": 186, "rules_evaluated": 1500, "ideas_proposed": 240, "start_time": "2026-12-24 15:01"}
  main_tests.json       {"basket": {"status": "failed", "members": 9, "validation": {"net": 1.1, "ci_low": -0.4, "ci_high": 2.6, "excess": 0.7, "p_net": 0.07, "p_excess": 0.12, "p_holm": 0.12, "days": 746}},
                         "gap_split": {"status": "not_opened", "development": {"with_gap": 9.1, "rest": 1.2, "difference": 7.9, "p": 0.01}}}          status: passed, failed or not_opened
  basket/members.csv    family,name,folder,weight,dev_net,val_net,id                  gap_fade,Fade the opening gap,gap_fade,0.11,2.1,-0.3,dev-5514-1fcc
Written by hand, headings and one example row:
  verdict.json          {"headline": "No rule is ready for real money", "status": "no_edge", "sentences": ["...", "..."], "best_lead": "...", "cheapest_next_test": "...",
                         "what_would_change_it": "...", "click_next": ["See the shortlist", {"text": "Read the answers to your questions", "go": "questions"}]}
                         status: no_edge, watch or candidate. go: funnel, main, shortlist, tested, questions, repairs, checks, data, honesty, files, tracking.
                         Optional: "figures": [{"file": "counts.json", "path": "rules_evaluated", "label": "exact rules tried"}] (at most five), "not_checked": ["..."]
  owner_questions.json  [{"question": "Does a bigger target earn more?", "short_answer": "No.", "table": [{"target": "2 x stop", "after costs, bp": -0.8}], "source": "file"}]
  issues.csv            area,fault,reproduced,fixed,could it change an earlier answer,evidence,commit
                        Data,Half days were read as full days,yes,yes,"Yes, rules that trade after 13:00",test_calendar.py,ab12cd3
  regression.csv        check,expected,got,match,why
                        "Noise band on QQQ, trades",1050,1048,no,Two half days are handled correctly now
  builds.csv            where,what,result
                        This Mac,Backend tests,512 passed
  coverage.csv          dataset,instrument,first,last,sessions,gaps,used for
                        One-minute bars,SPY,2016-01-04,2021-12-31,1511,none,One-day rules
  exposures.csv         who,what was seen,period,used
                        Worker 3,One closing price in a file name,2025,no
  backlog.csv           area,what,why later
                        Updater,Ask before a second update,Not needed for the research
  accounts.csv          family,rule_set,chance to pass,chance to break the rules          (any columns after the first two; shown with the rule of that family)
                        gap_fade,"Account A, 50K",18%,71%
  forward.json          {"start": "Monday 28 December 2026", "rule": "...", "what to record": ["..."], "it has failed if": "..."}          (any keys)
  overrides.csv         file,row,column,value          (read by export.py, survives a new export; row = family, for slate.csv the folder, empty for counts.json)
                        families.csv,gap_fade,rebuilt,yes
                        families.csv,gap_fade,name,Fade the opening gap in SPY          (a plain name; without it the big table shows the first words of the idea)
                        slate.csv,gap_fade,strongest_objection,Ten days hold the whole profit
                        counts.json,,end_time,2026-12-24 22:10
Optional: glossary.csv (word,meaning), not_checked.csv (item,why,what it would take), spot_checks.csv (any columns), rerun.json (any keys)."""
from __future__ import annotations
import argparse, base64, csv, hashlib, html, json, math, os, re, sys
from datetime import date, datetime, timedelta
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent; REAL = HERE.parent / "results"; MINUS, DASH = "\u2212", "\u2014"
esc = lambda s: html.escape(str(s), quote=True)


def scrub(s):
    """The page may be forwarded: the owner's account name and temporary folders do not belong in it."""
    s = re.sub(r"/Users/[^/\s]+/Coding/strata/", "", str(s)); s = re.sub(r"/(?:private/)?tmp/claude-\d+/\S*?/scratchpad/v15/", "working folder/", s); return re.sub(r"/Users/[^/\s]+/", "~/", s)


def f(v):
    try: x = float(str(v).replace(",", "").replace(MINUS, "-").replace("%", "")); return x if math.isfinite(x) else None
    except (TypeError, ValueError): return None


def fmt(v, kind="n2"):
    """Text of one figure. n2: signed, two decimals. u2: unsigned. int: 1,234. p: chance. pct: 12.3%. auto: as written, with thousands separators."""
    if v is None or str(v).strip() == "": return DASH
    x = f(v)
    if x is None: return scrub(v)
    if kind == "p": return "<0.001" if x < .001 else f"{x:.3f}"
    if kind == "int": return f"{x:,.0f}".replace("-", MINUS)
    m = re.fullmatch(r"([nu])(\d)", kind)
    if m: s = f"{abs(x):,.{m.group(2)}f}"; zero = float(s.replace(",", "")) == 0; return ("" if zero else MINUS if x < 0 else "+" if m.group(1) == "n" else "") + s
    if kind.startswith("pct"): d = int(kind[3:] or 1); return fmt(x, f"n{d}") + "%"
    if kind.startswith("upct"): d = int(kind[4:] or 1); return fmt(x, f"u{d}") + "%"
    s = str(v).strip(); return f"{x:,.0f}".replace("-", MINUS) if re.fullmatch(r"-?\d{5,}", s) else s.replace("-", MINUS, 1) if s.startswith("-") else s


# ------------------------------------------------------------------------------------------------ reading
norm = lambda c: re.sub(r"_+", "_", re.sub(r"^validation_", "val_", re.sub(r"^development_", "dev_", re.sub(r"\W+", "_", str(c).strip().lower())))).strip("_")


class Rows(list):
    """Rows of a CSV file; keys are normalised, orig keeps the file's own headings."""
    def __init__(self, name, rows=(), orig=None): super().__init__(rows); self.name, self.orig = name, orig or {}
    def has(self, c): return any(str(r.get(c) or "").strip() for r in self)


class Data:
    def __init__(self, folder): self.dir = folder; self.missing = []
    def path(self, n): return self.dir / n
    def csv(self, n, need=True):
        p = self.path(n)
        if not p.exists() or not p.read_text(encoding="utf-8-sig").strip(): self.missing.append(n) if need else None; return None
        with open(p, newline="", encoding="utf-8-sig") as fh:
            r = csv.reader(fh); head = next(r); keys = []
            for h in head:
                k = norm(h); k = re.sub(r"_(?:net_)?([124])x$", r"_x\1", k); keys.append(k)
            out = Rows(n, orig=dict(zip(keys, head)))
            for i, x in enumerate(r):
                if any(z.strip() for z in x): out.append({**dict(zip(keys, x)), "_i": len(out)})
            return out
    def json(self, n, need=True):
        p = self.path(n)
        if not p.exists() or not p.read_text(encoding="utf-8-sig").strip(): self.missing.append(n) if need else None; return None
        try: return json.loads(p.read_text(encoding="utf-8-sig"))
        except ValueError as e: sys.exit(f"{n} is not valid JSON: {e}")


# ------------------------------------------------------------------------------------------------ pieces of page. data-f file, data-r row, data-c column, data-p path in a JSON file, data-w how a figure was worked out
def cell(t, r, c, kind="text", tag="td", cls="", extra="", cut=None, lead=""):
    raw = r.get(c); v = "" if raw is None else str(raw).strip(); a = ""
    if kind == "text": shown = scrub(v) if v else DASH
    else: shown = fmt(v, kind); cls = (cls + " r").strip() if tag == "td" and f(v) is not None or not v else cls
    if cut and len(shown) > cut: shown = shown[:cut].rsplit(" ", 1)[0].rstrip(",;:. ") + " …"; a = ' data-cut="1"'
    return f'<{tag} data-c="{esc(t.orig.get(c, c))}"{a}{f" class={chr(34)}{cls}{chr(34)}" if cls else ""}>{lead}<span>{esc(shown)}</span>{extra}</{tag}>' if extra or lead else f'<{tag} data-c="{esc(t.orig.get(c, c))}"{a}{f" class={chr(34)}{cls}{chr(34)}" if cls else ""}>{esc(shown)}</{tag}>'


def src(d, *names, tail=""):
    """The line under each block that says where its figures come from."""
    ok = [n for n in names if (d.dir / n).exists()]; return f'<p class="src">Figures from {", ".join(link(d, n) for n in ok)}{"." if ok else "nowhere yet."}{" " + tail if tail else ""}</p>' if ok else ""


def link(d, n, text=None): return f'<a href="{esc(d.rel + "/" + n)}">{esc(text or n.rsplit("/", 1)[-1])}</a>'
def none(what="Not done tonight.", why=""): return f'<p class="empty">{esc(what)}{" " + esc(why) if why else ""}</p>'
def words(k): s = re.sub(r"[_\-]+", " ", str(k)).strip(); return s[:1].upper() + s[1:]


ICON = {"no": '<circle cx="8" cy="8" r="7" fill="none" stroke="var(--k)" stroke-width="1.8"/><path d="M5.3 5.3l5.4 5.4M10.7 5.3l-5.4 5.4" stroke="var(--k)" stroke-width="1.8" stroke-linecap="round"/>', "ok": '<circle cx="8" cy="8" r="8" fill="var(--k)"/><path d="M4.6 8.4l2.3 2.3 4.5-5" fill="none" stroke="#fff" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/>',
        "half": '<circle cx="8" cy="8" r="7" fill="none" stroke="var(--k)" stroke-width="1.8"/><path d="M8 1a7 7 0 0 1 0 14z" fill="var(--k)"/>', "ask": '<circle cx="8" cy="8" r="7" fill="none" stroke="var(--k)" stroke-width="1.8" stroke-dasharray="2.6 2.2"/><circle cx="8" cy="8" r="1.7" fill="var(--k)"/>', "eye": '<path d="M1 8s2.6-4.6 7-4.6S15 8 15 8s-2.6 4.6-7 4.6S1 8 1 8z" fill="none" stroke="var(--k)" stroke-width="1.7"/><circle cx="8" cy="8" r="2.2" fill="var(--k)"/>'}
STAGE = {"final": ("ok", "--good", "Confirmed by the final years"), "consistent": ("half", "--s1", "Consistent with what was known"), "failed_final": ("no", "--crit", "Not confirmed by the final years"), "validated": ("ok", "--good", "Passed the unseen years"), "failed_validation": ("no", "--crit", "Failed the unseen years"), "replicated": ("half", "--s1", "Development pass, rebuilt twice"), "development_pass": ("half", "--s1", "Passed development only"),
         "exploratory": ("half", "--serious", "Passed some gates"), "insufficient_evidence": ("ask", "--ref", "Too little data to say"), "rejected": ("no", "--ref", "Rejected")}
MAIN = {"split": ("eye", "--warn", "Passed in one program, narrowly missed in the other"), "passed": ("ok", "--good", "Passed"), "failed": ("no", "--crit", "Failed"), "not_opened": ("ask", "--ref", "Unseen years not opened yet")}
STATUS = {"no_edge": ("no", "--ref", "No edge found"), "watch": ("eye", "--warn", "Worth watching, not proven"), "candidate": ("eye", "--warn", "Worth following on paper, not proven")}
PASSED = ("development_pass", "replicated", "failed_validation", "validated", "consistent", "failed_final", "final")
stagekey = lambda s: re.sub(r"\W+", "_", str(s or "").strip().lower())


def chip(k, table=STAGE, big=False):
    i, col, w = table.get(stagekey(k), ("ask", "--ref", words(k) or "Not stated")); return f'<span class="chip{" big" if big else ""}" style="--k:var({col})"><svg viewBox="0 0 16 16" aria-hidden="true">{ICON[i]}</svg>{esc(w)}</span>'


def table(t, cols, cls="", tall=False, sort=True, minw=None, part=False):
    """A CSV file as a table. cols: (column, heading, kind, class). Columns that are empty everywhere are left out; columns nobody expected are added at the end."""
    known = {c[0] for c in cols}; cols = [c for c in cols if t.has(c[0])] + [(c, words(h), "auto", "") for c, h in t.orig.items() if c not in known and t.has(c)]
    num = {c[0]: c[2] != "text" and all(f(r.get(c[0])) is not None or not str(r.get(c[0]) or "").strip() for r in t) for c in cols}
    head = "".join(f'<th scope="col"{" data-s" if sort else ""} class="{(c[3] + " " if c[3] else "") + ("r" if num[c[0]] else "")}">{esc(c[1])}</th>' for c in cols)
    body = "".join(f'<tr data-r="{r["_i"]}">' + "".join(cell(t, r, c[0], c[2] if num[c[0]] or c[2] != "auto" else "text") for c in cols) + "</tr>" for r in t)
    return f'<div class="tw{" tall" if tall else ""}" tabindex="0" role="region" aria-label="{esc(t.name)}"><table class="{"sort " if sort else ""}{cls}" data-f="{esc(t.name)}"{"" if part else f" data-n={chr(34)}{len(t)}{chr(34)}"}{f" style={chr(34)}min-width:{minw}px{chr(34)}" if minw else ""}><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def two_lines(t, cols, more, tall=False):
    """A table whose rows have a second, full-width line: what matters stands in columns, the rest as labelled sentences below it."""
    cols = [c for c in cols if t.has(c[0])]; more = [m for m in more if t.has(m[0])]; head = "".join(f'<th scope="col" class="{c[3]}">{esc(c[1])}</th>' for c in cols); o = []
    for r in t:
        low = "".join(f'<p class="small"><b>{esc(w)}:</b> {cell(t, r, c, "text", "span")}</p>' for c, w in more if str(r.get(c) or "").strip())
        o.append(f'<tr{" class=top1" if low else ""} data-r="{r["_i"]}">' + "".join(cell(t, r, c[0], "text") for c in cols) + "</tr>" + (f'<tr data-r="{r["_i"]}"><td class="wide" colspan="{len(cols)}"><div>{low}</div></td></tr>' if low else ""))
    return f'<div class="tw{" tall" if tall else ""}" tabindex="0" role="region" aria-label="{esc(t.name)}"><table data-f="{esc(t.name)}" data-n="{len(t)}"><thead><tr>{head}</tr></thead><tbody>{"".join(o)}</tbody></table></div>'


def anyjson(o, path="", top=True):
    """Any JSON value in readable form, each leaf marked with its path."""
    j = lambda k: f"{path}/{k}" if path else str(k)
    if isinstance(o, dict): return '<dl class="kv">' + "".join(f"<dt>{esc(words(k))}</dt><dd>{anyjson(v, j(k), False)}</dd>" for k, v in o.items() if v not in (None, "", [], {})) + "</dl>"
    if isinstance(o, list) and o and all(isinstance(x, dict) for x in o):
        keys = list(dict.fromkeys(k for x in o for k in x)); return '<div class="tw"><table><thead><tr>' + "".join(headcell(words(k), [x.get(k) for x in o]) for k in keys) + "</tr></thead><tbody>" + "".join("<tr>" + "".join(leaf(x.get(k), f"{j(i)}/{k}", "td") for k in keys) + "</tr>" for i, x in enumerate(o)) + "</tbody></table></div>"
    if isinstance(o, list): return "<ul>" + "".join(leaf(x, j(i), "li") for i, x in enumerate(o)) + "</ul>"
    return leaf(o, path, "span")


def headcell(w, column): return f'<th{" class=" + chr(34) + "r" + chr(34) if any(isinstance(v, (int, float)) and not isinstance(v, bool) for v in column) else ""}>{esc(w)}</th>'


def leaf(v, path, tag="span", kind=None, cls=""):
    if isinstance(v, (dict, list)): return f"<{tag}>{esc(scrub(json.dumps(v, ensure_ascii=False)))}</{tag}>"
    if isinstance(v, bool): v = "yes" if v else "no"; return f"<{tag}>{v}</{tag}>"
    shown = DASH if v is None or v == "" else fmt(v, kind) if kind else fmt(v, "auto") if isinstance(v, (int, float)) else scrub(v); cls = (cls + " r").strip() if tag == "td" and (isinstance(v, (int, float)) or v is None and kind) else cls
    return f'<{tag} data-p="{esc(path)}"{f" class={chr(34)}{cls}{chr(34)}" if cls else ""}>{esc(shown)}</{tag}>'


# ------------------------------------------------------------------------------------------------ charts. Shapes are stretched with the page, text is not: positions are per cent, sizes are pixels
def ticks(lo, hi, n=4):
    if hi <= lo: hi = lo + 1
    raw = (hi - lo) / n; p = 10 ** math.floor(math.log10(raw)); st = next(s * p for s in (1, 2, 2.5, 5, 10) if s * p >= raw - 1e-12); a = math.ceil(lo / st - 1e-9); return [round(k * st, 10) for k in range(a, int(math.floor(hi / st + 1e-9)) + 1)], st


tickfmt = lambda v, st: (MINUS if v < 0 else "") + f"{abs(v):,.{0 if st >= 1 and st == int(st) else min(4, max(1, -math.floor(math.log10(st)) + (1 if '25' in f'{st:g}' else 0)))}f}"
def n1(v): s = f"{v:.1f}"; return s[:-2] if s.endswith(".0") else s


def thin(y, n=520):
    """Indices that keep every peak and trough when a long line is drawn small."""
    T = len(y)
    if T <= 2 * n: return list(range(T))
    e = np.linspace(0, T, n + 1).astype(int); k = {0, T - 1}
    for a, b in zip(e[:-1], e[1:]):
        if b > a: k.add(a + int(np.argmin(y[a:b]))); k.add(a + int(np.argmax(y[a:b])))
    return sorted(k)


def figure(title, sub, body, twin="", cls=""):
    return f'<figure{f" class={chr(34)}{cls}{chr(34)}" if cls else ""}><figcaption><b>{esc(title)}</b>{f"<span>{esc(sub)}</span>" if sub else ""}</figcaption>{body}{f"<details class={chr(34)}tv{chr(34)}><summary>The figures as a table</summary>{twin}</details>" if twin else ""}</figure>'


def vbars(items, unit, H=150):
    """Few columns, each with its value on top. items: (label, value, note, the marks that say which cell of which file it is)."""
    v = [i[1] for i in items]; lo, hi = min(0, *v), max(0, *v); span = (hi - lo) or 1; top, bot = 20 if hi > 0 else 6, 20 if lo < 0 else 2; y = lambda q: top + (hi - q) / span * (H - top - bot); z = y(0); n = len(items); o = []
    for i, (lab, q, note, mark) in enumerate(items):
        c = (i + .5) / n * 100; a, b = min(y(q), z), max(y(q), z); h = max(b - a, 1); cl = "b1" if q >= 0 else "bn"; r = min(4, h / 2); sq = f'<rect class="{cl}" x="{c:.2f}%" y="{n1(b - min(4, h) if q >= 0 else a)}" width="24" height="{n1(min(4, h))}" transform="translate(-12)"/>'
        o.append(f'<g data-t="{esc(lab)}|{esc(fmt(q, "n2"))} {esc(unit)}|{esc(note)}"><rect class="hit" x="{i / n * 100:.2f}%" y="0" width="{100 / n:.2f}%" height="{H}"/><rect class="{cl}" x="{c:.2f}%" y="{n1(a)}" width="24" height="{n1(h)}" rx="{n1(r)}" transform="translate(-12)"/>{sq}<text class="v" x="{c:.2f}%" y="{n1(a - 6 if q >= 0 else b + 15)}" text-anchor="middle" {mark}>{esc(fmt(q, "n2"))}</text><text x="{c:.2f}%" y="{H + 17}" text-anchor="middle">{esc(lab)}</text></g>')
    return f'<div class="plot" style="--pl:2px;--pr:2px"><svg class="cv" height="{H}" data-k tabindex="0" role="img" aria-label="{esc("; ".join(f"{i[0]}: {fmt(i[1])} {unit}" for i in items))}">{"".join(o)}<line class="ax" x1="0" x2="100%" y1="{n1(z)}" y2="{n1(z)}"/></svg></div>'


def hbars(items, unit="", kind="n2", ref=None):
    """One bar per row from a common zero line. items: (label, value, note, highlighted, the marks of the source cell). ref: (value, words) draws a dashed line."""
    v = [i[1] for i in items] + ([ref[0]] if ref else []); lo, hi = min(0, *v), max(0, *v); span = (hi - lo) or 1; x = lambda q: (q - lo) / span * 100; z = x(0); o = []
    for lab, q, note, hot, mark in items:
        a, b = min(x(q), z), max(x(q), z); w = max(b - a, .25) if q else 0; cl = "bn" if q < 0 else "b1" if hot is not False else "b0"; tx = f'<text class="v" x="{b:.2f}%" dx="7" y="15" {mark}>{esc(fmt(q, kind))}</text>' if q >= 0 else f'<text class="v" x="{a:.2f}%" dx="-7" y="15" text-anchor="end" {mark}>{esc(fmt(q, kind))}</text>'
        base = f'<rect class="{cl}" x="{z:.2f}%" y="4" width="4" height="14"{"" if q >= 0 else " transform=" + chr(34) + "translate(-4)" + chr(34)}/>' if w > 1.2 else ""; rl = f'<line class="rl" x1="{x(ref[0]):.2f}%" x2="{x(ref[0]):.2f}%" y1="-3" y2="25"/>' if ref else ""
        o.append(f'<span{" class=" + chr(34) + "on" + chr(34) if hot else ""}>{esc(lab)}</span><svg data-t="{esc(lab)}|{esc(fmt(q, kind))} {esc(unit)}|{esc(note)}" role="img" aria-label="{esc(lab)}: {esc(fmt(q, kind))} {esc(unit)}"><rect class="hit" width="100%" height="22"/><rect class="{cl}" x="{a:.2f}%" y="4" width="{w:.2f}%" height="14" rx="4"/>{base}<line class="ax" x1="{z:.2f}%" x2="{z:.2f}%" y1="-3" y2="25"/>{rl}{tx}</svg>')
    return f'<div class="rows{" two" if lo < 0 else ""}">{"".join(o)}</div>' + (f'<p class="small" style="margin:4px 0 0">Dashed line: {esc(ref[1])}</p>' if ref else "")


def equity(days, unit_pct, splits, name, who="This rule"):
    """Money made so far for the rule and its matched baseline, and below it how far the rule stood under its best point. One time axis, two panels, never two scales on one panel."""
    k = 100.0 if unit_pct else 1.0; dt = [date.fromisoformat(r["date"][:10]) for r in days]; o = np.array([q.toordinal() for q in dt], float); net = np.array([f(r.get("net")) or 0.0 for r in days]) / k; has = any(str(r.get("bench") or "").strip() for r in days); ben = np.array([f(r.get("bench")) or 0.0 for r in days]) / k
    e, b = np.cumsum(net), np.cumsum(ben); pk = np.maximum.accumulate(np.concatenate([[0], e]))[1:]; dd = e - pk; a, z = o[0], max(o[-1], o[0] + 1); X = lambda q: (q - a) / (z - a) * 1000; H1, G, H2 = 230, 30, 80; both = np.concatenate([e, b if has else e, [0]]); lo, hi = float(both.min()), float(both.max()); pad = (hi - lo) * .05 or 1; lo, hi = lo - pad, hi + pad * 2.2
    Y = lambda q: 8 + (hi - q) / (hi - lo) * (H1 - 8); dl = float(dd.min()) or -1.0; Z = lambda q: H1 + G + q / dl * H2; H = H1 + G + H2; u = "%" if unit_pct else ""; path = lambda v, S: "M" + "L".join(f"{n1(X(o[i]))} {n1(S(v[i]))}" for i in thin(v)); p = []
    for s in splits:
        w = [q for q, r in zip(o, days) if r.get("split") == s]
        if w and s != "development": p.append(f'<rect class="{"bandv" if s == "validation" else "bandf"}" x="{X(w[0]) / 10:.2f}%" y="0" width="{(X(w[-1]) - X(w[0])) / 10:.2f}%" height="{H}"/>')
        if w: p.append(f'<text x="{X(w[0]) / 10:.2f}%" dx="6" y="13">{esc({"development": "Development years", "validation": "Unseen years", "final": "Final years", "found": "Years it was found in"}.get(s, words(s)))}</text>')
    t1, s1 = ticks(lo, hi, 4)
    for q in t1: p.append(f'<line class="{"ax" if q == 0 else "gl"}" x1="0" x2="100%" y1="{n1(Y(q))}" y2="{n1(Y(q))}"/><text x="0" dx="-7" y="{n1(Y(q) + 4)}" text-anchor="end">{esc(tickfmt(q, s1))}{u}</text>')
    t2, s2 = ticks(dl, 0, 2)
    for q in t2: p.append(f'<line class="{"ax" if q == 0 else "gl"}" x1="0" x2="100%" y1="{n1(Z(q))}" y2="{n1(Z(q))}"/><text x="0" dx="-7" y="{n1(Z(q) + 4)}" text-anchor="end">{esc(tickfmt(q, s2))}{u}</text>')
    p.append(f'<text x="0" dx="2" y="{H1 + G - 8}" class="halo">Below its best point</text>'); yrs = range(dt[0].year + (0 if (dt[0].month, dt[0].day) == (1, 1) else 1), dt[-1].year + 1); marks = [(date(y, 1, 1), str(y)) for y in yrs]
    if len(marks) < 3: marks = [(date(y, m, 1), date(y, m, 1).strftime("%b %Y")) for y in range(dt[0].year, dt[-1].year + 1) for m in ((1, 4, 7, 10) if len(marks) else range(1, 13)) if dt[0] <= date(y, m, 1) <= dt[-1]]
    st = max(1, math.ceil(len(marks) / 10)); marks = marks[::st]
    for i, (q, w) in enumerate(marks):
        c = X(q.toordinal()) / 10
        if 1.5 < c < 98: p.append(f'<text x="{c:.2f}%" y="{H + 18}" text-anchor="middle"{" class=" + chr(34) + "hm" + chr(34) if i % 2 else ""}>{w}</text>')
    far = has and abs(Y(e[-1]) - Y(b[-1])) >= 15
    if far or not has: p.append(f'<text class="v hm" x="100%" dx="7" y="{n1(Y(e[-1]) + 4)}">{who}</text>' + (f'<text class="hm" x="100%" dx="7" y="{n1(Y(b[-1]) + 4)}">Baseline</text>' if has else ""))
    area = f'M{n1(X(o[0]))} {n1(Z(0))}L' + "L".join(f"{n1(X(o[i]))} {n1(Z(dd[i]))}" for i in thin(dd)) + f"L1000 {n1(Z(0))}Z"; p.append(f'<svg class="nz" viewBox="0 0 1000 {H}" preserveAspectRatio="none" width="100%" height="{H}"><path class="ar" d="{area}"/><path class="ln" d="{path(dd, Z)}"/>{f"<path class={chr(34)}l0{chr(34)} d={chr(34)}{path(b, Y)}{chr(34)}/>" if has else ""}<path class="l1" d="{path(e, Y)}"/></svg>')
    hi_ = sorted(set(np.linspace(0, len(o) - 1, min(len(o), 420)).astype(int).tolist())); dec = 1 if unit_pct else 0; ser = [{"n": who.lower(), "k": "--s1", "sign": 1, "dec": dec, "v": [round(float(e[i]), 2) for i in hi_]}] + ([{"n": "matched baseline", "k": "--ref", "sign": 1, "dec": dec, "v": [round(float(b[i]), 2) for i in hi_]}] if has else []) + [{"n": "below its best point", "k": "--neg", "dec": dec, "v": [round(float(dd[i]), 2) for i in hi_]}]
    h = json.dumps({"x": [int(X(o[i]) * 10) for i in hi_], "d": [f"{dt[i].day} {dt[i]:%b %Y}" for i in hi_], "s": ser, "u": u}, separators=(",", ":")); lg = f'<div class="legend"><span><i style="--k:var(--s1)"></i>{who}, after costs</span>{"<span><i style=" + chr(34) + "--k:var(--ref)" + chr(34) + "></i>Matched baseline</span>" if has else ""}<span><i style="--k:var(--neg)"></i>Below its best point</span></div>'
    return lg + f'<div class="plot ends"><svg class="cv" height="{H}" tabindex="0" role="img" aria-label="Sum of daily results over time for the rule{" and its matched baseline" if has else ""}; the drawdown is below. Arrow keys move the read-out." data-f="{esc(name)}" data-u="{"pct" if unit_pct else "raw"}" data-h="{esc(h)}">{"".join(p)}<line class="xh" y1="0" y2="{H}" visibility="hidden"/><rect class="hit" width="100%" height="{H}"/></svg></div>'


def bins(v):
    """Equal steps with an edge at zero; the outer one per cent on each side is collected in the end bins."""
    v = np.asarray(v, float); lo, hi = np.quantile(v, [.01, .99]); lo, hi = min(lo, 0), max(hi, 0); raw = (hi - lo) / 26 or 1; p = 10 ** math.floor(math.log10(raw)); st = next(s * p for s in (1, 2, 2.5, 5, 10) if s * p >= raw - 1e-12); a, b = math.floor(lo / st + 1e-9), math.ceil(hi / st - 1e-9); e = [round(k * st, 10) for k in range(a, b + 1)]
    if len(e) < 3: e = [-st, 0, st]
    return e, [int(((v >= (x if i else -np.inf)) & (v < (y if i < len(e) - 2 else np.inf))).sum()) for i, (x, y) in enumerate(zip(e[:-1], e[1:]))]


def hist(v, unit, what, name):
    e, c = bins(v); n, H = len(c), 150; top = max(c) or 1; o = []; w = 100 / n; st = e[1] - e[0]
    for i, k in enumerate(c):
        h = k / top * (H - 8); rng = (f"below {tickfmt(e[1], st)}" if i == 0 else f"{tickfmt(e[-2], st)} or more" if i == n - 1 else f"{tickfmt(e[i], st)} to {tickfmt(e[i + 1], st)}") + f" {unit}"
        o.append(f'<g data-t="{esc(rng)}|{k:,}|{esc(what)}"><rect class="hit" x="{i * w:.3f}%" y="0" width="{w:.3f}%" height="{H}"/>' + (f'<rect class="{"bn" if e[i + 1] <= 0 else "b1"} gap" x="{i * w:.3f}%" y="{n1(H - max(h, 1.5))}" width="{w:.3f}%" height="{n1(max(h, 1.5))}"/>' if k else "") + "</g>")
    m = float(np.mean(v)); x = min(max((m - e[0]) / (e[-1] - e[0]) * 100, 0), 100); t = [(i, q) for i, q in enumerate(e) if 0 < i < n and abs(q / st - round(q / st)) < 1e-6 and round(q / st) % max(1, round(n / 6)) == 0]
    lab = "".join(f'<text x="{i * w:.2f}%" y="{H + 17}" text-anchor="middle">{esc(tickfmt(q, st))}</text>' for i, q in t); left = x > 62
    return f'<div class="plot" style="--pl:2px;--pr:2px"><svg class="cv" height="{H}" data-k tabindex="0" role="img" aria-label="How often each size of result occurred">{"".join(o)}<line class="ax" x1="0" x2="100%" y1="{H}" y2="{H}"/><line class="rl" x1="{x:.2f}%" x2="{x:.2f}%" y1="0" y2="{H}"/><text class="v halo" x="{x:.2f}%" dx="{-6 if left else 6}" y="12" text-anchor="{"end" if left else "start"}">average <tspan data-f="{esc(name)}" data-w="mean:net" data-p="">{esc(fmt(m, "n2"))}</tspan></text>{lab}</svg></div>', e, c


def candles(x):
    """Price bars of one example with the entry and the exit. Grey bars, so that the two marks stand out."""
    b = [q for q in x.get("bars") or [] if len(q) >= 5 and all(f(z) is not None for z in q[1:5])]
    if len(b) < 2: return none("No price bars were stored for this example.")
    if not x.get("percent"):      # licensed prices never reach the page: every drawing is in per cent from the first price shown
        o = f(b[0][1]); P = lambda v: None if f(v) is None else (f(v) / o - 1) * 100; x = {**x, "percent": True, "entry": {**(x.get("entry") or {}), "price": P((x.get("entry") or {}).get("price"))}, "exit": {**(x.get("exit") or {}), "price": P((x.get("exit") or {}).get("price"))}}; b = [[q[0], *(P(z) for z in q[1:5])] for q in b]
    en, ex = x.get("entry") or {}, x.get("exit") or {}; n = len(b); H = 170; bd = [q for q in x.get("band") or [] if len(q) == 3 and all(f(z) is not None for z in q[1:])]; stop = f(x.get("stop")); pr = [f(z) for q in b for z in q[2:4]] + [f(q.get("price")) for q in (en, ex) if f(q.get("price")) is not None] + [f(z) for q in bd for z in q[1:]] + ([stop] if stop is not None else []); lo, hi = min(pr), max(pr); pad = (hi - lo) * .09 or 1; lo, hi = lo - pad, hi + pad; Y = lambda q: (hi - q) / (hi - lo) * H; X = lambda i: (i + .5) / n * 1000; w = 1000 / n * .32
    wick = "".join(f"M{n1(X(i))} {n1(Y(f(q[2])))}V{n1(Y(f(q[3])))}" for i, q in enumerate(b)); up = [(i, q) for i, q in enumerate(b) if f(q[4]) >= f(q[1])]; box = lambda s: "".join(f"M{n1(X(i) - w)} {n1(Y(max(f(q[1]), f(q[4]))))}h{n1(2 * w)}v{n1(max(abs(Y(f(q[1])) - Y(f(q[4]))), .8))}h{n1(-2 * w)}z" for i, q in s)
    lab = [str(q[0]) for q in b]; day = len(lab[0]) >= 10; tk, st = ticks(lo, hi, 3); p = "".join(f'<line class="gl" x1="0" x2="100%" y1="{n1(Y(q))}" y2="{n1(Y(q))}"/><text x="0" dx="-7" y="{n1(Y(q) + 4)}" text-anchor="end">{esc(tickfmt(q, st))}{"%" if x.get("percent") else ""}</text>' for q in tk)
    if day: at = [int(i) for i in np.linspace(n * .08, n * .92, 4)]; xt = [(i, date.fromisoformat(lab[i][:10]).strftime("%-d %b %y")) for i in at]
    else: hrs = [i for i, s in enumerate(lab) if s.endswith(":00")]; hrs = hrs[::max(1, math.ceil(len(hrs) / 6))] or [0, n - 1]; xt = [(i, lab[i]) for i in hrs]
    p += "".join(f'<text x="{X(i) / 10:.2f}%" y="{H + 17}" text-anchor="middle">{esc(s)}</text>' for i, s in xt)
    def where(t):
        if not t: return None
        t = str(t); return max([i for i, s in enumerate(lab) if s <= t] or [0]) if day else at24(t)
    def at24(t):
        m = lambda s: int(s[:2]) * 60 + int(s[3:5]); a = m(lab[0]); return max([i for i, s in enumerate(lab) if (m(s) - a) % 1440 <= (m(t[:5]) - a) % 1440] or [0])
    i, j = where(en.get("time")), where(ex.get("time")); mk = ""; e, z = f(en.get("price")), f(ex.get("price")); long = str(en.get("side")) != "short"; nz = f'<path class="wk" d="{wick}"/><path class="cu" d="{box(up)}"/><path class="cd" d="{box([q for q in enumerate(b) if f(q[1][4]) < f(q[1][1])])}"/>'
    if bd:
        at = {q[0]: k for k, q in enumerate(b)}; ln = [(at[q[0]], f(q[1]), f(q[2])) for q in bd if q[0] in at]; nz += "".join(f'<path class="bd" d="M' + "L".join(f"{n1(X(k))} {n1(Y(q[s]))}" for k, *q in ln) + '"/>' for s in (0, 1))
        k, u, v = ln[-1]; mk += f'<text class="bl halo" x="99.5%" y="{n1(Y(u) - 5)}" text-anchor="end">upper line</text><text class="bl halo" x="99.5%" y="{n1(Y(v) + 13)}" text-anchor="end">lower line</text>'
    if stop is not None and i is not None and j is not None: nz += f'<path class="st" d="M{n1(X(i))} {n1(Y(stop))}H{n1(max(X(j), X(i) + 60))}"/>'
    if i is not None and j is not None and e is not None and z is not None: nz += f'<path class="pt" d="M{n1(X(i))} {n1(Y(e))}L{n1(X(j))} {n1(Y(z))}"/>'
    near = i is not None and j is not None and abs(X(j) - X(i)) < 60      # in and out almost at once: their names go to different sides
    tri = lambda c, i, y, u, w: f'<svg x="{X(i) / 10:.2f}%" y="{n1(y)}" overflow="visible" width="1" height="1"><path class="{c}" d="{"M0 0L6 10H-6Z" if u else "M0 0L6 -10H-6Z"}"/></svg><text class="v halo" x="{X(i) / 10:.2f}%" dx="{9 if X(i) < 800 and not (near and w == "out") else -9}" y="{n1(min(max(y + (15 if u else -6), 11), H - 3))}" text-anchor="{"start" if X(i) < 800 and not (near and w == "out") else "end"}">{w}</text>'
    if i is not None and e is not None: mk += tri("en", i, Y(e), long, "in")
    if j is not None and z is not None: mk += tri("ex", j, Y(z), not long, "out")
    return f'<div class="plot"><svg class="cv" height="{H}" role="img" aria-label="Price bars with the entry and the exit">{p}<svg class="nz" viewBox="0 0 1000 {H}" preserveAspectRatio="none" width="100%" height="{H}">{nz}</svg>{mk}</svg></div>'


def mix(a, b, t):
    """Colour between two others, mixed in OKLab so that equal steps look equal."""
    def lab(h): c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]; c = [q / 12.92 if q <= .04045 else ((q + .055) / 1.055) ** 2.4 for q in c]; l = np.cbrt(np.array([[.4122214708, .5363325363, .0514459929], [.2119034982, .6806995451, .1073969566], [.0883024619, .2817188376, .6299787005]]) @ c); return np.array([[.2104542553, .793617785, -.0040720468], [1.9779984951, -2.428592205, .4505937099], [.0259040371, .7827717662, -.808675766]]) @ l
    q = lab(a) * (1 - t) + lab(b) * t; l = (np.array([[1, .3963377774, .2158037573], [1, -.1055613458, -.0638541728], [1, -.0894841775, -1.291485548]]) @ q) ** 3; c = np.array([[4.0767416621, -3.3077115913, .2309699292], [-1.2684380046, 2.6097574011, -.3413193965], [-.0041960863, -.7034186147, 1.707614701]]) @ l; c = np.clip(c, 0, 1); c = np.where(c <= .0031308, 12.92 * c, 1.055 * c ** (1 / 2.4) - .055); return "#" + "".join(f"{int(round(q * 255)):02x}" for q in c)


HEAT = [.16, .34, .52, .72]
def heatvars(mid, pos, neg): return "".join(f";--p{i}:{mix(mid, pos, t)};--n{i}:{mix(mid, neg, t)}" for i, t in enumerate(HEAT, 1)) + f";--z0:{mid}"


def heat(t, days, unit_pct):
    """Year by month. The colour repeats the figure; blue made money, red lost it."""
    k = 100.0 if unit_pct else 1.0; m, sp = {}, {}
    for r in days: m[r["date"][:7]] = m.get(r["date"][:7], 0.0) + (f(r.get("net")) or 0.0) / k; sp.setdefault(r["date"][:4], r.get("split"))
    size = sorted(abs(v) for v in m.values()); top = size[int(.92 * (len(size) - 1))] or 1; yrs = sorted(sp); d = 1 if unit_pct else 0; o = []
    def step(v): s = min(4, 1 + int(abs(v) / top * 4)); return "z0" if abs(v) < top * .04 else ("p" if v > 0 else "n") + str(s)
    for y in yrs:
        c = "".join((f'<td class="h {step(m[q])}" data-w="sum:net" data-p="{q}" data-t="{date(int(y), i, 1):%B %Y}|{fmt(m[q], f"n{d}")}{"%" if unit_pct else ""}|after costs">{fmt(m[q], f"n{d}")}</td>' if (q := f"{y}-{i:02d}") in m else '<td class="off">·</td>') for i in range(1, 13)); tot = sum(v for q, v in m.items() if q[:4] == y)
        o.append(f'<tr><th scope="row">{y}{" unseen" if sp[y] == "validation" else " final" if sp[y] == "final" else ""}</th>{c}<td class="sum" data-w="sum:net" data-p="{y}">{fmt(tot, f"n{d}")}</td></tr>')
    return f'<div class="tw" tabindex="0" role="region" aria-label="Result by month"><table class="heat" data-f="{esc(t.name)}" data-u="{"pct" if unit_pct else "raw"}"><thead><tr><th></th>{"".join(f"<th>{date(2000, i, 1):%b}</th>" for i in range(1, 13))}<th>Year</th></tr></thead><tbody>{"".join(o)}</tbody></table></div>'


# ------------------------------------------------------------------------------------------------ sections
def sec(i, n, title, body): return f'<section id="{i}"><h2 data-n="{n}">{esc(title)}</h2>{body}</section>'
def para(*s): return "".join(f"<p>{q}</p>" for q in s)


GO = {"main": r"main test|basket|\bgap\b", "funnel": "funnel|how many|counts", "shortlist": "shortlist|slate|candidate|best lead|rule card", "tested": "reject|every idea|everything|families|tested", "questions": "question|you asked", "repairs": "repair|application|fault|fix|bug|wrong", "checks": "check|regression|known answer|build", "data": r"\bdata\b|dates|protected", "honesty": "honest|not checked|correction", "again": "rerun|again", "files": "file|finder|folder|csv", "tracking": "track|paper|monday|28 dec"}


def verdict(d, v, counts, fun):
    kick = f"Strata research V15. {when(counts)}"
    if not v: return f'<section id="verdict"><p class="kicker">{esc(kick)}</p><h1>The verdict has not been written yet</h1>{none("The file verdict.json is missing.")}</section>'
    J = lambda k, tag="p", cls="": leaf(v.get(k), k, tag, cls=cls) if v.get(k) else ""; figs = v.get("figures"); o = []
    if figs:
        for x in figs[:5]:
            q, name, path = d.json(x["file"], False) if x["file"].endswith(".json") else None, x["file"], x["path"]
            for k in path.split("/"): q = q[int(k)] if isinstance(q, list) else (q or {}).get(k)
            o.append(f'<div class="fig-t" data-f="{esc(name)}">{leaf(q, path, "b", "auto")}<span>{esc(x["label"])}</span><small>{link(d, name)}</small></div>')
    else:
        for k, lab in (("families", "ideas put to the test"), ("rules", "exact rules tried"), ("dev", "passed the search years"), ("opened", "opened on unseen years"), ("validated", "passed the unseen years")):
            if fun.get(k): o.append(f'<div class="fig-t">{fun[k][0].replace("<td", "<b", 1).replace("</td>", "</b>").replace(" class=" + chr(34) + "r" + chr(34), "")}<span>{lab}</span><small>{link(d, fun[k][1])}</small></div>')
    nx = []
    for x in [v["click_next"]] if isinstance(v.get("click_next"), str) else v.get("click_next") or []:
        t = x if isinstance(x, str) else x.get("text", ""); g = None if isinstance(x, str) else x.get("go"); g = g or next((k for k, w in GO.items() if re.search(w, t.lower())), "shortlist"); nx.append(f'<li><a href="#{esc(g)}">{esc(scrub(t))}</a></li>')
    three = [("best_lead", "Best lead"), ("cheapest_next_test", "Cheapest next test"), ("what_would_change_it", "What would change this answer")]
    return f'<section id="verdict" data-f="verdict.json"><p class="kicker">{esc(kick)}</p>{chip(v.get("status"), STATUS, True)}{J("headline", "h1")}<div class="lede">{leaf(v["sentences"], "sentences", "p") if isinstance(v.get("sentences"), str) else "".join(leaf(s, f"sentences/{i}", "p") for i, s in enumerate(v.get("sentences") or []))}</div>{f"<div class={chr(34)}figs{chr(34)}>{chr(10).join(o)}</div>" if o else ""}<div class="three">{"".join(f"<div><h3>{w}</h3>{J(k)}</div>" for k, w in three if v.get(k))}</div>{f"<h3 class={chr(34)}nexth{chr(34)} style={chr(34)}margin:22px 0 0;font-size:15px{chr(34)}>What to click next</h3><ul class={chr(34)}next{chr(34)} style={chr(34)}margin-top:8px{chr(34)}>{chr(10).join(nx)}</ul>" if nx else ""}</section>'


def when(c):
    a, b = (str((c or {}).get(k) or "") for k in ("start_time", "end_time")); m = re.match(r"(\d{4}-\d\d-\d\d)", a) or re.match(r"(\d{4}-\d\d-\d\d)", b); day = date.fromisoformat(m.group(1)) if m else None; hm = lambda s: (re.search(r"(\d\d:\d\d)", s) or [None, None])[1]
    return (f"{day:%A} {day.day} {day:%B %Y}" if day else "") + (f", {hm(a)} to {hm(b)} Pacific." if hm(a) and hm(b) else f", from {hm(a)} Pacific." if hm(a) else "")


rebuilt = lambda r: stagekey(r.get("stage")) == "replicated" or str(r.get("rebuilt") or "").strip().lower().startswith("yes")


def funnel_cells(d, counts, fam):
    """{stage: (cell, file, value)}: from counts.json where it has a figure of its own, otherwise counted from families.csv."""
    c = counts or {}; o = {}
    for k, key in (("ideas", "ideas_proposed"), ("mechanisms", "distinct_mechanisms"), ("families", "families_registered"), ("rules", "rules_evaluated"), ("opened", "rules_opened_on_validation")):
        if f(c.get(key)) is not None: o[k] = (f'<td data-f="counts.json" data-p="{key}" class="r">{fmt(c[key], "int")}</td>', "counts.json", f(c[key]))
    if fam is not None:
        n = sum(rebuilt(r) for r in fam)
        if f(c.get("replicated")) is not None: o["replicated"] = (f'<td data-f="counts.json" data-p="replicated" class="r">{fmt(c["replicated"], "int")}</td>', "counts.json", f(c["replicated"]))
        elif n or fam.has("rebuilt"): o["replicated"] = (f'<td data-f="families.csv" data-w="rebuilt" data-p="" class="r">{n:,}</td>', "families.csv", n)
        for k, key, st in (("dev", "development_passes", PASSED), ("validated", "validated", ("validated", "consistent", "failed_final", "final")), ("final", "final", ("final",))):
            if f(c.get(key)) is not None: o[k] = (f'<td data-f="counts.json" data-p="{key}" class="r">{fmt(c[key], "int")}</td>', "counts.json", f(c[key]))
            else: n = sum(stagekey(r.get("stage")) in st for r in fam); o[k] = (f'<td data-f="families.csv" data-w="stages" data-p="{"+".join(st)}" class="r">{n:,}</td>', "families.csv", n)
        if "families" not in o: o["families"] = (f'<td data-f="families.csv" data-w="rows" data-p="" class="r">{len(fam):,}</td>', "families.csv", len(fam))
    return o


FUN = (("ideas", "Ideas proposed", "Written proposals, each with a reason why somebody would be paying."), ("mechanisms", "Different mechanisms", "Proposals that say the same thing count once."), ("families", "Ideas put to the test", "One main rule and at most 12 variations, written down before any result."), ("rules", "Exact rules tried", "Every setting counts as a rule of its own."),
       ("dev", "Passed the search years", "Made money after costs on the years used for searching, and passed every other gate."), ("replicated", "Rebuilt a second time", "For ten rules a second program, written separately from the words of the rule, gave the same results in the unseen years."), ("opened", "Opened on unseen years", "Ten rules and one control, frozen as code, then shown the unseen years once."), ("validated", "Passed the unseen years", "Still made money there after costs, and a rule without an edge rarely does that well."), ("final", "Confirmed by the final years", "Bonds, currencies and crypto only: a last block of years, opened once, had to agree."))


def funnel(d, fun):
    if not fun: return none()
    rows = "".join(f'<tr><th scope="row">{esc(w)}</th>{fun[k][0]}<td data-x>{esc(x)}</td><td>{link(d, fun[k][1])}</td></tr>' for k, w, x in FUN if k in fun); one = [k for k in fun if k != "rules"]; ch = hbars([(w, fun[k][2], x, None, " ".join(re.findall(r'data-\w="[^"]*"', fun[k][0]))) for k, w, x in FUN if k in one], "", "int") if one else ""
    return para("The gates were written down before the first result. Once the testing starts, the number should fall at every step: that is the point of the exercise.") + figure("Number left at each step", "One idea holds up to 13 exact rules. The rules are counted in the table, not in the chart.", ch) + f'<div class="tw"><table style="min-width:600px"><thead><tr><th>Step</th><th class="r">Number</th><th>What it means</th><th>File</th></tr></thead><tbody>{rows}</tbody></table></div>'


CLIP = lambda u, n=34: u if len(u) <= n else u[:n].rsplit(" ", 1)[0] + " …"
SHORT = lambda u: re.sub(r"\s*[,;(].*$", "", str(u or "")).replace("bp of gross notional per session", "bp a session").replace("bp of capital per day", "bp a day").replace("bp of capital a day", "bp a day").replace("bp per traded day", "bp a traded day").replace("percentage points", "points").strip()


def tested(d, fam):
    if fam is None: return none()
    o = []; opt = lambda c: "".join(f'<option value="{esc(v)}">{esc(STAGE[stagekey(v)][2] if c == "stage" and stagekey(v) in STAGE else v)}</option>' for v in sorted({str(r.get(c) or "").strip() for r in fam} - {""}, key=lambda v: list(STAGE).index(stagekey(v)) if c == "stage" and stagekey(v) in STAGE else v.lower()))
    pick = "".join(f'<label>{w}<select name="{c}"><option value="">All</option>{opt(c)}</select></label>' for c, w in (("stage", "Outcome"), ("market", "Market"), ("horizon", "Holding time"), ("desk", "Team")) if fam.has(c))
    dl = lambda r, items: '<dl class="kv">' + "".join(f"<dt>{w}</dt>{cell(fam, r, c, k, 'dd', extra=e)}" for c, w, k, e in items if str(r.get(c) or "").strip()) + "</dl>"
    for r in fam:
        st = stagekey(r.get("stage")); why = cell(fam, r, next((c for c in ("reason", "cause", "gate_failed") if str(r.get(c) or "").strip()), "gate_failed"), cut=230); name = "name" if str(r.get("name") or "").strip() else "mechanism"; u = SHORT(r.get("unit")); per = f"<small>{esc(CLIP(u))}</small>" if u else ""
        idea = f'<td><button type="button" class="x" aria-expanded="false">{cell(fam, r, name, "text", "span", cut=105)}</button><code class="mono" data-c="{esc(fam.orig.get("family", "family"))}">{esc(r.get("family"))}</code></td>'
        more = dl(r, [("mechanism", "The idea, in the team’s own words", "text", ""), ("reason", "Why this outcome", "text", ""), ("cause", "The result, in the team’s own words", "text", ""), ("strongest_objection", "Strongest objection", "text", ""), ("gate_failed", "Gates it failed", "text", ""), ("falsifier", "What would have proved it wrong, in the team’s own words", "text", ""), ("desk", "Team", "text", ""), ("configs", "Rules tried", "int", ""), ("days", "Days traded", "int", ""), ("first_date", "First day", "text", ""), ("last_date", "Last day", "text", ""), ("primary_net", "Result after costs", "n2", f" <small>{esc(scrub(r.get('unit') or ''))}</small>"), ("primary_excess", "Against its matched baseline", "n2", ""), ("p_net", "How often luck alone looks this good", "p", ""), ("p_excess", "How often luck alone beats the baseline by this much", "p", ""), ("family_p", "The first of these, counting its own variations", "p", ""), ("programme_p", "Both together, counting every idea of the night", "p", ""), ("primary_id", "Trial id of the main rule", "text", ""), ("passing_id", "Trial id of the variation that passes", "text", ""), ("best_id", "Trial id of its best variation", "text", ""), ("best_net", "Result of its best variation", "n2", ""), ("test_cannot_see", "Data the future-data test does not cover", "text", ""), ("rebuilt", "Rebuilt by a second program", "text", "")])
        o.append(f'<tbody data-r="{r["_i"]}"' + "".join(f' data-{c}="{esc(str(r.get(c) or "").strip())}"' for c in ("stage", "market", "horizon", "desk")) + f'><tr class="f">{idea}<td data-c="{esc(fam.orig.get("stage", "stage"))}" data-raw="{esc(r.get("stage"))}" data-v="{list(STAGE).index(st) if st in STAGE else 99}">{chip(st)}</td>{why}{cell(fam, r, "market")}{cell(fam, r, "horizon")}{cell(fam, r, "primary_net", "n2", extra=per)}{cell(fam, r, "p_net", "p")}{cell(fam, r, "programme_p" if fam.has("programme_p") else "family_p", "p")}</tr><tr class="more"><td colspan="8">{more}</td></tr></tbody>')
    lines = f'<b data-f="families.csv" data-w="rows" data-p="">{len(fam):,}</b> ideas are in this table, the failures included. Click an idea to read all of it. Click a heading to sort. What is marked “in the team’s own words” is technical and was left as it was written.', "<b>After costs</b> is the average of the main rule; bp means one hundredth of one per cent. Some rules are measured per traded day, others per calendar day: the unit stands under the figure. <b>Luck</b> is how often a worthless rule would look this good; the bar was 0.05. The last column counts every idea of the night, which makes the bar higher."
    head = "".join(f'<th scope="col" data-s{x} class="{c}">{w}</th>' for w, c, x in (("Idea", "w1", ""), ("Outcome", "w0", ""), ("Why", "w2", ""), ("Market", "w0", ""), ("Holding time", "", ""), ("After costs", "r", '="down"'), ("Luck", "r", ""), ("Luck, all ideas counted", "r", "")))
    return para(*lines) + f'<div class="filters" id="ff" role="group" aria-label="Filter the table">{pick}<label>Find a word<input type="search" autocomplete="off" spellcheck="false" placeholder="for example overnight"></label><button type="button" class="btn" id="fclear">Clear</button><span class="count" aria-live="polite">{len(fam)} shown</span></div><div class="tw tall" tabindex="0" role="region" aria-label="Everything tested"><table class="fam sort" data-f="families.csv" data-n="{len(fam)}"><thead><tr>{head}</tr></thead>{"".join(o)}</table></div><p class="empty" id="fnone" hidden>Nothing matches. Press Clear to see everything again.</p>' + src(d, "families.csv", "register.csv", tail="The second file lists every single rule with its settings.")


CARD = (("unseen_result", "What the unseen years said", "result_unseen"), ("instrument", "What is traded", "market|symbol|asset"), ("prices_used", "Prices used", "prices"), ("contract_and_roll", "Contract and roll", "contract|roll"), ("time_frame", "Bar size", "timeframe|bars|bar_size"), ("session", "Session", "trading_session|hours"), ("clock_exchange", "Exchange clock, New York", "exchange_clock|new_york|clock_new_york|exchange_time"), ("clock_pacific", "Your clock, Pacific", "pacific_clock|pacific|pacific_time"), ("inputs_and_formula", "Inputs and formula", "inputs|formula|inputs_formula|signal"), ("threshold", "Trigger and settings", "trigger|settings|thresholds"), ("stay_flat_when", "When to stay out", "when_to_stay_flat|stay_flat|no_trade"), ("order_and_fill", "Order and assumed fill", "order|fill|order_and_fill_assumption|entry"), ("stop_or_defined_risk", "Stop or defined risk", "stop|risk|defined_risk"), ("exit", "Exit", "exits"), ("flat_time", "Flat by", "flat_by"), ("costs", "Costs assumed", "cost"), ("size", "Size", "sizing|position_size"), ("suspension_rule", "When to stop trading it", "suspension|suspend_when|kill_rule"), ("biggest_counterexample", "Biggest counterexample", "counterexample"), ("what_would_prove_it_wrong", "What would prove it wrong", "falsifier|proves_it_wrong|proof_wrong"))
STATS = (("results", "Number of results", "int"), ("average", "Average result", "n2"), ("median", "Middle result (median)", "n2"), ("avg_win", "Average winner", "n2"), ("avg_loss", "Average loser", "n2"), ("hit_rate", "Share of winners", "upct1"), ("profit_factor", "Won for each 1 lost (profit factor)", "u2"), ("max_drawdown", "Deepest fall from a high (drawdown)", "u2"), ("max_drawdown_days", "Longest time below a high, in trading days", "int"), ("longest_losing_run", "Longest losing run", "int"), ("worst_day", "Worst day", "n2"), ("worst_week", "Worst week", "n2"), ("worst_month", "Worst month", "n2"))
SHARE = (("best_1_share", "The single best result"), ("best_3_share", "The best 3"), ("best_5_share", "The best 5"), ("best_1pct_share", "The best 1% of results"), ("best_5pct_share", "The best 5%"), ("best_10pct_share", "The best 10%"))
SP = {"development": "Development", "found": "Years it was found in", "validation": "Unseen years", "final": "Final years", "all": "All together"}


def slate_table(d, s):
    sp = [(p, w) for p, w in (("dev", "Development years"), ("val", "Unseen years"), ("final", "Final years")) if s.has(p + "_x1")]; mk = (("x1", "as assumed"), ("x2", "costs ×\u00a02"), ("x4", "costs ×\u00a04"))
    h1 = "".join(f'<th colspan="{len(mk)}" scope="colgroup" class="r">{w}, after costs</th>' for _, w in sp); h2 = "".join(f'<th class="r">{w}</th>' for _ in sp for _, w in mk); o = []; low = s.has("val_excess_low"); wide = 3 + len(sp) * len(mk) + int(low)
    for r in s:
        u = SHORT(r.get("unit")); fo = esc(r.get("folder") or r.get("family")); nm = "name" if str(r.get("name") or "").strip() else "family"; ob = cell(s, r, "strongest_objection", "text", "span") if str(r.get("strongest_objection") or "").strip() else "<span>Not written.</span>"
        o.append(f'<tr class="top1" data-r="{r["_i"]}">{cell(s, r, "rank", "int")}<td class="w1"><a href="#c-{fo}">{cell(s, r, nm, "text", "span")}</a>{f"<small>figures in {esc(u)}</small>" if u else ""}</td><td data-c="{esc(s.orig.get("status", "status"))}" data-raw="{esc(r.get("status"))}">{chip(r.get("status"))}</td>' + (cell(s, r, "val_excess_low", "n2") if low else "") + "".join(cell(s, r, f"{p}_{k}", "n2") for p, _ in sp for k, _ in mk) + f'</tr><tr data-r="{r["_i"]}"><td></td><td class="wide" colspan="{wide - 1}"><div><b>Strongest objection:</b> {ob}</div></td></tr>')
    det = [(k, w, q) for k, w, q in (("per_trade", "Per trade", "n2"), ("per_day", "Per eligible day, idle days count as 0", "n2"), ("ci_low", "Lowest likely value of that (95% range)", "n2"), ("ci_high", "Highest likely value", "n2"), ("per_risk", "Per unit of risk (1 = an average losing trade)", "n3"), ("excess", "Against its matched baseline", "n2"), ("excess_day", "The same per eligible day", "n2"), ("excess_low", "Lowest likely value of that (95% range)", "n2"), ("excess_high", "Highest likely value of that", "n2"), ("p", "How often luck alone looks this good", "p"), ("p_excess", "How often luck alone beats the baseline by this much", "p"), ("family_p", "The first of these, counting its own variations", "p"), ("programme_p", "Both together, corrected for all rules tried on those years", "p"), ("joined_p", "Both, over all unseen years together, corrected for the rules opened there", "p"), ("trades", "Trades", "int"), ("days", "Days traded", "int"))]
    return f'<div class="tw" tabindex="0" role="region" aria-label="Shortlist"><table data-f="{esc(s.name)}" data-n="{len(s)}"><thead><tr><th rowspan="2">#</th><th rowspan="2">Rule</th><th rowspan="2">Status</th>{"<th rowspan=2 class=r>Cautious figure</th>" if low else ""}{h1}</tr><tr>{h2}</tr></thead><tbody>{"".join(o)}</tbody></table></div>', sp, det


def twice(d):
    """Every opened rule, worked out by two programs."""
    s = d.csv("second.csv", False)
    if not s: return ""
    return "<h3>Every opened rule, worked out by two programs</h3>" + para("A second program was written for each rule from its words alone, without looking at the first one. Both ran once on the unseen years. “The same” means: same sign, nearly the same average, and days that run alike to at least 0.98 (1 = the same).") + f'<div class="tw" tabindex="0" role="region" aria-label="Two programs"><table data-f="{esc(s.name)}" data-n="{len(s)}"><thead><tr><th class="w1">Rule</th><th>Years</th><th class="r">After costs, first</th><th class="r">second</th><th class="r">Over the baseline, first</th><th class="r">second</th><th class="r">Days alike</th><th>Verdict</th></tr></thead><tbody>' + "".join(f'<tr data-r="{r["_i"]}">{cell(s, r, "name")}<td>{esc(SP.get(r.get("split"), r.get("split") or ""))}</td>{cell(s, r, "net_first", "n2")}{cell(s, r, "net_second", "n2")}{cell(s, r, "excess_first", "n2")}{cell(s, r, "excess_second", "n2")}{cell(s, r, "correlation", "u3")}{cell(s, r, "verdict")}</tr>' for r in s) + f'</tbody></table></div><p class="small">In bp per eligible day.</p>' + src(d, "second.csv")


BASKET = (("net", "Per day, after costs, in bp", "n2"), ("ci_low", "Lowest likely value of that (95% range)", "n2"), ("ci_high", "Highest likely value", "n2"), ("excess", "Per day, against the rules’ own baselines, in bp", "n2"), ("p_net", "How often luck alone looks this good", "p"), ("p_excess", "How often luck alone beats the baselines by this much", "p"), ("p_holm", "The larger of the two, counting both main tests", "p"), ("sharpe_net", "Yearly return per unit of swing (Sharpe ratio)", "n2"), ("sharpe_excess", "The same, against the baselines", "n2"), ("max_drawdown", "Deepest fall from a high, in per cent", "u1"), ("days", "Days", "int"), ("first", "First day", None), ("last", "Last day", None))
GAPS = (("with_gap", "Breaks the way of the gap, per trade, in bp", "n2"), ("rest", "All other breaks, per trade, in bp", "n2"), ("difference", "Difference, in bp", "n2"), ("ci_low", "Lowest likely difference (95% range)", "n2"), ("ci_high", "Highest likely difference", "n2"), ("p", "How often luck alone makes a difference this large", "p"), ("p_holm", "The same, counting both main tests", "p"), ("trades_with", "Trades the way of the gap", "int"), ("trades_rest", "Other trades", "int"), ("why", "Why there is no answer", None))


def years(days, pct, who="This rule"):
    """The daily results as a table, year by year."""
    el = [q for q in days if str(q.get("eligible", "1")).strip() not in ("0", "False", "false")]; yr = sorted({(q["date"][:4], q.get("split") or "") for q in el}); u = "%" if pct else ""; k = "n1" if pct else "n0"; S = lambda c, y: sum(f(q.get(c)) or 0 for q in el if q["date"][:4] == y) / (100 if pct else 1); hb = any(str(q.get("bench") or "").strip() for q in el)
    return f'<div class="tw"><table data-f="{days.name}" data-u="{"pct" if pct else "raw"}"><thead><tr><th>Year</th><th>Part</th><th class="r">Days traded</th><th class="r">{who}</th>{"<th class=" + chr(34) + "r" + chr(34) + ">Matched baseline</th>" if hb else ""}</tr></thead><tbody>' + "".join(f'<tr><th scope="row">{y}</th><td>{esc(SP.get(p, words(p)))}</td><td class="r" data-w="count:traded" data-p="{y}">{sum(str(q.get("traded")).strip() in ("1", "True", "true") for q in el if q["date"][:4] == y):,}</td><td class="r" data-w="sum:net" data-p="{y}">{fmt(S("net", y), k)}{u}</td>' + (f'<td class="r" data-w="sum:bench" data-p="{y}">{fmt(S("bench", y), k)}{u}</td>' if hb else "") + "</tr>" for y, p in yr) + "</tbody></table></div>"


def main_tests(d):
    """The two questions asked before any single rule: the basket of all frozen rules, and the gap split of the noise band."""
    m = d.json("main_tests.json")
    if not m: return none()
    def grid(key, rows):
        b = m[key]; sp = [(k, w) for k, w in (("development", "Development years"), ("validation", "Unseen years"), ("second", "Unseen years, second program")) if isinstance(b.get(k), dict)]; body = "".join(f'<tr><th scope="row">{w}</th>' + "".join(leaf(b[p].get(k), f"{key}/{p}/{k}", "td", q, "r") for p, _ in sp) + "</tr>" for k, w, q in rows if any(b[p].get(k) not in (None, "") for p, _ in sp))
        return f'<div class="tw"><table data-f="main_tests.json"><thead><tr><th></th>{"".join(f"<th class={chr(34)}r{chr(34)}>{w}</th>" for _, w in sp)}</tr></thead><tbody>{body}</tbody></table></div>' if body else none("No figures were stored.")
    o = [para("A single small rule is hard to confirm in three years, even when it is real. So two larger questions come first. They were written down before any unseen year was opened, and each gets one look.")]
    if b := m.get("basket"):
        days, mem = d.csv("basket/days.csv", False), d.csv("basket/members.csv", False); o.append(f'<div class="mt"><h3>1. Do the frozen rules make money together? {chip(b.get("status"), MAIN)}</h3>' + para("The frozen rules at equal risk in one basket. The weights were fixed on the development years. The noise band and the other intraday trend rules were left out: V13 had already looked at the band in the unseen years.") + grid("basket", BASKET))
        if b.get("missing_members"): o.append(f'<p class="note" data-f="main_tests.json"><b>Missing from the unseen years:</b> {leaf(b["missing_members"], "basket/missing_members")}</p>')
        if days: ss = list(dict.fromkeys(q.get("split") or "development" for q in days)); o.append(figure("The basket over time against the rules’ own baselines", "Daily results after costs, added up, in per cent of the money at work.", equity(days, True, ss, days.name, "The basket"), years(days, True, "The basket"))); o.append(figure("Month by month", "Sum of each month after costs, in per cent. Blue made money, red lost it.", heat(days, days, True)))
        if mem: here = {str(r.get("folder") or "") for r in d.csv("slate.csv", False) or []}; go = lambda r: (lambda c: f'<a href="#c-{esc(r.get("folder"))}">{c}</a>' if str(r.get("folder") or "") in here - {""} else c)(cell(mem, r, "name" if str(r.get("name") or "").strip() else "family", "text", "span")); wt = mem.has("weight"); o.append('<h4>What is in the basket</h4><p class="small">Each rule by itself, per day after costs, in bp.</p>' + f'<div class="tw"><table data-f="{mem.name}" data-n="{len(mem)}"><thead><tr><th class="w1">Rule</th>{"<th class=r>Weight</th>" if wt else ""}<th class="r">Development years</th><th class="r">Unseen years</th></tr></thead><tbody>' + "".join(f'<tr data-r="{r["_i"]}"><td>{go(r)}</td>{cell(mem, r, "weight", "auto") if wt else ""}{cell(mem, r, "dev_net", "n2")}{cell(mem, r, "val_net", "n2")}</tr>' for r in mem) + "</tbody></table></div>")
        o.append(src(d, "main_tests.json", "basket/days.csv", "basket/members.csv") + "</div>")
    if g := m.get("gap_split"):
        yr = g.get("by_year") or []; o.append(f'<div class="mt"><h3>2. Is the noise band better after an opening gap the same way? {chip(g.get("status"), MAIN)}</h3>' + para("The band buys or sells when the price leaves the range that is usual for the time of day. This test compares the breaks that go the way of an opening gap of 25 bp or more with all its other breaks. The development years here are 2011 to 2015, on a broker's quotes of the Nasdaq-100 index. The unseen years are on QQQ itself. How the band as a whole did in them was known from V13. This difference was not.") + grid("gap_split", GAPS))
        if yr: o.append(figure("Year by year", "Average per trade after costs, in bp.", f'<div class="tw"><table data-f="main_tests.json"><thead><tr><th>Year</th><th>Part</th><th class="r">The way of the gap</th><th class="r">All others</th></tr></thead><tbody>' + "".join(f'<tr><th scope="row">{esc(q.get("year"))}</th><td>{esc(SP.get(q.get("split"), q.get("split") or ""))}</td>{leaf(q.get("with_gap"), f"gap_split/by_year/{i}/with_gap", "td", "n2")}{leaf(q.get("rest"), f"gap_split/by_year/{i}/rest", "td", "n2")}</tr>' for i, q in enumerate(yr)) + "</tbody></table></div>"))
        o.append(src(d, "main_tests.json") + "</div>")
    return "".join(o)


def src1(t, r, c): return f'data-f="{esc(t.name)}" data-r="{r["_i"]}" data-c="{esc(t.orig.get(c, c))}"'
def cutat(s, n): return s if len(s) <= n else s[:n].rsplit(" ", 1)[0].rstrip(",;:. ") + " …"


ACC = [("rule_set", "Account rules", "text", "w1"), ("years", "Years", "text", ""), ("size", "Size", "text", ""), (norm("passed, %"), "Passed, %", "auto", ""), (norm("failed, %"), "Failed, %", "auto", ""), (norm("still open at the end, %"), "Still open, %", "auto", ""),
       (norm("passed by luck alone, % (the same trades with the edge taken out)"), "Passed by luck alone, %", "auto", ""), (norm("passed if the rule makes only half as much, %"), "Passed at half the gain, %", "auto", "")]
TABLES = '<p class="small">These are names of price tables that the rule reads by itself. The automatic test cannot alter them. The second program, written from the words alone, covers them.</p>'


def candidate(d, s, r, sp, det, acc):
    fo = str(r.get("folder") or r.get("family")).strip(); base = f"candidates/{fo}"; C = lambda n: d.csv(f"{base}/{n}", False); J = lambda n: d.json(f"{base}/{n}", False); days, tr, nb, cost, delay, ex, card, st = C("days.csv"), C("trades.csv"), C("neighbours.csv"), C("costs.csv"), C("delays.csv"), J("examples.json"), J("card.json"), J("stats.json"); o = []
    pct = str(r.get("unit") or (st or {}).get("unit") or "bp").lower().startswith("bp"); un = "bp" if pct else SHORT(r.get("unit")); nm = r.get("name") or words(r.get("family"))
    o.append(f'<div data-f="{esc(s.name)}" data-r="{r["_i"]}">{cell(s, r, "rule", "text", "p", "", "") if str(r.get("rule") or "").strip() else ""}<p class="note"><b>Strongest objection:</b> {cell(s, r, "strongest_objection", "text", "span")}</p>' + (f'<h3>Key figures</h3><div class="tw"><table><thead><tr><th>Average, after costs{", in bp" if pct else ""}</th>' + "".join(f'<th class="r">{w}</th>' for _, w in sp) + "</tr></thead><tbody>" + "".join(f'<tr><th scope="row">{w}{", interest not counted" if k == "per_trade" and re.search("_over_cash$|_with_interest$", str(r.get("family") or "")) else ""}</th>' + "".join(cell(s, r, f"{p}_{k}", q) for p, _ in sp) + "</tr>" for k, w, q in det if any(str(r.get(f"{p}_{k}") or "").strip() for p, _ in sp)) + "</tbody></table></div>" if sp else ""))
    gates = "".join(f"<div><h4>{w}</h4>{cell(s, r, c, 'text', 'p', 'small')}{TABLES if c == 'test_cannot_see' else ''}</div>" for c, w in (("gates_passed", "Gates passed"), ("gates_failed", "Gates failed"), ("test_cannot_see", "Not covered by the automatic test for future data"), ("rebuilt", "Rebuilt by a second program")) if str(r.get(c) or "").strip()); o.append((f'<div class="g2">{gates}</div>' if gates else "") + "</div>")
    if card:
        low = {norm(k): k for k in card}; used, rows, gone = set(), [], []
        for k, w, al in CARD:
            hit = [low[a] for a in [k, *al.split("|")] if a in low and low[a] not in used and card[low[a]] not in (None, "", [], {})]; used |= set(hit)
            if hit: rows.append(f'<dt>{w}</dt><dd>{"; ".join(leaf(card[h] if not isinstance(card[h], list) else "; ".join(map(str, card[h])), h) if not isinstance(card[h], list) else esc(scrub("; ".join(map(str, card[h])))) for h in hit)}</dd>')
            else: gone.append(w[:1].lower() + w[1:])
        rows += [f"<dt>{esc(words(k))}</dt><dd>{leaf(v, k)}</dd>" for k, v in card.items() if k not in used and v not in (None, "", [], {})]
        o.append(f'<h3>Rule card</h3><div class="box" data-f="{base}/card.json"><dl class="kv">{"".join(rows)}</dl></div>' + (f'<p class="src">Not stated on the card: {esc("; ".join(gone))}.</p>' if gone else ""))
    else: o.append("<h3>Rule card</h3>" + none("The rule card was not written."))
    if days:
        el = [q for q in days if str(q.get("eligible", "1")).strip() not in ("0", "False", "false")]; ss = list(dict.fromkeys(q.get("split") or "development" for q in el))
        o.append(figure("Result over time against the matched baseline", f"Daily results after costs, added up{', in per cent of the money at work' if pct else ' (' + SHORT(r.get('unit')) + ')'}. The baseline holds the same market for the same minutes or days without the signal.", equity(el, pct, ss, days.name), years(days, pct))); o.append(figure("Month by month", f"Sum of each month after costs{', in per cent' if pct else ''}. Blue made money, red lost it.", heat(days, el, pct)))
    else: o.append(none("The daily results of this rule were not stored."))
    g = []; note = lambda q: SP.get(q, words(q)).lower()
    if cost:
        lab = {0.0: "no costs", 1.0: "as assumed", 2.0: "× 2", 4.0: "× 4"}
        for p in dict.fromkeys(q.get("split") or "development" for q in cost):
            c = [q for q in cost if (q.get("split") or "development") == p and f(q.get("net")) is not None]; be = breakeven([(f(q["multiple"]), f(q["net"])) for q in c]); g.append(figure(f"If costs were different: {note(p)}", f"Average result in {un}." if be is None else "", (f'<p class="small" data-f="{cost.name}">Average result in {un}. It stops making money at about <b data-w="breakeven" data-p="{esc(p)}">{be:.1f}</b> times the assumed costs.</p>' if be is not None else "") + vbars([(lab.get(f(q["multiple"]), f"× {q['multiple']}"), f(q["net"]), "average result", src1(cost, q, "net")) for q in c], un)))
    if delay and any(f(q.get("net")) is not None for q in delay):
        for p in dict.fromkeys(q.get("split") or "development" for q in delay): g.append(figure(f"If the order were late: {note(p)}", f"Average result in {un}.", vbars([("on time" if f(q.get("delay_minutes")) == 0 else f"{q.get('delay_minutes')} min late", f(q["net"]), "average result", src1(delay, q, "net")) for q in delay if (q.get("split") or "development") == p and f(q.get("net")) is not None], un)))
    res = [f(q.get("net")) for q in tr or [] if f(q.get("net")) is not None]; whole = tr if res else days; res = res or [f(q.get("net")) for q in days or [] if str(q.get("traded")).strip() == "1" and f(q.get("net")) is not None]
    if len(res) >= 20:
        what = "trades" if tr and whole is tr else "days"; ch, e, c = hist(res, un, what, whole.name); st_ = e[1] - e[0]; g.append(figure("How the results are spread", f"Each {what[:-1]} by its result in {un}{', all years together' if len(set(q.get('split') for q in whole)) > 1 else ''}. Red lost, blue won. The two outer bars hold everything beyond the edge.", ch, f'<div class="tw"><table data-f="{whole.name}"><thead><tr><th>Result in {un}</th><th class="r">{words(what)}</th></tr></thead><tbody>' + "".join(f'<tr><th scope="row">{"below " + tickfmt(e[1], st_) if i == 0 else tickfmt(e[-2], st_) + " or more" if i == len(c) - 1 else tickfmt(e[i], st_) + " to " + tickfmt(e[i + 1], st_)}</th><td class="r" data-w="hist:net" data-p="{"" if i == 0 else e[i]}:{"" if i == len(c) - 1 else e[i + 1]}">{n:,}</td></tr>' for i, n in enumerate(c)) + "</tbody></table></div>"))
    if nb and len(nb) > 1:
        it = [("the rule itself" if str(q.get("chosen")).strip() == "1" else " = ".join(x for x in (str(q.get("parameter") or "").strip(), str(q.get("value") or "").strip()) if x), f(q.get("net")), "result on the development years", str(q.get("chosen")).strip() == "1", src1(nb, q, "net")) for q in nb if f(q.get("net")) is not None]; g.append(figure("Its neighbours", f"The same rule with one setting changed; development years, in {un}. A real effect should not vanish when a setting is nudged.", hbars(it, un), table(nb, [("parameter", "Setting", "text", ""), ("value", "Value", "text", ""), ("net", "After costs", "n2", ""), ("excess", "Against baseline", "n2", ""), ("chosen", "Chosen", "auto", ""), ("id", "Trial id", "text", "")], sort=False)))
    A = (st or {}).get("all") or st or {}
    if any(f(A.get(k)) is not None for k, _ in SHARE):
        pre = "all/" if (st or {}).get("all") else ""; it = [(w, f(A[k]), "of the whole profit", None, f'data-f="{base}/stats.json" data-p="{pre}{k}"') for k, w in SHARE if f(A.get(k)) is not None]; g.append(figure("How much hangs on a few results", "Share of the whole profit that came from the best ones. Above 100% means that all the rest together lost money.", hbars(it, "", "upct1", (100, "the whole profit (100%)")), f'<div class="tw"><table data-f="{base}/stats.json"><tbody>' + "".join(f'<tr><th scope="row">{w}</th>{leaf(A[k], pre + k, "td", "upct1")}</tr>' for k, w in SHARE if f(A.get(k)) is not None) + "</tbody></table></div>"))
    if g: o.append(f'<div class="g2">{"".join(g)}</div>')
    lack = [w for w, t in (("higher costs", cost), ("a late order", delay), ("nudged settings", nb if nb and len(nb) > 1 else None)) if not t]
    if lack: o.append(f'<p class="src">Not measured for this rule: {", ".join(lack)}.</p>')
    if st:
        cs = [k for k in ("development", "found", "validation", "final", "all") if isinstance(st.get(k), dict)] or [""]; G = lambda c, k: (st.get(c) or {}).get(k) if c else st.get(k); rows = []
        for k, w, q in STATS:
            if any(G(c, k) is not None for c in cs): rows.append(f'<tr><th scope="row">{w}</th>' + "".join((lambda v, pa: f'<td class="r">{leaf(v.get("net"), pa + "/net", "span", q)}<small>{esc(v.get("when"))}</small></td>' if isinstance(v, dict) else leaf(v, pa, "td", q, "r"))(G(c, k), f"{c}/{k}" if c else k) for c in cs) + "</tr>")
        ex_ = "".join(f'<tr><th scope="row">{w}</th>' + "<td></td>" * (len(cs) - 1) + leaf(st.get(k), k, "td", q, "r") + "</tr>" for k, w, q in (("without_2020", "Average result without 2020", "n2"), ("capital_needed", "Capital needed", "auto")) if st.get(k) is not None); one = st.get("one_result_is") or "one trade"
        o.append(f'<h3>The hard numbers</h3><p class="small">In {un} unless the line says otherwise. One result is {esc(one)}.</p><div class="tw"><table data-f="{base}/stats.json"><thead><tr><th></th>' + "".join(f'<th class="r">{SP.get(c, "Value")}</th>' for c in cs) + f'</tr></thead><tbody>{"".join(rows)}{ex_}</tbody></table></div>')
        if st.get("by_half_year"): o.append(f'<details class="tv"><summary>Half year by half year</summary><div class="tw"><table data-f="{base}/stats.json"><thead><tr><th>Half year</th><th>Part</th><th class="r">Days traded</th><th class="r">Sum</th><th class="r">Average</th></tr></thead><tbody>' + "".join(f'<tr><th scope="row">{esc(q.get("period"))}</th><td>{esc(SP.get(q.get("split"), q.get("split") or ""))}</td>{leaf(q.get("days"), f"by_half_year/{i}/days", "td", "int")}{leaf(q.get("net"), f"by_half_year/{i}/net", "td", "n1")}{leaf(q.get("average"), f"by_half_year/{i}/average", "td", "n2")}</tr>' for i, q in enumerate(st["by_half_year"])) + "</tbody></table></div></details>")
    if res and tr and whole is tr:
        key = [q for q in tr if f(q.get("net")) is not None]; key.sort(key=lambda q: -f(q["net"])); show = key[:5] + key[-5:] if len(key) >= 10 else key; cc = [(c, w) for c, w in (("session", "Day"), ("instrument", "Traded"), ("side", "Side"), ("entry_date", "In on"), ("entry_time", "In at"), ("entry_price", "Price in"), ("exit_date", "Out on"), ("exit_time", "Out at"), ("exit_price", "Price out"), ("exit_reason", "Reason")) if tr.has(c)]
        o.append(f'<details class="tv"><summary>The five best and the five worst trades</summary><div class="tw"><table data-f="{esc(tr.name)}"><thead><tr>' + "".join(f"<th{' class=r' if c.endswith('price') else ''}>{w}</th>" for c, w in cc) + f'<th class="r">After costs, {un}</th></tr></thead><tbody>' + "".join(f'<tr data-r="{q["_i"]}">' + "".join(cell(tr, q, c, "u2" if c.endswith("price") else "text") for c, _ in cc) + cell(tr, q, "net", "n2") + "</tr>" for q in show) + "</tbody></table></div></details>")
    more = C("extra.csv")
    if more: o.append("<h3>Other checks on this rule</h3>" + table(more, [("check", "Check", "text", "w1"), ("result", "Result", "auto", ""), ("note", "Note", "text", "w2")], sort=False))
    if ex:
        o.append(f'<h3>Real days</h3>{"<p class=small>Blue mark: in. Dark mark: out. Times are New York" + (", three hours ahead of Pacific. Dashed: the two lines of the rule. Red: the stop. Prices in per cent from the first price of the day." if any(x.get("band") for x in ex) else ". Prices in per cent from the first price shown.") + "</p>" if any(x.get("bars") for x in ex) else ""}<div class="exs" data-f="{base}/examples.json">')
        for i, x in enumerate(ex): v = x.get("net"); o.append(f'<figure><figcaption><b>{esc(x.get("title") or words(x.get("kind")))}{": " + esc(nice(x.get("date"))) if x.get("date") else ""}</b><span>{leaf(x.get("text"), f"{i}/text")} {"" if x.get("kind") == "skipped" or v is None else "Result after costs " + leaf(v, f"{i}/net", "span", "n2") + " " + esc(x.get("unit") or "") + "."}</span></figcaption>{candles(x) if x.get("bars") else ""}</figure>')
        o.append("</div>")
    if acc: o.append("<h3>In a funded-account evaluation</h3>" + acc)
    ids = [q for q in re.split(r"[;,\s]+", str(r.get("trial_ids") or "")) if q]; files = [p.name for p in sorted((d.dir / base).glob("*")) if p.suffix in (".csv", ".json")] if (d.dir / base).exists() else []
    o.append(f'<h3>Exact trials and files</h3><p class="mono">{esc(", ".join(ids)) or "No trial id was given."}</p>' + (f'<p class="src">Files of this rule: {", ".join(link(d, f"{base}/{n}") for n in files)}.{"" if tr else " No single trades were stored for this rule. Its result is kept day by day in days.csv."}</p>' if files else none("No detail files were stored for this rule.")))
    fig = "".join(f'<span class="small">{w}: {cell(s, r, p + "_x1", "n2", "b")} {esc(SHORT(r.get("unit")))}</span>' for p, w in sp if str(r.get(p + "_x1") or "").strip())
    op = " open" if str(r.get("status") or "").lower().startswith(("validated", "passed")) else ""   # the rule that passed is unfolded from the start
    return f'<details class="cand" id="c-{esc(fo)}"{op}><summary data-f="{esc(s.name)}" data-r="{r["_i"]}"><span class="nm">{esc(r.get("rank") or "")}. {esc(scrub(nm))}</span><span class="fx">{chip(r.get("status"))}{fig}</span></summary><div>{"".join(o)}</div></details>'


def nice(s):
    try: q = date.fromisoformat(str(s)[:10]); return f"{q.day} {q:%B %Y}"
    except ValueError: return str(s)


def breakeven(p):
    p = sorted(x for x in p if None not in x)
    for (a, x), (b, y) in zip(p[:-1], p[1:]):
        if x > 0 >= y: return a + (b - a) * x / (x - y)
    return None


def shortlist(d, acc, counts):
    s = d.csv("slate.csv"); fw = d.json("forward.json", False); track = f'<h3 id="tracking">Tracking on new days</h3>' + (f'<div class="box" data-f="forward.json" style="padding:6px 8px">{anyjson(fw)}</div>{src(d, "forward.json")}' if fw else none("No plan was made.", "Only sessions from Monday 28 December 2026 on can confirm anything; without a rule worth tracking there is nothing to record."))
    if s is None: return none() + track
    if not s: return none("No rule earned a place on the shortlist.") + track
    if s.has("rank"): order = sorted(s, key=lambda r: f(r.get("rank")) if f(r.get("rank")) is not None else 1e9); s2 = Rows(s.name, order, s.orig)
    else: s2 = s
    tb, sp, det = slate_table(d, s2); A = lambda r: (lambda t: table(Rows(t.name, t, {k: h for k, h in acc.orig.items() if k != "family"}), ACC, sort=False, part=True) + '<p class="small">Worked out on 20,000 made-up histories of 250 trading days, put together from pieces of the real years. Luck alone means the same trades with the gain taken out. Half means the rule makes only half of what it made in those years, which is closer to what to expect. The best and the worst starting year use the real order of days, so a share can lie outside of them. The fees of a firm are not counted.</p>' + src(d, "accounts.csv") if t else "")(Rows(acc.name, [q for q in acc if q.get("family") == r.get("family")])) if acc is not None and "family" in acc.orig else ""
    left = acc is not None and not any(q.get("family") in {r.get("family") for r in s2} for q in acc)
    old = (counts or {}).get("v13_configurations"); before = f'V13, the search before this one, had already tried <span data-f="counts.json" data-p="v13_configurations">{fmt(old, "int")}</span> rules, and had opened these unseen years of SPY, QQQ and IWM for about 24 of them. So they are new only for a new idea.' if f(old) else "V13 had already opened these unseen years of SPY, QQQ and IWM for about 24 rules. So they are new only for a new idea."
    seen = [bool(str(r.get("val_x1") or "").strip()) for r in s2]; first = "These rules were frozen as code before the unseen years were opened. Each was shown those years once. A rule that failed there stays in the list." if all(seen) else "These rules were frozen as code before the unseen years were opened. A dash means that those years were not opened for the rule. A rule that failed there stays in the list." if any(seen) else "These rules were frozen as code. The unseen years have not been opened for any of them, so nothing here is confirmed."
    third = ["The list is in the order of a cautious figure: the lowest likely gain over the matched baseline in the unseen years, per day (the lower end of the 95% range). Above zero means that luck is an unlikely explanation."] if s.has("val_excess_low") else []
    return para(first, before, *third) + tb + src(d, "slate.csv") + twice(d) + f'<p><button type="button" class="btn" data-all="1">Open all</button> <button type="button" class="btn" data-all="0">Close all</button></p>' + "".join(candidate(d, s2, r, sp, det, A(r)) for r in s2) + ("<h3>In a funded-account evaluation</h3>" + table(acc, [("family", "Rule", "text", "")]) + src(d, "accounts.csv") if left else "") + track


def questions(d):
    q = d.json("owner_questions.json")
    if not q: return none()
    o = []
    for i, x in enumerate(q):
        t = x.get("table"); b = ""
        if isinstance(t, dict) and t.get("rows") and t.get("columns"): b = '<div class="tw"><table><thead><tr>' + "".join(headcell(c, [r[k] if k < len(r) else None for r in t["rows"]]) for k, c in enumerate(t["columns"])) + "</tr></thead><tbody>" + "".join("<tr>" + "".join(leaf(v, f"{i}/table/rows/{j}/{k}", "td") for k, v in enumerate(r)) + "</tr>" for j, r in enumerate(t["rows"])) + "</tbody></table></div>"
        elif isinstance(t, list) and t and isinstance(t[0], list): b = '<div class="tw"><table><thead><tr>' + "".join(headcell(c, [r[k] if k < len(r) else None for r in t[1:]]) for k, c in enumerate(t[0])) + "</tr></thead><tbody>" + "".join("<tr>" + "".join(leaf(v, f"{i}/table/{j}/{k}", "td") for k, v in enumerate(r)) + "</tr>" for j, r in enumerate(t) if j) + "</tbody></table></div>"
        elif t: b = anyjson(t, f"{i}/table")
        extra = x.get("source") or x.get("file"); o.append(f"<h3>{esc(scrub(x.get('question')))}</h3>{leaf(x.get('short_answer'), f'{i}/short_answer', 'p')}{b}" + (f'<p class="src">Source: {esc(scrub(extra))}</p>' if extra else ""))
    return f'<div data-f="owner_questions.json">{"".join(o)}</div>' + src(d, "owner_questions.json")


def repairs(d):
    i, b = d.csv("issues.csv"), d.csv("backlog.csv", False); o = two_lines(i, [("area", "Part", "text", ""), ("fault", "What was wrong", "text", "w2"), ("reproduced", "Seen to happen", "text", ""), ("fixed", "Fixed", "text", ""), ("could_it_change_an_earlier_answer", "Could it change an earlier answer?", "text", "w1")], [("evidence", "Evidence"), ("still_open", "Still open"), ("tested_on", "Tested on"), ("commit", "Change number")], tall=len(i) > 14) + src(d, "issues.csv") if i else none()
    return para("Faults found in the application tonight. A fault that could have changed an earlier result says so.") + o + (f"<h3>Left for later</h3>{table(b, [])}{src(d, 'backlog.csv')}" if b else "")


def checks(d):
    r, b, s = d.csv("regression.csv"), d.csv("builds.csv"), d.csv("spot_checks.csv", False); o = "<h3>Known answers</h3>" + para("Old results with a known answer were run again. They have to come out the same.") + (table(r, [("check", "Check", "text", "w1"), ("expected", "Expected", "auto", ""), ("got", "Got", "auto", ""), ("match", "Match", "text", ""), ("why", "Why not, or note", "text", "w2")]) + src(d, "regression.csv") if r else none())
    o += "<h3>Builds and test runs</h3>" + (table(b, [("where", "Where", "text", ""), ("what", "What", "text", "w1"), ("result", "Result", "text", "w1")]) + src(d, "builds.csv") if b else none()); return o + (f"<h3>Trades checked by hand</h3>{table(s, [])}{src(d, 'spot_checks.csv')}" if s else "")


def protocol_table(d):
    p = HERE.parent / "PROTOCOL.md"
    if not p.exists(): return none("The table of dates was not found.")
    ls = [x for x in p.read_text(encoding="utf-8").split("## Splits", 1)[-1].split("##", 1)[0].splitlines() if x.strip().startswith("|")]; c = [[q.strip() for q in x.strip().strip("|").split("|")] for x in ls if not re.fullmatch(r"[|\s:\-]+", x.strip())]; rows = "".join("<tr>" + "".join(f"<td>{esc(q)}</td>" for q in x) + "</tr>" for x in c[1:])
    return f'<div class="tw"><table data-f="PROTOCOL.md"><thead><tr>{"".join(f"<th class={chr(34)}w1{chr(34)}>{esc(q)}</th>" for q in c[0])}</tr></thead><tbody>{rows}</tbody></table></div><p class="src">From PROTOCOL.md, written before any result was looked at. It also says: V13 had opened the validation years of the three funds for about 24 rules, so those years are unseen for a new idea only.</p>'


def data_(d):
    c, e = d.csv("coverage.csv"), d.csv("exposures.csv"); o = "<h3>What was used</h3>" + (table(c, [("dataset", "Data", "text", "w1"), ("instrument", "Instrument", "text", ""), ("first", "First day", "text", ""), ("last", "Last day", "text", ""), ("sessions", "Days", "int", ""), ("gaps", "Gaps", "auto", "w1"), ("used_for", "Used for", "text", "w1")], tall=len(c) > 16) + src(d, "coverage.csv") if c else none())
    o += "<h3>Which years were open, and which stayed shut</h3>" + para("Development years are for searching. Validation years may be opened once, for frozen rules only. The years in the last column stay shut, except where the line says otherwise.") + protocol_table(d)
    return o + "<h3>Seen, but not counted</h3>" + para("Figures from years that should have stayed shut, or from a source that should not have been used. None of them chose, changed or confirmed a rule.") + (table(e, [("who", "Who", "text", ""), ("saw", "What was seen", "text", "w2"), ("what_was_seen", "What was seen", "text", "w2"), ("figure", "What was seen", "text", "w2"), ("period", "From which time", "text", ""), ("used", "Used?", "text", "")]) + src(d, "exposures.csv") if e else none("No list was made tonight."))


CT = {"ideas_proposed": "Ideas proposed", "distinct_mechanisms": "Different mechanisms among them", "families_registered": "Ideas registered before testing", "families_evaluated": "Ideas with a result", "rules_evaluated": "Exact rules tried", "evaluations": "Evaluations stored, repeats and extra looks included", "extra_looks": "Extra looks, which can never count as a pass", "refused_for_future_data": "Refused because they used future data", "stopped_with_an_error": "Stopped with an error", "observations": "Daily results stored, all rules together", "register_unbroken": "The record is unbroken: each line carries a fingerprint of the line before it", "development_passes": "Ideas that passed the search years", "validated": "Ideas with a rule that passed the unseen years", "final": "Ideas confirmed by the final years", "rules_opened_on_validation": "Rules opened on the unseen years", "rules_opened_on_final": "Rules opened on the final years",
      "workers_launched": "Workers started", "workers_finished": "Workers that handed in", "workers_failed": "Workers that failed", "workers_stopped": "Workers stopped", "workers_still_running_at_export": "Workers still running when this was counted", "workers_peak_at_once": "Most workers at the same time", "start_time": "Start", "end_time": "End", "exported_at": "Counted at", "allowance_seen": "Allowance used, as shown", "v13_configurations": "Rules tried in V13, the search before this one", "v13_families": "Idea families in V13"}


def addenda():
    """The headings of everything that was added to the plan later, as PROTOCOL.md has them."""
    p = HERE.parent / "PROTOCOL.md"; a = [x.lstrip("# ").strip() for x in p.read_text(encoding="utf-8").splitlines() if re.match(r"#+\s*(Addendum|Added)", x)] if p.exists() else []
    return "<h3>What was added to the plan later</h3><ul>" + "".join(f"<li>{esc(x)}</li>" for x in a) + '</ul><p class="src">The headings as they stand in PROTOCOL.md, the plan of the night. Everything else in it was fixed before the first result.</p>' if a else ""


def honesty(d, counts, v):
    o = para("A search this wide always finds something that looks good by luck. These rules keep that from fooling us.") + '<ol class="steps"><li><b>Written down first.</b> Each idea was registered with its main rule, at most 12 variations and the result that would prove it wrong, before anyone saw a number.</li><li><b>No peeking at the future.</b> Each one-day rule was replayed on histories whose later prices had been replaced by noise. If an earlier decision changed, the rule was refused. Rules that hold for days needed a test of the same kind; without one they could not pass. The test does not cover extra tables that a rule reads; those are named with the rule.</li><li><b>Costs in every figure.</b> Results are after trading costs, and again at twice and four times those costs.</li><li><b>Compared with doing the obvious.</b> A rule must beat a matched baseline: the same market over the same minutes or days without the signal.</li><li><b>All tries counted.</b> The luck figure is made stricter for the idea’s own variations, and again for every idea of the night.</li><li><b>One look at the unseen years.</b> A rule had to be frozen as code before it could be shown those years. There is no second look and no replacement.</li></ol>' + addenda()
    if counts:
        rows = "".join(f"<tr><th scope='row'>{esc(CT.get(k) or words(k))}</th>{leaf(x, k, 'td', 'int' if isinstance(x, (int, float)) and not isinstance(x, bool) else None, 'r')}</tr>" for k, x in counts.items() if not isinstance(x, (dict, list)) and x not in (None, "")); gone = [(CT.get(k) or words(k)) for k, x in counts.items() if x in (None, "")]; o += f'<h3>The counts</h3><div class="tw"><table data-f="counts.json"><tbody>{rows}</tbody></table></div>' + (f'<p class="src">Not recorded: {esc("; ".join(q[:1].lower() + q[1:] for q in gone))}.</p>' if gone else "") + src(d, "counts.json")
    else: o += "<h3>The counts</h3>" + none()
    nc, li = d.csv("not_checked.csv", False), (v or {}).get("not_checked"); return o + "<h3>What was not checked</h3>" + ((f'<ul data-f="verdict.json">{"".join(leaf(x, f"not_checked/{i}", "li") for i, x in enumerate(li))}</ul>' if li else "") + (table(nc, []) + src(d, "not_checked.csv") if nc else "") or none("No list was written tonight.", "Read that as: nobody promises that everything was checked."))


def again(d):
    r = d.json("rerun.json", False)
    if r: return f'<div data-f="rerun.json">{anyjson(r)}</div>'
    return para("You do not need this part to read the report. It is for the person, or the Claude session, that has to get the same figures again.") + '<ol class="steps"><li>Give them the folder <b>research/V15</b>, which holds this page. The rules of the game are in PROTOCOL.md, the calculation kit is in the folder kit.</li><li>Export the stored results into the folder results:<code class="cmd">report/export.py</code></li><li>Build this page from that folder:<code class="cmd">report/build.py</code></li><li>Compare every figure on the page with its file:<code class="cmd">report/check.py</code></li><li>To work out the trades again as well, build the price files from your data folder, test the kit, then run the frozen list:<code class="cmd">kit/build_packs.py, kit/build_24h.py, kit/selftest.py, kit/opening.py</code></li></ol><p class="note">desks.zip holds the program of every single idea and the full record of the trials. The price data are licensed. They stay on this Mac, in Downloads, Strata-Transfer, and are not in the folder. The free prices of other markets have to be fetched again; the part Data says where from. The older years of the gap rule that were set aside must not be fetched again.</p>'


FILES = {"verdict.json": "The verdict at the top of this page", "counts.json": "How much was tried, by how many workers", "families.csv": "Every idea with its outcome", "register.csv": "Every single rule with its settings and result", "slate.csv": "The frozen shortlist", "main_tests.json": "The two main tests", "accounts.csv": "Funded-account simulation", "issues.csv": "Faults found in the application", "regression.csv": "Known answers, run again", "builds.csv": "Builds and test runs", "coverage.csv": "Data used", "exposures.csv": "Protected figures seen by accident", "backlog.csv": "Left for later", "forward.json": "Plan for new days", "glossary.csv": "Extra words for the list below", "owner_questions.json": "Your questions and the answers", "overrides.csv": "Corrections made by hand to the exported tables", "not_checked.csv": "What was not checked", "spot_checks.csv": "Trades checked by hand", "rerun.json": "How to get the same result again", "second.csv": "Every opened rule, worked out by a second program", "tracking.json": "The two unproven leads on the page TRACKING.html", "all_account_tests.csv": "Account tests of the noise band, every size", "account_tests_finalists.csv": "Account tests of the shortlist, every set of rules and every starting year", "account_risk_finalists.csv": "Account tests of the shortlist: worst day, worst month, losing runs"}


def files(d, cands):
    fs = [p for p in sorted(d.dir.glob("*")) if p.suffix in (".csv", ".json")]; size = lambda p: "under 1 KB" if p.stat().st_size < 1024 else f"{p.stat().st_size / 1024:,.0f} KB" if p.stat().st_size < 1e6 else f"{p.stat().st_size / 1048576:,.1f} MB"; where = HERE.parent
    try: parts = where.relative_to(Path.home()).parts
    except ValueError: parts = where.parts[-4:]
    o = '<ol class="steps"><li>Click the desktop, then press <kbd>Shift</kbd> <kbd>Command</kbd> <kbd>H</kbd>. Your home folder opens in Finder.</li><li>Open ' + ", then ".join(f"<b>{esc(p)}</b>" for p in parts) + '.</li><li><b>V15_REPORT.html</b> is this page. The folder <b>results</b> holds the tables below. A double click on a file ending in .csv opens it in Numbers or Excel; files ending in .json are for the program.</li><li>Beside this page: <b>TRACKING.html</b> (the two unproven leads, to follow on paper), the folder <b>forward</b> (the gap rule, to follow on paper), <b>PROTOCOL.md</b> (the plan, written before the results), <b>STATUS.md</b> (the log of the night), <b>frozen</b> (the programs as they were frozen), <b>checks</b> (the test runs), <b>kit</b> (the programs that judged the rules) and <b>desks.zip</b> (every program of the search and the full record of the trials).</li><li>The page works without internet, on any computer. The links to files work only while it stays in its folder. It shows some single prices from your data suppliers, so do not pass it on or publish it.</li></ol>'
    return o + (f'<div class="tw"><table><thead><tr><th>File</th><th>What it holds</th><th class="r">Size</th></tr></thead><tbody>{"".join(f"<tr><td>{link(d, p.name)}</td><td>{esc(FILES.get(p.name, words(p.stem)))}</td><td class={chr(34)}r{chr(34)} data-f={chr(34)}{esc(p.name)}{chr(34)} data-w={chr(34)}size{chr(34)} data-p={chr(34)}{esc(p.name)}{chr(34)}>{size(p)}</td></tr>" for p in fs)}</tbody></table></div>' if fs else none()) + ("<p class='src'>Each rule on the shortlist has its own folder inside results/candidates.</p>" if cands else "")


WORDS = (("bp, basis point", "One hundredth of one per cent. 10 bp on $10,000 is $10."), ("Matched baseline", "The same market over the same minutes or days, held without the signal."), ("Development years", "The years used for searching. A good result there proves little."), ("Unseen years, validation", "Later years, opened once after the rules were frozen."), ("Luck, p", "How often a worthless rule would look at least this good. 0.05 means 5 times in 100. It is not the chance that the rule is worthless."), ("Counting the variations", "The same figure, made stricter because several settings or ideas were tried."), ("Drawdown", "The fall from the highest point so far."), ("Eligible day", "A day on which the rule could have traded, whether it did or not."), ("Sharpe ratio", "The average return of a year divided by the usual size of its swings. Higher is steadier."), ("Stand-in, proxy", "A price series used in place of the real contract."), ("Desk, team", "A worker or group that tested one kind of idea."))


def glossary(d):
    g = d.csv("glossary.csv", False); r = [(esc(a), esc(b)) for a, b in WORDS]
    if g: k = list(g.orig); r += [(esc(q.get(k[0])), esc(scrub(q.get(k[1]) or ""))) for q in g if len(k) > 1]
    return f'<div class="box"><dl class="kv">{"".join(f"<dt>{a}</dt><dd>{b}</dd>" for a, b in r)}</dl></div>'


def build(folder, out, test):
    d = Data(folder); d.rel = os.path.relpath(folder, out.parent).replace(os.sep, "/"); v, counts, fam, acc = d.json("verdict.json"), d.json("counts.json"), d.csv("families.csv"), d.csv("accounts.csv", False); fun = funnel_cells(d, counts, fam); S = shortlist(d, acc, counts); cands = 'class="cand"' in S
    parts = [("funnel", "Funnel", "From ideas to survivors", funnel(d, fun)), ("main", "Main tests", "The two main tests", main_tests(d)), ("shortlist", "Shortlist", "The shortlist", S), ("tested", "All ideas", "Everything that was tested, and why it was turned down", tested(d, fam)), ("questions", "Your questions", "Your own questions", questions(d)), ("repairs", "Repairs", "What was wrong in the application, and what was fixed", repairs(d)), ("checks", "Checks", "Does the program still give the known answers?", checks(d)), ("data", "Data", "The data", data_(d)), ("honesty", "Honesty", "How the search was kept honest", honesty(d, counts, v)), ("again", "Rerun", "Getting the same result again", again(d)), ("files", "Files", "Where the files are", files(d, cands)), ("words", "Words", "Words used on this page", glossary(d))]
    css = (HERE / "page.css").read_text(encoding="utf-8"); js = (HERE / "page.js").read_text(encoding="utf-8").strip(); hl, hd = heatvars("#efefef", "#257de0", "#ec4647"), heatvars("#383838", "#338ced", "#eb6263"); css = css.replace("/*HEATL*/", hl).replace("/*HEATD*/", hd).replace("/*HEATC*/", "".join(f".h.p{i}{{background:var(--p{i})}}.h.n{i}{{background:var(--n{i})}}" for i in range(1, 5)) + ".h.z0{background:var(--z0)}"); css = re.sub(r"/\*.*?\*/", "", css, flags=re.S); js = re.sub(r"/\*.*?\*/\s*", "", js, flags=re.S)
    csp = f"default-src 'none'; style-src 'unsafe-inline'; script-src 'sha256-{base64.b64encode(hashlib.sha256(js.encode()).digest()).decode()}'; img-src data:; base-uri 'none'; form-action 'none'"; title = ("TEST DATA: " if test else "") + "Strata V15 report"
    nav = '<a href="#verdict">Verdict</a>' + "".join(f'<a href="#{i}">{s}</a>' for i, s, _, _ in parts); body = verdict(d, v, counts, fun) + "".join(sec(i, n, t, b) for n, (i, _, t, b) in enumerate(parts, 2)); lack = [m for m in dict.fromkeys(d.missing)]
    page = f'<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta http-equiv="Content-Security-Policy" content="{csp}">\n<meta name="viewport" content="width=device-width,initial-scale=1">\n<meta name="color-scheme" content="light dark">\n<meta name="robots" content="noindex">\n<title>{title}</title>\n<link rel="icon" href="data:,">\n<style>{css}</style>\n</head>\n<body data-test="{int(test)}">\n' + ('<div class="wm" aria-hidden="true"><span>TEST DATA</span></div>\n<div class="testbar">TEST DATA. A trial build of the page. Its texts and many of its figures are invented. Do not act on anything here.</div>\n' if test else "")
    page += f'<header class="top"><div><nav aria-label="Sections">{nav}</nav><button type="button" class="btn" id="theme">Look<span class="hm">: as this Mac</span></button></div></header>\n<main>\n{body}\n<footer><p>Built on {datetime.now():%-d %B %Y at %H:%M} from the files in {esc("the test folder" if test else "research/V15/results")}. This page loads nothing from the internet. It is a research record, not advice to trade.</p>' + (f"<p>Not there when the page was built: {esc(', '.join(lack))}.</p>" if lack else "") + f"</footer>\n</main>\n<script>{js}</script>\n</body>\n</html>\n"
    out.parent.mkdir(parents=True, exist_ok=True); tmp = out.with_suffix(".tmp"); tmp.write_text(page, encoding="utf-8"); os.replace(tmp, out); print(f"built {out} ({out.stat().st_size / 1e6:.2f} MB){', stamped TEST DATA' if test else ''}"); print("missing:", ", ".join(lack) or "nothing")


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); a.add_argument("--results", default=str(REAL)); a.add_argument("--out"); a.add_argument("--test", action="store_true"); z = a.parse_args(); folder = Path(z.results).resolve(); test = z.test or folder != REAL.resolve() or (folder / "TEST_DATA").exists()
    build(folder, Path(z.out).resolve() if z.out else HERE.parent / "V15_REPORT.html" if not test else sys.exit("a test build needs --out"), test)

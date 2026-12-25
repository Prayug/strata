"""Checks the finished report before anybody reads it. Shares no code with build.py on purpose.

    v15run check.py                                    checks research/V15/V15_REPORT.html against research/V15/results
    v15run check.py --page FILE --results DIR          checks a test build

It opens the finished file and proves: nothing in it can load anything from outside; every figure in a table equals the file it names (or is worked out again here from that
file); every linked file and every inner link exists; no blank to be filled in was left behind; no private path or address is printed. Ends with exit code 1 when anything fails."""
import argparse, base64, csv, hashlib, json, math, re, sys
from collections import Counter
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote

HERE = Path(__file__).resolve().parent
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
MARKS = ("data-c", "data-p", "data-w")


class Node:
    __slots__ = ("tag", "a", "kids", "up", "line")
    def __init__(self, tag, a, up, line): self.tag, self.a, self.kids, self.up, self.line = tag, a, [], up, line
    def walk(self):
        yield self
        for k in self.kids:
            if isinstance(k, Node): yield from k.walk()
    def text(self, own=False):
        """All text below; with own=True without the parts that carry a mark of their own and without small print beside the figure."""
        return "".join(k if isinstance(k, str) else "" if own and (any(m in k.a for m in MARKS) or k.tag == "small") else k.text(own) for k in self.kids)
    def near(self, name):
        n = self
        while n is not None:
            if name in n.a: return n.a[name]
            n = n.up
        return None


class Tree(HTMLParser):
    def __init__(self): super().__init__(convert_charrefs=True); self.root = self.cur = Node("#", {}, None, 0); self.faults = []
    def handle_starttag(self, t, a):
        d = dict(a)
        if len(d) != len(a): self.faults.append(f"line {self.getpos()[0]}: <{t}> has the same attribute twice")
        n = Node(t, d, self.cur, self.getpos()[0]); self.cur.kids.append(n)
        if t not in VOID: self.cur = n
    def handle_startendtag(self, t, a): n = Node(t, dict(a), self.cur, self.getpos()[0]); self.cur.kids.append(n)
    def handle_endtag(self, t):
        if t in VOID: return
        n = self.cur
        while n.up is not None and n.tag != t: n = n.up
        if n.up is None: self.faults.append(f"line {self.getpos()[0]}: </{t}> closes nothing"); return
        if n is not self.cur: self.faults.append(f"line {self.getpos()[0]}: </{t}> closes over an open <{self.cur.tag}>")
        self.cur = n.up
    def handle_data(self, s): self.cur.kids.append(s)


# ------------------------------------------------------------------------------------------------ comparing
flat = lambda s: re.sub(r"\s+", " ", str(s)).strip()
def tidy(s): s = re.sub(r"/Users/[^/\s]+/Coding/strata/", "", str(s)); s = re.sub(r"/(?:private/)?tmp/claude-\d+/\S*?/scratchpad/v15/", "working folder/", s); return re.sub(r"/Users/[^/\s]+/", "~/", s)
def number(s):
    s = flat(s).replace("\u2212", "-").replace(",", "").replace("+", "").rstrip("%")
    try: v = float(s); return v if math.isfinite(v) else None
    except ValueError: return None


def same(shown, raw, cut=False):
    """Is the printed text the source value, rounded no further than its own last digit?"""
    shown = flat(shown); empty = raw is None or flat(raw) == ""
    if shown == "\u2014": return empty
    if empty: return shown == ""
    if isinstance(raw, bool): return shown == ("yes" if raw else "no")
    if shown.startswith("<") and number(shown[1:]) is not None: return number(raw) is not None and number(raw) < number(shown[1:])
    a, b = number(shown), number(raw)
    if a is not None and b is not None: t = shown.rstrip("%"); d = len(t.split(".")[1]) if "." in t else 0; return abs(a - b) <= .5 * 10 ** -d * (1 + 1e-6) + 1e-9
    src = flat(tidy(raw))
    return src.startswith(flat(shown.rstrip("\u2026"))) if cut else src == shown


class Files:
    def __init__(self, folder): self.dir = folder; self.c, self.j = {}, {}
    def csv(self, n):
        if n not in self.c:
            with open(self.dir / n, newline="", encoding="utf-8-sig") as fh: self.c[n] = [r for r in csv.DictReader(fh) if any((v or "").strip() for v in r.values() if isinstance(v, str))]
        return self.c[n]
    def json(self, n):
        if n not in self.j: self.j[n] = json.loads((self.dir / n).read_text(encoding="utf-8-sig"))
        return self.j[n]
    def at(self, n, path):
        o = self.json(n)
        for k in path.split("/"): o = o[int(k)] if isinstance(o, list) else o[k]
        return o


def rework(F, name, how, arg, unit):
    """Figures the page worked out itself, worked out again here in another way."""
    if how == "size": return (F.dir / arg).stat().st_size
    rows = F.csv(name); live = [r for r in rows if (r.get("eligible") or "1").strip() not in ("0", "False", "false")]
    if how == "rows": return len(rows)
    if how == "rebuilt": return sum((r.get("stage") or "").strip().lower() == "replicated" or (r.get("rebuilt") or "").strip().lower().startswith("yes") for r in rows)
    if how == "stages": w = set(arg.split("+")); return sum(re.sub(r"\W+", "_", (r.get("stage") or "").strip().lower()) in w for r in rows)
    k, col = (how.split(":") + [""])[:2]
    if k == "sum": return math.fsum(float(r[col]) for r in live if r["date"].startswith(arg) and (r.get(col) or "").strip()) / (100 if unit == "pct" else 1)
    if k == "count": return sum((r.get(col) or "").strip() in ("1", "True", "true") for r in live if r["date"].startswith(arg))
    if k == "hist":
        lo, hi = (float(x) if x else None for x in arg.split(":")); v = [float(r[col]) for r in rows if (r.get(col) or "").strip() and (r.get("traded") or "1").strip() != "0"]; return sum((lo is None or x >= lo) and (hi is None or x < hi) for x in v)
    if k == "mean": v = [float(r[col]) for r in rows if (r.get(col) or "").strip() and (r.get("traded") or "1").strip() != "0"]; return math.fsum(v) / len(v)
    if k == "breakeven":
        p = sorted((float(r["multiple"]), float(r["net"])) for r in rows if (r.get("split") or "development") == arg and (r.get("net") or "").strip()); return next((a + (b - a) * x / (x - y) for (a, x), (b, y) in zip(p, p[1:]) if x > 0 >= y), None)
    raise KeyError(how)


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); a.add_argument("--page", default=str(HERE.parent / "V15_REPORT.html")); a.add_argument("--results", default=str(HERE.parent / "results")); z = a.parse_args(); page, folder = Path(z.page).resolve(), Path(z.results).resolve()
    raw = page.read_text(encoding="utf-8"); T = Tree(); T.feed(raw); T.close(); nodes = list(T.root.walk()); F = Files(folder); bad, notes = Counter(), []; body = next(n for n in nodes if n.tag == "body"); test = body.a.get("data-test") == "1"
    def report(title, faults, ok):
        print(("FAIL  " if faults else "ok    ") + title + (f": {len(faults)} fault(s)" if faults else f": {ok}")); bad[title] = len(faults)
        for x in faults[:12]: print("        -", x)
        if len(faults) > 12: print(f"        ... and {len(faults) - 12} more")

    # 1. nothing can be loaded
    f = list(T.faults) and [f"broken page: {x}" for x in T.faults]; csp = [n.a.get("content", "") for n in nodes if n.tag == "meta" and n.a.get("http-equiv", "").lower() == "content-security-policy"]; scripts = [n for n in nodes if n.tag == "script"]
    if len(csp) != 1: f.append("there must be exactly one content security policy")
    else:
        P = {p.split()[0]: p.split()[1:] for p in csp[0].split(";") if p.strip()}; want = "'sha256-" + base64.b64encode(hashlib.sha256(scripts[0].text().encode()).digest()).decode() + "'" if scripts else None
        if P.get("default-src") != ["'none'"]: f.append("the policy does not forbid everything by default")
        for k, ok in (("style-src", ["'unsafe-inline'"]), ("script-src", [want]), ("img-src", ["data:"]), ("base-uri", ["'none'"]), ("form-action", ["'none'"])):
            if P.get(k) != ok: f.append(f"policy {k} is {P.get(k)}, expected {ok}")
        extra = set(P) - {"default-src", "style-src", "script-src", "img-src", "base-uri", "form-action"}
        if extra: f.append(f"the policy allows more than it should: {extra}")
    if len(scripts) != 1: f.append(f"{len(scripts)} scripts, expected 1")
    for n in nodes:
        if n.tag in ("iframe", "object", "embed", "base", "img", "image", "video", "audio", "source", "track", "form", "frame", "portal", "applet", "use", "foreignobject"): f.append(f"line {n.line}: <{n.tag}> is not allowed")
        if n.tag == "link" and n.a != {"rel": "icon", "href": "data:,"}: f.append(f"line {n.line}: <link {n.a}>")
        if n.tag == "meta" and n.a.get("http-equiv", "").lower() == "refresh": f.append("a page refresh")
        for k, v in n.a.items():
            if k.startswith("on") or k in ("src", "srcset", "data", "action", "formaction", "poster", "background", "ping", "manifest", "xlink:href", "srcdoc", "imagesrcset", "codebase", "archive"): f.append(f"line {n.line}: <{n.tag} {k}=...>")
            if k == "style" and re.search(r"url\(|image-set|expression", v or "", re.I): f.append(f"line {n.line}: a style loads something")
            if k == "href" and n.tag != "link" and (re.match(r"[a-z][a-z0-9+.\-]*:|//|/", v or "", re.I)): f.append(f"line {n.line}: link to {v[:60]}")
    css = "".join(n.text() for n in nodes if n.tag == "style"); js = "".join(s.text() for s in scripts)
    for w in (r"url\(", r"@import", r"@font-face", r"image-set\("):
        if re.search(w, css, re.I): f.append(f"the style sheet contains {w}")
    for w in (r"\bfetch\s*\(", r"XMLHttpRequest", r"WebSocket", r"EventSource", r"sendBeacon", r"\bimport\s*\(", r"new\s+Image", r"Worker\s*\(", r"window\.open", r"location\s*=", r"location\.(href|assign|replace)", r"\beval\s*\(", r"innerHTML", r"localStorage", r"document\.cookie"):
        if re.search(w, js): f.append(f"the script contains {w}")
    if re.search(r"https?:", css + js): f.append("a web address in the style sheet or the script")
    if re.search(r"https?://", body.text().replace(js, "")): notes.append("a web address is printed as plain text somewhere (it is not a link and loads nothing)")
    report("Nothing can be loaded from outside", f, f"one policy that forbids everything, one script with a matching fingerprint, {len(nodes):,} elements looked at")

    # 2. every figure equals its file
    f = []; n_ok = n_calc = words = 0
    for n in nodes:
        m = next((k for k in MARKS if k in n.a), None)
        if m is None or n.tag in ("script", "style"): continue
        name = n.near("data-f"); shown = n.a["data-raw"] if "data-raw" in n.a else n.text(own=True); where = f"{name} {n.a.get('data-c') or n.a.get('data-p')}"
        if name is None: f.append(f"line {n.line}: a marked figure names no file ({flat(shown)[:40]})"); continue
        try:
            if "data-w" in n.a: src = rework(F, name, n.a["data-w"], n.a.get("data-p", ""), n.near("data-u")); n_calc += 1; where += f" [{n.a['data-w']}]"
            elif m == "data-c":
                r, c = int(n.near("data-r")), n.a["data-c"]; where += f" row {r + 2}"; row = F.csv(name)[r]
                if c not in row and flat(shown) != "\u2014": raise KeyError(c)
                src = row.get(c)
            else: src = F.at(name, n.a["data-p"])
            if shown == "under 1 KB": hit = src < 1024
            elif n.a.get("data-w") == "size": q = flat(shown).replace(",", ""); v = float(q.split()[0]) * (1024 if q.endswith("KB") else 1048576); hit = abs(v - src) <= (512 if q.endswith("KB") else 52429) + 1
            else: hit = same(shown, src, "data-cut" in n.a)
        except (KeyError, IndexError, ValueError, FileNotFoundError, TypeError) as e: f.append(f"{where}: cannot be looked up ({type(e).__name__}: {e})"); continue
        if hit: n_ok += 1
        else: f.append(f"{where}: the page says {flat(shown)[:60]!r}, the file says {flat(src)[:60]!r}")
    points = 0
    for n in nodes:                                          # the read-out of the line charts: every point against the running sum of the daily results
        if "data-h" not in n.a: continue
        h = json.loads(n.a["data-h"]); k = 100 if n.a["data-u"] == "pct" else 1; net = ben = peak = 0.0; at = {}
        for r in F.csv(n.a["data-f"]):
            if (r.get("eligible") or "1").strip() in ("0", "False", "false"): continue
            net += float(r.get("net") or 0) / k; ben += float(r.get("bench") or 0) / k; peak = max(peak, net); q = date.fromisoformat(r["date"][:10]); at[f"{q.day} {q:%b %Y}"] = {"this rule": net, "the basket": net, "matched baseline": ben, "below its best point": net - peak}
        for i, x in enumerate(h["d"]):
            for s in h["s"]:
                points += 1
                if x not in at or abs(at[x][s["n"]] - s["v"][i]) > .0051: f.append(f"{n.a['data-f']}: the chart shows {s['n']} {s['v'][i]} on {x}, the daily results give {at.get(x, {}).get(s['n'])}")
        if h["d"][-1] != x or x != list(at)[-1]: f.append(f"{n.a['data-f']}: the chart does not end on the last day")
    for t in nodes:
        if t.tag != "table": continue
        if "data-n" in t.a and not (folder / t.a["data-f"]).exists(): f.append(f"{t.a['data-f']}: the page shows a table of this file, but the file is gone"); continue
        if "data-n" in t.a: want, got = len(F.csv(t.a["data-f"])), len({c.a["data-r"] for c in t.walk() if "data-r" in c.a}); f += [] if want == got == int(t.a["data-n"]) else [f"{t.a['data-f']}: {want} rows in the file, {got} on the page"]
        if t.near("data-f") == "PROTOCOL.md":
            text = flat((HERE.parent / "PROTOCOL.md").read_text(encoding="utf-8")); f += [f"PROTOCOL.md does not contain {flat(c.text())[:50]!r}" for c in t.walk() if c.tag in ("td", "th") and flat(c.text()) not in text]; continue
        for c in t.walk():
            if c.tag == "td" and "data-x" in c.a: words += 1
            elif c.tag == "td" and re.search(r"\d", c.text()) and not any(k in q.a for q in c.walk() for k in MARKS) and not any(k in u.a for u in ups(c) for k in ("data-c",)): f.append(f"line {c.line}: a figure without a source: {flat(c.text())[:50]!r}")
    report("Every figure equals its file", f, f"{n_ok:,} figures and texts compared, {n_calc:,} of them worked out again from the raw rows; {points:,} points of the line charts; {words} cells hold explanations only")

    # 3. links and files
    f = []; ids = Counter(n.a["id"] for n in nodes if "id" in n.a); f += [f"the name {k} is used {v} times" for k, v in ids.items() if v > 1]; k = inner = 0
    for n in nodes:
        h = n.a.get("href")
        if n.tag != "a" or h is None: continue
        if h.startswith("#"): inner += 1; f += [] if unquote(h[1:]) in ids else [f"line {n.line}: {h} points to nothing"]
        else: k += 1; p = (page.parent / unquote(h)).resolve(); f += [] if p.is_file() else [f"missing file: {h}"]; f += [] if folder in p.parents else [f"link outside the results folder: {h}"]
    report("Every link leads somewhere", f, f"{k} links to files, {inner} inside the page")

    # 4. leftovers, privacy, size
    skip = {id(n) for s in nodes if s.tag in ("script", "style") for n in s.walk()}; texts = [(n, flat("".join(x for x in n.kids if isinstance(x, str)))) for n in nodes if id(n) not in skip]; whole = " ".join(t for _, t in texts); f = []
    for n, t in texts:
        if re.search(r"\b(TODO|TBD|FIXME|XXX+|lorem|ipsum)\b|\{\{|\}\}|\?\?\?|<insert|\[object|to be (written|filled|done|confirmed)", t, re.I) or t in ("None", "nan", "NaN", "null", "undefined", "inf", "-inf"): f.append(f"line {n.line}: {t[:80]!r}")
    if test: f += [] if any(n.a.get("class") == "wm" for n in nodes) and "TEST DATA" in whole else ["a test build without its TEST DATA stamp"]
    else:
        f += [f"the final page still says {w!r}" for w in ("TEST DATA", "invented", "Invented", "made-up market", "Test text") if w in whole]
        if not (folder / "verdict.json").exists(): f.append("the verdict has not been written")
    report("Nothing was left unfinished", f, "no blanks, no stray words" + (", stamped TEST DATA" if test else "")); every = whole + " ".join(str(v) for n in nodes for v in n.a.values()); f = [f"an e-mail address: {m}" for m in set(re.findall(r"[\w.+\-]+@[\w\-]+\.[\w.]+", every))] + (["a path with the owner's account name"] if "/Users/" in every else []) + ([f"the account name {Path.home().name!r}"] if Path.home().name.lower() in every.lower() else [])
    report("Nothing private is printed", f, "no e-mail address, no account name, no home folder"); mb = page.stat().st_size / 1048576; report("Size", [f"{mb:.1f} MB, the limit is 6"] if mb >= 6 else [], f"{mb:.2f} MB of at most 6")

    # 5. do the files agree with each other
    f = []; have = lambda n: (folder / n).exists(); reg = {r["id"] for r in F.csv("register.csv")} if have("register.csv") else set()
    if have("counts.json") and have("families.csv"):
        c, n = F.json("counts.json").get("families_registered"), len(F.csv("families.csv"))
        if c is not None and c != n: f.append(f"counts.json says {c} families, families.csv has {n}")
        c, n = F.json("counts.json").get("development_passes"), [(r.get("dev_stage") or r.get("stage") or "").strip().lower() in ("development_pass", "replicated") for r in F.csv("families.csv")]
        if c is not None and c != sum(n): f.append(f"counts.json says {c} ideas passed the search years, families.csv has {sum(n)}")
    if have("slate.csv") and have("families.csv"):
        ran = {r.get("family") for r in F.csv("families.csv")}; f += [f"slate.csv holds {r.get('family')}, which families.csv does not know" for r in F.csv("slate.csv") if r.get("family") and r["family"] not in ran and not test]
    if have("slate.csv"):
        for r in F.csv("slate.csv"):
            r = {re.sub(r"^validation_", "val_", re.sub(r"^development_", "dev_", re.sub(r"\W+", "_", k.strip().lower()))): v for k, v in r.items() if k}; fo = folder / "candidates" / (r.get("folder") or r.get("family") or "?")
            if reg: f += [f"trial {i} of {r.get('family')} is not in register.csv" for i in re.split(r"[;,\s]+", r.get("trial_ids") or "") if i and i not in reg]
            if not (fo / "days.csv").exists(): notes.append(f"{fo.name}: no days.csv, so its charts are missing"); continue
            D = F.csv(f"candidates/{fo.name}/days.csv")
            for p, s in (("dev", "development"), ("val", "validation"), ("final", "final")):
                v = [float(q["net"]) for q in D if q["split"] == s and q["eligible"] == "1" and (q["net"] or "").strip()]; el = sum(q["split"] == s and q["eligible"] == "1" for q in D); x = r.get(f"{p}_per_day")
                if x and el and abs(math.fsum(v) / el - float(x)) > 6e-4 * max(1, abs(float(x))): f.append(f"{fo.name} {s}: days.csv averages {math.fsum(v) / el:.4f} per eligible day, slate.csv says {x}")
            prot = [q["date"] for q in D if "2025-01-02" <= q["date"] <= "2026-12-10"]
            if prot: notes.append(f"{fo.name}: {len(prot)} days between {prot[0]} and {prot[-1]} are shown. Right only for a market whose final years were opened on purpose; never for SPY, QQQ, IWM or their stand-ins")
            if len({q["date"] for q in D}) != len(D): f.append(f"{fo.name}: a date appears twice in days.csv")
    if have("main_tests.json") and have("basket/days.csv"):
        D, b = F.csv("basket/days.csv"), F.json("main_tests.json").get("basket") or {}
        for s in ("development", "validation"):
            v = [(float(q["net"]), float(q["excess"])) for q in D if q["split"] == s]; m = b.get(s) or {}
            for i, k in enumerate(("net", "excess")):
                if v and m.get(k) is not None and abs(math.fsum(x[i] for x in v) / len(v) - float(m[k])) > 6e-4: f.append(f"basket {s}: days.csv averages {math.fsum(x[i] for x in v) / len(v):.4f} ({k}), main_tests.json says {m[k]}")
        if len({q["date"] for q in D}) != len(D): f.append("basket: a date appears twice in days.csv")
        prot = [q["date"] for q in D if "2025-01-02" <= q["date"] <= "2026-12-10"]; f += [f"basket: {len(prot)} days after 2024 are shown, which the plan does not allow"] if prot else []
    report("The files agree with each other", f, "counts, trial ids and daily sums fit together")

    # 6. figures in the verdict's own sentences
    if have("verdict.json"):
        v = F.json("verdict.json"); said = " ".join(str(x) for x in [v.get("headline"), *([v["sentences"]] if isinstance(v.get("sentences"), str) else v.get("sentences") or []), v.get("best_lead"), v.get("cheapest_next_test"), v.get("what_would_change_it")] if x); known = {w.replace(",", "").replace("\u2212", "-").strip("+%-") for w in re.findall(r"[+\u2212\-]?\d[\d,]*\.?\d*%?", " ".join(t for n, t in texts if not (n.near("data-f") == "verdict.json")))}
        lost = [w for w in dict.fromkeys(re.findall(r"\d[\d,]*\.?\d*", said)) if w.replace(",", "").rstrip(".") not in known]; notes += [f"the verdict's own words contain {', '.join(lost)}, which no table on the page shows: check by hand"] if lost else []
    for x in notes: print("note  ", x)
    k = sum(bad.values()); print(("\nThe page may go out." if not test else "\nThe test page is sound.") if not k else f"\n{k} fault(s). Do not send this page."); sys.exit(1 if k else 0)


def ups(n):
    while n.up is not None: n = n.up; yield n


if __name__ == "__main__": main()

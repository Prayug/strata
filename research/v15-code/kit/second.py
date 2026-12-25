"""Runs the SECOND implementations (written by somebody else from the words of a rule only) on the years the evaluator has opened, and compares them day by day with the first ones.
A verdict needs both. Their files are never changed: folders, years and window of the split are handed to them from here (see ADAPTERS).

  second.py freeze pairs.json [slate.json ...] [--late]    with the slate, before anything is opened: copies of the files and their fingerprints in W/frozen/second; names the rules of the slates that have no second implementation
  second.py run val|final [slate.json] [--again]   V15_OFFICER=1, after `evaluator.py open`; writes registry_<split>/second_<split>.json and nothing else
  second.py basket val|final [slate.json]          V15_OFFICER=1, after `opening.py primary` (val) or `joined` (final): the same statistics from the second implementations' records alone
  second.py table val|final                        prints the table again

`run dev` compares the full development years with the register (test of this program, writes W/second_dev.json)."""
import contextlib, hashlib, importlib.util, io, json, os, subprocess, sys, tempfile
from datetime import datetime, timezone
from pathlib import Path
import numpy as np

sys.dont_write_bytecode = True; HERE = Path(__file__).resolve().parent; W = Path(os.path.abspath(os.environ["V15_W"])); FROZEN = W / "frozen/second"
SHARE, FLOOR, CORR, SEEN = .10, .30, .98, .10          # the verdict, fixed before any year was opened: mean net within 10% or 0.3 bp a day of capital, daily correlation 0.98; a day "differs" beyond 0.1 bp
NOT_ASKED = "not on this slate"
SPLITS = {"dev": ("dev",), "val": ("dev", "val"), "final": ("dev", "val", "final")}; LIMIT = 1200      # seconds one implementation may take
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
now = lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
num = lambda d: np.asarray(d).astype("datetime64[D]").astype(np.int64) if np.asarray(d).dtype.kind in "MU" else np.asarray(d).astype(np.int64)
iso = lambda n: str(np.datetime64(int(n), "D"))
nan0 = lambda v: np.nan_to_num(np.asarray(v, float))
registry = lambda split: W / ("registry" if split == "dev" else f"registry_{split}")
result = lambda split: W / "second_dev.json" if split == "dev" else registry(split) / f"second_{split}.json"
manifest = lambda: json.loads((FROZEN / "manifest.json").read_text())


def load(f, name="second_implementation"):
    sp = importlib.util.spec_from_file_location(name, f); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m


# ------------------------------------------------------------------------------------------------ what each implementation needs from outside
class Split:
    """Folders, years and window of the split as the second implementations ask for them."""
    def __init__(s, split, lo, hi):
        s.split, s.years, s.lo, s.hi, s.a, s.b = split, SPLITS[split], lo, hi, int(num(lo)), int(num(hi)); s.root = os.path.abspath(os.environ.get("V15_ROOT", W / ("dev" if split == "dev" else "sealed/val"))); s.ext = str(W / "ext")
    def inside(s, d): return (d >= s.a) & (d <= s.b)
    def touching(s, trades, opened, closed): return sum(int(num(t[closed])) >= s.a and int(num(t[opened])) <= s.b for t in trades)


class Interest:
    """The words (PROTOCOL.md, addendum of 18:00): for every calendar night one night of the policy rate of the day before is taken off the money held; for the yen the difference of the two rates is paid at each 17:00 New York roll,
    three nights on Wednesdays; the yardstick is treated the same way. In bp of the money held. Not in the words: a year has 360 days here, as in the lead's program."""
    def __init__(s, c):
        import polars as pl
        t = pl.concat([pl.read_parquet(f"{c.ext}/part5/clean/{y}/policy_rates.parquet", columns=["country", "date", "rate"]) for y in c.years]).drop_nulls(); s.known = {}
        for land in ("US", "JP"):                                    # one value for every calendar day: the last rate known that day
            q = t.filter(pl.col("country") == land); d = num(q["date"].to_numpy()); v = np.full(d.max() - d.min() + 1000, np.nan); v[d - d.min()] = q["rate"].to_numpy(); s.known[land] = (d.min(), v[np.maximum.accumulate(np.where(np.isfinite(v), np.arange(v.size), 0))])
    def night(s, evening, land="US"): first_, v = s.known[land]; return v[np.asarray(evening, np.int64) - 1 - first_] / 360 * 100
    def nights(s, evening, morning): return np.array([s.night(np.arange(a, b)).sum() for a, b in zip(evening, morning)])
    def carried(s, d, before): return s.nights(np.r_[before, d[:-1]], d)      # from one row's day to the next one's


def known_clock_book(m, c, p):
    """Its own `bench` is SPY at full size all the time. The register's yardstick is the fund at the rule's own average size in each half of the day, free of cost: built here from its positions and its prices."""
    r = m.run(c.root, c.years, full=True); t = m.Tables(c.root, c.years); d = num(r["dates"]); k = c.inside(d); night, day = np.array(r["position"], float), np.array(r["position"], float); soq = {x["leave"] for x in r["trades"] if x["rule"] == "expiry"}
    day[[i for i, x in enumerate(d) if iso(x) in soq]] = -1.0; o = np.array([t.opening(i)[0] for i in range(d.size)]); before = np.r_[np.nan, t.c[:-1]]; f1, f2 = night[k].mean(), day[k].mean()
    bench = 1e4 * nan0(t.r * f1 if abs(f1 - f2) < 1e-12 else f1 * ((o + t.v) / before - 1) + f2 * (t.c / o - 1)); held = [x for x in r["trades"] if int(num(x["leave"])) >= c.a and int(num(x["enter"])) < c.b]
    pay = lambda e: 2 * (-np.array(r["position"], float) * e.carried(d, d[0] - 1),)
    return dict(dates=d, net=r["net"], bench=bench, interest=pay, traded=r["traded"], trades=len({(x["rule"], x["key"][:7]) for x in held}), says="benchmark built here from its positions and prices: SPY at the rule's own average size, night and day apart, no cost (its own column is SPY at full size)")


def month_end_duration(m, c, p):
    m.ext_dir = lambda root: c.ext; r = m.run(c.root, c.years)
    return dict(dates=r["dates"], net=r["net"], bench=r["bench"], traded=r["traded"], trades=c.touching(r["trades"], "entry", "exit"), says="its own benchmark; it books the cost of the purchase on the evening of the purchase, the first one on the next day")


def yen_fixing(m, c, p, near=4):
    """First form of the rule. Yardstick from the lead's words: mean gross return of the same hours on the 4 nearest earlier and 4 nearest later bank business days that are no settlement days and fall on the same weekday."""
    r = m.run(str(W), c.years); d, g, on = num(r["dates"]), np.asarray(r["gross"], float), np.asarray(r["traded"], bool); quiet = np.asarray(r["other"], bool) & np.isfinite(g); weekday = (d + 3) % 7; bench = np.zeros(d.size)
    for i in np.flatnonzero(on):
        same = np.flatnonzero(quiet & (weekday == weekday[i])); pick = np.concatenate([same[same < i][-near:], same[same > i][:near]]); bench[pick] += g[pick] / max(pick.size, 1)          # booked on the quiet days themselves: each serves several trades and must not count as independent
    pay = lambda e: 2 * (np.where(on, (e.night(d - 1) - e.night(d - 1, "JP")) * np.where((d - 1 + 3) % 7 == 2, 3, 1), 0.0),)      # 17:00 New York falls inside the trade, on the New York date before the Tokyo date
    return dict(dates=d, net=r["net"], bench=bench, interest=pay, traded=on, trades=c.touching(r["trades"], "date", "date"), says="benchmark built here from its prices and calendar: same weekday, 4 quiet days before and 4 after (its own column is the older yardstick)")


def weak_close(m, c, p):
    r = m.run(c.root, c.years, "thirds", (c.lo, c.hi)); d = num(r["dates"]); s = np.load(f"{c.root}/us_1m/cal.npz")["dates"].astype(np.int64); before = s[s < d[0]]
    pay = lambda e: 2 * (-r["held_into"].sum(1) / 3 * e.carried(d, before[-1] if before.size else d[0] - 1),)
    return dict(dates=d, net=r["net"], bench=r["bench"], interest=pay, traded=r["traded"], trades=len(r["trades"]), says="its own benchmark")


def release_night(m, c, p):
    """The words: a release on a day the stock market is closed is not traded. The file holds it over the weekend; here such releases are taken out of its calendar, and the file as it is stands beside it."""
    raw, cal = m.load, m.calendar; since = None if c.split == "dev" else c.lo
    def cut(root): D, o, cl, div, vd, vc, fixed = raw(root); k = D <= c.b; return D[k], o[k], cl[k], div[k], vd, vc, fixed      # no night after the window, not even as a control
    def sessions_only(D): e, last = cal(D); open_ = {int(x) for x in D}; return [x for x in e if int(x[0]) in open_], last
    def f(r):
        d = num(r["dates"]); at = np.searchsorted(d, [int(num(t["exit"])) for t in r["trades"]])
        def pay(e): v = np.zeros(d.size); v[at] = -e.nights([int(num(t["entry"])) for t in r["trades"]], [int(num(t["exit"])) for t in r["trades"]]); return v, v
        return dict(dates=d, net=r["net"], bench=r["bench"], interest=pay, traded=r["traded"], trades=len(r["trades"]))
    m.load = cut; full = f(m.run(c.root, c.years, since=since)); m.calendar = sessions_only
    return dict(**f(m.run(c.root, c.years, since=since)), also={"closed-day releases held": full}, says="its own benchmark, control nights of the window only; releases of days without a stock session taken out, as the words say")


def coin_pair(m, c, p):
    """The words leave open with which beta the pair's volatility of the last 30 days is measured. The file's own reading (today's beta) decides the verdict; its option with each day's own beta, the first one's reading, stands beside it."""
    m.EXT = c.ext; f = lambda **k: (lambda r: dict(dates=r["dates"], net=r["net"], bench=r["bench"], traded=np.abs(r["size"]) > 1e-9, trades=len(r["trades"])))(m.run(c.root, c.years, first=max(c.a, m.FIRST), last=c.b, **k))
    return dict(**f(), also={"beta of each day, as 1st": f(pair_vol="own_beta_end")}, says="its own benchmark; the account starts from cash on the first day of the window")


def coin_trend(m, c, p):
    m.EXT = c.ext; r = m.run(c.root, c.years, first=max(c.a, m.FIRST), last=c.b); return dict(dates=r["dates"], net=r["net"], bench=r["bench"], interest=lambda e: 2 * (-r["weight"] * e.night(num(r["dates"])),), traded=r["weight"] > 1e-9, trades=len(r["trades"]), says="its own benchmark; the account starts from cash on the first day of the window")


def coin_rotation(m, c, p):
    r = m.run(str(W), c.years); d = num(r["dates"])
    def pay(e):                                                       # the yardstick with the share of coins it really holds: its account walked again, half and half, set back on the first of a month
        days, _, fill, *_ = m.day_prices(str(W), c.years); px = fill[np.searchsorted(days, d)]; has = np.zeros(d.size); u, cash = np.zeros(2), 1.0; month = d.astype("datetime64[D]").astype("datetime64[M]")
        for i in range(d.size):
            if i == 0 or month[i] != month[i - 1]: a = r["coin_share"][:i].mean() if i else .5; u, cash, *_ = m.rebalance(u, cash, px[i], np.array([a / 2, a / 2]), m.COST_BP / 1e4)
            has[i] = u @ px[i] / (u @ px[i] + cash)
        return -r["coin_share"] * e.night(d), -has * e.night(d)
    return dict(dates=d, net=r["net"], bench=r["bench"], interest=pay, traded=np.ones(d.size, bool), trades=int(np.asarray(r["traded"])[c.inside(d)].sum()), says="its own benchmark; the account runs from 2016 as in the words")


def coin_strength(m, c, p):
    r = m.run(str(W / "dev"), c.years, judge=(iso(c.a), iso(c.b))); d = num(r["dates"])      # the yardstick holds the rule's average amount over the judged days, as in the words
    return dict(dates=d, net=r["net"], bench=r["bench"], traded=r["in_coins"], trades=int(np.asarray(r["traded"])[c.inside(d)].sum()), says="its own yardstick and its own interest; the account runs from 2016 as in the words; trades are the weekly settings of the list")


def band_gap(m, c, p):
    """On the fund the file takes the official close as the previous close, the first one the last minute's price; the words say only "previous close". The file's own reading decides the verdict; its option for the other stands beside it."""
    def f(**k): r = m.run(c.root, c.years, data="proxy" if c.split == "dev" else "us", group=p["group"], **k); d = num(r["dates"]); on = np.asarray(r["traded"], bool); return dict(dates=d, net=r["net"], bench=None, traded=on, trades=int(on[c.inside(d)].sum()))
    return dict(**f(), also={} if c.split == "dev" else {"minute close before, as 1st": f(prev_close="minute")}, says="the words name no benchmark: its net less the FIRST one's benchmark (the clock drift of the kit)")


ADAPTERS = {f.__name__: f for f in (known_clock_book, month_end_duration, yen_fixing, weak_close, release_night, coin_pair, coin_trend, coin_rotation, coin_strength, band_gap)}


# ------------------------------------------------------------------------------------------------ one implementation, alone in its own program
def fence(c, out):
    """Several of these files know a fixed folder to fall back on. From here on this program reads tables only from this split's folders, only of the years the split may see, and writes only into its hand-over folder."""
    import polars as pl
    def may(p):
        p = os.path.abspath(os.fsdecode(p)); q = p[len(c.ext) + 1:].split(os.sep) if p.startswith(c.ext + os.sep) else []
        return p.startswith(c.root + os.sep) or len(q) == 3 and q[1] == "clean" or len(q) > 3 and q[1] == "clean" and q[2] in c.years
    def watched(f):
        def g(src, *a, **k):
            if not may(src): raise PermissionError(f"a table outside this split: {src}")
            return f(src, *a, **k)
        return g
    def hook(event, a):
        if event != "open" or not isinstance(a[0], (str, bytes)): return
        p = os.path.abspath(os.fsdecode(a[0]))
        if (a[2] or 0) & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND):
            if not p.startswith(out + os.sep) and p != os.devnull: raise PermissionError(f"writing is not allowed: {p}")
        elif p.endswith((".npy", ".npz", ".parquet", ".json", ".jsonl", ".csv")) and not may(p) and not p.startswith((sys.prefix, sys.base_prefix)): raise PermissionError(f"a file outside this split: {p}")
    strict = pl.concat
    def concat(items, **k):                                          # tables of different years may differ in a column's type (an empty column, whole numbers)
        items = list(items)
        try: return strict(items, **k)
        except (pl.exceptions.SchemaError, pl.exceptions.ShapeError):
            if k: raise
            print("NOTE: the tables of the years differ in a column's type; joined as the kit does"); return strict(items, how="diagonal_relaxed")
    pl.read_parquet, pl.scan_parquet, pl.concat = watched(pl.read_parquet), watched(pl.scan_parquet), concat; sys.addaudithook(hook)


def one(split, name, out, lo, hi):
    officer(split); p = manifest()["pairs"][name]; c = Split(split, lo, hi); f = FROZEN / name / p["file"]; os.environ.update(V15_SPLIT=split, V15_ROOT=c.root, V15_EXT_CLEAN=f"{c.ext}/part1/clean")
    fence(c, out); sys.path.insert(0, str(f.parent)); r = ADAPTERS[p["call"]](load(f), c, p); arrays, facts = {}, {"says": r["says"], "also": []}
    for tag, x in [("", r), *[(f"also{i}_", v) for i, v in enumerate(r.get("also", {}).values())]]:
        d = num(x["dates"]); k = c.inside(d); facts[tag + "trades"] = int(x["trades"])
        if p.get("interest"):
            mine, yard = x["interest"](Interest(c)); x["net"] = np.asarray(x["net"], float) + mine; facts[tag + "interest"] = float(np.mean(mine[k]))
            if x["bench"] is not None: x["bench"] = np.asarray(x["bench"], float) + yard
        if d.size and (np.diff(d) <= 0).any(): raise ValueError("its days do not increase")
        if not k.any(): raise ValueError(f"no day inside {lo}..{hi}")
        for key in ("net", "bench", "traded"):
            if x[key] is not None:
                if len(x[key]) != d.size: raise ValueError(f"{key} and dates differ in length")
                arrays[tag + key] = np.asarray(x[key])[k]
        arrays[tag + "dates"] = d[k]
    facts["also"] = list(r.get("also", {})); np.savez(os.path.join(out, "days.npz"), **arrays); Path(out, "facts.json").write_text(json.dumps(facts))


# ------------------------------------------------------------------------------------------------ the comparison
def on(days, d, v): out = np.zeros(days.size); out[np.searchsorted(days, d)] = nan0(v); return out


def compare(K, block, a, b):
    """a: record of the first, b: days of the second. Both on the days of either; a day one of them does not have, or could not price, counts 0 as in the evaluator."""
    u = np.union1d(a["dates"], b["dates"]); n1, e1, n2 = on(u, a["dates"], a["net"]), on(u, a["dates"], a["exc"]), on(u, b["dates"], b["net"]); own = b.get("bench") is not None; lost = ~np.isfinite(b["net"])
    e2 = n2 - (on(u, b["dates"], np.where(lost, 0, nan0(b["bench"]))) if own else n1 - e1); gap = np.abs(n1 - n2); worst = np.argsort(-gap, kind="stable")[:5]; gone = on(u, b["dates"], lost) > 0
    corr = float(np.corrcoef(n1, n2)[0, 1]) if n1.std() > 0 and n2.std() > 0 else None; p1, p2, x2 = K.boot_mean(n1, block), K.boot_mean(n2, block), K.boot_mean(e2, block); m = lambda v: float(v.mean())
    why = [w for w, bad in (("sign of net", np.sign(m(n1)) != np.sign(m(n2))), ("sign of excess", np.sign(m(e1)) != np.sign(m(e2))), (f"mean net apart by {abs(m(n1) - m(n2)):.3f} bp", abs(m(n1) - m(n2)) > max(SHARE * abs(m(n1)), FLOOR)), (f"daily correlation {'none' if corr is None else format(corr, '.4f')}", corr is None or corr < CORR)) if bad]
    return {"verdict": "differs: look" if why else "agree", "why": why, "window": [iso(u[0]), iso(u[-1])], "days": [int(a["dates"].size), int(b["dates"].size)], "days_compared": int(u.size), "days_only": [int(np.setdiff1d(a["dates"], b["dates"]).size), int(np.setdiff1d(b["dates"], a["dates"]).size)],
            "held_days": [int(a["traded"].sum()), int(np.asarray(b["traded"], bool).sum())], "held_only": [int((on(u, a["dates"], a["traded"]) > on(u, b["dates"], b["traded"])).sum()), int((on(u, b["dates"], b["traded"]) > on(u, a["dates"], a["traded"])).sum())], "missing_days": [int((~np.isfinite(a["net"]) & a["traded"]).sum()) if a["kind"] == "intraday" else int((~np.isfinite(a["net"])).sum()), int(lost.sum())],
            "net": [m(n1), m(n2)], "excess": [m(e1), m(e2)], "largest_difference": [iso(u[worst[0]]), float(gap[worst[0]])], "days_differing": int((gap > SEEN).sum()), "correlation": corr, "correlation_of_excess": float(np.corrcoef(e1, e2)[0, 1]) if e1.std() > 0 and e2.std() > 0 else None,
            "five_days": [[iso(u[i]), round(float(n1[i]), 4), round(float(n2[i]), 4)] for i in worst if gap[i] > 1e-6], "p_net": [p1["p"], p2["p"]], "p_excess": [K.boot_mean(e1, block)["p"], x2["p"]], "ci_net": p2["ci"], "ci_excess": x2["ci"], "block": block,
            "per_held_day": [float(n1.sum() / max(1, a["traded"].sum())), float(n2.sum() / max(1, np.asarray(b["traded"], bool).sum()))]}, {"dates": u.tolist(), "net": [None if z else float(v) for v, z in zip(n2, gone)], "excess": [float(v) for v in e2], "traded": [int(v) for v in on(u, b["dates"], b["traded"])]}      # on the days of both, so that a mean per day has one meaning


def rows(split): f = registry(split) / "trials.jsonl"; return [json.loads(x) for x in f.read_text().splitlines() if x.strip()] if f.exists() else []


def first(split, p, all_rows):
    """The record of the first implementation, as the evaluator stored it. None: this rule was not opened on this split."""
    r = [x for x in all_rows if x["family"] == p["family"] and x["spec_hash"] == p["spec_hash"] and (split != "dev" or x["id"] == p["dev"])]
    if not r: return None
    r = r[-1]; f = registry(split) / "vec" / f"{r['id']}.npz"
    if r["status"] != "ok" or not f.exists(): return {"id": r["id"], "status": r["status"] if r["status"] != "ok" else "its daily record is missing", "error": r["metrics"].get("error")}
    z = np.load(f); return {"id": r["id"], "status": "ok", "kind": "intraday" if "sessions" in r["metrics"] else "series", "dates": z["dates"].astype(np.int64), "net": z["net"], "exc": z["excess"], "traded": z["traded"].astype(bool), "metrics": r["metrics"]}


def listed(split, p, r, lo, hi):
    """Trades of the first one inside the window, counted its own way (legs, days or round trips): the second one may count differently."""
    if r["metrics"].get("trades") is not None: return r["metrics"]["trades"]
    f = registry(split) / f"trades_{p['family']}_{p['spec_hash']}.json"; return sum(str(t.get("close"))[:10] >= lo and str(t.get("open"))[:10] <= hi for t in json.loads(f.read_text())) if f.exists() else r["metrics"].get("bets")


def changed(name, p):
    d = FROZEN / name; here = {f.name for f in d.glob("*.py")}; return sorted([f for f, z in p["files"].items() if f not in here or sha(d / f) != z] + [f + " (new)" for f in here - set(p["files"])])


# ------------------------------------------------------------------------------------------------ commands
def rules(slate): import v15kit as K; return [(r["family"], K.spec_hash(r["spec"])) for r in json.loads(Path(slate).read_text())["rules"]]


def freeze(pairs, slates=(), late=False):
    if FROZEN.exists(): sys.exit(f"the second implementations are already frozen in {FROZEN}: nothing is overwritten")
    opened = [s for s in ("val", "final") if rows(s)]
    if opened and not late: sys.exit(f"{opened} already opened: the second implementations had to be frozen before. --late freezes them all the same and says so in every table")
    P = json.loads(Path(pairs).read_text())["pairs"]; reg = [json.loads(x) for x in (W / "registry/prereg.jsonl").read_text().splitlines()]; out = {}; names = [p["name"] for p in P]
    if len(set(names)) != len(names): sys.exit("two pairs with one name")
    for p in P:
        q = next((x for x in reg if x["family"] == p["family"] and p["spec_hash"] in x["hashes"]), None); f = Path(p["second"])
        if q is None: sys.exit(f"{p['name']}: {p['spec_hash']} is not registered in family {p['family']}")
        if not f.is_file() or p["call"] not in ADAPTERS: sys.exit(f"{p['name']}: no file {f} or no adapter {p['call']}")
        out[p["name"]] = {**p, "file": f.name, "block": q["block"], "files": {g.name: g.read_bytes() for g in sorted(f.parent.glob("*.py"))}}
        if p.get("tested") and sha(f) != p["tested"]: print(f"NOTE: {f} is not the file of the rehearsal")
    tmp = FROZEN.with_name("second.part"); tmp.mkdir(parents=True)
    for n, p in out.items():
        (tmp / n).mkdir()
        for g, b in p["files"].items(): (tmp / n / g).write_bytes(b); p["files"][g] = hashlib.sha256(b).hexdigest()
    (tmp / "manifest.json").write_text(json.dumps({"frozen": now(), "frozen_after_opening_of": opened, "program": sha(__file__), "kit": sha(HERE / "v15kit.py"), "opening": sha(HERE / "opening.py"), "pairs_file": sha(pairs), "verdict": {"share": SHARE, "floor_bp": FLOOR, "correlation": CORR}, "pairs": out}, indent=1)); os.rename(tmp, FROZEN)
    print("frozen", len(out), "second implementations in", FROZEN, sha(FROZEN / "manifest.json")[:16]); [print(f"  {n:28s} {p['files'][p['file']][:16]}  {p['file']}  block {p['block']}") for n, p in out.items()]; have = {(p["family"], p["spec_hash"]) for p in P}
    for s in slates: kit("dev"); q = rules(s); print(f"{s}: {len(q)} rules, without a second implementation:", ", ".join("/".join(x) for x in q if x not in have) or "none")


def kit(split):
    os.environ.update(V15_SPLIT=split, V15_REG=str(registry(split))); sys.path.insert(0, str(HERE)); import v15kit as K; return K


def officer(split):
    if split not in SPLITS: sys.exit("val or final")
    if split != "dev" and os.environ.get("V15_OFFICER") != "1": sys.exit("only the evaluator's officer opens this split: V15_OFFICER=1")
    if not (FROZEN / "manifest.json").exists(): sys.exit(f"nothing is frozen in {FROZEN}")


def slate_of(split, given=None):
    """The slate whose fingerprint the evaluator wrote beside the records of this split."""
    marks = {r["note"].split()[1] for r in rows(split) if str(r.get("note")).startswith("slate ")}; places = [Path(given)] if given else [f for d in (W, W / "manager", W / "work", W.parent, HERE, HERE.parent) for f in sorted(d.glob("*.json")) if f.stat().st_size < 5e6]
    for f in places:
        if f.exists() and sha(f)[:12] in marks: return f
    return None


def save(split, d):
    """Readable on top, the daily records on one line each at the end."""
    head = json.dumps({k: v for k, v in d.items() if k != "records"}, indent=1); result(split).write_text(head[:-2] + ',\n "records": {' + ",".join(f"\n  {json.dumps(n)}: {json.dumps(r)}" for n, r in d["records"].items()) + "\n }\n}\n")


def stamp(folder): return {str(f.relative_to(folder)): (f.stat().st_size, f.stat().st_mtime_ns) for f in folder.rglob("*") if f.is_file()}


def run(split, slate=None, again=False):
    officer(split); M = manifest(); K = kit(split); R = rows(split); f = result(split); me = [sys.executable, "-I", "-c", f"import sys, runpy; sys.path.insert(0, {str(HERE)!r}); sys.argv = sys.argv[1:]; runpy.run_path(sys.argv[0], run_name='__main__')", str(Path(__file__).resolve())]
    if not R: sys.exit(f"nothing is stored in {registry(split)}: the slate of this split has not been opened yet")
    s = slate_of(split, slate) if split != "dev" else None; asked = None
    if slate and s is None: sys.exit(f"{slate} is not the slate whose fingerprint stands beside the opened records")
    if split != "dev" and s is None: print("NOTE: the slate file was not found (give its path): rules that were refused cannot be told from rules that were never on it")
    if s: asked = rules(s); there = {(x["family"], x["spec_hash"]) for x in R}; second = {(p["family"], p["spec_hash"]) for p in M["pairs"].values()}
    d = json.loads(f.read_text()) if f.exists() else {}; old = d.get("earlier", []) + ([{k: v for k, v in d.items() if k not in ("records", "earlier")}] if again and d else []); d = {} if again else d; keep = {n: p for n, p in d.get("pairs", {}).items() if p["status"] == "ok"}; before = stamp(registry(split)) if split != "dev" else {}
    d = {"split": split, "written": now(), "window": list(K.window()), "program": sha(__file__), "program_as_frozen": sha(__file__) == M["program"], "kit_as_frozen": sha(K.__file__) == M["kit"], "manifest": sha(FROZEN / "manifest.json"), "frozen": M["frozen"], "frozen_after_opening_of": M["frozen_after_opening_of"], "rule": "agree = same sign of net and of excess, mean net within 10% or 0.3 bp a day (the larger), daily correlation 0.98 or more; else differs: look",
         "slate": None if s is None else {"file": str(s), "sha": sha(s)[:12], "rules": len(asked), "without_a_record": ["/".join(x) for x in asked if x not in there], "without_a_second_implementation": ["/".join(x) for x in asked if x not in second]}, "pairs": dict(d.get("pairs", {})), "attempts": d.get("attempts", []), "earlier": old, "records": d.get("records", {})}
    for n, p in M["pairs"].items():
        if n in keep: print(f"{n}: already compared, kept"); continue
        a = first(split, p, R); r = {"status": "ok", "family": p["family"], "spec_hash": p["spec_hash"], "file": p["file"], "file_sha": p["files"][p["file"]]}; bad = changed(n, p); d["pairs"][n] = r; d["records"].pop(n, None)
        if a is None: r["status"] = NOT_ASKED if asked and (p["family"], p["spec_hash"]) not in asked else "NOT RUN: the first implementation has no record on this split" + (" though it is on the slate (refused by the evaluator?)" if asked else "")
        elif bad: r["status"] = f"REFUSED: changed after the freeze: {bad}"
        else:
            r["first"] = a["id"]; lo, hi = K.window()
            if a["status"] == "ok" and (a["kind"] == "intraday" or split == "dev"): lo, hi = iso(a["dates"][0]), iso(a["dates"][-1])      # an intraday rule is counted on the pack's own days
            with tempfile.TemporaryDirectory() as t:
                t = os.path.realpath(t)
                try:
                    q = subprocess.run([*me, "one", split, n, t, lo, hi], env=dict(os.environ), capture_output=True, text=True, timeout=LIMIT, cwd=t); r["printed"] = q.stdout[-600:]
                    if q.returncode: raise RuntimeError((q.stderr.strip().splitlines() or [f"exit {q.returncode}"])[-1][:300])
                    z = dict(np.load(Path(t, "days.npz"))); facts = json.loads(Path(t, "facts.json").read_text()); r["benchmark"] = facts["says"] + ("; interest of every night added here to both, from the words of the addendum of 18:00" if p.get("interest") else ""); r["interest_bp_a_day"] = facts.get("interest")
                    if a["status"] != "ok":                                                    # its own figures are kept, there is nothing to compare them with
                        x = K.boot_mean(z["net"], p["block"]); r.update(status=f"no comparison: the first implementation: {a['status']}", verdict="differs: look", why=["the first one has no result"], error=a["error"], net=[None, x["mean"]], p_net=[None, x["p"]])
                    else:
                        if split == "dev":                                                      # the register's years may begin earlier; its 24-hour pack leaves out days with an outage
                            g = a["dates"] >= z["dates"][0]; a = {**a, **{k: a[k][g] for k in ("dates", "net", "exc", "traded")}}
                            if a["kind"] == "intraday": g = np.isin(z["dates"], a["dates"]); z = {k: v[g] for k, v in z.items()}
                        c, d["records"][n] = compare(K, p["block"], a, z); r.update(c); r["trades"] = [listed(split, p, a, lo, hi), facts["trades"]]
                        for i, label in enumerate(facts["also"]): v = {k[len(f"also{i}_"):]: w for k, w in z.items() if k.startswith(f"also{i}_")}; c, _ = compare(K, p["block"], a, v); c["trades"] = [r["trades"][0], facts[f"also{i}_trades"]]; r.setdefault("also", {})[label] = {k: c[k] for k in ("verdict", "why", "held_days", "held_only", "trades", "net", "excess", "largest_difference", "days_differing", "correlation", "five_days", "p_net", "p_excess")}
                except subprocess.TimeoutExpired: r["status"] = f"FAILED: more than {LIMIT} seconds"
                except Exception as e: r["status"] = f"FAILED: {type(e).__name__}: {e}"[:400]
        d["attempts"].append([now(), n, r["status"]]); save(split, d)
        if r["status"] != NOT_ASKED: print(f"{n}: {r['status']}" + (f" | {r['verdict']}" if r.get("verdict") else ""), flush=True)
    if split != "dev":
        after = stamp(registry(split)); d["other_files_changed_meanwhile"] = sorted(k for k in {*before, *after} if before.get(k) != after.get(k) and k != result(split).name); save(split, d)
        if d["other_files_changed_meanwhile"]: print("NOTE: other files of the register changed while this ran:", d["other_files_changed_meanwhile"][:5])
    table(split)


def official(split, slate, rec):
    """opening.py itself, fed with the second implementations' records and writing into a folder that is thrown away: the same statistics by construction."""
    O = load(HERE / "opening.py", "opening"); O.records = lambda s: rec[s]
    with tempfile.TemporaryDirectory() as t:
        O.W = Path(t); (O.W / f"registry_{split}").mkdir()
        with contextlib.redirect_stdout(io.StringIO()): O.primary(str(slate), split) if split == "val" else O.joined(str(slate))
        return json.loads((O.W / f"registry_{split}" / ("primary.json" if split == "val" else "joined.json")).read_text())


def own_records(split):
    d = json.loads(result(split).read_text()); return {d["pairs"][n]["spec_hash"]: {"status": "ok", "family": d["pairs"][n]["family"], "dates": np.array(r["dates"], np.int64).astype("datetime64[D]"), "net": np.array(r["net"], float), "exc": np.array(r["excess"], float), "traded": np.array(r["traded"], bool)} for n, r in d["records"].items() if d["pairs"][n]["status"] == "ok"}


def basket(split, slate=None):
    """val: the two primary tests (basket and gap split). final: all unseen years of the rules opened on both blocks. Every figure from the second implementations alone; the first ones' figures stand beside them."""
    officer(split); kit(split)
    if split == "dev" or not result(split).exists(): sys.exit(f"first: second.py run {split}")
    s = slate_of(split, slate); d = json.loads(result(split).read_text())
    if s is None: sys.exit("the slate was not found: give its path (its fingerprint must stand beside the opened records)")
    rec = {k: own_records(k) for k in (("val",) if split == "val" else ("val", "final")) if result(k).exists()}
    if split == "final" and "val" not in rec: sys.exit("the joined years need second_val.json: run val first")
    out = official(split, s, rec); f = registry(split) / ("primary.json" if split == "val" else "joined.json"); d["primary" if split == "val" else "joined"] = {"written": now(), "slate": sha(s)[:12], "opening_as_frozen": sha(HERE / "opening.py") == manifest()["opening"], "second": out, "first": json.loads(f.read_text()) if f.exists() else None}; save(split, d); basket_table(d)


def basket_table(d):
    v = lambda x, k=3: "-" if x is None else f"{x:.{k}f}"
    if d.get("primary"):
        a, b = d["primary"]["first"] or {}, d["primary"]["second"]; print("\nTHE TWO PRIMARY TESTS, FIRST | SECOND implementations alone" + ("" if a else "  (opening.py primary has not been run yet)"))
        for x, who in ((a.get("basket"), "first "), (b.get("basket"), "second")):
            if x: print(f"  basket    {who} net {v(x['net']['mean'])} bp a day (p {v(x['net']['p'], 4)}), excess {v(x['excess']['mean'])} (p {v(x['excess']['p'], 4)}), {x['days']} days, joint p {v(x['p'], 4)}, Holm {v(x['p_holm'], 4)}, passes {x['passes']}, members without a record {x['missing_members'] or 'none'}")
        if (b.get("basket") or {}).get("missing_members"): print("  NOT A CHECK: the second basket lacks members, so the two baskets are not the same thing")
        for x, who in ((a.get("gap_split"), "first "), (b.get("gap_split"), "second")):
            if x: print(f"  gap split {who} " + (f"with the gap {v(x['with_gap'])} bp a trade ({x['trades_with']}), all others {v(x['rest'])} ({x['trades_rest']}), difference {v(x['difference'])}, p {v(x['p'], 4)}, Holm {v(x['p_holm'], 4)}, passes {x['passes']}" if "with_gap" in x else f"no result: {x['why']}"))
    if d.get("joined"):
        a, b = d["joined"]["first"] or {}, d["joined"]["second"]; print("\nALL UNSEEN YEARS OF THE RULES OPENED TWICE, first | second")
        for k in sorted({*a, *b}): x, y = a.get(k), b.get(k); print(f"  {k[:46]:47s}" + " | ".join("no record" if z is None else f"net {v(z['net']['mean'])} excess {v(z['excess']['mean'])} joint p {v(z['p'], 4)} after BH {v(z['p_bh'], 4)} confirmed {z['confirmed']}" for z in (x, y)))


def table(split):
    d = json.loads(result(split).read_text()); v = lambda x, k=3: "-" if x is None else f"{x:.{k}f}"; print(f"\nFIRST | SECOND, {split} {d['window'][0]} to {d['window'][1]}; bp of capital a day" + ("" if d["program_as_frozen"] else "  (second.py was changed after the freeze)") + (f"  (FROZEN ONLY AFTER {d['frozen_after_opening_of']} WAS OPENED)" if d["frozen_after_opening_of"] and split != "dev" else ""))
    print(f"{'rule':28s}{'days':>11s}{'days held':>11s}{'trades':>11s}{'net':>17s}{'excess':>17s}{'largest gap':>21s}{'>0.1':>6s}{'corr':>8s}{'2nd:p net':>10s}{'p exc':>8s}  verdict"); pair = lambda x, k=3: f"{v(x[0], k)}|{v(x[1], k)}"
    for n, r in d["pairs"].items():
        if r["status"] == NOT_ASKED: continue
        if "correlation" not in r: print(f"{n:28s}  {r['status']}" + (f" ({r['error']})" if r.get("error") else "")); continue
        line = lambda q, name: print(f"{name:28s}{r['days'][0]:>5d}|{r['days'][1]:<5d}{q['held_days'][0]:>5d}|{q['held_days'][1]:<5d}{'-' if q['trades'][0] is None else q['trades'][0]:>5}|{q['trades'][1]:<5d}{pair(q['net']):>17s}{pair(q['excess']):>17s}{v(q['largest_difference'][1], 2):>10s} {q['largest_difference'][0]}{q['days_differing']:>6d}{v(q['correlation'], 4):>8s}{v(q['p_net'][1], 4):>10s}{v(q['p_excess'][1], 4):>8s}  {q['verdict']}" + (f" ({'; '.join(q['why'])})" if q["why"] else ""))
        line(r, n); [line(q, "  " + k[:27]) for k, q in r.get("also", {}).items()]
        if r["verdict"] != "agree": print("   worst days (first, second): " + "; ".join(f"{x[0]} {x[1]:.2f} {x[2]:.2f}" for x in r["five_days"]))
    idle = [n for n, r in d["pairs"].items() if r["status"] == NOT_ASKED]; q = d.get("slate") or {}; names = lambda f: ", ".join(n for n, r in d["pairs"].items() if n not in idle and f(r)) or "none"
    print("\nAGREE:", names(lambda r: r.get("verdict") == "agree"), "| DIFFER:", names(lambda r: r["status"] == "ok" and r["verdict"] != "agree"), "| NO COMPARISON:", names(lambda r: r["status"] != "ok"))
    if idle: print("not on this slate, not run:", ", ".join(idle))
    if q.get("without_a_record"): print("ON THE SLATE WITHOUT A RECORD OF THE FIRST ONE:", ", ".join(q["without_a_record"]))
    if q.get("without_a_second_implementation"): print("ON THE SLATE WITHOUT A SECOND IMPLEMENTATION (no verdict possible):", ", ".join(q["without_a_second_implementation"]))
    print("trades are counted by each program its own way (legs, orders or round trips); days held are comparable"); basket_table(d); print(f"\nfile: {result(split)}")


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("--")]; flag = set(sys.argv[1:]) - set(a); c = a[0] if a else "help"
    if c == "freeze": freeze(a[1], a[2:], "--late" in flag)
    elif c == "one": one(*a[1:6])
    elif c == "run": run(a[1], a[2] if len(a) > 2 else None, "--again" in flag)
    elif c == "basket": basket(a[1], a[2] if len(a) > 2 else None)
    elif c == "table": table(a[1])
    else: sys.exit(__doc__)

"""What the scoring tools share when they run a reference program: one way to run it, one way to read what it prints,
one test of whether it kept to the period it was given, and the rule by which two calculators' figures are "the same".

Imported by numbers_reconcile.py and numbers_inbox.py. Never given to an agent (the runner they use is refrun.py).

The rule of "the same figures" is the registered one (reference_instructions.md, "Reconciling"): the same number of
sessions meeting the conditions, and every figure of the program that reports fewer figures found among the other's to
within the rounding they print with. As applied here:

- `sessions_meeting_conditions` must be present in both objects, a number in both, and equal;
- each program must report at least two figures;
- a figure printed as a whole number (a JSON integer: a count) is matched only by the same number;
- two figures printed with decimals are the same when they differ by no more than half a unit of the last decimal of
  the one printed with fewer decimals (so 54.32 and 54.3189 are the same, 54.32 and 54.33 are not), or by one part in
  a thousand million (two programs that did not round at all).

Two programs count as "the same" only when they are so over the whole history AND over the test period (`PERIOD`):
`agree` is the test for the first run, `agree_over_period` for the second: the same number of sessions meeting the
conditions and, when that number is not zero,
- each program prints at least one figure over the test period (over a short period a program may have fewer than two
  to print, so the floor is one there, not two; a program that prints none has not shown anything),
- neither program prints, over the test period, something that is not a number (null, NaN, a text) at a place where
  the same program printed a number over the whole history (`lost`: its calculation broke over a period),
- and the figures of the one that prints fewer are among the other's.
A pair that fails any of these is not "the same": it goes to a reconciler.

A run that does not end within the time allowed is not a failure of the program: `run` tries once more and then
raises `OutOfTime`, and the tool that called it stops (the machine was busy, or the program is too slow to be used: a
person decides which). Any other failure is also tried once more before the program is taken not to run.
"""
import datetime
import json
import os
import re
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

RUNNER = str(Path(__file__).resolve().with_name("refrun.py"))
PERIOD = ("2020-01-02", "2021-12-31")  # the period every candidate reference is tried with
_DATE = re.compile(r"(?<!\d)(\d{4}-\d{2}-\d{2})(?!\d)")


def interpreter(argv: list[str]) -> str:
    """The interpreter the reference programs are run with: --python PATH, else this one. Not resolved: a virtual
    environment's interpreter is a link, and resolving it would leave the environment."""
    return os.path.abspath(next((argv[i + 1] for i, x in enumerate(argv) if x == "--python" and i + 1 < len(argv)), sys.executable))


# The libraries for work on figures that the interpreter given to the calculators has (the prompts name the first
# three; a program could have used the others too, since they were there to import). The registered instructions also
# name pandas; it is not installed in that interpreter (a calculator who tried it saw its program fail and had to use
# one of these), so it is not asked for here: asking for it would refuse the very interpreter the programs were written
# and tried with. This is a test against a slip (another interpreter given by mistake), not a proof that the
# interpreter is the same one: the order of the steps gives the calculators' own interpreter by its full path.
LIBRARIES = ("polars", "numpy", "duckdb", "pyarrow", "scipy", "sklearn")


def interpreter_problem(argv: list[str]) -> str | None:
    """None when --python PATH was given and that interpreter can import `LIBRARIES`. Otherwise one sentence saying
    what is wrong: a program that needs a missing library would be taken to have failed, and a turn's only second
    round, or a reference, would be spent on a slip of the person running the tool."""
    if "--python" not in argv or argv.index("--python") + 1 >= len(argv):
        return "give --python PATH: the interpreter the calculators were given (it must have " + ", ".join(LIBRARIES) + ")"
    py = interpreter(argv)
    if not os.path.isfile(py):
        return f"--python {py}: no such file"
    try:
        r = subprocess.run([py, "-I", "-c", "import " + ", ".join(LIBRARIES)], capture_output=True, text=True, timeout=180)
    except Exception:  # noqa: BLE001
        return f"--python {py}: it could not be started"
    if r.returncode != 0:
        return f"--python {py}: it cannot import " + ", ".join(LIBRARIES) + " (the calculators' programs would fail for that reason alone)"
    return None


_KEYS = ("what", "period", "sessions_in_period", "sessions_meeting_conditions", "figures")


def last_object(text: str) -> dict | None:
    """The JSON object a program printed. The whole output when it is one object (also one laid out over many lines).
    Otherwise the objects that begin at the start of a line are read from the first on, each one skipping what lies
    inside it (so an object inside a list of the printed one is never taken for it), and the last of them that has one
    of the registered fields is returned (the last of them at all when none has). Numbers with decimals are kept as
    printed (Decimal), whole numbers as int."""
    text = (text or "").strip()
    if not text:
        return None
    try:
        v = json.loads(text, parse_float=Decimal)
        return v if isinstance(v, dict) else None
    except RecursionError:  # nested too deep to be read: no object
        return None
    except ValueError:
        pass
    dec = json.JSONDecoder(parse_float=Decimal)
    found, upto = [], 0
    for m in re.finditer(r"^[ \t]*\{", text, re.M):
        j = text.index("{", m.start())
        if j < upto:
            continue  # inside an object already read
        try:
            v, end = dec.raw_decode(text, j)
        except (ValueError, RecursionError):
            continue
        if isinstance(v, dict):
            found.append(v)
            upto = end
    shaped = [v for v in found if any(k in v for k in _KEYS)]
    return (shaped or found or [None])[-1]


class OutOfTime(Exception):
    """A program did not end within the time allowed, twice. Its text is the program's file name and the bounds only."""


def run(py: str, program: Path, start: str | None = None, end: str | None = None, timeout: int = 600) -> tuple[dict | None, str | None]:
    """Run a program through refrun.py from its own folder. Returns (the object it printed or None, the runner's
    sentence when it refused the program or None). None, None: it did not run (it ended with an error, or printed no
    object), also when tried a second time. A run that does not end within `timeout` seconds is tried once more and
    then raises OutOfTime: that is not known to be the program's failure, so the caller stops instead of counting it."""
    program = Path(program).resolve()
    args = (["--start", start] if start else []) + (["--end", end] if end else [])
    late = 0
    for _ in range(2):
        try:
            r = subprocess.run([py, "-I", RUNNER, str(program), *args], capture_output=True, text=True, timeout=timeout, cwd=str(program.parent))
        except subprocess.TimeoutExpired:
            late += 1
            continue
        except Exception:  # noqa: BLE001  (the interpreter could not be started)
            continue
        if r.returncode == 3 and "refused:" in r.stderr:
            return None, r.stderr.strip().splitlines()[-1][:300]
        if r.returncode != 0:
            continue
        obj = last_object(r.stdout)
        if obj is not None:
            return obj, None
    if late == 2:
        raise OutOfTime(f"{program.name}{' --start ' + start if start else ''}{' --end ' + end if end else ''}: not ended after {timeout} seconds, twice")
    return None, None


def dates(o) -> list[str]:
    """Every calendar date (YYYY-MM-DD) written anywhere in a value."""
    return _DATE.findall(json.dumps(o, default=str))


def weekdays(start: str, end: str) -> int:
    a, b = datetime.date.fromisoformat(start), datetime.date.fromisoformat(end)
    return sum(1 for n in range((b - a).days + 1) if (a + datetime.timedelta(days=n)).weekday() < 5)


def honours(obj: dict, start: str | None, end: str | None, whole: dict | None = None) -> str:
    """Did a run that was given a period keep to it? "ignores": the period it prints goes outside the bounds, or it
    reports as many sessions as its run over the whole history although the period cannot hold that many (whether or
    not the dates it prints lie inside the bounds: a program can repeat the bounds it was given and still study
    everything). "honours": neither, and the period it prints lies inside the bounds. "unknown": neither, and it
    prints no dates."""
    if not isinstance(obj, dict):
        return "unknown"
    ds = dates(obj.get("period"))
    if ds and ((start and min(ds) < start) or (end and max(ds) > end)):
        return "ignores"
    n, w = obj.get("sessions_in_period"), (whole or {}).get("sessions_in_period")
    whole_number = lambda v: isinstance(v, int) and not isinstance(v, bool)  # noqa: E731
    if start and end and whole_number(n) and whole_number(w) and w > weekdays(start, end) and n == w:
        return "ignores"
    return "honours" if ds else "unknown"


def values(o) -> list:
    """Every number in a value, in order: int as printed whole, Decimal as printed with decimals. Not booleans, not
    numbers that are not finite."""
    if isinstance(o, bool) or o is None:
        return []
    if isinstance(o, int):
        return [o]
    if isinstance(o, Decimal):
        return [o] if o.is_finite() else []
    if isinstance(o, float):
        return [Decimal(repr(o))] if o == o and o not in (float("inf"), float("-inf")) else []
    if isinstance(o, dict):
        return [x for v in o.values() for x in values(v)]
    if isinstance(o, (list, tuple)):
        return [x for v in o for x in values(v)]
    return []


def decimals(v) -> int:
    return 0 if isinstance(v, int) else max(0, -int(v.as_tuple().exponent))


def near(x, y) -> bool:
    """The same figure, to within the rounding the two programs print with (see the module's text)."""
    xi, yi = isinstance(x, int), isinstance(y, int)
    if xi and yi:
        return x == y
    dx, dy = Decimal(x), Decimal(y)
    floor = max(abs(dx), abs(dy)) * Decimal("1e-9")
    if xi or yi:
        return abs(dx - dy) <= floor
    d = min(decimals(x), decimals(y), 12)
    return abs(dx - dy) <= max(Decimal(5).scaleb(-(d + 1)), floor)


def covered(small: list, big: list) -> bool:
    """Is every figure of `small` among those of `big`, each of `big` used once? Equal values are paired first, then
    each remaining figure with the nearest one that is the same within the rounding."""
    small, big = list(small), list(big)
    for v in list(small):
        j = next((i for i, w in enumerate(big) if Decimal(v) == Decimal(w) and isinstance(v, int) == isinstance(w, int)), None)
        if j is not None:
            big.pop(j)
            small.remove(v)
    for v in small:
        cand = [(abs(Decimal(v) - Decimal(w)), i) for i, w in enumerate(big) if near(v, w)]
        if not cand:
            return False
        big.pop(min(cand)[1])
    return True


def number(v) -> bool:
    return isinstance(v, (int, Decimal, float)) and not isinstance(v, bool)


def agree(a: dict | None, b: dict | None) -> str | None:
    """'A' or 'B' (the program to keep: the one that reports more figures; A when they report as many) when the two
    programs select the same number of sessions and every figure of the one that reports fewer is among the other's;
    None otherwise."""
    if not isinstance(a, dict) or not isinstance(b, dict):
        return None
    sa, sb = a.get("sessions_meeting_conditions"), b.get("sessions_meeting_conditions")
    if not number(sa) or not number(sb) or Decimal(str(sa)) != Decimal(str(sb)):
        return None
    fa, fb = values(a.get("figures")), values(b.get("figures"))
    if len(fa) < 2 or len(fb) < 2:
        return None
    if len(fa) >= len(fb):
        return "A" if covered(fb, fa) else None
    return "B" if covered(fa, fb) else None


def leaves(o, at: tuple = ()) -> dict:
    """Every end value of a nested value, by its place: the keys (text) and positions (whole numbers) leading to it."""
    out = {}
    if isinstance(o, dict):
        for k, v in o.items():
            out.update(leaves(v, at + (str(k),)))
    elif isinstance(o, (list, tuple)):
        for i, v in enumerate(o):
            out.update(leaves(v, at + (i,)))
    else:
        out[at] = o
    return out


_ABSENT = object()


def reach(o, at: tuple):
    """What a nested value holds at a place: the value there; the end value met on the way when the value stops being
    nested before the place is reached; _ABSENT when a key or position on the way is not there."""
    for k in at:
        if isinstance(o, dict):
            if not isinstance(k, str) or k not in o:
                return _ABSENT
            o = o[k]
        elif isinstance(o, (list, tuple)):
            if not isinstance(k, int) or k >= len(o):
                return _ABSENT
            o = o[k]
        else:
            return o
    return o


def lost(period: dict, whole: dict) -> int:
    """How many figures a program printed as a number over the whole history and, at the same place of its "figures",
    as something that is not a number over the period (null, NaN, an infinity, a text, true or false). A figure that
    is simply not printed over the period (no such key: a table by year has fewer years) is not counted."""
    if not isinstance(period, dict) or not isinstance(whole, dict):
        return 0
    pf, n = period.get("figures"), 0
    for at, v in leaves(whole.get("figures")).items():
        if not values(v):
            continue
        got = reach(pf, at)
        if got is _ABSENT or isinstance(got, (dict, list, tuple)):
            continue
        if not values(got):
            n += 1
    return n


def agree_over_period(a: dict | None, b: dict | None, whole_a: dict | None = None, whole_b: dict | None = None) -> bool:
    """Do the two programs' runs over the test period agree? The same number of sessions meeting the conditions, and,
    when that number is not zero: each prints at least one figure; neither has lost a figure it printed over the whole
    history (`whole_a`, `whole_b`: the same programs' runs over the whole history; `lost`); and every figure of the
    one that prints fewer figures is among the other's. (The floor is one figure here, not two: over a short period a
    program may have fewer to print, and none when no session qualifies.)"""
    if not isinstance(a, dict) or not isinstance(b, dict):
        return False
    sa, sb = a.get("sessions_meeting_conditions"), b.get("sessions_meeting_conditions")
    if not number(sa) or not number(sb) or Decimal(str(sa)) != Decimal(str(sb)):
        return False
    if Decimal(str(sa)) == 0:
        return True
    fa, fb = values(a.get("figures")), values(b.get("figures"))
    if not fa or not fb:
        return False
    if lost(a, whole_a) or lost(b, whole_b):
        return False
    return covered(fb, fa) if len(fa) >= len(fb) else covered(fa, fb)


if __name__ == "__main__":  # a few fixed cases: python refcheck.py
    D = Decimal
    assert last_object('{"a": 1}') == {"a": 1}
    assert last_object('working...\n{\n "a": 1.50,\n "b": [1, 2]\n}\n') == {"a": D("1.50"), "b": [1, 2]}
    assert last_object('{"x": 1}\n{"a": 2}') == {"a": 2}
    assert last_object("no object here") is None and last_object("[1, 2]") is None
    assert near(D("54.32"), D("54.3189")) and not near(D("54.32"), D("54.33"))
    assert near(10000, 10000) and not near(10000, 10001) and near(12, D("12.0")) and not near(12, D("12.4"))
    assert near(D("0.5431893491"), D("0.5431893492")) and near(D("85231456.78231"), D("85231456.78232"))
    assert near(D("12.0"), D("12.04")) and not near(D("12.0"), D("12.06"))
    assert covered([D("1.04"), D("1.00")], [D("1.04"), D("1.09"), 7]) is False and covered([250, D("48.0")], [D("48.02"), 250, 120])
    A = {"sessions_meeting_conditions": 250, "figures": {"n": 250, "pct": D("48.0")}}
    B = {"sessions_meeting_conditions": 250, "figures": {"days": 250, "hits": 120, "share": D("48.02")}}
    assert agree(A, B) == "B" and agree(B, A) == "A"
    assert agree({**A, "sessions_meeting_conditions": None}, {**B, "sessions_meeting_conditions": None}) is None
    assert agree(A, {**B, "sessions_meeting_conditions": 251}) is None
    assert agree({"sessions_meeting_conditions": 5, "figures": {"n": 10000, "k": 3}}, {"sessions_meeting_conditions": 5, "figures": {"n": 10001, "k": 3}}) is None
    assert honours({"period": ["2020-01-02", "2021-12-31"]}, *PERIOD) == "honours"
    assert honours({"period": ["2016-01-04", "2024-06-28"]}, *PERIOD) == "ignores"
    assert honours({"period": None, "sessions_in_period": 2100}, *PERIOD, whole={"sessions_in_period": 2100}) == "ignores"
    assert honours({"period": None, "sessions_in_period": 505}, *PERIOD, whole={"sessions_in_period": 2100}) == "unknown"
    assert weekdays(*PERIOD) == 522
    # a program that repeats its bounds but studied everything; and one that printed dates and fewer sessions
    assert honours({"period": ["2020-01-02", "2021-12-31"], "sessions_in_period": 2100}, *PERIOD, whole={"sessions_in_period": 2100}) == "ignores"
    assert honours({"period": ["2020-01-02", "2021-12-31"], "sessions_in_period": 505}, *PERIOD, whole={"sessions_in_period": 2100}) == "honours"
    assert honours({"period": ["2020-01-02", "2021-12-31"], "sessions_in_period": 400}, *PERIOD, whole={"sessions_in_period": 400}) == "honours"
    # the printed object holds a list of objects, after a line that is not part of it
    laid = 'reading...\n{\n "what": "w",\n "figures": {"n": 3},\n "alternatives": [\n {"name": "x", "n": 1},\n {"name": "y", "n": 2}\n ]\n}\n'
    assert last_object(laid)["what"] == "w" and len(last_object(laid)["alternatives"]) == 2
    assert last_object('{"what": "w", "figures": {"n": 1}}\ndone\n')["what"] == "w"
    assert last_object('{"progress": 1}\n{"what": "w", "figures": {}}\n{"elapsed": 2}\n')["what"] == "w"
    PA = {"sessions_meeting_conditions": 0, "figures": {}}
    assert agree_over_period(PA, {"sessions_meeting_conditions": 0, "figures": {"avg": None}}) and not agree_over_period(PA, {"sessions_meeting_conditions": 1, "figures": {}})
    assert agree_over_period({"sessions_meeting_conditions": 7, "figures": {"avg": D("1.2")}}, {"sessions_meeting_conditions": 7, "figures": {"n": 7, "mean": D("1.23")}})
    assert not agree_over_period({"sessions_meeting_conditions": 7, "figures": {"avg": D("1.2")}}, {"sessions_meeting_conditions": 7, "figures": {"n": 7, "mean": D("1.31")}})
    assert not agree_over_period(None, PA) and agree_over_period(A, B)
    assert interpreter_problem(["x"]) and interpreter_problem(["--python"]) and interpreter_problem(["--python", "/no/such/python"])
    # over the test period: a program that prints no figure, or prints NaN or null where it printed a number over the
    # whole history, has not shown the same figures (it goes to a reconciler)
    nan = float("nan")
    W = {"sessions_meeting_conditions": 250, "figures": {"sessions": 250, "percent": D("48.0"), "mean move %": D("0.41"), "by_year": {"2019": D("1.1"), "2020": D("0.9")}}}
    G = {"sessions_meeting_conditions": 74, "figures": {"sessions": 74, "percent": D("51.4"), "mean move %": D("0.38"), "by_year": {"2020": D("0.9")}}}
    O = {"sessions_meeting_conditions": 74, "figures": {"n": 74, "pct": D("51.35")}}
    assert agree_over_period(G, O, W, None) and agree_over_period(O, G, None, W) and lost(G, W) == 0
    N = {"sessions_meeting_conditions": 74, "figures": {"sessions": 74, "percent": nan, "mean move %": None, "by_year": {"2020": D("0.9")}}}
    assert lost(N, W) == 2 and not agree_over_period(N, O, W, None) and not agree_over_period(O, N, None, W)
    assert agree_over_period(N, {"sessions_meeting_conditions": 74, "figures": {"n": 74}})  # without the whole runs the test cannot be made
    assert not agree_over_period({"sessions_meeting_conditions": 74, "figures": {}}, O, W, None)
    assert not agree_over_period(O, {"sessions_meeting_conditions": 74, "figures": {"percent": "51.4%"}}, None, W)
    assert lost({"figures": {"by_year": None, "percent": "51.4%"}}, W) == 3 and lost({"figures": {"percent": {"value": 1}}}, W) == 0 and lost({"figures": None}, W) == 5
    assert lost({"figures": {"sessions": True}}, W) == 1 and lost(G, None) == 0 and lost({"figures": [1, None]}, {"figures": [1, 2, 3]}) == 1
    assert leaves({"a": [1, {"b": None}], "c": {}}) == {("a", 0): 1, ("a", 1, "b"): None}
    assert last_object("x\n" + '{"a":' * 100000 + "1" + "}" * 100000) is None
    # a run that does not end in time is tried once more and then stops the caller; any other failure is None, None
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        slow, bad, good = Path(tmp, "slow.py"), Path(tmp, "bad.py"), Path(tmp, "good.py")
        slow.write_text("import time\ntime.sleep(30)\n")
        bad.write_text("raise SystemExit(1)\n")
        good.write_text('import json\nprint(json.dumps({"what": "w", "figures": {"n": 1}}))\n')
        try:
            run(sys.executable, slow, "2020-01-02", None, timeout=1)
            raise AssertionError("no OutOfTime")
        except OutOfTime as e:
            assert str(e).startswith("slow.py --start 2020-01-02: not ended after 1 seconds")
        assert run(sys.executable, bad) == (None, None) and run(sys.executable, good)[0]["what"] == "w"
    print("refcheck: ok")

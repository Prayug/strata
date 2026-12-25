"""Follows one frozen rule on paper: QQQ, the first break out of the noise band, traded only when it goes the way of an opening gap of at least 25 bp.

Started by a double click on "Update the gap rule.command". Each time it
  1. reads the QQQ prices that Strata has stored on this Mac. It never writes there and never asks the internet;
  2. works out every complete session from the first one that counts on (rule.json: 28 December 2026), as the frozen program does;
  3. adds each new session once to record.csv. A line that is there is never changed. If the stored prices of an old session were corrected since, a second
     line marked "revised" is added; the first one goes on counting;
  4. writes FOLLOW_THE_GAP_RULE.html.
There is no order, no signal and no alarm in it: a session is looked at only after it has ended.

Earlier sessions are read for three numbers the rule needs on a day: the close before, the average move of 20 sessions, the average range of 14. No more of them
are read than that takes (`load`), the two averages are never shown or stored, and what the rule would have done on an earlier day is never worked out (`trade`
refuses such a day).

A session that cannot be worked out is never counted as zero. It is listed with the reason and added when its prices are there.
Needs Python 3.11 or later with polars and numpy, which Strata's own Python has. Checked against the frozen program day by day on 2016-2024; see the report of V15.
"""
from __future__ import annotations

import argparse
import csv
import datetime as D
import fcntl
import hashlib
import html
import io
import json
import math
import os
import plistlib
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import polars as pl

HERE = Path(__file__).resolve().parent
RULE, RECORD, COPY, PAGE = (HERE / n for n in ("rule.json", "record.csv", "record (copy after the last good run).csv", "FOLLOW_THE_GAP_RULE.html"))
BUTTON = "Update the gap rule"
NY, PT, UTC, DAY = ZoneInfo("America/New_York"), ZoneInfo("America/Los_Angeles"), D.timezone.utc, D.timedelta(1)
OPEN, FULL, SHORT = 570, 390, 210      # 9:30 New York as a minute of the day; the minutes of a whole and of a shortened session
PARAMETERS = {"symbol": "QQQ", "band_days": 20, "band_width": 1.0, "first_check_minute": 30, "last_check_minute": 360, "check_every_minutes": 15, "smallest_gap_bp": 25.0,
              "range_days": 14, "stop_share_of_range": 0.15, "open_looked_for_in_minutes": 5, "wait_for_a_price_minutes": 5}
COSTS = {"bp_a_side": 0.5, "bp_more_on_a_stop": 0.5}
FROZEN_PROGRAM = "d6df97d611c843b978e282657ce639ba1398005f280320fa6ad58ddfc2cf6387"
LATE = 5                               # minutes: a session is whole when its prices begin and end within this of its open and close, without a longer hole
PATIENCE = 5                           # later sessions: so long a session with a longer hole waits for a better download; a trading halt never fills up
AFTER_CLOSE = D.timedelta(minutes=20)  # so long after the close a session counts as over
RESULT = ["group", "gap_bp", "side", "in_new_york", "in_price", "out_new_york", "out_price", "out_by", "gross_bp", "cost_bp", "net_bp"]
COLUMNS = ["line", "session", "kind", *RESULT, "minutes_without_price", "prices", "rule", "terms", "program", "written_pacific", "remark", "chain"]


class Stop(Exception):
    """Something that has to be put right first, said in words."""


# ------------------------------------------------------------------------------------------------ the exchange's calendar
def nth(y, m, weekday, n):
    d = D.date(y, m, 1)
    return d + DAY * ((weekday - d.weekday()) % 7 + 7 * (n - 1))


def good_friday(y):
    a, b, c = y % 19, y // 100, y % 100
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    k = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    m = (a + 11 * h + 22 * k) // 451
    return D.date(y, (h + k - 7 * m + 114) // 31, (h + k - 7 * m + 114) % 31 + 1) - 2 * DAY


def holidays(y):
    def moved(d):
        return d - DAY if d.weekday() == 5 else d + DAY if d.weekday() == 6 else d
    out = {nth(y, 1, 0, 3), nth(y, 2, 0, 3), good_friday(y), D.date(y, 5, 31) - DAY * D.date(y, 5, 31).weekday(), moved(D.date(y, 7, 4)), nth(y, 9, 0, 1), nth(y, 11, 3, 4), moved(D.date(y, 12, 25))}
    if y >= 2022:
        out.add(moved(D.date(y, 6, 19)))
    if D.date(y, 1, 1).weekday() != 5:  # a New Year's Day on a Saturday is not made up for
        out.add(moved(D.date(y, 1, 1)))
    return out


class Calendar:
    def __init__(self, extra: dict):
        self.shut, self.early = ({D.date.fromisoformat(x) for x in extra.get(k) or []} for k in ("extra_closed_days", "extra_early_closes"))

    def is_session(self, d):
        return d.weekday() < 5 and d not in holidays(d.year) and d not in self.shut

    def minutes(self, d):
        july, eve = D.date(d.year, 7, 3), D.date(d.year, 12, 24)
        short = d in self.early or (d == july and d.weekday() < 4) or d == nth(d.year, 11, 3, 4) + DAY or d == eve
        return SHORT if short else FULL

    def sessions(self, a, b):
        return [a + DAY * i for i in range((b - a).days + 1) if self.is_session(a + DAY * i)]

    def over(self, d, now):
        return now >= D.datetime.combine(d, D.time(0), NY) + D.timedelta(minutes=OPEN + self.minutes(d)) + AFTER_CLOSE


# ------------------------------------------------------------------------------------------------ Strata's stored prices, read only
def newest(folder: Path):
    """The dataset's highest version, which is the one Strata reads."""
    return max((p for p in folder.glob("v*") if p.name[1:].isdigit()), key=lambda p: int(p.name[1:]), default=None)


def chosen(key: str):
    """What the owner chose in the application's menu (Choose Data Folder...); of several versions of Strata the one used last comes first."""
    for f in sorted((Path.home() / "Library/Preferences").glob("local.strata-research.*.plist"), key=lambda f: -f.stat().st_mtime):
        try:
            v = plistlib.loads(f.read_bytes()).get(key)
        except (OSError, ValueError, plistlib.InvalidFileException):
            continue
        if isinstance(v, str) and v:
            yield v


def usual_folder(home: Path) -> Path:
    """As strata/config.py: STRATA_DATA_DIR of the .env file in Strata's folder, else its folder data. Nothing else in that file is used or shown."""
    raw, env = "data", home / ".env"
    if env.is_file():
        for line in env.read_text(errors="replace").splitlines():
            key, _, value = line.partition("=")
            if key.strip() == "STRATA_DATA_DIR":
                value = value.strip()
                raw = (value[1:].split(value[0])[0] if value[:1] in ("'", '"') else value.split(" #")[0].strip()) or raw
    p = Path(raw).expanduser()
    return p if p.is_absolute() else home / p


def find_library(home: Path) -> Path:
    """The first folder that holds QQQ by the minute; a made-up market never counts."""
    if os.environ.get("STRATA_DATA_DIR"):
        p = Path(os.environ["STRATA_DATA_DIR"]).expanduser()
        places = [p if p.is_absolute() else home / p]
    else:
        places = [*(Path(x).expanduser() for x in chosen("dataFolder")), usual_folder(home)]
    invented = False
    for p in places:
        if (p / "MADE-UP MARKET.txt").is_file():
            invented = True
        elif newest(p / "market/datasets/alpaca/QQQ/underlying/trade/1m"):
            return p.resolve()
    if invented:
        raise Stop("Strata has the made-up market open. Choose “Use the Usual Data Folder” in Strata's menu, then double-click again. Invented prices never get into this record.")
    raise Stop(f"No QQQ prices by the minute were found in Strata's data folder ({', '.join(tilde(p) for p in dict.fromkeys(places))}). Double-click “{BUTTON}” on the Mac that holds your prices. If this is that Mac, choose their folder in Strata's menu under “Choose Data Folder…” and double-click again.")


class Library:
    """QQQ in Strata's folder, up to `last`: prices by the day from `by_day` on, by the minute from `by_minute` on, nothing earlier. Of the two weeks before that only
    which days are stored. minutes[day] = open, high, low, close of each minute (NaN where nothing was printed), daily[day] = (open, close), dividends[day]."""

    def __init__(self, folder: Path, by_day: D.date, by_minute: D.date, last: D.date):
        self.by_day, self.by_minute, market, since = by_day, by_minute, folder / "market", by_day - 14 * DAY
        t0, t1, t2 = (D.datetime.combine(d, D.time(0), NY).astimezone(UTC) for d in (since, by_minute, last + DAY))
        ts, local = pl.col("ts"), pl.col("ts").dt.convert_time_zone("America/New_York")
        self.minutes, self.odd, self.days_by_minute = {}, {}, set()
        for f in sorted((newest(market / "datasets/alpaca/QQQ/underlying/trade/1m") / "data").glob("*.parquet")):
            if not f.stem.isdigit() or not since.year <= int(f.stem) <= t2.year:
                continue
            q = pl.scan_parquet(f)
            self.days_by_minute |= set(self._read(f, q.filter(ts >= t0, ts < t2).select(local.dt.date().alias("d")).unique())["d"])
            t = self._read(f, q.filter(ts >= t1, ts < t2).select("ts", "open", "high", "low", "close")).drop_nulls().sort("ts")
            t = t.with_columns(local.dt.date().alias("d"), (local.dt.hour().cast(pl.Int32) * 60 + local.dt.minute().cast(pl.Int32) - OPEN).alias("m"))
            for (d,), part in t.filter(pl.col("m") >= 0, pl.col("m") < FULL).partition_by("d", as_dict=True).items():
                m, p = part["m"].to_numpy(), part.select("open", "high", "low", "close").to_numpy().T
                real = (np.isfinite(p) & (p > 0)).all(0)
                x = self.minutes.setdefault(d, np.full((4, FULL), np.nan))
                x[:, m[real]] = p[:, real]
                bad = real & ((p[1] < np.maximum(p[0], p[3])) | (p[2] > np.minimum(p[0], p[3])))
                if bad.any():
                    self.odd[d] = int(m[bad][0])
        self.daily, self.days_by_day, held = {}, set(), newest(market / "datasets/yahoo/QQQ/underlying/trade/1d")
        if held and (held / "data/daily.parquet").is_file():
            f, on = held / "data/daily.parquet", pl.col("date")
            self.days_by_day = set(self._read(f, pl.scan_parquet(f).filter(on >= since, on <= last).select("date"))["date"])
            t = self._read(f, pl.scan_parquet(f).filter(on >= by_day, on <= last).select("date", "open", "close")).drop_nulls()
            self.daily = {d: (o, c) for d, o, c in t.iter_rows() if math.isfinite(o) and math.isfinite(c) and o > 0 and c > 0}
        f = market / "reference/corporate_actions/QQQ.parquet"
        if not f.is_file():
            raise Stop("Strata has no list of QQQ's dividends yet, and without it an opening gap can be wrong. In Strata: Data, Collector, “Collect now”. Then double-click again.")
        t = self._read(f, pl.scan_parquet(f).filter(pl.col("ex_date") >= by_day, pl.col("ex_date") <= last).select("ex_date", "action", "ratio", "amount"))
        self.dividends, self.splits = {}, set()
        for d, action, ratio, amount in t.iter_rows():
            if action == "dividend" and amount:
                self.dividends[d] = self.dividends.get(d, 0.0) + amount
            if action == "split" and ratio and ratio != 1:
                self.splits.add(d)
        self.last_daily = max(self.daily, default=None)

    @staticmethod
    def _read(f: Path, q) -> pl.DataFrame:
        try:
            return q.collect()
        except Exception as e:  # noqa: BLE001
            raise Stop(f"Strata's file {tilde(f)} could not be read ({type(e).__name__}). If Strata is downloading just now, wait until it has finished and double-click again.") from None

    def shut(self, d) -> bool:
        """A day the calendar does not know: neither source has it, and both have a day within the four before and the four after. Then the exchange was closed."""
        return all(d not in have and any(d - k * DAY in have for k in range(1, 5)) and any(d + k * DAY in have for k in range(1, 5)) for have in (self.days_by_minute, self.days_by_day))

    def fault(self, d, n) -> str | None:
        """Why the stored minutes of a day are not a whole session from its open to its close, or None."""
        have = np.flatnonzero(np.isfinite(self.minutes[d][3, :n])) if d in self.minutes else np.array([])
        if not have.size:
            return "has no prices by the minute yet"
        if have[0] >= LATE:
            return f"is stored only from {clock(int(have[0]))} on"
        if have[-1] < n - 1 - LATE:
            return f"is stored only up to {clock(int(have[-1]) + 1)}"
        return None

    def doubt(self, d, n) -> str | None:
        """What a better download could still mend in a session that is whole: more than LATE minutes on end without a price, or a price that cannot be."""
        have = np.flatnonzero(np.isfinite(self.minutes[d][3, :n]))
        i = int(np.argmax(np.diff(have)))
        if have[i + 1] - have[i] > LATE + 1:
            return f"has no prices from {clock(int(have[i]) + 1)} to {clock(int(have[i + 1]))}: trading was halted, or the download has a hole"
        return f"has a price at {clock(self.odd[d])} that cannot be right" if self.odd.get(d, FULL) < n else None

    def fingerprint(self, d, n) -> str:
        """Of the four prices of every minute of the session, and its dividend."""
        x = np.round(np.nan_to_num(self.minutes[d][:, :n], nan=-1.0), 4) + 0.0
        return hashlib.sha256(x.astype("<f8").tobytes() + repr(round(self.dividends.get(d, 0.0), 6)).encode()).hexdigest()[:12]


# ------------------------------------------------------------------------------------------------ the rule, one session
def true_range(lib, d, before, n, n_before):
    """The day's range, from the close before if that lies outside it. The dividend of the day is taken off the close before."""
    x, pc = lib.minutes[d][:, :n], last_close(lib, before, n_before) - lib.dividends.get(d, 0.0)
    return max(np.nanmax(x[1]), pc) - min(np.nanmin(x[2]), pc)


def last_close(lib, d, n):
    c = lib.minutes[d][3, :n]
    return float(c[np.flatnonzero(np.isfinite(c))[-1]])


def trade(lib: Library, cal: Calendar, days: list, i: int, first: D.date) -> dict:
    """What the frozen program does on session days[i]: the values of RESULT, as text. days: all sessions; the 20 before this one are stored by the day, the 15 before it by the minute."""
    d, p, n = days[i], PARAMETERS, cal.minutes(days[i])
    if d < first:
        raise Stop(f"{d} lies before the first session that counts: it is never worked out.")
    out = dict.fromkeys(RESULT, "")
    O, H, L, C = lib.minutes[d][:, :n]
    move = float(np.mean([abs(lib.daily[x][1] / lib.daily[x][0] - 1) for x in days[i - p["band_days"]:i]]))
    span = float(np.mean([true_range(lib, days[j], days[j - 1], cal.minutes(days[j]), cal.minutes(days[j - 1])) for j in range(i - p["range_days"], i)]))
    start = float(O[np.flatnonzero(np.isfinite(O[:p["open_looked_for_in_minutes"]]))[0]])
    before = last_close(lib, days[i - 1], cal.minutes(days[i - 1])) - lib.dividends.get(d, 0.0)
    gap = (start / before - 1) * 1e4
    out.update(group="no break", gap_bp=f"{gap:.3f}")
    known = np.maximum.accumulate(np.where(np.isfinite(C), np.arange(n), 0))  # a minute without a print keeps the last price
    for e in range(p["first_check_minute"], min(p["last_check_minute"], n - 1) + 1, p["check_every_minutes"]):
        price, width = float(C[known[e - 1]]), p["band_width"] * move * math.sqrt(e / 390)
        side = 1 if price > max(start, before) * (1 + width) else -1 if price < min(start, before) * (1 - width) else 0
        if side:
            break
    else:
        return out
    out.update(group="rule" if gap * side > p["smallest_gap_bp"] - 1e-9 else "control", side="long" if side > 0 else "short", in_new_york=new_york(e))
    m = next((k for k in range(e, min(n - 1, e + p["wait_for_a_price_minutes"]) + 1) if np.isfinite(O[k])), None)
    if m is None:
        return out  # no price to go in at: no trade, and no result
    went_in = float(O[m])
    stop = went_in - side * (p["stop_share_of_range"] * span / price) * went_in
    came_out, at, by = None, None, "close"
    for k in range(m, n):
        if not np.isfinite(O[k]):
            continue
        if side * (O[k] - stop) <= 0:
            came_out, at, by = float(O[k]), k, "stop"
        elif (L[k] <= stop) if side > 0 else (H[k] >= stop):
            came_out, at, by = stop, k, "stop"
        if by == "stop":
            break
        came_out, at = float(C[k]), k
    ratio = came_out / went_in
    gross = side * (ratio - 1) * 1e4
    cost = COSTS["bp_a_side"] * (1 + ratio) + (COSTS["bp_more_on_a_stop"] * ratio if by == "stop" else 0.0)
    out.update(in_new_york=new_york(m), in_price=f"{went_in:.4f}", out_new_york=new_york(at if by == "stop" else n), out_price=f"{came_out:.4f}", out_by=by,
               gross_bp=f"{gross:.3f}", cost_bp=f"{cost:.3f}", net_bp=f"{gross - cost:.3f}")
    return out


def load(folder: Path, cal: Calendar, first: D.date, today: D.date) -> Library:
    """Of the weeks before `first` no more than the rule needs: 20 sessions by the day, 15 by the minute, one more for each day the exchange was shut without a plan."""
    before, more = cal.sessions(first - 90 * DAY, first - DAY), 0
    while True:
        lib = Library(folder, before[-PARAMETERS["band_days"] - more], before[-PARAMETERS["range_days"] - 1 - more], today)
        shut = sum(lib.shut(d) for d in before if d >= lib.by_day)
        if shut == more:
            return lib
        more = shut


def not_ready(lib: Library, cal: Calendar, first: D.date, now: D.datetime) -> list:
    """Sessions before the first one that it needs and that are not stored whole yet. Dates only."""
    days = [d for d in cal.sessions(lib.by_day, first - DAY) if not lib.shut(d)]
    return [d for d in days if cal.over(d, now) and (d not in lib.daily or (d in days[-PARAMETERS["range_days"] - 1:] and lib.fault(d, cal.minutes(d))))]


def left_out(lib: Library, cal: Calendar) -> list:
    """Sessions not stored whole although a later one is stored: Strata's collector goes on after the last session it has and does not come back for these."""
    return [d for d in cal.sessions(lib.by_minute, max(lib.minutes, default=lib.by_minute) - DAY) if not lib.shut(d) and lib.fault(d, cal.minutes(d))]


def work_out(lib: Library, cal: Calendar, first: D.date, now: D.datetime):
    """({day: its results}, {day: why there are none yet}, days the exchange was shut without a plan) for every session from `first` on that is over."""
    known = cal.sessions(lib.by_day, now.astimezone(NY).date())
    shut = [d for d in known if lib.shut(d)]
    days = [d for d in known if d not in shut]
    done, waiting = {}, {}
    for i, d in enumerate(days):
        if d < first or not cal.over(d, now):
            continue
        why = lib.fault(d, cal.minutes(d))
        if why is None and (doubt := lib.doubt(d, cal.minutes(d))) and sum(lib.fault(x, cal.minutes(x)) is None for x in days[i + 1:]) < PATIENCE:
            why = f"{doubt}. It waits until {PATIENCE} later sessions are stored, then it counts as it is"
        if why is None and (lib.last_daily is None or lib.last_daily < d):
            why = "waits for the daily prices, which bring the dividends"
        if why is None:
            for x in reversed(days[i - PARAMETERS["range_days"] - 1:i]):
                if w := lib.fault(x, cal.minutes(x)):
                    why = f"needs {day(x)} before it, which {w}"
                    break
        if why is None and (gone := [x for x in days[i - PARAMETERS["band_days"]:i] if x not in lib.daily]):
            why = f"needs the daily price of {day(gone[-1])}, which is not stored"
        if why is None and (cut := [x for x in lib.splits if days[i - PARAMETERS["range_days"] - 1] < x <= d]):
            why = f"comes too soon after QQQ's split of {day(cut[0])}: prices before and after it cannot be compared here"
        if why:
            waiting[d] = why
        else:
            done[d] = trade(lib, cal, days, i, first)
    return done, waiting, [d for d in shut if d >= first]


# ------------------------------------------------------------------------------------------------ the record: lines are added, never changed
def link(before: str, fields: list) -> str:
    return hashlib.sha256("|".join([before, *fields]).encode()).hexdigest()[:12]


def text_of(rows: list) -> str:
    f = io.StringIO()
    csv.writer(f, lineterminator="\n").writerows(rows)
    return f.getvalue()


def verified(raw: str):
    """(the lines as dictionaries, what is wrong or None): every line has its number and hangs on the one before."""
    rows = list(csv.reader(io.StringIO(raw)))
    if not rows or rows[0] != COLUMNS:
        return [], "its first line is not the one this program writes"
    out, before = [], "start"
    for k, r in enumerate(rows[1:], 1):
        if len(r) != len(COLUMNS) or r[0] != str(k) or r[-1] != link(before, r[:-1]):
            return out, f"line {k} is not as it was written"
        before = r[-1]
        out.append(dict(zip(COLUMNS, r)))
    return out, None if raw.endswith("\n") else "its last line was cut off"


def read_record():
    """(raw text, lines, trouble or None, whether it came from the copy). A record that is gone comes back from its copy; one that was changed is left alone."""
    raw, copy = (f.read_bytes().decode("utf-8", "replace") if f.exists() else "" for f in (RECORD, COPY))
    good = bool(copy) and verified(copy)[1] is None
    if not raw:
        return (copy, verified(copy)[0], None, True) if good else ("", [], None, False)
    lines, wrong = verified(raw)
    if wrong is None and good and not raw.startswith(copy):
        wrong = "lines that were in it are gone"
    if wrong:
        wrong = f"The record was changed after it was written: {wrong}. Nothing more is added to it." + (f" To get it back, put the file record.csv in the Trash and double-click “{BUTTON}” again: its copy takes its place." if good else "")
    return raw, lines, wrong, False


def add_lines(raw: str, lines: list, done: dict, lib: Library, cal: Calendar, stamps: dict, now: D.datetime) -> list:
    """Every session that is new, and a second line for every one whose result or prices are not the recorded ones any more. The old text stays as it is."""
    last, new, before = {}, [], lines[-1]["chain"] if lines else "start"
    for r in lines:
        last[r["session"]] = r
    for d, res in sorted(done.items()):
        n, old = cal.minutes(d), last.get(d.isoformat())
        prices, empty = lib.fingerprint(d, n), int(np.sum(~np.isfinite(lib.minutes[d][3, :n])))
        same = old is not None and all(old[k] == res[k] for k in RESULT)
        if same and old["prices"] == prices:
            continue
        remark = "" if old is None else ("the stored prices or the dividend of this day were corrected" if old["prices"] != prices else
                                         "this program was changed" if old["program"] != stamps["program"] else "stored prices of an earlier day, which the rule uses, were corrected") + ("; the result is the same" if same else "")
        if res["side"] and not res["net_bp"]:
            remark = "; ".join(x for x in (remark, "no price to go in at within five minutes") if x)
        row = {"line": len(lines) + len(new) + 1, "session": d.isoformat(), "kind": "first" if old is None else "revised", **res, "minutes_without_price": empty, "prices": prices, **stamps,
               "written_pacific": now.astimezone(PT).strftime("%Y-%m-%d %H:%M:%S"), "remark": remark}
        fields = [str(row[c]) for c in COLUMNS[:-1]]
        before = link(before, fields)
        new.append(dict(zip(COLUMNS, [*fields, before])))
    whole = (raw or text_of([COLUMNS])) + text_of([[r[c] for c in COLUMNS] for r in new])
    for f in (RECORD, COPY):  # written beside it and then renamed: the file is the old one or the new one, never half of it
        if not f.exists() or f.read_bytes() != whole.encode():
            put(f, whole)
    return new


def put(f: Path, text: str):
    tmp = f.with_name(f".{f.name}.new")
    with open(tmp, "w", encoding="utf-8", newline="") as h:
        h.write(text)
        h.flush()
        os.fsync(h.fileno())
    os.replace(tmp, f)


# ------------------------------------------------------------------------------------------------ rule.json and what it says about judging
MEASURES = {"sum": ("each", "below"), "mean": ("minimum_trades", "at_most"), "difference": ("minimum_trades", "at_most"), "missing_share": ("each", "above")}


def unset(x) -> bool:
    if isinstance(x, dict):
        return any(unset(v) for v in x.values())
    if isinstance(x, list):
        return any(unset(v) for v in x)
    return isinstance(x, str) and x.startswith("FILL")


def number(x):
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def stamp(x) -> str:
    return hashlib.sha256(json.dumps(x, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:12]


def read_rule() -> dict:
    """rule.json. What was frozen has to be as it was; the terms may still say FILL, but nothing this program does not understand."""
    try:
        rule = json.loads(RULE.read_text(encoding="utf-8"))
        fz, terms = rule["frozen"], rule["terms"]
        if fz["parameters"] != PARAMETERS or fz["costs"] != COSTS or fz["program"]["sha256"] != FROZEN_PROGRAM or (fz["first_session"] != "2026-12-28" and not rule.get("test_copy")):
            raise Stop("rule.json does not say any more what was frozen on 24 December 2026. Nothing was worked out. Put the original file back.")
        for x in [fz["first_session"], *(x for x in terms["review_dates"] if not unset(x))]:
            D.date.fromisoformat(x)
        Calendar(rule["calendar"]), D.datetime.fromisoformat(fz["frozen_at"].replace(" Pacific", "")), fz["name"], fz["benchmark"]["control"], rule["words"], terms["expectation"]  # all that the page needs is there
        for s in [{"measure": "mean", "when": "minimum_trades", "at_most": terms["minimum_trades"], "then": "stop", "words": "minimum_trades"}, *terms["stopping"]]:
            when, key = MEASURES[s["measure"]]
            level = s[key]
            values = [s.get("from", 1), *([level[k] for k in ("fixed", "per_trade", "per_root_trade")] if isinstance(level, dict) else [level])]
            if s["when"] != when or s["then"] not in ("stop", "void") or not all(unset(x) or number(x) is not None for x in values):
                raise ValueError(f"not understood: {s['words']}")
        return rule
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise Stop(f"rule.json could not be read ({type(e).__name__}: {e}). Nothing was worked out.") from None


def frozen_program(rule: dict) -> str:
    f = HERE.parent / "frozen" / rule["frozen"]["program"]["file"]
    if not f.is_file():
        return "The frozen program itself is not in this copy, so its fingerprint was not compared today."
    return "The frozen program beside this folder still has this fingerprint." if hashlib.sha256(f.read_bytes()).hexdigest() == FROZEN_PROGRAM else "WARNING: the frozen program beside this folder was changed since."


def line_at(s: dict, n: int) -> float:
    """The stopping line after n trades, in bp: a number, or fixed + per_trade x n + per_root_trade x the square root of n."""
    b = s["below"]
    return b["fixed"] + b["per_trade"] * n + b["per_root_trade"] * math.sqrt(n) if isinstance(b, dict) else float(b)


def judge(first: list, waiting: dict, terms: dict) -> list:
    """The stopping rules that are met, as (then, words). Only what is filled in is applied. The first lines are taken in the order of the record, not by date: a
    session that arrives late comes after what was known before, so a rule once met stays met."""
    rule, control = ([(k, r["session"], float(r["net_bp"])) for k, r in enumerate(first) if r["group"] == g and r["net_bp"]] for g in ("rule", "control"))
    met, need, mean = [], int(number(terms["minimum_trades"]) or 0), lambda v: sum(v) / len(v) if v else 0.0
    for s in terms["stopping"]:
        if unset(s):
            continue
        if s["measure"] == "sum":
            total = 0.0
            for n, (_, d, x) in enumerate(rule, 1):
                total += x
                if n >= s.get("from", 1) and total < line_at(s, n):
                    met.append((s["then"], f"{s['words']} That happened on {day(D.date.fromisoformat(d), True)} after {count(n, 'trade')}: {bp(total)} against {bp(line_at(s, n))}."))
                    break
        elif s["measure"] == "missing_share":
            n = len(first) + len(waiting)
            if n >= s.get("from", 1) and len(waiting) > s["above"] * n:
                met.append((s["then"], f"{s['words']} {len(waiting)} of {n}."))
        elif need and len(rule) >= need:
            v = mean([x for _, _, x in rule[:need]]) - (mean([x for k, _, x in control if k < rule[need - 1][0]]) if s["measure"] == "difference" else 0.0)
            if v <= s["at_most"]:
                met.append((s["then"], f"{s['words']} It is {bp(v)} against {bp(s['at_most'])}."))
    return met


# ------------------------------------------------------------------------------------------------ words
esc = lambda s: html.escape(str(s), quote=True)  # noqa: E731
tilde = lambda p: str(p).replace(str(Path.home()), "~", 1)  # noqa: E731
count = lambda n, word: f"{n:,} {word}{'' if n == 1 else 's'}"  # noqa: E731


def new_york(m):
    return f"{(OPEN + m) // 60:02d}:{(OPEN + m) % 60:02d}"


def clock(m):
    """A minute of the session in Pacific time, always three hours behind New York: both change their clocks on the same nights."""
    h, k = divmod(OPEN - 180 + m, 60)
    return f"{(h - 1) % 12 + 1}:{k:02d} {'am' if h < 12 else 'pm'}"


def pacific(hhmm):
    return clock(int(hhmm[:2]) * 60 + int(hhmm[3:]) - OPEN)


def day(d, year=False, week=True):
    return f"{d:%A} {d.day} {d:%B}" + (f" {d.year}" if year else "") if week else f"{d.day} {d:%B} {d.year}"


def bp(x):
    return f"{'+' if x >= 0.05 else '−' if x <= -0.05 else ''}{abs(x):,.1f} bp"


def money(x):
    return f"{'+' if x >= 0.5 else '−' if x <= -0.5 else ''}${abs(x):,.0f}"


def told(r: dict) -> str:
    """One session in plain words."""
    gap, up = float(r["gap_bp"]), r["side"] == "long"
    size = f"{abs(gap) / 100:.2f}"
    s = f"It opened {size if size != '0.25' else format(abs(gap) / 100, '.4f')}% {'above' if gap >= 0 else 'below'} the close before. "  # 0.25 is the border: there it says on which side
    if r["group"] == "no break":
        return s + "The price was inside the band at every check. No trade."
    s += f"At {pacific(r['in_new_york'])} it had broken out {'above' if up else 'below'}"
    if r["group"] == "rule":
        s += ", the way of the gap. The rule"
    else:
        s += f". The rule stays out: the gap {'points the other way' if (gap > 0) != up else 'is smaller than 0.25%'}. The control"
    if not r["net_bp"]:
        return s + " had no price to go in at, so no trade."
    s += f" {'bought' if up else 'sold short'} on paper at {float(r['in_price']):,.2f} and "
    return s + (f"was stopped out at {pacific(r['out_new_york'])} at {float(r['out_price']):,.2f}." if r["out_by"] == "stop" else f"went out at the close, {pacific(r['out_new_york'])}, at {float(r['out_price']):,.2f}.")


# ------------------------------------------------------------------------------------------------ the page
CSS = """
:root{color-scheme:light;--plane:#f9f9f9;--surface:#fff;--sunk:#f3f4f6;--ink:#191919;--ink2:#5f5f5f;--grid:#e7e7e7;--axis:#c2c2c2;--line:rgba(11,11,11,.12);--s1:#257de0;--ref:#8a8a8a;--crit:#dc3c3d;--good:#0aac23;--warn:#fbb315;--mark:#fff1cc;--markink:#5c4300}
@media (prefers-color-scheme:dark){:root{color-scheme:dark;--plane:#0b0b0b;--surface:#191919;--sunk:#222;--ink:#efefef;--ink2:#a6a6a6;--grid:#303030;--axis:#474747;--line:rgba(255,255,255,.13);--s1:#338ced;--ref:#8f8f8f;--mark:#4a3a0c;--markink:#ffe3a1}}
*{box-sizing:border-box}html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--plane);color:var(--ink);font:16px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:940px;margin:0 auto;padding:30px 20px 72px}
h1,h2{line-height:1.22;margin:0;font-weight:650;letter-spacing:-.011em;text-wrap:balance}h1{font-size:clamp(26px,3.7vw,38px);letter-spacing:-.022em;margin:0 0 12px}h2{font-size:22px;margin:44px 0 8px}
p{margin:0 0 12px;max-width:72ch}small,.small{font-size:13px;color:var(--ink2)}.kicker{font-size:14px;color:var(--ink2);margin:0 0 8px;max-width:none}
.mono{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:.86em;overflow-wrap:anywhere}
.chip{display:inline-flex;align-items:center;gap:8px;font-size:15px;font-weight:600;border:1px solid var(--line);border-radius:99px;padding:5px 14px 5px 11px;background:var(--surface);margin:0 0 14px}
.chip::before{content:"";width:10px;height:10px;border-radius:50%;background:var(--c,var(--ref))}
.say{font-size:18px;line-height:1.5;max-width:66ch}
.bar{padding:9px 16px;font-size:15px;font-weight:600;text-align:center;background:var(--warn);color:#0b0b0b}.bar.bad{background:var(--crit);color:#fff}
.figs{display:flex;flex-wrap:wrap;gap:1px;background:var(--line);border:1px solid var(--line);border-radius:10px;overflow:hidden;margin:18px 0 10px}
.figs>div{flex:1 1 30%;min-width:190px;background:var(--surface);padding:12px 15px 11px}.figs b{display:block;font-size:25px;line-height:1.2;font-weight:640;letter-spacing:-.02em}.figs b.w{font-size:18px;line-height:1.65}.figs span{display:block;font-size:14px;margin-top:2px}.figs small{display:block;font-size:12.5px;margin-top:2px;line-height:1.35}
.box{background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:14px 16px;overflow-x:auto;margin:8px 0 6px}
.box svg{display:block;width:100%;min-width:620px;height:auto}.legend{display:flex;flex-wrap:wrap;gap:4px 20px;font-size:13.5px;margin:0 0 8px}.legend i{display:inline-block;width:22px;height:0;border-top:2px solid;margin-right:7px;vertical-align:middle}
svg text{font:12px system-ui,-apple-system,sans-serif;fill:var(--ink2)}svg .n{fill:var(--ink);font-weight:600}svg .hit{fill:transparent}svg g:hover>.hit{fill:var(--line)}
.tw{overflow-x:auto;background:var(--surface);border:1px solid var(--line);border-radius:10px;margin:8px 0 6px}table{border-collapse:collapse;width:100%;min-width:720px;font-size:14px;line-height:1.45;font-variant-numeric:tabular-nums}
th,td{padding:9px 12px;text-align:left;vertical-align:top;border-bottom:1px solid var(--grid)}tbody tr:last-child>td{border-bottom:0}thead th{font-weight:600;font-size:13px;color:var(--ink2);vertical-align:bottom}.r{text-align:right;white-space:nowrap}td.d{white-space:nowrap}
tr.rule>td:first-child{box-shadow:inset 3px 0 0 var(--s1)}td small{display:block}.figs .fill{display:inline-block;margin:0}.fill{background:var(--mark);color:var(--markink);border-radius:4px;padding:1px 7px;font-size:14px}
ul,ol{margin:0 0 12px;padding-left:22px;max-width:74ch}li{margin:3px 0}details{margin:8px 0}summary{cursor:pointer;color:var(--ink2)}
"""


def steps(lo, hi):
    raw = (hi - lo) / 5
    unit = 10 ** math.floor(math.log10(raw))
    s = next(k * unit for k in (1, 2, 5, 10) if k * unit >= raw)
    return [s * i for i in range(math.floor(lo / s), math.ceil(hi / s) + 1)]


def chart(first: list, line, begins: int) -> str:
    """The running sums of the rule and of the control, session by session, against the stopping line for as many trades as the rule had by then."""
    own, other, limit, a, b, n = [0.0], [0.0], [None], 0.0, 0.0, 0
    for r in first:
        x = float(r["net_bp"] or 0)
        if r["group"] == "rule" and r["net_bp"]:
            a, n = a + x, n + 1
        elif r["net_bp"]:
            b += x
        own.append(a), other.append(b), limit.append(line(n) if line and n >= max(1, begins) else None)
    have = [v for v in own + other + limit if v is not None]
    ticks = steps(min(*have, -10), max(*have, 10))
    W, H, left, right, top, bottom = 900, 330, 58, 116, 24, 30
    X = lambda i: left + (W - left - right) * i / len(first)  # noqa: E731
    Y = lambda v: top + (H - top - bottom) * (ticks[-1] - v) / (ticks[-1] - ticks[0])  # noqa: E731
    s = [f'<text x="{left - 8}" y="12" text-anchor="end">bp</text>']
    for t in ticks:
        s.append(f'<line x1="{left}" x2="{W - right}" y1="{Y(t):.1f}" y2="{Y(t):.1f}" stroke="var(--{"axis" if t == 0 else "grid"})"/><text x="{left - 8}" y="{Y(t) + 4:.1f}" text-anchor="end">{"−" if t < 0 else ""}{abs(t):,g}</text>')
    shown = left - 60
    for i, r in enumerate(first, 1):  # as many dates as fit
        if X(i) - shown >= 84 or len(first) == 1:
            d, shown = D.date.fromisoformat(r["session"]), X(i)
            s.append(f'<text x="{X(i):.1f}" y="{H - 8}" text-anchor="middle">{d.day} {d:%b %Y}</text>')
    lines = [("Stopping line", limit, "crit", ' stroke-dasharray="6 4"')] if limit[-1] is not None else []
    lines += [("The control", other, "ref", ""), ("The rule", own, "s1", "")]
    ends = []
    for name, v, color, extra in lines:
        path = "M" + "L".join(f"{X(i):.1f},{Y(y):.1f}" for i, y in enumerate(v) if y is not None)
        s.append(f'<path d="{path}" fill="none" stroke="var(--{color})" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"{extra}/>')
        ends.append((Y(v[-1]), name, v[-1], color))
    ends.sort()
    at = [y for y, *_ in ends]
    for k in range(1, len(at)):  # labels never lie on each other ...
        at[k] = max(at[k], at[k - 1] + 31)
    over = max(0.0, at[-1] + 16 - (H - bottom))  # ... nor below the chart
    for k in range(len(at) - 1, -1, -1):
        at[k] = min(at[k], (H - bottom - 16 if k == len(at) - 1 else at[k + 1] - 31)) if over else at[k]
    for (y, name, v, color), label in zip(ends, at):
        s.append(f'<circle cx="{X(len(first)):.1f}" cy="{y:.1f}" r="4" fill="var(--{color})" stroke="var(--surface)" stroke-width="2"/><text x="{X(len(first)) + 11:.1f}" y="{label - 1:.1f}">{name}</text>'
                 f'<text class="n" x="{X(len(first)) + 11:.1f}" y="{label + 13:.1f}">{bp(v)}</text>')
    w = (W - left - right) / len(first)
    for i, r in enumerate(first, 1):
        what = ("The rule " if r["group"] == "rule" else "The control ") + bp(float(r["net_bp"])) if r["net_bp"] else "No trade"
        so_far = f"So far: rule {bp(own[i])}, control {bp(other[i])}" + (f", stopping line {bp(limit[i])}" if limit[i] is not None else "")
        s.append(f'<g><rect class="hit" x="{X(i) - w / 2:.1f}" y="{top}" width="{w:.1f}" height="{H - top - bottom}"/><title>{day(D.date.fromisoformat(r["session"]), True)}\n{what}\n{so_far}</title></g>')
    legend = "".join(f'<span><i style="border-color:var(--{c});{"border-top-style:dashed" if x else ""}"></i>{n}</span>' for n, _, c, x in reversed(lines))
    return f'<div class="box"><div class="legend">{legend}</div><svg viewBox="0 0 {W} {H}" role="img" aria-label="Running sums after costs in bp, session by session. The figures are in the table below.">{"".join(s)}</svg></div>'


def spans(waiting: dict) -> list:
    """Sessions that wait for the same reason, one after the other, together: [first, last, why, how many]."""
    out = []
    for d, why in sorted(waiting.items()):
        if out and out[-1][2] == why:
            out[-1][1], out[-1][3] = d, out[-1][3] + 1
        else:
            out.append([d, d, why, 1])
    return out


def clicks(gone: list) -> str:
    """What to press in Strata and in Finder, and what more when days in the middle are missing."""
    more = ""
    if gone:
        which = ", ".join(day(d, week=False) for d in gone[:4]) + (" and more" if len(gone) > 4 else "")
        more = (f"<li>Collect now goes on after the last stored session. It does not come back for {which}. For {'that day' if len(gone) == 1 else 'those days'} choose <b>Data</b>, then <b>Get more</b>, then <b>One source at a time, with the dates you choose</b>. "
                f"Beside Alpaca Market Data press <b>Choose</b>. Set What to 1-minute stock bars, Symbols to QQQ, From to {day(gone[0], week=False)} and To to {day(gone[-1], week=False)}, and press <b>Download</b>.</li>")
    return ("<ol><li>In Strata choose <b>Data</b>, then <b>Collector</b>, and press <b>Collect now</b>. QQQ has to be among the watch-list symbols there, and “Prices every” has to include 1 minute. "
            f"With “Collect after each close” switched on, Strata does this by itself while it is open.</li>{more}"
            f"<li>When it has finished, double-click <b>{BUTTON}</b> in the folder research/V15/forward. A Terminal window shows for a few seconds; it can be closed. This page opens again.</li></ol>")


def page(rule, lines, now, place, trouble, new, waiting, shut, early, unchecked, gone, ahead) -> str:
    fz, terms, begin = rule["frozen"], rule["terms"], D.date.fromisoformat(rule["frozen"]["first_session"])
    cal, date = Calendar(rule["calendar"]), lambda r: D.date.fromisoformat(r["session"])
    recorded = [r for r in lines if r["kind"] == "first"]
    first, latest, revised = sorted(recorded, key=lambda r: r["session"]), {r["session"]: r for r in lines}, [r for r in lines if r["kind"] == "revised"]
    nets = {g: [float(r["net_bp"]) for r in first if r["group"] == g and r["net_bp"]] for g in ("rule", "control")}
    total, n, need = sum(nets["rule"]), len(nets["rule"]), int(number(terms["minimum_trades"]) or 0)
    law = next((s for s in terms["stopping"] if s["measure"] == "sum" and not unset(s)), None)
    line, begins = (lambda k: line_at(law, k)) if law else None, int(law.get("from", 1)) if law else 1
    met, dates = judge(recorded, waiting, terms), sorted(D.date.fromisoformat(x) for x in terms["review_dates"] if not unset(x))
    today = now.astimezone(PT).date()
    past, coming = [d for d in dates if d < today], [d for d in dates if d >= today]
    fixed = D.datetime.fromisoformat(fz["frozen_at"].replace(" Pacific", ""))
    o = []
    if rule.get("test_copy"):
        o.append('<div class="bar">TEST COPY on old prices. Nothing on this page belongs to the record.</div>')
    if trouble:
        o.append(f'<div class="bar bad" role="alert">{esc(trouble)}</div>')
    o.append(f'<main><p class="kicker">Followed on paper, not proven. The rule was fixed on {day(fixed, week=False)} at {clock(fixed.hour * 60 + fixed.minute + 180 - OPEN)} Pacific. Nothing is traded here.</p><h1>{esc(fz["name"])}</h1>')
    if any(then == "stop" for then, _ in met):
        chip = ("crit", "Stopped: it failed its test on paper")
    elif met:
        chip = ("crit", "It cannot be judged")
    elif not first:
        chip = ("ref", "Waiting for its first session")
    elif need and n >= need:
        chip = ("warn", "Enough trades: time to judge it")
    else:
        chip = ("s1", "Being counted")
    o.append(f'<p class="chip" style="--c:var(--{chip[0]})">{chip[1]}</p>')
    if first:
        o.append(f'<p class="say">After {count(len(first), "session")} the rule has made {count(n, "trade")}: <b>{bp(total)}</b> after costs. That is {money(total)} if every trade had been $10,000. '
                 f'The control, all other breaks of the same band, made {bp(sum(nets["control"]))} in {count(len(nets["control"]), "trade")}.</p>')
    else:
        o.append(f'<p class="say">Nothing is counted yet. The first session that counts is {day(begin, True)}; it ends at {clock(cal.minutes(begin))} Pacific. What the rule would have done on earlier days is neither worked out nor shown.</p>')
    o += [f"<p><b>{esc(w)}</b></p>" for _, w in met]
    if early:
        o.append(f"<p>Strata's prices were found. {count(len(early), 'session')} the rule needs before its first one {'is' if len(early) == 1 else 'are'} not stored whole yet: {', '.join(day(d, week=False) for d in early[:6])}{' and more' if len(early) > 6 else ''}. This brings {'it' if len(early) == 1 else 'them'}:</p>{clicks(gone)}")
    elif early is not None:
        o.append("<p>Strata's prices were found, and every earlier session the rule needs so far is stored.</p>")
    must = "had" if today >= begin else "have"
    if unset(terms):
        o.append(f'<p><span class="fill">Not finished: some terms of the test are not filled in yet (rule.json, the places marked FILL). They {must} to be fixed before {day(begin)}.</span></p>')
    if any(r["terms"] != stamp(terms) for r in lines):
        o.append('<p><span class="fill">The terms of the test were changed after sessions had been recorded.</span></p>')

    fig = lambda b, t, small="", w=False: f'<div><b class="{"w" if w else ""}">{b}</b><span>{t}</span><small>{small}</small></div>'  # noqa: E731
    mean = lambda v: f"{bp(sum(v) / len(v))} a trade" if v else "no trade yet"  # noqa: E731
    gap = '<span class="fill">not filled in</span>'
    level = line(n) if line and n >= max(1, begins) else None
    if level is not None:
        stop_fig = fig(bp(level), "stopping line now", f"the sum is {abs(total - level):,.1f} bp {'above' if total >= level else 'below'} it")
    else:
        stop_fig = fig("none yet" if law else gap, "stopping line", f"it begins with trade {max(1, begins)}" if law else "", True)
    o.append('<div class="figs">' + "".join([
        fig(bp(total) if n else "0", "the rule so far, after costs", mean(nets["rule"])),
        fig(f"{n} of {need}" if need else n, "trades so far of those needed" if need else "trades so far", "" if need else f"number needed: {gap}"),
        stop_fig,
        fig(bp(sum(nets["control"])) if nets["control"] else "0", "the control so far, after costs", mean(nets["control"])),
        fig(day(coming[0], week=False) if coming else gap if unset(terms["review_dates"]) else "none left", "next review", "", True),
        fig(day(date(first[-1]), week=False) if first else "none yet", "last session counted", f"The next one, {day(ahead)}, can be counted from {clock(cal.minutes(ahead) + int(AFTER_CLOSE.seconds / 60))} on", True)]) + "</div>")
    o.append('<p class="small">1 bp is one hundredth of one percent: $1 on $10,000. All times are Pacific.</p>')
    if first:
        o.append(f"<h2>Running sum against the stopping line</h2>{chart(first, line, begins)}" + ("" if law else '<p class="small">No stopping line is drawn: it is not filled in yet.</p>'))

    if first or waiting:
        o.append("<h2>Sessions that are not counted yet</h2>")
        if waiting:
            o.append("<p>They are missing, not zero. Each is added as soon as its prices are here.</p><ul>")
            for x, y, why, k in spans(waiting):
                which = day(x, True) if k == 1 else f"{count(k, 'session')}, {day(x, True)} to {day(y, True)}"
                o.append(f"<li><b>{which}</b>: {esc(why)}.</li>")
            o.append(f"</ul>{clicks(gone)}")
        else:
            o.append(f"<p>None. Every session that is over is counted. To add the next one:</p>{clicks(gone)}")
        if shut:
            o.append(f'<p class="small">No session on {", ".join(day(d, True) for d in shut)}: neither source has a price for it although both have the days around it, so the exchange was closed.</p>')
        if unchecked:
            o.append(f'<p class="small">{count(len(unchecked), "recorded session")} could not be checked again, because not all prices behind {"it" if len(unchecked) == 1 else "them"} are stored any more. What was recorded stays.</p>')

    if first:
        run, rows = {"rule": 0.0, "control": 0.0}, []
        for r in first:
            cells = {"rule": "", "control": ""}
            if r["net_bp"]:
                run[r["group"]] += float(r["net_bp"])
                cells[r["group"]] = f"{bp(float(r['net_bp']))}<small>{bp(run[r['group']])} so far</small>"
            notes = [f"{count(int(r['minutes_without_price']), 'minute')} without a price"] if r["minutes_without_price"] != "0" else []
            notes += ["corrected afterwards, see below"] if latest[r["session"]]["kind"] == "revised" else []
            rows.append(f'<tr class="{r["group"].split()[0]}"><td class="d">{date(r):%a} {day(date(r), week=False)}</td><td>{esc(told(r))}{"".join(f"<small>{x}</small>" for x in notes)}</td><td class="r">{cells["rule"]}</td><td class="r">{cells["control"]}</td></tr>')
        rows.reverse()
        table = lambda x: f'<div class="tw"><table><thead><tr><th>Session</th><th>What happened</th><th class="r">The rule</th><th class="r">The control</th></tr></thead><tbody>{"".join(x)}</tbody></table></div>'  # noqa: E731
        o.append("<h2>What happened in each session</h2>" + table(rows[:40]))
        if len(rows) > 40:
            o.append(f"<details><summary>{count(len(rows) - 40, 'earlier session')}</summary>{table(rows[40:])}</details>")
    if revised:
        after = sum(float(r["net_bp"]) for r in latest.values() if r["group"] == "rule" and r["net_bp"])
        o.append(f"<h2>Corrected afterwards</h2><p>Something behind these sessions changed after they were recorded. The first line goes on counting, the new one stands beside it in record.csv. With the corrected lines the rule would stand at {bp(after)} instead of {bp(total)}.</p><ul>")
        for r in revised:
            result = f" After costs: {bp(float(r['net_bp']))}." if r["net_bp"] else ""
            o.append(f"<li><b>{day(date(r), True)}</b>, seen {day(D.date.fromisoformat(r['written_pacific'][:10]), week=False)}: {esc(r['remark'])}. {esc(told(r))}{result}</li>")
        o.append("</ul>")
    if past and first:
        o.append("<h2>Reviews that are due or done</h2><ul>")
        for d in past:
            v, c = ([float(r["net_bp"]) for r in first if r["group"] == g and r["net_bp"] and date(r) <= d] for g in ("rule", "control"))
            o.append(f"<li><b>{day(d, week=False)}</b>: until then {count(len(v), 'trade')} of the rule, {bp(sum(v))}, and {count(len(c), 'trade')} of the control, {bp(sum(c))}.</li>")
        o.append("</ul>")

    said = lambda x: f'<span class="fill">{esc(x)}</span>' if unset(x) else esc(x)  # noqa: E731
    o.append("<h2>The rule in words</h2><ol>" + "".join(f"<li>{esc(w)}</li>" for w in rule["words"]) + f'</ol><p><b>The control.</b> {esc(fz["benchmark"]["control"])}</p>')
    o.append(f'<h2>How it is judged</h2><p>{said(terms["expectation"])}</p><ul><li>Trades needed: {said(terms["minimum_trades"])}</li>')
    o.append("<li>Reviews: " + ", ".join(said(x) if unset(x) else day(D.date.fromisoformat(x), week=False) for x in terms["review_dates"]) + "</li>")
    for s in terms["stopping"]:
        if unset(s):
            say = '<span class="fill">level not filled in</span>'
        elif s["measure"] == "sum":
            at = f"at {bp(s['below'])}" if not isinstance(s["below"], dict) else "at " + ", ".join(f"{bp(line_at(s, k))} after {k} trades" for k in (10, 30, 60, 100))
            say = f"The line lies {at}. It counts from trade {int(s.get('from', 1))} on."
        elif s["measure"] == "missing_share":
            say = f"More than {100 * s['above']:g}%, counted from {count(int(s.get('from', 1)), 'session')} on."
        else:
            say = f"Level: {bp(s['at_most'])}."
        o.append(f'<li>{esc(s["words"])} {say} Then {"the test is over and the rule has failed" if s["then"] == "stop" else "the test cannot be judged"}.</li>')
    o.append("</ul><p>Sessions are checked in the order in which they were recorded. A session that arrives late cannot undo a stop.</p>"
             "<h2>What this page can and cannot show</h2><ul><li>It shows what the frozen rule would have made on days nobody had seen when it was fixed, at the printed prices less the stated costs.</li>"
             "<li>It cannot show that an order would have been filled at these prices, and a good stretch does not show that it goes on.</li>"
             "<li>A stop is taken at its own price, or at the first price of the minute if that was already worse. In a fast market it can be worse still.</li></ul>")
    o.append(f'<details><summary>Where this comes from</summary><p class="small">Prices: {esc(place)}, read only. Minutes from Alpaca, daily prices and dividends from Yahoo, as in the tests. '
             f'Record: record.csv beside this page, {count(len(lines), "line")}, each chained to the one before; a run adds lines and changes none. {esc(frozen_program(rule))}</p>'
             f'<p class="small mono">frozen program {FROZEN_PROGRAM}<br>rule {stamp(fz)}, terms {stamp(terms)}, this program {MINE}</p></details>'
             f'<p class="small">Written {day(today, True)}, {now.astimezone(PT).strftime("%I:%M %p").lstrip("0").lower()} Pacific. {count(len(new), "line")} added to the record in this run.</p></main>')
    csp = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'"
    return ('<!doctype html>\n<html lang="en"><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="' + csp + '"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">'
            '<title>The gap rule on paper</title><link rel="icon" href="data:,"><style>' + CSS + "</style></head>\n<body>" + "\n".join(o) + "</body></html>\n")


MINE = hashlib.sha256(Path(__file__).resolve().read_bytes()).hexdigest()[:12]


# ------------------------------------------------------------------------------------------------ one run
def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("--home", type=Path, default=HERE.parents[2], help="Strata's folder")
    a.add_argument("--now", help="test copies only: YYYY-MM-DDTHH:MM, Pacific")
    a = a.parse_args()
    with open(HERE / ".lock", "a+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Stop("It is running already. Wait until the other window has finished.") from None
        rule = read_rule()
        if a.now and not rule.get("test_copy"):
            raise Stop("--now is for a test copy only.")
        now = D.datetime.fromisoformat(a.now).replace(tzinfo=PT) if a.now else D.datetime.now(UTC)
        cal, first, today = Calendar(rule["calendar"]), D.date.fromisoformat(rule["frozen"]["first_session"]), now.astimezone(NY).date()
        raw, lines, broken, back = read_record()
        if back:
            put(RECORD, raw)
        due = [d for d in cal.sessions(first, today) if cal.over(d, now)]
        trouble, new, done, waiting, shut, early, gone, place = broken, [], {}, {}, [], None, [], "not found"
        try:
            folder = find_library(a.home)
            place = tilde(folder)
            lib = load(folder, cal, first, today)
            gone = left_out(lib, cal)
            if due:
                done, waiting, shut = work_out(lib, cal, first, now)
                if not broken:
                    new = add_lines(raw, lines, done, lib, cal, {"rule": stamp(rule["frozen"]), "terms": stamp(rule["terms"]), "program": MINE}, now)
                    lines += new
            else:
                early = not_ready(lib, cal, first, now)
        except Stop as e:
            trouble = broken or str(e)
            waiting = {d: "could not be looked at, see the top of the page" for d in due}
        have = {r["session"] for r in lines}
        waiting |= {d: "is not added as long as the record is not in order" for d in done if d.isoformat() not in have}
        unchecked = [d for d in waiting if d.isoformat() in have]
        waiting = {d: why for d, why in waiting.items() if d.isoformat() not in have}
        ahead = next(d for d in cal.sessions(max(first, today), max(first, today) + 15 * DAY) if not cal.over(d, now))
        put(PAGE, page(rule, lines, now, place, trouble, new, waiting, shut, early, unchecked, gone, ahead))
    if back:
        print("record.csv was gone. It was put back from its copy.")
    print(trouble or f"{count(len(new), 'line')} added to the record. {count(len(waiting), 'session')} missing.")


if __name__ == "__main__":
    try:
        main()
    except Stop as e:
        print(e)
        sys.exit(2)

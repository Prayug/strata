"""Independent trade-by-trade recalculation of six options backtests from the raw Parquet of the sandbox store.

No import of strata. Conventions followed are the STATED ones (docs/PLAN_BACKTEST.md sections 3-7, 11):
  * recorded price of a contract at minute T = close of its last one-minute trade bar that ENDED by T (bar start <= T-1),
    at most 300 seconds old (age measured from the bar's end: bar start >= T-6).  The print's start minute is kept so the
    other reading (bar start >= T-5) can be told apart.
  * underlying price at T = close of the last underlying one-minute bar with start minute < T.
  * atm = the listed strike (index rows of that session, expiration and right, any status) nearest the underlying price.
  * fill = print * (1 +/- 3%) ; commission $0.70 a contract each time bought or sold; none and no slippage on settlement.
  * time exit at T: at T if every leg has a recent print, else the first later minute of the session at which every leg
    has one; a leg still open at the close of its expiration day is settled at intrinsic value against the official close.
  * target / stop: per unit against the entry premium at the fills, looked at once a minute at the closing fills.
  * no entry on a session the store marks partial; no entry when the expiration is not in the index for that session.
Writes mine_<n>.parquet (trades) and mine_<n>_skips.json.
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

import polars as pl

BASE = Path("<scratch>/sandbox/recompute-backtests/market/datasets")
OUT = Path("<scratch>/findings/recompute-backtests")
COMM = 0.70
SLIP = 0.03
CAPITAL = 100_000.0
EARLY = {dt.date(2024, 7, 3), dt.date(2024, 11, 29), dt.date(2024, 12, 24), dt.date(2025, 7, 3), dt.date(2025, 11, 28),
         dt.date(2025, 12, 24), dt.date(2026, 11, 27), dt.date(2026, 12, 24)}


class Sym:
    def __init__(self, sym: str):
        self.sym = sym
        self.ob = BASE / f"alpaca/{sym}/options/trade/1m/v1"
        idx = pl.read_parquet(self.ob / "index.parquet")
        self.idx: dict[dt.date, pl.DataFrame] = {k[0]: v for k, v in idx.partition_by("date", as_dict=True).items()}
        self.partial = {dt.date.fromisoformat(k) for k in json.load(open(self.ob / "sessions.json"))}
        files = sorted((BASE / f"alpaca/{sym}/underlying/trade/1m/v1/data").glob("*.parquet"))
        und = pl.concat([pl.read_parquet(p) for p in files if p.stem >= "2024"])
        und = und.with_columns(ny=pl.col("ts").dt.convert_time_zone("America/New_York"))
        und = und.with_columns(date=pl.col("ny").dt.date(),
                               m=(pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32)))
        und = und.filter((pl.col("m") >= 570) & (pl.col("m") < 960)).sort("ts")
        self.und: dict[dt.date, list[tuple[int, float]]] = {}
        for k, v in und.partition_by("date", as_dict=True).items():
            self.und[k[0]] = list(zip(v["m"].to_list(), [round(x, 4) for x in v["close"].to_list()]))
        daily = pl.read_parquet(BASE / f"yahoo/{sym}/underlying/trade/1d/v1/data/daily.parquet")
        self.daily = {d: round(c, 4) for d, c in zip(daily["date"].to_list(), daily["close"].to_list()) if c is not None}
        self.sessions = sorted(d for d in self.und if d in self.daily)
        self._day_cache: dict[dt.date, dict[str, list[tuple[int, float]]]] = {}
        self.opt_dates = sorted(dt.date.fromisoformat(p.stem) for p in (self.ob / "data").glob("*/*.parquet"))

    def close_minute(self, d: dt.date) -> int:
        return 780 if d in EARLY else 960

    def und_price(self, d: dt.date, T: int) -> float | None:
        last = None
        for m, c in self.und.get(d, []):
            if m < T:
                last = c
            else:
                break
        return last

    def day(self, d: dt.date) -> dict[str, list[tuple[int, float]]]:
        """occ -> [(start minute, close)] for one session, regular hours only."""
        if d in self._day_cache:
            return self._day_cache[d]
        p = self.ob / "data" / str(d.year) / f"{d.isoformat()}.parquet"
        out: dict[str, list[tuple[int, float]]] = {}
        if p.exists():
            df = pl.read_parquet(p, columns=["ts", "occ", "close"]).with_columns(ny=pl.col("ts").dt.convert_time_zone("America/New_York"))
            df = df.with_columns(m=(pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32)),
                                 dd=pl.col("ny").dt.date()).filter(pl.col("dd") == d).sort("occ", "ts")
            for occ, m, c in zip(df["occ"].to_list(), df["m"].to_list(), df["close"].to_list()):
                out.setdefault(occ, []).append((m, c))
        if len(self._day_cache) > 3:
            self._day_cache.pop(next(iter(self._day_cache)))
        self._day_cache[d] = out
        return out

    def recorded(self, d: dt.date, occ: str, T: int, max_age_min: int = 5) -> tuple[float, int] | None:
        """(price, bar start minute) of the last bar ended by T whose end is at most max_age_min minutes before T."""
        best = None
        for m, c in self.day(d).get(occ, []):
            if m + 1 <= T:
                best = (c, m)
            else:
                break
        if best is None or T - (best[1] + 1) > max_age_min:
            return None
        return best

    def listed(self, d: dt.date, exp: dt.date, right: str) -> pl.DataFrame:
        ix = self.idx.get(d)
        if ix is None:
            return pl.DataFrame()
        return ix.filter((pl.col("expiration") == exp) & (pl.col("right") == right))

    def atm(self, d: dt.date, exp: dt.date, right: str, S: float) -> tuple[float, str, bool] | None:
        ls = self.listed(d, exp, right)
        if ls.is_empty():
            return None
        strikes = sorted(set(zip(ls["strike"].to_list(), ls["occ"].to_list())))
        dist = sorted((abs(k - S), k, occ) for k, occ in strikes)
        tie = len(dist) > 1 and abs(dist[0][0] - dist[1][0]) < 1e-9
        return dist[0][1], dist[0][2], tie

    def occ_at(self, d: dt.date, exp: dt.date, right: str, strike: float) -> str | None:
        ls = self.listed(d, exp, right).filter((pl.col("strike") - strike).abs() < 1e-9)
        return None if ls.is_empty() else ls["occ"][0]

    def next_session(self, d: dt.date) -> dt.date | None:
        i = self.sessions.index(d)
        return self.sessions[i + 1] if i + 1 < len(self.sessions) else None


def buy_fill(p: float) -> float:
    return p * (1 + SLIP)


def sell_fill(p: float) -> float:
    return max(p * (1 - SLIP), 0.0)


def exit_legs(S: Sym, d: dt.date, legs: list[dict], T: int, expiring: bool) -> dict:
    """Close every leg together at T, or at the first later minute at which each has a recent print; else settle."""
    C = S.close_minute(d)
    for t in range(T, C + 1):
        if expiring and t == C and t != T:
            break  # a waiting exit that reaches the close of the expiration day is a settlement
        if expiring and t == C and t == T:
            break  # an exit AT the close of the expiration day is that expiration
        got = [S.recorded(d, lg["occ"], t) for lg in legs]
        if all(g is not None for g in got):
            kind = "on_time" if t == T and all(t - (g[1] + 1) < 1 for g in got) else ("older_trade" if t == T else "delayed")
            return {"t": t, "prints": [g[0] for g in got], "print_m": [g[1] for g in got], "kind": kind, "settled": False}
    if expiring:
        off = S.daily[d]
        vals = []
        for lg in legs:
            v = max(off - lg["strike"], 0.0) if lg["right"] == "C" else max(lg["strike"] - off, 0.0)
            vals.append(v if v >= 0.01 else 0.0)
        return {"t": C, "prints": vals, "print_m": [None] * len(legs), "kind": "settlement", "settled": True, "official": off}
    # not expiring: last trade of the session however old, if every leg traded that session
    got = []
    for lg in legs:
        b = S.day(d).get(lg["occ"], [])
        got.append((b[-1][1], b[-1][0]) if b else None)
    if all(g is not None for g in got):
        return {"t": C, "prints": [g[0] for g in got], "print_m": [g[1] for g in got], "kind": "older_trade", "settled": False}
    return {"t": None, "prints": None, "print_m": None, "kind": "carried", "settled": False}


def pnl_of(legs: list[dict], entry_prints: list[float], ex: dict) -> dict:
    """Per-unit cash at the fills, slippage and commissions; legs carry side (+1 buy, -1 sell)."""
    entry_cash = 0.0
    exit_cash = 0.0
    comm = 0.0
    slip = 0.0
    efills, xfills = [], []
    for lg, pe, px in zip(legs, entry_prints, ex["prints"]):
        if lg["side"] > 0:
            ef = buy_fill(pe)
            xf = px if ex["settled"] else sell_fill(px)
            entry_cash -= ef * 100
            exit_cash += xf * 100
        else:
            ef = sell_fill(pe)
            xf = px if ex["settled"] else buy_fill(px)
            entry_cash += ef * 100
            exit_cash -= xf * 100
        comm += COMM + (0.0 if ex["settled"] else COMM)
        slip += abs(ef - pe) * 100 + (0.0 if ex["settled"] else abs(xf - px) * 100)
        efills.append(ef)
        xfills.append(xf)
    return {"entry_cash": entry_cash, "exit_cash": exit_cash, "commissions": comm, "slippage": slip,
            "pnl": entry_cash + exit_cash - comm, "entry_fills": efills, "exit_fills": xfills}


def run_single(S: Sym, right: str, T_in: int, T_out: int, stop: float | None = None, target: float | None = None) -> tuple[list[dict], dict]:
    """Buy the at-the-money 0DTE option at T_in, sell at T_out (same session); optional premium stop / target in percent."""
    trades, skips = [], {}
    first, last = S.opt_dates[0], S.opt_dates[-1]
    for d in S.sessions:
        if d < first or d > last:
            continue

        def skip(why: str) -> None:
            skips.setdefault(why, []).append(d.isoformat())

        C = S.close_minute(d)
        if T_in >= C:
            skip("entry time not on early close"); continue
        if T_out > C:
            skip("exit time not on early close"); continue
        if d in S.partial:
            skip("partial session"); continue
        if d not in S.idx:
            skip("no option data for session"); continue
        if S.listed(d, d, right).is_empty():
            skip("no 0DTE expiration in index"); continue
        px = S.und_price(d, T_in)
        if px is None:
            skip("no underlying price"); continue
        k, occ, tie = S.atm(d, d, right, px)
        rec = S.recorded(d, occ, T_in)
        if rec is None:
            skip("chosen contract not traded in 5 min before entry"); continue
        leg = {"occ": occ, "strike": k, "right": right, "side": +1}
        ef = buy_fill(rec[0])
        reason = "time"
        ex = None
        if stop is not None or target is not None:
            for t in range(T_in + 1, T_out + 1):
                r = S.recorded(d, occ, t)
                if r is None:
                    continue
                gain = sell_fill(r[0]) - ef
                if target is not None and gain >= ef * target / 100 - 1e-9:
                    ex = {"t": t, "prints": [r[0]], "print_m": [r[1]], "kind": "on_time" if r[1] == t - 1 else "older_trade", "settled": False}
                    reason = "target"; break
                if stop is not None and -gain >= ef * stop / 100 - 1e-9:
                    ex = {"t": t, "prints": [r[0]], "print_m": [r[1]], "kind": "on_time" if r[1] == t - 1 else "older_trade", "settled": False}
                    reason = "stop"; break
        if ex is None:
            ex = exit_legs(S, d, [leg], T_out, expiring=True)
            if ex["settled"]:
                reason = "expiration"
        pn = pnl_of([leg], [rec[0]], ex)
        trades.append({"date": d, "occ": occ, "expiration": d, "strike": k, "right": right, "und_at_entry": px, "atm_tie": tie,
                       "entry_min": T_in, "entry_print": rec[0], "entry_print_min": rec[1], "entry_fill": pn["entry_fills"][0],
                       "exit_date": d, "exit_min": ex["t"], "exit_print": ex["prints"][0], "exit_print_min": ex["print_m"][0],
                       "exit_fill": pn["exit_fills"][0], "exit_kind": ex["kind"], "exit_reason": reason,
                       "commissions": pn["commissions"], "slippage": pn["slippage"], "pnl": pn["pnl"]})
    return trades, skips


def run_next_session_call(S: Sym, T_in: int, T_out: int) -> tuple[list[dict], dict]:
    """Buy the at-the-money call expiring on the NEXT session at T_in; sell at T_out on that next session. max_open 1."""
    trades, skips = [], {}
    first, last = S.opt_dates[0], S.opt_dates[-1]
    for d in S.sessions:
        if d < first or d > last:
            continue

        def skip(why: str) -> None:
            skips.setdefault(why, []).append(d.isoformat())

        C = S.close_minute(d)
        if T_in >= C:
            skip("entry time not on early close"); continue
        d1 = S.next_session(d)
        if d1 is None or d1 > last:
            skip("position would still be open when stored prices end"); continue
        if d in S.partial:
            skip("partial session"); continue
        if d not in S.idx:
            skip("no option data for session"); continue
        if S.listed(d, d1, "C").is_empty():
            skip("next-session expiration not in index"); continue
        px = S.und_price(d, T_in)
        k, occ, tie = S.atm(d, d1, "C", px)
        rec = S.recorded(d, occ, T_in)
        if rec is None:
            skip("chosen contract not traded in 5 min before entry"); continue
        leg = {"occ": occ, "strike": k, "right": "C", "side": +1}
        in_index_next = occ in set(S.idx.get(d1, pl.DataFrame({"occ": []}))["occ"].to_list())
        ex = exit_legs(S, d1, [leg], T_out, expiring=True)
        pn = pnl_of([leg], [rec[0]], ex)
        trades.append({"date": d, "occ": occ, "expiration": d1, "strike": k, "right": "C", "und_at_entry": px, "atm_tie": tie,
                       "entry_min": T_in, "entry_print": rec[0], "entry_print_min": rec[1], "entry_fill": pn["entry_fills"][0],
                       "exit_date": d1, "exit_min": ex["t"], "exit_print": ex["prints"][0], "exit_print_min": ex["print_m"][0],
                       "exit_fill": pn["exit_fills"][0], "exit_kind": ex["kind"], "exit_reason": "expiration" if ex["settled"] else "time",
                       "commissions": pn["commissions"], "slippage": pn["slippage"], "pnl": pn["pnl"], "pair_in_index_on_exit_day": in_index_next})
    return trades, skips


def run_two_leg(S: Sym, T_in: int, T_out: int, second: str) -> tuple[list[dict], dict]:
    """second = 'straddle': buy atm call + buy put at the same strike.  second = 'spread5': buy atm call, sell call $5 above."""
    trades, skips = [], {}
    first, last = S.opt_dates[0], S.opt_dates[-1]
    for d in S.sessions:
        if d < first or d > last:
            continue

        def skip(why: str) -> None:
            skips.setdefault(why, []).append(d.isoformat())

        C = S.close_minute(d)
        if T_in >= C:
            skip("entry time not on early close"); continue
        if T_out > C:
            skip("exit time not on early close"); continue
        if d in S.partial:
            skip("partial session"); continue
        if d not in S.idx:
            skip("no option data for session"); continue
        if S.listed(d, d, "C").is_empty():
            skip("no 0DTE expiration in index"); continue
        px = S.und_price(d, T_in)
        k, occ, tie = S.atm(d, d, "C", px)
        rec1 = S.recorded(d, occ, T_in)
        if second == "straddle":
            k2, right2, side2 = k, "P", +1
        else:
            k2, right2, side2 = k + 5.0, "C", -1
        occ2 = S.occ_at(d, d, right2, k2)
        if rec1 is None:
            skip("chosen contract not traded in 5 min before entry"); continue
        if occ2 is None:
            skip("second leg strike not listed"); continue
        rec2 = S.recorded(d, occ2, T_in)
        if rec2 is None or (side2 < 0 and rec2[0] <= 0):
            skip("second leg no usable price"); continue
        legs = [{"occ": occ, "strike": k, "right": "C", "side": +1}, {"occ": occ2, "strike": k2, "right": right2, "side": side2}]
        ex = exit_legs(S, d, legs, T_out, expiring=True)
        pn = pnl_of(legs, [rec1[0], rec2[0]], ex)
        trades.append({"date": d, "occ": occ, "occ2": occ2, "expiration": d, "strike": k, "strike2": k2, "und_at_entry": px, "atm_tie": tie,
                       "entry_min": T_in, "entry_print": rec1[0], "entry_print2": rec2[0], "entry_print_min": rec1[1], "entry_print_min2": rec2[1],
                       "entry_fill": pn["entry_fills"][0], "entry_fill2": pn["entry_fills"][1],
                       "exit_date": d, "exit_min": ex["t"], "exit_print": ex["prints"][0], "exit_print2": ex["prints"][1],
                       "exit_print_min": ex["print_m"][0], "exit_print_min2": ex["print_m"][1],
                       "exit_fill": pn["exit_fills"][0], "exit_fill2": pn["exit_fills"][1], "exit_kind": ex["kind"],
                       "exit_reason": "expiration" if ex["settled"] else "time",
                       "commissions": pn["commissions"], "slippage": pn["slippage"], "pnl": pn["pnl"]})
    return trades, skips


def summary(trades: list[dict]) -> dict:
    pn = [t["pnl"] for t in trades]
    by_day: dict[dt.date, float] = {}
    for t in trades:
        by_day[t["exit_date"]] = by_day.get(t["exit_date"], 0.0) + t["pnl"]
    v = CAPITAL
    hi = CAPITAL
    dd = 0.0
    ddp = 0.0
    for d in sorted(by_day):
        v += by_day[d]
        if hi - v > dd:
            dd = hi - v
        if (hi - v) / hi * 100 > ddp:
            ddp = (hi - v) / hi * 100
        hi = max(hi, v)
    return {"trades": len(pn), "winners": sum(1 for x in pn if x > 0), "losers": sum(1 for x in pn if x < 0),
            "net_pnl": round(sum(pn), 2), "commissions": round(sum(t["commissions"] for t in trades), 2),
            "slippage": round(sum(t["slippage"] for t in trades), 2), "max_drawdown_dollars": round(dd, 2),
            "max_drawdown_percent": round(ddp, 4), "best": round(max(pn), 2) if pn else None, "worst": round(min(pn), 2) if pn else None}


def save(n: int, trades: list[dict], skips: dict) -> None:
    pl.DataFrame(trades, infer_schema_length=None).write_parquet(OUT / f"mine_{n}.parquet")
    s = summary(trades)
    json.dump({"summary": s, "skips": {k: {"count": len(v), "dates": v} for k, v in skips.items()}}, open(OUT / f"mine_{n}_skips.json", "w"), indent=1)
    print(n, s, {k: len(v) for k, v in skips.items()}, flush=True)


if __name__ == "__main__":
    which = set(sys.argv[1:]) or {"1", "2", "3", "4", "5", "6"}
    spy = Sym("SPY") if which & {"1", "3", "4", "5"} else None
    qqq = Sym("QQQ") if which & {"2", "6"} else None
    if "1" in which:
        save(1, *run_single(spy, "C", 575, 635))
    if "3" in which:
        save(3, *run_single(spy, "C", 575, 635, stop=25, target=50))
    if "4" in which:
        save(4, *run_next_session_call(spy, 900, 600))
    if "5" in which:
        save(5, *run_two_leg(spy, 600, 900, "straddle"))
    if "2" in which:
        save(2, *run_single(qqq, "P", 575, 635))
    if "6" in which:
        save(6, *run_two_leg(qqq, 600, 840, "spread5"))

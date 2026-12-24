"""A research record of the owner's own beside a closed one.

The lab's record can be closed: `python -m strata.lab merge` puts several teams' registries together into one folder that is read and never added to. What is
asked after that, by the owner or by the assistant for them, goes into `<data>/lab-own`: the same files, the same chained lines and the same protocol in a folder
of its own. The closed folder is never written.

It is not a fresh start. Whoever asks has read what the closed record found, so everything the protocol counts is counted over both records together:

  - the number of rules tried (distinct configurations: one tried in both records is one), which the deflated Sharpe ratio is worked out with;
  - the candidates: for the Benjamini-Hochberg step, for "at most three per idea" and for "one configuration is one candidate";
  - the final test years: a candidate whose configuration, parameter family or trades had its holdout evaluated in the closed record finds it spent here;
    so does one that takes nearly the same trades (`NEARLY` of either's): one more filter, and an exit five minutes later, do not make a rule whose final
    years were seen a new one.

`Beside` is that registry and `OwnLab` the lab that works on it; the functions below say which record holds what. This file lives outside `strata/lab` because
every evaluation is stamped with a hash of that folder's files.
"""
from __future__ import annotations

import json
import os
import re
from collections.abc import Callable
from typing import Any

import numpy as np

from strata.lab import investigate as I
from strata.lab.registry import CHAINED, Registry
from strata.lab.stats import per_day_sharpe

NAME = "your own record"
NEARLY = 0.8      # of the trades of one of two rules: from here on the final years of one say what those of the other would
ALIKE = 0.95      # correlation of what two rules made on the days both traded: from here on they hold the same position but for a few minutes


def _ends_whole(f) -> bool:
    """Whether the last line of a file has its end (a file that is not there, or empty, has no line without one)."""
    if not f.exists() or not f.stat().st_size:
        return True
    with open(f, "rb") as fh:
        fh.seek(-1, os.SEEK_END)
        return fh.read(1) == b"\n"


class Beside(Registry):
    """A registry that can be added to, read together with a closed one: the lines of both, new lines only here."""

    def __init__(self, path, closed: Registry):
        super().__init__(path)
        self.closed = closed
        self._closed_lines: dict[str, list[dict]] = {}
        merged = closed.program or {}
        # what a finding says its counts were taken over (leaderboard.program_adjustment)
        self.program = {**merged, "sources": [*(merged.get("sources") or []), {"name": NAME, "path": str(self.path)}]}
        self._merge_writing = True  # the record that takes no lines is `closed`, not this one
        self._memo = _Kept(self)
        self.dates: Callable[[str, str], list[str] | None] = lambda fingerprint, split: None  # the sessions a vector's values belong to (OwnLab.calendar)
        self._common: dict[tuple[str, str], tuple[int, int, int] | None] = {}
        self._near: tuple[int, dict[str, dict], dict[str, dict], list[dict], dict[str, dict]] | None = None
        self._mend()

    def _mend(self) -> None:
        """A line that was being written when the Mac went down is not a line. It is set aside (`registry.jsonl.cut`) and the record ends with the last whole one; until
        then every page of the lab stopped at it. Nothing is lost: an evaluation is told only after its line is on the disk."""
        for f in (self.path / name for name in CHAINED):
            if _ends_whole(f):
                continue
            with self._locked():  # not while another program is in the middle of writing one
                raw = f.read_bytes()
                keep = raw.rfind(b"\n") + 1
                if keep == len(raw):
                    continue
                try:
                    json.loads(raw[keep:])
                    with open(f, "ab") as fh:
                        fh.write(b"\n")  # the line is whole, only its end was missing
                except ValueError:
                    with open(f.with_name(f"{f.name}.cut"), "ab") as fh:
                        fh.write(raw[keep:] + b"\n")
                    os.truncate(f, keep)

    def _read(self, name: str) -> list[dict]:
        if name not in self._closed_lines:  # it does not change: read once
            self._closed_lines[name] = self.closed._read(name)
        return [*self._closed_lines[name], *self.mine(name)]

    def mine(self, name: str = "registry.jsonl") -> list[dict]:
        """The lines recorded here, without the closed record's (those carry the team they came from: `team_registry`)."""
        f = self.path / name
        return [json.loads(line) for line in f.read_text().splitlines() if line.strip()] if f.exists() else []

    def vector(self, row: dict | str) -> np.ndarray:
        row = self.get(row) if isinstance(row, str) else row
        return self.closed.vector(row) if row.get("team_registry") else super().vector(row)

    def _vector_folder(self, row: dict) -> Path:
        return self.closed._vector_folder(row) if row.get("team_registry") else super()._vector_folder(row)

    # ------------------------------------------------------------------ nearly the same trades
    def _shared(self, a: dict, b: dict) -> tuple[int, int, int] | None:
        """(trades both took, those of `a`, those of `b`) of two development evaluations: one trade a session at most, the same one when it came to
        the same, or when on all the days both traded they went up and down together (`ALIKE`). None when one of them holds no trades to compare, or
        not the days they belong to, or when one is in dollars (an options plan) and the other in basis points. A day on which neither entered is
        no trade they share: an options plan of an older record holds 0 there, and is read without it (`Registry.trade_vector`)."""
        key = (a["id"], b["id"])
        if key not in self._common:
            try:
                if self.unit_of(a) != self.unit_of(b):  # dollars of an options plan are not basis points of a share rule
                    raise LookupError
                x, y = (self.trade_vector(r) for r in (a, b))  # NaN where nothing was entered: two plans idle on one day did not take the same trade
                if self.provenance(a) != self.provenance(b):   # calculated on other prices or another period: laid side by side by the day
                    days = [self.sessions_of(r) for r in (a, b)]
                    if any(d is None or len(d) != len(v) for d, v in zip(days, (x, y))):
                        raise LookupError
                    all_ = {d: i for i, d in enumerate(sorted({*days[0], *days[1]}))}
                    laid = np.full((2, len(all_)), np.nan)
                    for row, d, v in zip(laid, days, (x, y)):
                        row[[all_[q] for q in d]] = v
                    x, y = laid
                fx, fy = np.isfinite(x), np.isfinite(y)
                both = fx & fy
                same = both & (np.abs(np.nan_to_num(x) - np.nan_to_num(y)) <= 1e-4)
                if both.sum() >= 10 and x[both].std() > 0 and y[both].std() > 0 and np.corrcoef(x[both], y[both])[0, 1] >= ALIKE:
                    same = both
                self._common[key] = (int(same.sum()), int(fx.sum()), int(fy.sum())) if fx.any() and fy.any() else None
            except (KeyError, OSError, LookupError, ValueError, IndexError):
                self._common[key] = None
        return self._common[key]

    def nearly(self, c: dict) -> dict:
        """What a candidate of the owner's shares with the rules whose final years were evaluated before its own: {"overlap": {"family", "team", "shared", "mine",
        "theirs"}} with the one it shares most with, when that is nearly all of either's trades; {"unchecked": [family, ...]} for those whose record holds no
        trades to compare. Only rules of the same instrument and direction can take the same trades."""
        size = len(self.rows())
        if self._near is None or self._near[0] != size:  # worked out once for each state of the record: a page asks for every candidate several times
            ok = [r for r in self.rows() if r.get("status") == "ok"]
            dev = [r for r in ok if r["split"] == "development"]
            self._near = (size, {r["id"]: r for r in dev}, {r["spec_hash"]: r for r in dev}, [r for r in ok if r["split"] == "holdout"], {})
        _, by_id, by_spec, spent, said = self._near
        me = by_id.get(str(c.get("development_evaluation") or ""))
        if me is None:
            return {}
        if me["id"] not in said:
            said[me["id"]] = self._nearest(c, me, by_spec, spent)
        return dict(said[me["id"]])

    def _nearest(self, c: dict, me: dict, by_spec: dict[str, dict], spent: list[dict]) -> dict:
        best, blind = None, []
        for h in spent:
            if h["spec_hash"] == c["spec_hash"]:
                break    # its own final test: what was evaluated later says nothing about it
            other = by_spec.get(h["spec_hash"])
            if _what(h.get("spec")) != _what(c.get("spec")):
                continue
            n = self._shared(me, other) if other else None
            if n is None:
                blind.append(str(h.get("family") or ""))
            elif max(n[0] / n[1], n[0] / n[2]) >= NEARLY and (best is None or n[0] / n[1] > best["shared"] / best["mine"]):
                best = {"family": h.get("family"), "team": h.get("team"), "shared": n[0], "mine": n[1], "theirs": n[2]}
        return {"overlap": best} if best else {"unchecked": list(dict.fromkeys(blind))} if blind else {}

    def candidates(self, family: str | None = None) -> list[dict]:
        out = super().candidates(family)
        for c in out:
            if not c.get("team_registry") and (near := self.nearly(c)):   # those of the closed record stay as they were recorded
                c.update(near, holdout_spent=bool(c.get("holdout_spent")) or "overlap" in near)
        return out

    def register_candidate(self, family: str, spec: dict, team: str, note: str = "") -> dict:
        c = super().register_candidate(family, spec, team, note)
        return next((x for x in self.candidates(family) if x["candidate"] == c["candidate"]), c)

    def _append(self, name: str, rows: list[dict]) -> list[dict]:
        if name == "candidates.jsonl":  # the line that puts it forward says what was known then
            rows = [{**r, "holdout_spent": True, **near} if r.get("event") == "candidate" and "overlap" in (near := self.nearly(r)) else r for r in rows]
        return super()._append(name, rows)

    def _head_ok(self, name: str) -> bool | None:
        return False if self.closed._head_ok(name) is False else super()._head_ok(name)

    def verify(self) -> dict:
        own, closed = Registry(self.path).verify(), self.closed.verify()
        return {**own, "closed": closed, "intact": own["intact"] and closed["intact"]}

    def sharpes(self) -> list[float]:
        """The per-day Sharpe ratio of every distinct intraday configuration that produced returns, in either record."""
        first: dict[str, dict] = {}
        for r in self.rows():
            if r.get("status") == "ok" and r.get("asset") == "underlying":
                first.setdefault(r["spec_hash"], r)
        files: dict[tuple, list[int]] = {}
        for r in first.values():
            files.setdefault((bool(r.get("team_registry")), r["vector"]["file"]), []).append(r["vector"]["index"])
        out: list[float] = []
        for (closed, name), rows in files.items():
            block = np.load((self.closed if closed else self).path / "vectors" / name, mmap_mode="r")
            out.extend(per_day_sharpe(np.asarray(block[i][0], float)) for i in rows)
        return out


def _what(spec: Any) -> tuple:
    """The instrument and the direction of a rule."""
    s = spec if isinstance(spec, dict) else {}
    plan = s.get("plan") if isinstance(s.get("plan"), dict) else {}
    return s.get("kind") == "options_plan", s.get("symbol") or plan.get("symbol"), s.get("side") or s.get("direction") or plan.get("direction")


class _Kept(dict):
    """What the lab's statistics keep while the record has not changed (`stats._memo`). The Sharpe ratios of everything tried are put here by the record itself:
    `stats.program_deflated` would look for a closed record's vectors in this folder."""

    def __init__(self, reg: Beside):
        super().__init__()
        self.reg = reg

    def __contains__(self, key: object) -> bool:
        if not super().__contains__(key) and isinstance(key, tuple) and key and key[0] == "sharpes":
            self[key] = self.reg.sharpes()
        return super().__contains__(key)


class OwnLab(I.Lab):
    """The owner's record beside `closed`: investigations, evaluations and findings go here, on the same prices. Nothing is created until something is asked."""

    def __init__(self, closed: I.Lab):
        super().__init__(closed.root.with_name(f"{closed.root.name}-own"), data=closed.data)
        self.closed = closed

    @property
    def registry(self) -> Beside:
        if self._registry is None:
            self._registry = Beside(self.root, self.closed.registry)
            self._registry.dates = self.calendar
        return self._registry

    def calendar(self, fingerprint: str, split: str) -> list[str] | None:
        return super().calendar(fingerprint, split) or self.closed.calendar(fingerprint, split)


def prices(lab: I.Lab):
    """The stored one-minute prices the lab works on, or the refusal in words where there are none."""
    try:
        return lab.data()
    except LookupError:
        raise I.LabError("refused", "The lab works on one-minute prices of SPY, QQQ and IWM, and none are stored. The Data page gets them.") from None


# ----------------------------------------------------------------------------- which record holds what
def beside(lab: I.Lab) -> OwnLab | None:
    """The owner's record beside this one when this one is closed; None when it can be added to (it is then the owner's own)."""
    if isinstance(lab, OwnLab):
        return lab
    if not lab.read_only():
        return None
    if getattr(lab, "_beside", None) is None:
        lab._beside = OwnLab(lab)
    return lab._beside


def records(lab: I.Lab) -> list[I.Lab]:
    """The records there are, the owner's first. A record of the owner's that nothing was asked in yet is left out."""
    own = beside(lab)
    if own is None:
        return [lab]
    return [own, own.closed] if own.exists() else [own.closed]


def counting(lab: I.Lab) -> Registry:
    """The registry whose counts are the whole search: the owner's beside the closed one, or the only one."""
    return records(lab)[0].registry


def has(lab: I.Lab, finding: Any) -> bool:
    fid = str(finding or "")
    return bool(re.fullmatch(r"[A-Za-z0-9:_-]{1,120}", fid)) and (lab.root / "findings" / f"{fid}.json").exists()


def holding(lab: I.Lab, finding: Any) -> I.Lab:
    """The record that holds this finding; the last one when none does (whoever reads it there says that there is none)."""
    all_ = records(lab)
    return next((x for x in all_ if has(x, finding)), all_[-1])


def with_investigation(lab: I.Lab, inv: str) -> I.Lab:
    all_ = records(lab)
    return next((x for x in all_ if inv in x.investigations()), all_[-1])


def for_action(lab: I.Lab, action: str, args: dict) -> I.Lab:
    """The record one of the assistant's lab actions works on: new research goes to the owner's own; a finding is read where it is."""
    own = beside(lab)
    if own is None:
        return lab
    return holding(lab, args.get("id")) if action == "finding" else own

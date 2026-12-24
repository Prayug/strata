"""A research record of the owner's own beside a closed one.

The lab's record can be closed: `python -m strata.lab merge` puts several teams' registries together into one folder that is read and never added to. What is
asked after that, by the owner or by the assistant for them, goes into `<data>/lab-own`: the same files, the same chained lines and the same protocol in a folder
of its own. The closed folder is never written.

It is not a fresh start. Whoever asks has read what the closed record found, so everything the protocol counts is counted over both records together:

  - the number of rules tried (distinct configurations: one tried in both records is one), which the deflated Sharpe ratio is worked out with;
  - the candidates: for the Benjamini-Hochberg step, for "at most three per idea" and for "one configuration is one candidate";
  - the final test years: a candidate whose configuration, parameter family or trades had its holdout evaluated in the closed record finds it spent here.

`Beside` is that registry and `OwnLab` the lab that works on it; the functions below say which record holds what. This file lives outside `strata/lab` because
every evaluation is stamped with a hash of that folder's files.
"""
from __future__ import annotations

import json
import re
from typing import Any

import numpy as np

from strata.lab import investigate as I
from strata.lab.registry import Registry
from strata.lab.stats import per_day_sharpe

NAME = "your own record"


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

"""The append-only registry of the research protocol.

One folder holds everything a research program did:

  registry.jsonl      one line per evaluation of a configuration on a split (team, family, exact configuration, split,
                      counts, metrics, fingerprints, time). Lines are chained: each carries the hash of the line before
                      it, so a removed or edited line is found by `verify()`. Nothing here is ever rewritten.
  vectors/*.npy       the per-session vectors of those evaluations (float32: net return, net return in excess of the split's
                      average path, and since evidence version 15 a third row, in excess of the average path of EARLIER sessions;
                      an options plan's are dollars of the trades entered, and its second row is NaN: no benchmark is recorded
                      for it), which the family-wise bootstrap needs
  vectors/dates-*.json  the session dates a vector's values belong to (evidence version 15), named by the row (`vector.dates`)
  candidates.jsonl    candidates put forward for validation (at most 3 per family), and their freezing
  access.jsonl        every request to evaluate validation or holdout, allowed or refused
  grids.jsonl         the parameter grids that were run (needed to find a configuration's neighbours)
  findings/*.json     leaderboard records (leaderboard.py)

The evaluator writes the row itself (`strategy.evaluate`, `options.run_plan`): there is no way to get a figure out of the
lab's public functions without a line here.

The holdout lock is a recorded procedure, not a security boundary. Anyone who can read the data folder can read the bars;
what the lab guarantees is that its evaluator refuses holdout for a research role, runs it once per frozen candidate for
the evaluation officer, and leaves a line for every request either way. A registry can be given an officer token
(`set_officer_token`), after which holdout also needs the token.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from contextlib import contextmanager
from datetime import date, datetime, timezone
from datetime import time as clock_time
from pathlib import Path

import numpy as np

from strata.lab import protocol as P

GENESIS = "0" * 16


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Unwritable(ValueError):
    """A value whose text would not say what it is."""


def _written(v):
    """What JSON has no form for, written out in full, or refused. Its text was taken before: a long array prints as "[0 1 2 ... 97 98 99]" and an object as the name
    of its class, so two different ones had one hash and the record held a picture of what was evaluated (the review's a10 and a26)."""
    if isinstance(v, np.generic) and v.dtype.kind in "biuf":
        return v.item()
    if isinstance(v, np.ndarray) and v.dtype.kind in "biufUM":
        return v.astype(str).tolist() if v.dtype.kind == "M" else v.tolist()
    if isinstance(v, (date, clock_time, np.datetime64, os.PathLike)):
        return str(v)
    raise Unwritable(f"a {type(v).__module__}.{type(v).__name__} cannot be written out in full: what is recorded, and known again by its hash, is plain values only "
                     "(numbers, text, dates, true/false, lists, tables and arrays of them)")


def canonical(obj) -> str:
    """The one text of a value: what is hashed and what is written. A value that has none is refused (`Unwritable`), never shortened."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=_written)


def recordable(v):
    """A spec that could not be laid out, as the record can hold it: what has no text of its own is named by its type. Only for a row that says it is invalid."""
    try:
        canonical(v)
        return v
    except (TypeError, ValueError):
        pass
    if isinstance(v, dict):
        return {str(k): recordable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [recordable(x) for x in v]
    return f"<{type(v).__module__}.{type(v).__name__}: not a plain value>"


def spec_hash(spec: dict) -> str:
    return hashlib.sha256(canonical(spec).encode()).hexdigest()[:16]


# what the evaluator reads of each entry (strategy.signals); anything else in it changes the hash of a spec and none of its trades
ENTRY_READS = {"time": ("type", "at"), "or_break": ("type", "minutes", "side", "from", "until"), "prev_day_break": ("type", "side", "from", "until"),
               "vwap_dev": ("type", "bp", "side", "from", "until"), "custom": ("type", "name", "params", "from", "until")}
UNREAD_OF_A_PLAN = ("assumptions", "note")  # words beside an options plan: the engine reads none of them
_VALUE = re.compile(r"-?\d+(\.\d+)?|\d{1,2}:\d{2}(:\d{2})?|\d{4}-\d{2}-\d{2}")  # a number, a clock time or a date written as text is a parameter value too


def rules_of(spec: dict) -> dict:
    """The part of a spec that decides its trades. A key the evaluator never reads (a note, a signal beside a fixed direction) gives a spec another
    hash and leaves its trades as they were; so does "follow" for a break upwards, which is "long" in another word."""
    if spec.get("kind") == "pair":
        return {"kind": "pair", "legs": [rules_of(x) if isinstance(x, dict) else x for x in spec.get("legs") or []]}
    if spec.get("kind") == "options_plan":
        plan = spec.get("plan")
        return {"kind": "options_plan", "plan": {k: v for k, v in plan.items() if k not in UNREAD_OF_A_PLAN} if isinstance(plan, dict) else plan}
    e = spec.get("entry")
    if spec.get("kind", "intraday") != "intraday" or not isinstance(e, dict) or e.get("type") not in ENTRY_READS:
        return spec
    kind, side, way = e["type"], e.get("side", "both"), spec.get("direction", "long")
    if kind not in ("time", "custom") and side in ("up", "down") and way in ("follow", "fade"):
        way = "long" if (side == "up") == (way == "follow") else "short"
    signed = kind == "time" and way in ("follow", "fade")
    filters = [{k: f[k] for k in ("feature", "minutes", "days", "min", "max") if k in f} if isinstance(f, dict) else f for f in spec.get("filters") or []]
    other = (signed and spec.get("signal") == "rel_strength") or any(isinstance(f, dict) and f.get("feature") == "rel_strength_bp" for f in filters)
    x = spec.get("exit") if isinstance(spec.get("exit"), dict) else {}
    return {"kind": "intraday", "symbol": spec.get("symbol"), "entry": {k: e[k] for k in ENTRY_READS[kind] if k in e}, "direction": None if kind == "custom" else way, "filters": filters,
            "exit": {k: x[k] for k in ("at", "stop", "target", "trail") if k in x}, **({"signal": spec.get("signal")} if signed else {}), **({"other": spec.get("other")} if other else {})}


def skeleton(spec: dict) -> str:
    """The rules of a spec (`rules_of`) with every parameter value taken out: two configurations that differ only in parameter values share it. A
    candidate changed after its holdout was seen is recognised by it even when it is put forward under another family name."""
    def strip(x):
        if isinstance(x, dict):
            return {k: strip(v) for k, v in x.items()}
        if isinstance(x, list):
            return [strip(v) for v in x]
        value = (isinstance(x, (int, float)) and not isinstance(x, bool)) or (isinstance(x, str) and _VALUE.fullmatch(x.strip()))
        return "#" if value else x
    r = strip(rules_of(spec))
    if isinstance(r.get("exit"), dict) and r["exit"].get("at") == "eod":  # the end of the day is one more value of the exit time
        r["exit"]["at"] = "#"
    return hashlib.sha256(canonical(r).encode()).hexdigest()[:16]


NEARLY = 0.8  # of the sessions on which either of two rules traded, both did: from here on they are nearly the same trades ...
ALIKE = 0.95  # ... when what they made on those sessions went up and down together at least this closely


def nearly_same_trades(a: np.ndarray, b: np.ndarray) -> bool:
    """Whether two net vectors over the same sessions are one position but for a few minutes, a filter that hardly binds, or a changed trade. A rule put
    forward again under another name is one of these long before it is `same_trades`."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    if a.shape != b.shape:
        return False
    fa, fb = np.isfinite(a), np.isfinite(b)
    both = fa & fb
    n = int(both.sum())
    if not n or n < NEARLY * int((fa | fb).sum()):
        return False
    x, y = a[both], b[both]
    if not x.any() and not y.any():
        return False
    if n < 10 or x.std() == 0 or y.std() == 0:
        return bool(np.allclose(x, y, rtol=0, atol=1e-4))
    return bool(np.corrcoef(x, y)[0, 1] >= ALIKE)


def side_by_side(reg_a: "Registry", row_a: dict, reg_b: "Registry", row_b: dict) -> tuple[np.ndarray, np.ndarray] | None:
    """The net vectors of two evaluations over one list of sessions, also when they come from two records or two revisions of the prices. None when
    they are not in one unit or the records do not name the sessions."""
    if unit_of(row_a) != unit_of(row_b):
        return None
    try:
        x, y = reg_a.trade_vector(row_a), reg_b.trade_vector(row_b)
    except (KeyError, OSError):
        return None
    if reg_a.provenance(row_a) == reg_b.provenance(row_b):
        return x, y
    da, db = reg_a.sessions_of(row_a), reg_b.sessions_of(row_b)
    if da is None or db is None:
        return None
    at = {d: i for i, d in enumerate(sorted({*da, *db}))}
    out = np.full((2, len(at)), np.nan)
    out[0, [at[d] for d in da]], out[1, [at[d] for d in db]] = x, y
    return out[0], out[1]


def instruments(spec) -> tuple:
    """What a rule trades: its symbol, both of a pair, or an options plan's underlying."""
    s = spec if isinstance(spec, dict) else {}
    if s.get("kind") == "pair":
        return ("pair", *(str((x or {}).get("symbol")) for x in s.get("legs") or []))
    if s.get("kind") == "options_plan":
        return ("options", str((s.get("plan") or {}).get("symbol") if isinstance(s.get("plan"), dict) else None))
    return ("shares", str(s.get("symbol")))


def program_sha(fn) -> str | None:
    """The identity of the program a registered signal is (`strategy.Signal.describe`): its code and everything it carries: enclosed and default values, the names of
    its own module that its code reads, tables and lists included. A signal rewritten under the same name, or given another table, is another program. The
    look-ahead audit, the candidate and the count of the search all read this one hash. None for a callable nothing can be said about."""
    from strata.lab.strategy import Signal
    try:
        return Signal(fn).describe()["sha"]
    except Exception:  # noqa: BLE001 - without an identity no check recorded for another evaluation covers it, and none is taken from it
        return None


def signal_of(spec) -> str | None:
    """The hash of the program registered here as the custom signal of this spec; None for the lab's own entries and for a signal not registered here."""
    e = (spec.get("entry") if isinstance(spec, dict) else None) or {}
    if not isinstance(e, dict) or e.get("type") != "custom":
        return None
    from strata.lab.strategy import CUSTOM
    fn = CUSTOM.get(e.get("name"))
    return program_sha(fn) if fn is not None else None


def configuration_of(row: dict) -> str | None:
    """The configuration a row is an evaluation of: its own spec hash, or, for a cost stress, that of the plan it stresses."""
    return row.get("variant_of") or row.get("spec_hash")


def count_configurations(rows) -> int:
    """Distinct configurations among rows. A custom signal rewritten under one name is another program for each version the rows name (`signal_sha`)."""
    programs: dict = {}
    for r in rows:
        programs.setdefault(configuration_of(r), set()).add(r.get("signal_sha"))
    return sum(max(1, len(v - {None})) for v in programs.values())


def same_trades(a: np.ndarray, b: np.ndarray) -> bool:
    """Two per-session vectors with the same trade sessions and the same values (within 1e-6 bp): the same strategy on the
    evidence, whatever its spec says. Two vectors without a single result other than 0 (two options plans that never traded, as older rows
    hold them) say nothing about each other. Give the net vectors as `Registry.trade_vector` reads them."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    return a.shape == b.shape and bool(np.nan_to_num(a).any()) and np.array_equal(np.isfinite(a), np.isfinite(b)) \
        and bool(np.allclose(np.nan_to_num(a), np.nan_to_num(b), rtol=0, atol=1e-6))


def unit_of(row: dict) -> str:
    """"usd" for an options plan, whose vector is the net dollars of the trades entered each session, "bp" of the amount traded otherwise."""
    return "usd" if row.get("asset") == "options" or (row.get("spec") or {}).get("kind") == "options_plan" else "bp"


# The rule an options row's vector was written by since evidence version 15. Before it a session without a trade was 0, as a trade that
# made exactly nothing was, and the second row repeated the first under the name of an excess over drift.
USD15 = "usd15: net dollars of the trades entered each session, NaN when none was entered"
NOT_SAID = "a session of 0 in this row is a session without a trade or one whose trades made exactly 0: the record of that time does not say which"
MAX_FAILED_VALIDATIONS = 2  # attempts of a candidate's validation (or of its holdout) that ended without figures, failed or interrupted, before it is refused
# the protocol versions whose splits and embargo are the same (lab/protocol.py at 215ff2a and 136da7b): their sessions are the same sessions
SAME_SPLITS = ("aefeaad073ae", "6d8807573a71")
SPLITS_OF_2026_12_11 = "a202408d89d4"  # the hash of those splits and that embargo, so that a later change of either is not taken for them


def split_rule(fingerprint: str | None) -> str:
    """Which split rule a protocol fingerprint stands for: the protocols that share their splits and embargo share the sessions of a split."""
    if fingerprint in SAME_SPLITS:
        return SPLITS_OF_2026_12_11
    if fingerprint == P.fingerprint():
        return hashlib.sha256(json.dumps([{a: {k: [str(x) for x in v] for k, v in s.items()} for a, s in P.SPLITS.items()}, P.EMBARGO_SESSIONS],
                                         sort_keys=True).encode()).hexdigest()[:12]
    return str(fingerprint)


def dates_sha(dates: list[str]) -> str:
    return hashlib.sha256(json.dumps([str(d)[:10] for d in dates]).encode()).hexdigest()[:16]


def default_path() -> Path:
    from strata.config import get_settings
    return get_settings().data_dir / "lab"


CHAINED = ("registry.jsonl", "candidates.jsonl", "access.jsonl", "grids.jsonl")
FINDINGS = "findings.jsonl"  # the sha256 of every finding as it was saved, chained like the others (none in a record written before version 15's repair)
FOLLOWS = "follows.json"  # the older records this one follows, so that whoever opens it later counts them too


def normal_spec(spec: dict) -> dict:
    """The spec as it is hashed: an options plan as given, a pair with each leg laid out (evidence15.pair_spec), a share rule by the evaluator."""
    if spec.get("kind") == "options_plan":
        return spec
    if spec.get("kind") == "pair":
        from strata.lab.evidence15 import pair_spec
        return pair_spec(*spec.get("legs", []))
    from strata.lab.strategy import normalise
    return normalise(spec)


def vector_sha(block: np.ndarray) -> str:
    """The hash of one stored float32 vector block, all its rows (its bytes, C order)."""
    return hashlib.sha256(np.ascontiguousarray(block, dtype=np.float32).tobytes()).hexdigest()[:16]


def read_net(row: dict, v) -> np.ndarray:
    """The first vector of a row as its trades (`Registry.trade_vector`)."""
    v = np.asarray(v, float)
    return np.where(v == 0, np.nan, v) if unit_of(row) == "usd" and not str(row.get("vector_rule") or "").startswith("usd15") else v


def trades_sha(v: np.ndarray) -> str | None:
    """A hash of the trades of one net vector (`Registry.trade_vector`): which sessions traded and what each came to, to 0.0001. None without a trade."""
    v = np.asarray(v, float)
    t = np.isfinite(v)
    if not t.any():
        return None
    return hashlib.sha256(np.packbits(t).tobytes() + np.round(v[t] * 1e4).astype(np.int64).tobytes()).hexdigest()[:16]


class Registry:
    def __init__(self, path: Path | str | None = None, readonly: bool = False, archives: list[Path | str] | tuple = ()):
        """`readonly`: nothing is written, not even the folder (an old programme record is counted beside a new one, `combined`).
        `archives`: older records of the same search, read only, whose trials count beside this one's (stats.program_deflated, a finding's
        `adjustment`) and whose holdouts are seen (`register_candidate`): a new registry alone would forget everything tried before it."""
        self.path = Path(path) if path is not None else default_path()
        self.archives = tuple(Path(a) for a in archives)
        for a in self.archives:  # a mistyped path would otherwise be a record of nothing, and every correction would be too small without a word
            if not (a / "registry.jsonl").exists():
                raise FileNotFoundError(f"{a} holds no registry.jsonl: the older record this registry is to follow is not there")
            if a.resolve() == self.path.resolve():
                raise ValueError(f"{a} is this registry itself, not an older one")
        self.absent: tuple[str, ...] = ()  # older records this one says it follows and that are not there: no correction over them can be worked out
        self._recall()
        self._older: list[Registry] | None = None
        self.readonly = readonly
        if not readonly:
            (self.path / "vectors").mkdir(parents=True, exist_ok=True)
        self._rows_cache: tuple[int, list[dict]] | None = None
        # a merged program record (merge.py): every team's lines, wrapped, read through as one registry; never written to
        # except by the merge itself
        prog = self.path / "program.json"
        self.program: dict | None = json.loads(prog.read_text()) if prog.exists() else None
        self._merge_writing = False

    def _recall(self) -> None:
        """The older records named when this registry was written to (`FOLLOWS`) are followed by whoever opens it, told or not."""
        try:
            told = json.loads((self.path / FOLLOWS).read_text()).get("older") or []
        except (OSError, ValueError, AttributeError):
            return
        have, lost = {a.resolve() for a in self.archives}, []
        for w in told:
            places = [Path(str(w.get("path"))), self.path / str(w.get("relative"))]
            p = next((q for q in places if (q / "registry.jsonl").exists()), None)
            if p is None:
                lost.append(str(places[0]))
            elif p.resolve() not in have and p.resolve() != self.path.resolve():
                self.archives = (*self.archives, p)
                have.add(p.resolve())
        self.absent = tuple(lost)

    def _remember(self) -> None:
        """Keep the older records this one follows in its own folder. Call with the lock held."""
        f = self.path / FOLLOWS
        try:
            told = json.loads(f.read_text()).get("older") or []
        except (OSError, ValueError, AttributeError):
            told = []
        new = [{"path": str(a.resolve()), "relative": os.path.relpath(a.resolve(), self.path.resolve())} for a in self.archives if str(a.resolve()) not in {w.get("path") for w in told}]
        if new:
            tmp = self.path / f".{FOLLOWS}.{os.getpid()}.tmp"
            tmp.write_text(json.dumps({"older": [*told, *new]}, indent=1))
            os.replace(tmp, f)

    def older(self) -> list["Registry"]:
        """The older records this one follows (`archives`), read only. Their trials, candidates, validations and holdouts are part of the same search."""
        if self._older is None:
            found: dict[Path, Registry] = {}
            for a in self.archives:
                reg = Registry(a, readonly=True)
                for r in (reg, *reg.older()):  # what an older record itself followed
                    if r.path.resolve() != self.path.resolve():
                        found.setdefault(r.path.resolve(), r)
            self._older = list(found.values())
        return self._older

    def uncounted(self) -> str | None:
        """The program's own record (`default_path`), when it holds evaluations and this registry neither is it nor follows it: its search is then in none
        of this registry's corrections."""
        try:
            home = default_path()
            if not (home / "registry.jsonl").exists():
                return None
            mine = {self.path.resolve(), *(a.resolve() for a in self.archives), *((c.path.resolve(),) if (c := getattr(self, "closed", None)) is not None else ())}
            return None if home.resolve() in mine else str(home)
        except Exception:  # noqa: BLE001 - no settings, no program record to name
            return None

    # ------------------------------------------------------------------ files
    @contextmanager
    def _locked(self):
        """One writer at a time across processes (several research agents may share a registry)."""
        fh = open(self.path / ".lock", "a+")
        try:
            try:
                import fcntl
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
            except (ImportError, OSError):
                pass
            yield
        finally:
            fh.close()

    def _read(self, name: str) -> list[dict]:
        f = self.path / name
        if not f.exists():
            return []
        out = [json.loads(line) for line in f.read_text().splitlines() if line.strip()]
        if self.program is not None and name in CHAINED:
            out = [self._unwrap(name, w) for w in out]
        return out

    def _family_in_program(self, src: str, family: str | None) -> str | None:
        return ((self.program or {}).get("families") or {}).get(src, {}).get(family, family)

    def _unwrap(self, name: str, w: dict) -> dict:
        """A line of a merged record as a row of one registry: ids prefixed with the team's registry name so that two teams'
        e0000001 stay apart, families renamed only where two teams used the same name (program.json lists the renames)."""
        src, rec = w["source"], dict(w["record"])
        pre = lambda x: None if x is None else f"{src}/{x}"
        rec["family"] = self._family_in_program(src, rec.get("family"))
        rec["team_registry"] = src
        if name == "registry.jsonl":
            rec.update(id=pre(rec["id"]), vector={**rec["vector"], "file": f"{src}/{rec['vector']['file']}"})
            if rec.get("candidate"):
                rec["candidate"] = pre(rec["candidate"])
        elif name == "candidates.jsonl":
            rec["candidate"] = pre(rec.get("candidate"))
            if rec.get("development_evaluation"):
                rec["development_evaluation"] = pre(rec["development_evaluation"])
        elif name == "access.jsonl":
            if rec.get("candidate"):
                rec["candidate"] = pre(rec["candidate"])
        elif name == "grids.jsonl":
            rec["ids"] = [pre(i) for i in rec.get("ids") or []]
        return rec

    def _tail(self, name: str) -> tuple[int, str]:
        """(sequence number, hash) of the last line of a chained file."""
        f = self.path / name
        if not f.exists() or f.stat().st_size == 0:
            return 0, GENESIS
        with open(f, "rb") as fh:
            size = fh.seek(0, os.SEEK_END)
            step = min(size, 1 << 16)
            while True:
                fh.seek(size - step)
                chunk = fh.read(step)
                lines = chunk.rstrip(b"\n").split(b"\n")
                if len(lines) > 1 or step == size:
                    break
                step = min(size, step * 4)
        last = lines[-1]
        return int(json.loads(last)["seq"]), hashlib.sha256(last).hexdigest()[:16]

    def _write_head(self, name: str, seq: int, h: str) -> None:
        """The last line's sequence number and hash, beside the file: without it the last line is covered by nothing (no line
        after it carries its hash) and a truncated file is a valid chain."""
        tmp = self.path / f".{name}.head.{os.getpid()}.tmp"
        tmp.write_text(json.dumps({"seq": seq, "hash": h}))
        os.replace(tmp, self.path / f"{name}.head")

    def _head_check(self, name: str, raws: list[bytes] | None = None) -> tuple[bool | None, int]:
        """(ok, uncovered lines). ok is None when no head was ever written (an older registry), False when the line the head
        names is gone or changed (the file was cut short, or that line edited), True otherwise. Lines after the head's line
        were appended by a writer that keeps no head (code from before heads, still running in another process): they are
        reported as uncovered, not as broken, because appending hides nothing that was recorded."""
        hf = self.path / f"{name}.head"
        if not hf.exists():
            return None, 0
        head = json.loads(hf.read_text())
        if raws is None:
            f = self.path / name
            raws = [ln for ln in (f.read_bytes().splitlines() if f.exists() else []) if ln.strip()]
        seq = int(head["seq"])
        if seq < 1 or len(raws) < seq or hashlib.sha256(raws[seq - 1]).hexdigest()[:16] != head["hash"]:
            return False, 0
        return True, len(raws) - seq

    def _head_ok(self, name: str) -> bool | None:
        return self._head_check(name)[0]

    def _append(self, name: str, rows: list[dict]) -> list[dict]:
        """Append chained lines. Call with the lock held."""
        if self.readonly:
            raise P.ProtocolError("This registry was opened to be read only.")
        if self.program is not None and not self._merge_writing:
            raise P.ProtocolError("This is a merged program record (python -m strata.lab merge): it is read, not written. Evaluate in a team's registry and merge again.")
        if self.archives:
            self._remember()
        seq, prev = self._tail(name)
        out, text = [], []
        for r in rows:
            seq += 1
            row = {"seq": seq, "prev": prev, **r}
            line = canonical(row)
            prev = hashlib.sha256(line.encode()).hexdigest()[:16]
            out.append(row)
            text.append(line)
        with open(self.path / name, "a") as fh:
            fh.write("\n".join(text) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        self._write_head(name, seq, prev)
        return out

    def verify(self) -> dict:
        """Check the chain of every file (a line edited or removed breaks it), the head file (an edited, added or dropped LAST
        line breaks it; a registry written before heads were kept says `last_line_covered: false`), the sha256 of every stored
        vector block a row names, and in a merged record that every team line still has the hash it had in its team's file, and that each team's
        lines are as many, and end with the same one, as program.json wrote down at the merge (a file cut short whose head was deleted too).
        A vector without a sha256 (an older row) is held against the number of trades and the mean its own row states; a finding against the hash
        written when it was saved. `not_covered` says what nothing in the record can vouch for."""
        out = {}
        open_: list[str] = []
        for name in CHAINED:
            f = self.path / name
            prev, n, bad, src_bad = GENESIS, 0, None, None
            raws = [ln for ln in (f.read_bytes().splitlines() if f.exists() else []) if ln.strip()]
            for raw in raws:
                n += 1
                row = json.loads(raw)
                if bad is None and (row.get("prev") != prev or row.get("seq") != n):
                    bad = n
                if self.program is not None and src_bad is None and hashlib.sha256(canonical(row.get("record")).encode()).hexdigest()[:16] != row.get("source_hash"):
                    src_bad = n
                prev = hashlib.sha256(raw).hexdigest()[:16]
            head, uncovered = self._head_check(name, raws)
            if head is None and not n:
                head = True
            short = self._cut_short(name, raws)
            if head is None and n:
                open_.append(f"the last line of {name} (no head file: a registry written before heads were kept, or a head that was deleted)")
            ok = bad is None and head is not False and src_bad is None and not short
            out[name] = {"lines": n, **({"unlike_program_json": short} if short else {}), "intact": ok, "last_line_covered": bool(head) and not uncovered, **({"first_broken_line": bad} if bad else {}),
                         **({"uncovered_tail_lines": uncovered} if uncovered else {}),
                         **({"head": "the line the head file names is missing or changed (the last covered line was edited, or the file was cut short)"} if head is False else {}),
                         **({"first_line_unlike_its_team_record": src_bad} if src_bad else {})}
        bad_vec = []
        blocks: dict[str, np.ndarray] = {}
        for r in self.rows():
            v = r.get("vector") or {}
            if not v.get("sha256"):
                continue
            if v["file"] not in blocks:
                try:
                    blocks[v["file"]] = np.load(self.path / "vectors" / v["file"])
                except OSError:
                    blocks[v["file"]] = None
            b = blocks[v["file"]]
            if b is None or v["index"] >= len(b) or vector_sha(b[v["index"]]) != v["sha256"]:
                bad_vec.append(r["id"])
        checked = sum(1 for r in self.rows() if (r.get("vector") or {}).get("sha256"))
        unlike, held, bare = self._unhashed()
        out["vectors"] = {"checked": checked, "intact": not bad_vec and not unlike, "held_against_their_own_figures": held, "without_any_check": bare,
                          **({"changed": (bad_vec + unlike)[:50]} if bad_vec or unlike else {})}
        if held or bare:
            open_.append(f"{held + bare} vectors carry no sha256 (older rows): {held} agree with the number of trades and the mean their rows state, {bare} have no figures to be held against")
        out["findings"] = self._findings_check()
        if out["findings"]["without_a_hash"]:
            open_.append(f"{out['findings']['without_a_hash']} findings were saved without a hash: a change of one cannot be told")
        named_after = {str(c.get("development_evaluation")) for c in self.candidates()} | {i for g in self.grids() for i in g.get("ids") or []}
        gone = sorted(i for i in named_after - {r["id"] for r in self.rows()} - {"None"} if self.program is not None or "/" not in i)  # an id with a team's name is another record's
        if gone:  # a candidate or a grid names evaluations the file no longer holds: it was cut short
            out["registry.jsonl"].update(intact=False, missing_evaluations={"count": len(gone), "first": gone[:5]})
        named = {(self._vector_folder(r), r["vector"]["dates"]) for r in self.rows() if (r.get("vector") or {}).get("dates")}
        if named:
            bad_dates = sorted(sha for folder, sha in named if (d := self._dates_file(folder, sha)) is None or dates_sha(d) != sha)
            out["session_dates"] = {"checked": len(named), "intact": not bad_dates, **({"changed": bad_dates[:50]} if bad_dates else {})}
        out["intact"] = all(v["intact"] for v in out.values())
        if open_:
            out["not_covered"] = open_
        return out

    def _cut_short(self, name: str, raws: list[bytes]) -> list[str]:
        """In a merged record, the teams whose lines are not as many, or do not end with the same line, as program.json says."""
        if self.program is None:
            return []
        last: dict[str, tuple[int, str]] = {}
        for raw in raws:
            w = json.loads(raw)
            last[w.get("source")] = (last.get(w.get("source"), (0, ""))[0] + 1, w.get("source_hash"))
        out = []
        for src in self.program.get("sources") or []:
            want, tail = (src.get("lines") or {}).get(name), (src.get("last_line_hash") or {}).get(name)
            n, h = last.get(src["name"], (0, None))
            if want is not None and (n != want or (tail and h != tail)):
                out.append(f"{src['name']}: {n} lines, {want} when it was merged" if n != want else f"{src['name']}: another last line than when it was merged")
        return out

    def _unhashed(self) -> tuple[list[str], int, int]:
        """(ids of the rows whose vector is not what the row states, rows that agree, rows with nothing to compare) among the vectors without a sha256."""
        files: dict[Path, list[dict]] = {}
        for r in self.rows():
            v = r.get("vector") or {}
            if v.get("file") and not v.get("sha256"):
                files.setdefault(self._vector_folder(r) / Path(v["file"]).name, []).append(r)
        unlike, held, bare = [], 0, 0
        for f, rs in files.items():
            try:
                block = np.load(f, mmap_mode="r")
            except (OSError, ValueError):
                unlike += [r["id"] for r in rs]
                continue
            for r in rs:
                m = r.get("metrics") or {}
                if r["vector"]["index"] >= len(block):
                    unlike.append(r["id"])
                    continue
                x = np.asarray(block[r["vector"]["index"]][0], float)
                if r.get("status") != "ok" or m.get("mean_bp") is None or unit_of(r) == "usd":
                    net = (m.get("figures") or {}).get("net_pnl") if r.get("status") == "ok" else None
                    if net is None:
                        bare += 1
                    elif abs(float(np.nansum(x)) - float(net)) > max(0.02, 1e-4 * abs(float(net))):
                        unlike.append(r["id"])
                    else:
                        held += 1
                    continue
                n = int(np.isfinite(x).sum())
                if (m.get("trades") is not None and n != int(m["trades"])) or not n or abs(float(np.nanmean(x)) - float(m["mean_bp"])) > max(1e-3, 1e-4 * abs(float(m["mean_bp"]))):
                    unlike.append(r["id"])
                else:
                    held += 1
        return unlike, held, bare

    def note_finding(self, file: Path | str) -> None:
        """Write down the sha256 of a finding as it was just saved (leaderboard.save). A merged record takes no lines: `verify` says a finding saved into it has no hash."""
        if self.readonly or self.program is not None:
            return
        p = Path(file)
        with self._locked():
            self._append(FINDINGS, [{"finding": p.stem, "time": _now(), "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}])

    def _findings_check(self) -> dict:
        """Every finding against the hash written when it was saved: this registry's own, and in a merged record each team's beside its findings."""
        folder = self.path / "findings"
        checked = bare = 0
        changed, gone, broken = [], [], []
        for where, f in [(folder, self.path / FINDINGS), *((folder / src["name"], folder / src["name"] / FINDINGS) for src in (self.program or {}).get("sources") or [])]:
            raws = [ln for ln in (f.read_bytes().splitlines() if f.exists() else []) if ln.strip()]
            prev, said, chain = GENESIS, {}, True
            for i, raw in enumerate(raws):
                w = json.loads(raw)
                chain = chain and w.get("prev") == prev and w.get("seq") == i + 1
                prev = hashlib.sha256(raw).hexdigest()[:16]
                said[w["finding"]] = w["sha256"]
            if not chain or (f.parent == self.path and self._head_check(FINDINGS, raws)[0] is False):
                broken.append(str(f.relative_to(self.path)))
            files = {p.stem: p for p in (where.glob("*.json") if where.exists() else [])}
            checked += len(set(files) & set(said))
            bare += len(set(files) - set(said))
            name = lambda k: str((where / k).relative_to(folder))
            changed += [name(k) for k, p in files.items() if k in said and hashlib.sha256(p.read_bytes()).hexdigest() != said[k]]
            gone += [name(k) for k in set(said) - set(files)]
        return {"checked": checked, "without_a_hash": bare, "intact": not changed and not gone and not broken, **({"changed": sorted(changed)[:50]} if changed else {}),
                **({"missing": sorted(gone)[:50]} if gone else {}), **({"broken": broken} if broken else {})}

    # ------------------------------------------------------------------ evaluations
    def record(self, rows: list[dict], vectors: np.ndarray, label: str = "", dates: list[str] | None = None) -> list[dict]:
        """Write evaluations: `vectors` is [len(rows), 2, sessions] (net, excess over the split's average path) or [len(rows), 3, sessions] (and the excess over the
        average path of the sessions before each trade, `trailing`). Returns the rows as stored (with their ids). `dates`: the session each
        column belongs to, kept beside the vectors and named by the rows, so that two evaluations can be laid side by side day by day
        (stats.align). Without it the dates the caller of the registry knows (`self.dates`, set by the lab) are used, or none are recorded."""
        vectors = np.asarray(vectors, dtype=np.float32)
        if vectors.ndim != 3 or vectors.shape[0] != len(rows) or vectors.shape[1] not in (2, 3):
            raise ValueError("one [2, sessions] vector block per row is required, or one of [3, sessions]")
        ran: dict = {}  # which program each custom signal is, not only its name; worked out once a call
        for r in rows:
            e = (r.get("spec") or {}).get("entry") if isinstance(r.get("spec"), dict) else None
            if isinstance(e, dict) and e.get("type") == "custom" and e.get("name") not in ran:
                ran[e.get("name")] = signal_of(r["spec"])
        rows = [{**r, "signal_sha": sha} if not r.get("signal_sha") and ran and (sha := ran.get(((r.get("spec") or {}).get("entry") or {}).get("name"))) else r for r in rows]
        n = int(vectors.shape[2])
        if dates is None and rows:
            known = {(r.get("data_fingerprint"), r.get("split")) for r in rows}
            look = getattr(self, "dates", None)
            if len(known) == 1 and callable(look) and unit_of(rows[0]) == "bp":
                try:
                    dates = look(str(rows[0].get("data_fingerprint") or ""), str(rows[0].get("split") or ""))
                except Exception:  # noqa: BLE001 - a calendar that cannot be read names no dates; nothing is lost
                    dates = None
            if dates is not None and len(dates) != n:
                dates = None  # not the sessions of these vectors
        if dates is not None:
            dates = [str(d)[:10] for d in dates]
            if len(dates) != n or dates != sorted(set(dates)):
                raise ValueError(f"the dates given are not one session per value: {len(dates)} dates for {n} values, each once and in order")
        with self._locked():
            seq, _ = self._tail("registry.jsonl")
            name = f"v{seq + 1:07d}-{len(rows)}.npy"
            tmp = self.path / "vectors" / f".{name}.{os.getpid()}.tmp"
            with open(tmp, "wb") as fh:
                np.save(fh, vectors)
            os.replace(tmp, self.path / "vectors" / name)
            named = {}
            if dates is not None:
                named = {"dates": dates_sha(dates)}
                f = self.path / "vectors" / f"dates-{named['dates']}.json"
                if not f.exists():
                    tmp = f.with_name(f".{f.name}.{os.getpid()}.tmp")
                    tmp.write_text(json.dumps(dates))
                    os.replace(tmp, f)
            stamp = _now()
            stored = self._append("registry.jsonl", [{"id": f"e{seq + 1 + i:07d}", "time": stamp, **r, "vector": {"file": name, "index": i, "sessions": int(vectors.shape[2]),
                                                                                                                  "sha256": vector_sha(vectors[i]), **named, **({"holds": ["net", "excess", "excess_trailing"]} if vectors.shape[1] == 3 else {})}}
                                                 for i, r in enumerate(rows)])
        self._rows_cache = None
        return stored

    def rows(self, family: str | None = None, team: str | None = None, split: str | None = None, spec: str | None = None, asset: str | None = None) -> list[dict]:
        f = self.path / "registry.jsonl"
        size = f.stat().st_size if f.exists() else 0
        if self._rows_cache is None or self._rows_cache[0] != size:
            self._rows_cache = (size, self._read("registry.jsonl"))
        return [r for r in self._rows_cache[1] if (family is None or r.get("family") == family) and (team is None or r.get("team") == team) and (split is None or r.get("split") == split)
                and (spec is None or r.get("spec_hash") == spec) and (asset is None or r.get("asset") == asset)]

    def get(self, eval_id: str) -> dict:
        for r in self.rows():
            if r["id"] == eval_id:
                return r
        raise KeyError(f"no evaluation {eval_id} in {self.path}")

    def vector(self, row: dict | str) -> np.ndarray:
        """[2, sessions]: net return per session, and net return in excess of drift (the split's average path, later sessions included)."""
        row = self.get(row) if isinstance(row, str) else row
        v = row["vector"]
        return np.load(self.path / "vectors" / v["file"], mmap_mode="r")[v["index"]][:2]

    def trailing(self, row: dict | str) -> np.ndarray | None:
        """[sessions]: net return in excess of what the symbol's average path over the sessions BEFORE each trade earned between the same two minutes, NaN without a
        trade or with too few sessions before it. None for a row that was written without it."""
        row = self.get(row) if isinstance(row, str) else row
        if "excess_trailing" not in (row["vector"].get("holds") or ()):
            return None
        return np.asarray(np.load(self._vector_folder(row) / Path(row["vector"]["file"]).name, mmap_mode="r")[row["vector"]["index"]][2], float)

    def _vector_folder(self, row: dict) -> Path:
        return (self.path / "vectors" / row["vector"]["file"]).parent

    @staticmethod
    def _dates_file(folder: Path, sha: str) -> list[str] | None:
        try:
            return json.loads((folder / f"dates-{sha}.json").read_text())
        except (OSError, ValueError):
            return None

    unit_of = staticmethod(unit_of)

    def trade_vector(self, row: dict | str) -> np.ndarray:
        """[sessions]: the net figure of the trade (or trades) of each session, NaN where the strategy did not trade. An options row written before
        evidence version 15 holds 0 for a session without a trade; those read NaN here (`NOT_SAID`: a true 0 among them cannot be told apart)."""
        row = self.get(row) if isinstance(row, str) else row
        return read_net(row, self.vector(row)[0])

    def sessions_of(self, row: dict | str) -> list[str] | None:
        """The dates of the sessions a row's vector covers, when the record says them: written with the row, or an options plan's period by the
        exchange calendar, or the lab's calendar of the same data revision. None when it does not, or when their number is not the vector's."""
        row = self.get(row) if isinstance(row, str) else row
        v = row.get("vector") or {}
        n = int(v.get("sessions") or 0)
        found = None
        if v.get("dates"):
            found = self._dates_file(self._vector_folder(row), v["dates"])
        if found is None and unit_of(row) == "usd" and isinstance(row.get("period"), dict):
            from datetime import date as _d

            from strata.core import calendar as cal
            try:
                found = [d.isoformat() for d in cal.trading_days(_d.fromisoformat(str(row["period"]["start"])[:10]), _d.fromisoformat(str(row["period"]["end"])[:10]))]
            except (KeyError, ValueError):
                found = None
        if found is None and unit_of(row) == "bp" and row.get("data_fingerprint"):
            look = getattr(self, "dates", None)
            try:
                found = look(str(row["data_fingerprint"]), str(row.get("split") or "")) if callable(look) else None
            except Exception:  # noqa: BLE001 - as above
                found = None
        return [str(d)[:10] for d in found] if found and len(found) == n else None

    def provenance(self, row: dict) -> tuple:
        """What fixes the sessions of a row's vector: two rows alike in it cover the same sessions, in the same order."""
        return (unit_of(row), str(row.get("split")), str(row.get("data_fingerprint")), canonical(row.get("period")), split_rule(row.get("protocol")),
                int((row.get("vector") or {}).get("sessions") or 0))

    def count(self, family: str | None = None) -> int:
        """Rows: every evaluation, on any split, failed or not. With `family`, the rows of that family."""
        return len(self.rows(family=family))

    def trials(self, family: str | None = None) -> int:
        """Trials: distinct configurations evaluated (spec hashes, on any split, failed or not). A configuration evaluated
        again (a rerun, its full report after a grid row, the same rules tried by two teams in a merged record) is one trial, and a cost
        stress of a plan (`variant_of`: the same rules at other costs) is a diagnostic of it, not another; a stress of a plan that was never run itself
        is a trial of that plan. A custom signal rewritten under the same name is another configuration (`signal_sha`)."""
        return count_configurations(self.rows(family=family))

    def program_trials(self) -> int:
        """`trials` over this record and every older one it follows: a configuration in two of them is one."""
        return count_configurations(r for reg in (self, *self.older()) for r in reg.rows())

    def program_count(self) -> int:
        """`count` over this record and every older one it follows."""
        return sum(reg.count() for reg in (self, *self.older()))

    def tried(self, split: str) -> set[str]:
        """Spec hashes whose evaluation on this split was begun: with figures, failed, or allowed and never finished. A look that ended without figures was a
        look: a signal that fails when it does not like what it reads would otherwise take itself out of every count."""
        return {configuration_of(r) for r in self.rows(split=split)} | {a["spec_hash"] for a in self.accesses() if a["split"] == split and a["outcome"] == "allowed" and a.get("spec_hash")}

    def program_holdouts(self) -> set[str]:
        """The strategies whose holdout was looked at, in this record or an older one it follows (`tried`)."""
        return set().union(*(reg.tried("holdout") for reg in (self, *self.older())))

    def stress_of(self, row: dict, mult: float = 2.0) -> dict | None:
        """The first recorded run with figures of this plan at `mult` times its slippage, on the same split and in the same family."""
        size = lambda r: (r.get("variant") or {}).get("slippage_mult")
        return next((r for r in self.rows(family=row.get("family"), split=row.get("split")) if r.get("variant_of") == row.get("spec_hash") and r.get("status") == "ok"
                     and size(r) is not None and abs(float(size(r)) - mult) < 1e-9), None)

    def renamed(self) -> dict[str, list[str]]:
        """Configurations evaluated under more than one family name, by spec hash: the same rules under another name are the same trial."""
        fams: dict[str, set[str]] = {}
        for r in self.rows():
            if r.get("spec_hash") and not r.get("variant_of"):
                fams.setdefault(r["spec_hash"], set()).add(str(r.get("family")))
        return {h: sorted(f) for h, f in fams.items() if len(f) > 1}

    def twins(self, row: dict | str) -> list[dict]:
        """The evaluations with figures of the same split under ANOTHER family that are this one again: the same rules (spec hash), rules spelled
        differently that made the same trades on the same sessions, or rules on the same instrument that made nearly the same trades
        (`nearly_same_trades`: an exit a minute later, one trade changed). Each with `"twin": "same rules" | "same trades" | "nearly the same trades"`."""
        row = self.get(row) if isinstance(row, str) else row
        n, trades, out = int((row.get("vector") or {}).get("sessions") or 0), int((row.get("metrics") or {}).get("trades") or 0), []
        what, where, near = instruments(row.get("spec")), self.provenance(row), {}
        for r in self.rows(split=row.get("split")):
            if r.get("status") != "ok" or r.get("family") == row.get("family") or r.get("variant_of"):
                continue
            if r.get("spec_hash") == row.get("spec_hash"):
                out.append({**r, "twin": "same rules"})
                continue
            k = int((r.get("metrics") or {}).get("trades") or 0)
            if trades and k and min(k, trades) >= NEARLY * max(k, trades) and (r.get("vector") or {}).get("sessions") == n and self.provenance(r) == where:
                near.setdefault(self._vector_folder(r) / Path(r["vector"]["file"]).name, []).append(r)
        if near:
            try:
                mine = self.trade_vector(row)
            except (KeyError, OSError):
                return out
            for f, rs in near.items():  # each vector file is read once
                try:
                    block = np.load(f, mmap_mode="r")
                except OSError:
                    continue
                for r in rs:
                    v = read_net(r, block[r["vector"]["index"]][0])
                    if same_trades(mine, v):
                        out.append({**r, "twin": "same trades"})
                    elif instruments(r.get("spec")) == what and nearly_same_trades(mine, v):
                        out.append({**r, "twin": "nearly the same trades"})
        return out

    def families(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for r in self.rows():
            out[r.get("family", "")] = out.get(r.get("family", ""), 0) + 1
        return out

    def record_grid(self, family: str, team: str, split: str, base: dict, axes: dict, ids: list[str]) -> dict:
        with self._locked():
            return self._append("grids.jsonl", [{"time": _now(), "family": family, "team": team, "split": split, "base": base, "axes": axes, "ids": ids}])[0]

    def grids(self, family: str | None = None) -> list[dict]:
        return [g for g in self._read("grids.jsonl") if family is None or g["family"] == family]

    # ------------------------------------------------------------------ candidates
    def _events(self) -> list[dict]:
        return self._read("candidates.jsonl")

    def candidates(self, family: str | None = None) -> list[dict]:
        """Candidates with their current state (frozen or not, whether holdout can still be used)."""
        out: dict[str, dict] = {}
        for e in self._events():
            if e["event"] == "candidate":
                out[e["candidate"]] = {**{k: v for k, v in e.items() if k not in ("seq", "prev", "event")}, "frozen": False}
            elif e["event"] == "freeze" and e["candidate"] in out:
                out[e["candidate"]].update(frozen=True, frozen_at=e["time"], frozen_by=e.get("by"), review=e.get("review"))
            elif e["event"] == "prospective" and e["candidate"] in out:
                out[e["candidate"]].update(prospective=e.get("prospective"))
        seen = {a.get("candidate") for a in self.accesses() if a["split"] == "holdout" and a["outcome"] == "allowed"}
        seen_specs = self.holdout_specs().union(*(reg.holdout_specs() for reg in self.older()))
        for c in out.values():
            c["holdout_seen"] = c["candidate"] in seen or c["spec_hash"] in seen_specs
        return [c for c in out.values() if family is None or c["family"] == family]

    def holdout_specs(self) -> set[str]:
        """Spec hashes with a recorded holdout evaluation that produced figures, in any family. This, not the access log, is
        what spends a holdout: an 'aborted' line or a shortened access.jsonl cannot re-arm a holdout whose figures exist."""
        return {r["spec_hash"] for r in self.rows(split="holdout") if r.get("status") == "ok"}

    def seen_twin(self, dev_id: str | None, shash: str) -> str | None:
        """A rule whose holdout was seen, here or in an older record this one follows, and whose development trades are these ones, or nearly
        (`nearly_same_trades`): the same strategy spelled differently, or with a filter that hardly binds. Returns its spec hash, or None."""
        if not dev_id:
            return None
        try:
            mine = self.get(dev_id)
        except KeyError:
            return None
        for reg in (self, *self.older()):
            seen = reg.holdout_specs() | {x["spec_hash"] for x in reg.candidates() if x.get("holdout_seen")}
            for h in sorted(seen - {shash}):
                theirs = next((r for r in reg.rows(split="development", spec=h) if r.get("status") == "ok"), None)
                if theirs is None or (reg is self and theirs["id"] == mine["id"]) or instruments(theirs.get("spec")) != instruments(mine.get("spec")):
                    continue
                pair = side_by_side(self, mine, reg, theirs)
                if pair is not None and (same_trades(*pair) or nearly_same_trades(*pair)):
                    return h
        return None

    def holdout_twin(self, c: dict) -> str | None:
        """`seen_twin` of a candidate, by its development evaluation."""
        return self.seen_twin(c.get("development_evaluation"), c["spec_hash"])

    def candidate_of(self, family: str, shash: str) -> dict | None:
        return next((c for c in self.candidates(family) if c["spec_hash"] == shash), None)

    def register_candidate(self, family: str, spec: dict, team: str, note: str = "") -> dict:
        """Put a configuration forward for validation. It needs a recorded development evaluation of exactly this
        configuration (the development evidence), and a family holds at most 3 candidates (counting, under any family name, the
        candidates that differ from this one only in parameter values: they are one parameter grid). A candidate registered after a
        holdout of its family was seen has its holdout spent, and so has one that differs only in parameter values from a
        candidate of any family whose holdout was seen (a changed candidate under a new family name is still a changed
        candidate)."""
        spec = normal_spec(spec)
        h = spec_hash(spec)
        with self._locked():
            cur = self.candidates(family)
            if any(c["spec_hash"] == h for c in cur):
                return next(c for c in cur if c["spec_hash"] == h)
            other = next((c for c in self.candidates() if c["spec_hash"] == h), None)
            if other is not None:  # the candidate id is c-<spec hash>: a second family's entry would overwrite the first's
                raise P.ProtocolError(f"This exact configuration is already a candidate of the family {other['family']!r} ({other['candidate']}); one configuration "
                                      "is one candidate, under one family.")
            if len(cur) >= P.MAX_CANDIDATES_PER_FAMILY:
                raise P.ProtocolError(f"The family {family!r} already has {len(cur)} candidates; the protocol allows {P.MAX_CANDIDATES_PER_FAMILY}.")
            sk = skeleton(spec)
            same = [c for c in self.candidates() if skeleton(c["spec"]) == sk]
            if len(same) >= P.MAX_CANDIDATES_PER_FAMILY:  # a family is one hypothesis and its whole parameter grid, whatever it is called
                raise P.ProtocolError(f"{len(same)} candidates differing from this one only in parameter values are already registered (families "
                                      f"{sorted({c['family'] for c in same})}): they are one hypothesis family, which the protocol allows {P.MAX_CANDIDATES_PER_FAMILY} candidates.")
            dev = [r for r in self.rows(family=family, split="development", spec=h) if r.get("status") == "ok"]
            if not dev:
                raise P.ProtocolError("A candidate is registered on development evidence: no development evaluation of exactly this configuration is recorded in this family.")
            mine = self.trade_vector(dev[-1])
            for o in self.candidates():
                try:
                    other = self.get(o["development_evaluation"]) if o.get("development_evaluation") else None
                    theirs = self.trade_vector(other) if other and unit_of(other) == unit_of(dev[-1]) else None  # dollars are not basis points
                except (KeyError, OSError):
                    theirs = None
                if theirs is not None and same_trades(mine, theirs):  # a key the evaluator never reads changes the hash, not the trades
                    raise P.ProtocolError(f"This configuration's development trades are identical to those of the candidate {o['candidate']} (family {o['family']!r}): "
                                          "it is the same strategy spelled differently, and it is already a candidate.")
            spent = any(c["holdout_seen"] for c in cur) or any(c["holdout_seen"] for c in same)
            for older in self.older():  # a holdout seen in the record this one follows is seen: a new registry does not give it back
                spent = spent or any(r["spec_hash"] == h or skeleton(r["spec"]) == sk for r in older.rows(split="holdout") if r.get("status") == "ok")
            spent = spent or self.seen_twin(dev[-1]["id"], h) is not None  # nor does a filter that hardly binds, or an exit a few minutes later
            row = self._append("candidates.jsonl", [{"event": "candidate", "candidate": f"c-{h}", "time": _now(), "family": family, "team": team, "spec": spec, "spec_hash": h,
                                                     "development_evaluation": dev[-1]["id"], "holdout_spent": spent, "note": note}])[0]
        return {**{k: v for k, v in row.items() if k not in ("seq", "prev", "event")}, "frozen": False, "holdout_seen": False}

    def freeze(self, candidate: str, by: str, review: str) -> dict:
        """Freeze a candidate for its single holdout evaluation. `review` is the reference to the skeptics' review: the
        protocol puts holdout after it, so a freeze without one is refused."""
        if not str(review or "").strip():
            raise P.ProtocolError("A candidate is frozen after the skeptics' review: say which review (its text or where it is).")
        with self._locked():
            c = next((x for x in self.candidates() if x["candidate"] == candidate), None)
            if c is None:
                raise KeyError(f"no candidate {candidate}")
            if not self.rows(family=c["family"], split="validation", spec=c["spec_hash"]):
                raise P.ProtocolError("This candidate has no validation evaluation yet; it is frozen after validation.")
            if not c["frozen"]:
                self._append("candidates.jsonl", [{"event": "freeze", "candidate": candidate, "time": _now(), "by": by, "review": str(review)[:2000]}])
        return next(x for x in self.candidates() if x["candidate"] == candidate)

    def note_prospective(self, candidate: str, info: dict) -> dict:
        with self._locked():
            self._append("candidates.jsonl", [{"event": "prospective", "candidate": candidate, "time": _now(), "prospective": info}])
        return next(x for x in self.candidates() if x["candidate"] == candidate)

    # ------------------------------------------------------------------ the lock
    def accesses(self) -> list[dict]:
        return self._read("access.jsonl")

    def set_officer_token(self, token: str) -> None:
        """Give this registry an officer token (once). After this, holdout needs the token as well as the role."""
        f = self.path / "officer.json"
        with self._locked():
            if f.exists():
                raise P.ProtocolError("This registry already has an officer token; it cannot be replaced.")
            f.write_text(json.dumps({"sha256": hashlib.sha256(token.encode()).hexdigest(), "set": _now()}))

    def _log_access(self, **row) -> dict:
        return self._append("access.jsonl", [{"time": _now(), "pid": os.getpid(), **row}])[0]

    def authorize(self, split: str, role: str, family: str, shash: str, team: str, token: str | None = None, variant: str | None = None, objection: str | None = None) -> dict | None:
        """Decide whether this evaluation may run, and write the decision down. Development: always. Validation: only a
        registered candidate. Holdout: never for a research role; for the evaluation officer once per frozen candidate
        whose holdout is not spent. Raises ProtocolError when refused (the refusal is recorded too). `variant`: a diagnostic of the
        configuration `shash` (its cost stress), allowed as the configuration is and logged as what it is. `objection`: why the caller must not run it although the
        candidate may be evaluated (its signal is another program now): refused with that reason. Nothing was looked at, so it is no attempt."""
        if role not in P.ROLES:
            raise ValueError(f"unknown role {role!r}: one of {', '.join(P.ROLES)}")
        if split == "development":
            return None
        with self._locked():
            c = self.candidate_of(family, shash)
            why, note = None, {}
            if split == "holdout" and role != "evaluation_officer":
                why = "Holdout is not evaluated by a research role."
            elif split == "prospective" and (c is None or not c.get("prospective")):
                why = "Prospective sessions are evaluated for a candidate registered for paper tracking (leaderboard.register_prospective)."
            elif c is None:
                why = f"This configuration is not a registered candidate of the family {family!r}: {split} is evaluated for registered candidates only."
            elif split == "validation":
                # The first validation evaluation with figures is the one the evidence reads (stats.validation_bh, leaderboard.evidence_from): a second
                # is a rerun, recorded as such, and cannot replace it. Attempts that ended without figures are limited: a signal that fails when it does
                # not like what it reads would otherwise be run again until it passes.
                first = next((r["id"] for r in self.rows(family=family, split="validation", spec=shash) if r.get("status") == "ok"), None)
                asked = [a for a in self.accesses() if a["split"] == "validation" and a.get("candidate") == c["candidate"] and a["outcome"] == "allowed" and not a.get("variant")]
                blank = len(asked) - sum(1 for r in self.rows(family=family, split="validation", spec=shash) if r.get("status") == "ok")
                if first is None and variant:  # its cost stress would show the validation of a plan whose own was never made, or was refused
                    why = "A cost stress is run after the plan's own evaluation with figures on the same split: this candidate has none on validation."
                elif first is None and blank >= MAX_FAILED_VALIDATIONS:
                    why = (f"The validation of this candidate failed or was interrupted {blank} times without figures: it is not attempted again. "
                           "A candidate whose validation cannot be completed is Inconclusive.")
                note = {"attempts_without_figures": blank} if blank else {}
                if first is not None:
                    note["repeat_of"] = first
            elif split == "holdout":
                tok = self.path / "officer.json"
                done = [a for a in self.accesses() if a["split"] == "holdout" and (a.get("candidate") == c["candidate"] or a.get("spec_hash") == shash)]
                # an allowed request with no later 'aborted' line, or figures recorded for this spec in any family, spend it
                lost = sum(1 for a in done if a["outcome"] == "aborted")
                spent = sum(1 for a in done if a["outcome"] == "allowed") > lost or shash in self.holdout_specs()
                twin = None if spent else self.holdout_twin(c)
                heads = [n for n in ("registry.jsonl", "access.jsonl") if self._head_ok(n) is False]
                if variant:
                    why = "The holdout is evaluated once, by the plan itself: its cost stress is run on development and validation."
                elif heads:
                    why = (f"In the registry's {' and '.join(heads)} the line its head file names is missing or changed (a line was edited, or the file was cut short): "
                           "no holdout is evaluated.")
                elif tok.exists() and hashlib.sha256(str(token or "").encode()).hexdigest() != json.loads(tok.read_text())["sha256"]:
                    why = "This registry has an officer token and the one given does not match it."
                elif not c["frozen"]:
                    why = "Holdout is evaluated for a frozen candidate: freeze it first (after validation and the skeptics' review)."
                elif c.get("holdout_spent"):
                    why = ("This candidate was registered after a holdout of its family, or of a candidate differing from it only in parameter values, had been seen: "
                           "its holdout is spent. The best class it can reach is awaiting prospective validation.")
                elif spent:
                    why = "The holdout of this candidate has already been evaluated once. It is not evaluated again."
                elif lost >= MAX_FAILED_VALIDATIONS:
                    why = (f"The holdout evaluation of this candidate failed {lost} times without figures: it is not attempted again. A program that fails when it does not "
                           "like what it reads could otherwise be run until it passes.")
                elif twin:
                    why = (f"This candidate's development trades are identical to those of {twin}, or nearly, whose holdout was already evaluated: it is the same strategy "
                           "spelled differently, and its holdout is spent.")
            why = why or objection
            extra = {**(note if split == "validation" and c is not None else {}), **({"variant": variant} if variant else {})}
            self._log_access(split=split, role=role, team=team, family=family, spec_hash=shash, candidate=(c or {}).get("candidate"), outcome="refused" if why else "allowed", reason=why, **extra)
        if why:
            raise P.ProtocolError(why)
        return c

    def aborted(self, split: str, role: str, family: str, shash: str, team: str, candidate: str | None, error: str) -> None:
        """An allowed evaluation failed before it produced a figure: say so, so that the single holdout use is not lost to a crash."""
        with self._locked():
            self._log_access(split=split, role=role, team=team, family=family, spec_hash=shash, candidate=candidate, outcome="aborted", reason=error[:300])


def combined(paths: list[Path | str]) -> dict:
    """What several records hold together, counted without changing any of them: the old programme record beside the registries opened since. A
    configuration (spec hash) in two records is one configuration, and evaluations with the same trades on the same split are one set of trades,
    whatever they are called. Nothing is written, not even a folder."""
    records: list[dict] = []
    specs: set[str] = set()
    trades: dict[tuple, set] = {}
    seen_in: dict[str, list[str]] = {}
    renamed: dict[str, set] = {}
    rows_all = ok_all = 0
    for p in paths:
        reg = Registry(p, readonly=True)
        if not (reg.path / "registry.jsonl").exists():
            records.append({"path": str(reg.path), "rows": 0, "configurations": 0, "note": "no evaluation is recorded there"})
            continue
        mine: set[str] = set()
        rows, blocks = reg.rows(), {}
        ok = 0
        for r in rows:
            h = configuration_of(r)
            if h:
                mine.add(h)
                fam, team = str(r.get("family")), r.get("team_registry")  # a merged record writes a name two teams used as <team>/<name>
                renamed.setdefault(h, set()).add(fam[len(team) + 1:] if team and fam.startswith(f"{team}/") else fam)
            if r.get("status") != "ok" or not r.get("vector"):
                continue
            ok += 1
            blocks.setdefault(r["vector"]["file"], []).append(r)
        for f, rs in blocks.items():  # each vector file is read once
            try:
                block = np.load(reg.path / "vectors" / f, mmap_mode="r")
            except OSError:
                continue
            for r in rs:
                v = np.asarray(block[r["vector"]["index"]][0], float)
                if unit_of(r) == "usd" and not str(r.get("vector_rule") or "").startswith("usd15"):
                    v = np.where(v == 0, np.nan, v)
                t = trades_sha(v)
                if t is not None and not r.get("variant_of"):
                    trades.setdefault((unit_of(r), r.get("split"), t), set()).add(r.get("spec_hash"))
        for h in mine:
            seen_in.setdefault(h, []).append(str(reg.path))
        specs |= mine
        rows_all, ok_all = rows_all + len(rows), ok_all + ok
        records.append({"path": str(reg.path), "rows": len(rows), "with_figures": ok, "configurations": len(mine), "candidates": len(reg.candidates()),
                        "holdouts_with_figures": len(reg.holdout_specs()), "merged_program": reg.program is not None})
    return {"records": records, "rows": rows_all, "with_figures": ok_all, "configurations": len(specs), "configurations_in_more_than_one_record": sum(1 for v in seen_in.values() if len(v) > 1),
            "configurations_under_more_than_one_family_name": sum(1 for v in renamed.values() if len(v) > 1),
            "distinct_trades": {s: sum(1 for k in trades if k[1] == s) for s in sorted({k[1] for k in trades})},
            "configurations_with_the_trades_of_another": sum(len(v) - 1 for v in trades.values() if len(v) > 1),
            "counting": "a configuration is a distinct spec hash; a rerun of one and a cost stress of a plan add none. Distinct trades: the same sessions and results to 0.0001"}


def code_fingerprint() -> dict:
    """The lab's own source, hashed, and the repository commit it sits on (read from .git, nothing is run)."""
    here = Path(__file__).resolve().parent
    h = hashlib.sha256()
    for f in sorted(here.glob("*.py")):
        h.update(f.name.encode() + f.read_bytes())
    commit = None
    try:
        git = here.parents[2] / ".git"
        head = (git / "HEAD").read_text().strip()
        commit = ((git / head[5:]).read_text().strip() if head.startswith("ref: ") else head)[:12]
    except OSError:
        pass
    return {"lab": h.hexdigest()[:12], "commit": commit}


_started = time.time()

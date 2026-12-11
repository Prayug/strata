"""The append-only registry of the research protocol.

One folder holds everything a research program did:

  registry.jsonl      one line per evaluation of a configuration on a split (team, family, exact configuration, split,
                      counts, metrics, fingerprints, time). Lines are chained: each carries the hash of the line before
                      it, so a removed or edited line is found by `verify()`. Nothing here is ever rewritten.
  vectors/*.npy       the per-session vectors of those evaluations ([2, sessions] float32: net return, and net return in
                      excess of the unconditional drift), which the family-wise bootstrap needs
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
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from strata.lab import protocol as P

GENESIS = "0" * 16


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def spec_hash(spec: dict) -> str:
    return hashlib.sha256(canonical(spec).encode()).hexdigest()[:16]


def skeleton(spec: dict) -> str:
    """A spec with every number taken out: two configurations that differ only in parameter values share it. A candidate
    changed after its holdout was seen is recognised by it even when it is put forward under another family name."""
    def strip(x):
        if isinstance(x, dict):
            return {k: strip(v) for k, v in x.items()}
        if isinstance(x, list):
            return [strip(v) for v in x]
        return "#" if isinstance(x, (int, float)) and not isinstance(x, bool) else x
    return hashlib.sha256(canonical(strip(spec)).encode()).hexdigest()[:16]


def same_trades(a: np.ndarray, b: np.ndarray) -> bool:
    """Two per-session vectors with the same trade sessions and the same values (within 1e-6 bp): the same strategy on the
    evidence, whatever its spec says."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    return a.shape == b.shape and bool(np.isfinite(a).any()) and np.array_equal(np.isfinite(a), np.isfinite(b)) \
        and bool(np.allclose(np.nan_to_num(a), np.nan_to_num(b), rtol=0, atol=1e-6))


def default_path() -> Path:
    from strata.config import get_settings
    return get_settings().data_dir / "lab"


CHAINED = ("registry.jsonl", "candidates.jsonl", "access.jsonl", "grids.jsonl")


def vector_sha(block: np.ndarray) -> str:
    """The hash of one stored [2, sessions] float32 vector block (its bytes, C order)."""
    return hashlib.sha256(np.ascontiguousarray(block, dtype=np.float32).tobytes()).hexdigest()[:16]


class Registry:
    def __init__(self, path: Path | str | None = None):
        self.path = Path(path) if path is not None else default_path()
        (self.path / "vectors").mkdir(parents=True, exist_ok=True)
        self._rows_cache: tuple[int, list[dict]] | None = None
        # a merged program record (merge.py): every team's lines, wrapped, read through as one registry; never written to
        # except by the merge itself
        prog = self.path / "program.json"
        self.program: dict | None = json.loads(prog.read_text()) if prog.exists() else None
        self._merge_writing = False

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
        if self.program is not None and not self._merge_writing:
            raise P.ProtocolError("This is a merged program record (python -m strata.lab merge): it is read, not written. Evaluate in a team's registry and merge again.")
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
        vector block a row names, and in a merged record that every team line still has the hash it had in its team's file."""
        out = {}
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
            ok = bad is None and head is not False and src_bad is None
            out[name] = {"lines": n, "intact": ok, "last_line_covered": bool(head) and not uncovered, **({"first_broken_line": bad} if bad else {}),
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
        out["vectors"] = {"checked": sum(1 for r in self.rows() if (r.get("vector") or {}).get("sha256")), "intact": not bad_vec, **({"changed": bad_vec[:50]} if bad_vec else {})}
        out["intact"] = all(v["intact"] for v in out.values())
        return out

    # ------------------------------------------------------------------ evaluations
    def record(self, rows: list[dict], vectors: np.ndarray, label: str = "") -> list[dict]:
        """Write evaluations: `vectors` is [len(rows), 2, sessions]. Returns the rows as stored (with their ids)."""
        vectors = np.asarray(vectors, dtype=np.float32)
        if vectors.ndim != 3 or vectors.shape[0] != len(rows):
            raise ValueError("one [2, sessions] vector block per row is required")
        with self._locked():
            seq, _ = self._tail("registry.jsonl")
            name = f"v{seq + 1:07d}-{len(rows)}.npy"
            tmp = self.path / "vectors" / f".{name}.{os.getpid()}.tmp"
            with open(tmp, "wb") as fh:
                np.save(fh, vectors)
            os.replace(tmp, self.path / "vectors" / name)
            stamp = _now()
            stored = self._append("registry.jsonl", [{"id": f"e{seq + 1 + i:07d}", "time": stamp, **r, "vector": {"file": name, "index": i, "sessions": int(vectors.shape[2]),
                                                                                                                  "sha256": vector_sha(vectors[i])}} for i, r in enumerate(rows)])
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
        """[2, sessions]: net return per session, and net return in excess of drift."""
        row = self.get(row) if isinstance(row, str) else row
        v = row["vector"]
        return np.load(self.path / "vectors" / v["file"], mmap_mode="r")[v["index"]]

    def count(self, family: str | None = None) -> int:
        """Rows: every evaluation, on any split, failed or not. With `family`, the rows of that family."""
        return len(self.rows(family=family))

    def trials(self, family: str | None = None) -> int:
        """Trials: distinct configurations evaluated (spec hashes, on any split, failed or not). A configuration evaluated
        again (a rerun, its full report after a grid row, the same rules tried by two teams in a merged record) is one trial."""
        return len({r.get("spec_hash") for r in self.rows(family=family)})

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
        seen_specs = self.holdout_specs()
        for c in out.values():
            c["holdout_seen"] = c["candidate"] in seen or c["spec_hash"] in seen_specs
        return [c for c in out.values() if family is None or c["family"] == family]

    def holdout_specs(self) -> set[str]:
        """Spec hashes with a recorded holdout evaluation that produced figures, in any family. This, not the access log, is
        what spends a holdout: an 'aborted' line or a shortened access.jsonl cannot re-arm a holdout whose figures exist."""
        return {r["spec_hash"] for r in self.rows(split="holdout") if r.get("status") == "ok"}

    def holdout_twin(self, c: dict) -> str | None:
        """A candidate whose holdout was seen and whose development vector is identical to this candidate's: the same
        strategy spelled differently (a key the evaluator never reads changes the spec hash, not the trades). Returns its spec
        hash, or None."""
        dev_id = c.get("development_evaluation")
        if not dev_id:
            return None
        try:
            mine = np.asarray(self.vector(dev_id), float)
        except (KeyError, OSError):
            return None
        seen = self.holdout_specs() | {x["spec_hash"] for x in self.candidates() if x.get("holdout_seen")}
        for o in self.candidates():
            if o["spec_hash"] == c["spec_hash"] or o["spec_hash"] not in seen or not o.get("development_evaluation"):
                continue
            try:
                theirs = np.asarray(self.vector(o["development_evaluation"]), float)
            except (KeyError, OSError):
                continue
            if same_trades(mine, theirs):
                return o["spec_hash"]
        return None

    def candidate_of(self, family: str, shash: str) -> dict | None:
        return next((c for c in self.candidates(family) if c["spec_hash"] == shash), None)

    def register_candidate(self, family: str, spec: dict, team: str, note: str = "") -> dict:
        """Put a configuration forward for validation. It needs a recorded development evaluation of exactly this
        configuration (the development evidence), and a family holds at most 3 candidates (counting, under any family name, the
        candidates that differ from this one only in parameter values: they are one parameter grid). A candidate registered after a
        holdout of its family was seen has its holdout spent, and so has one that differs only in parameter values from a
        candidate of any family whose holdout was seen (a changed candidate under a new family name is still a changed
        candidate)."""
        from strata.lab.strategy import normalise
        spec = normalise(spec) if spec.get("kind") != "options_plan" else spec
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
            mine = np.asarray(self.vector(dev[-1]), float)
            for o in self.candidates():
                try:
                    theirs = np.asarray(self.vector(o["development_evaluation"]), float) if o.get("development_evaluation") else None
                except (KeyError, OSError):
                    theirs = None
                if theirs is not None and same_trades(mine, theirs):  # a key the evaluator never reads changes the hash, not the trades
                    raise P.ProtocolError(f"This configuration's development trades are identical to those of the candidate {o['candidate']} (family {o['family']!r}): "
                                          "it is the same strategy spelled differently, and it is already a candidate.")
            spent = any(c["holdout_seen"] for c in cur) or any(c["holdout_seen"] for c in same)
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

    def authorize(self, split: str, role: str, family: str, shash: str, team: str, token: str | None = None) -> dict | None:
        """Decide whether this evaluation may run, and write the decision down. Development: always. Validation: only a
        registered candidate. Holdout: never for a research role; for the evaluation officer once per frozen candidate
        whose holdout is not spent. Raises ProtocolError when refused (the refusal is recorded too)."""
        if role not in P.ROLES:
            raise ValueError(f"unknown role {role!r}: one of {', '.join(P.ROLES)}")
        if split == "development":
            return None
        with self._locked():
            c = self.candidate_of(family, shash)
            why = None
            if split == "holdout" and role != "evaluation_officer":
                why = "Holdout is not evaluated by a research role."
            elif split == "prospective" and (c is None or not c.get("prospective")):
                why = "Prospective sessions are evaluated for a candidate registered for paper tracking (leaderboard.register_prospective)."
            elif c is None:
                why = f"This configuration is not a registered candidate of the family {family!r}: {split} is evaluated for registered candidates only."
            elif split == "holdout":
                tok = self.path / "officer.json"
                done = [a for a in self.accesses() if a["split"] == "holdout" and (a.get("candidate") == c["candidate"] or a.get("spec_hash") == shash)]
                # an allowed request with no later 'aborted' line, or figures recorded for this spec in any family, spend it
                spent = sum(1 for a in done if a["outcome"] == "allowed") > sum(1 for a in done if a["outcome"] == "aborted") or shash in self.holdout_specs()
                twin = None if spent else self.holdout_twin(c)
                heads = [n for n in ("registry.jsonl", "access.jsonl") if self._head_ok(n) is False]
                if heads:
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
                elif twin:
                    why = (f"This candidate's development trades are identical to those of {twin}, whose holdout was already evaluated: it is the same strategy "
                           "spelled differently, and its holdout is spent.")
            self._log_access(split=split, role=role, team=team, family=family, spec_hash=shash, candidate=(c or {}).get("candidate"), outcome="refused" if why else "allowed", reason=why)
        if why:
            raise P.ProtocolError(why)
        return c

    def aborted(self, split: str, role: str, family: str, shash: str, team: str, candidate: str | None, error: str) -> None:
        """An allowed evaluation failed before it produced a figure: say so, so that the single holdout use is not lost to a crash."""
        with self._locked():
            self._log_access(split=split, role=role, team=team, family=family, spec_hash=shash, candidate=candidate, outcome="aborted", reason=error[:300])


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

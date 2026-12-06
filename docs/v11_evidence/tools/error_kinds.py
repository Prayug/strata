"""Counts, and nothing but counts, of how the turns of a run that ended in an error ended.

    python error_kinds.py <run_root> [<config>...]

Reads each run's state.json and, for every stage whose disposition is "error", matches the text shown to the user against the
fixed sentences with which the application ends a turn in an error (backend/strata/ai/toolagent.py, the `_stop` calls). It
prints the number of stages of each kind and never a word of a question, a reply or a record, so it can be run while the
sealed set is still unread.
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

KINDS = [
    ("more than the limit of model calls for one message", re.compile(r"needed more than \d+ model calls")),
    ("more than the limit of seconds for one message", re.compile(r"needed more than \d+ seconds")),
    ("more than the limit of tool calls for one message", re.compile(r"needed more than \d+ tool calls")),
    ("three unusable tool calls in a row", re.compile(r"three tool calls in a row that could not be used")),
    ("every plan the model wrote was unusable", re.compile(r"none of them could be used as written")),
    ("the model could not be used (provider error or time-out)", re.compile(r"The model could not be used")),
    ("the model declined", re.compile(r"The model declined to answer")),
    ("the model's reply was cut off", re.compile(r"cut off before it said anything")),
    ("the model returned an empty reply", re.compile(r"returned an empty reply")),
    ("the reply stated figures no tool returned", re.compile(r"stated figures that no tool returned")),
    ("the result could not be read back", re.compile(r"could not be read back from the store of results")),
    ("no model that supports tools is chosen", re.compile(r"supports tools")),
]


def strings(o):
    if isinstance(o, str):
        yield o
    elif isinstance(o, dict):
        for k, v in o.items():
            if k.startswith("technical_record") or k in ("tools_called", "lookups"):
                continue  # what was computed, not what the user was told
            yield from strings(v)
    elif isinstance(o, list):
        for v in o:
            yield from strings(v)


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    root = Path(argv[0])
    configs = argv[1:] or sorted(p.name for p in root.iterdir() if (p / "state.json").is_file())
    for c in configs:
        f = root / c / "state.json"
        if not f.is_file():
            print(f"{c}: no state.json")
            continue
        recs = json.loads(f.read_text()).get("records") or []
        recs = list(recs.values()) if isinstance(recs, dict) else recs
        kinds, n_err, n_stage = Counter(), 0, 0
        with_result = 0
        for r in recs:
            for i, st in enumerate(r.get("stages") or [], 1):
                n_stage += 1
                if st.get("disposition") != "error":
                    continue
                n_err += 1
                text = "\n".join(strings(st))
                hit = next((name for name, rx in KINDS if rx.search(text)), "another kind of error (not one of the tool agent's sentences)")
                kinds[(i, hit)] += 1
                if "The result above was calculated before that" in text:
                    with_result += 1
        print(f"{c}: {n_err} error stages of {n_stage} stages recorded ({with_result} of them after a result had already been calculated and shown)")
        for (i, name), n in sorted(kinds.items()):
            print(f"  stage {i}: {n:3d}  {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

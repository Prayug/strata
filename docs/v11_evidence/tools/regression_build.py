"""Build the permanent regression set from V10's held-out questions (the brief: "Use the V10 failures as a permanent
regression set").

    regression_build.py extract <regression_run_dir> <tally.json> <out.jsonl>
        One line per turn of V10's held-out set: the conversation, what its author meant, V10's own verdict on it, the verdict
        of the V11 regression run (Claude through the MCP tools, judged blind twice), and, for a turn that run got right, the
        plan(s) it ran: the known-right representation of the question.
    regression_build.py run <out.jsonl> --shard I/K
        Run every such plan on the stored history with the current code and write what came back (status, headline, the
        number of sessions or trades) to <out.jsonl>.shard-I.json. Slow for backtests: start K of them side by side.
    regression_build.py merge <out.jsonl> K
        Put the shards' results into the file as each plan's `expect`.

Run from the backend folder with the application's interpreter. These questions have been seen: passing them again is a
regression check, never evidence that anything improved.
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
HELDOUT = REPO / "docs" / "v10_evidence" / "eval" / "heldout"
V10_VERDICTS = REPO / "docs" / "v10_evidence" / "heldout_run" / "A" / "verdicts_final.json"
RIGHT_AT_ONCE = ("R", "C", "B", "G")


def right(v: str, after: str) -> bool:
    """Did the turn end on what its author meant (at once, or after the simulated user's reply)?"""
    return (v in RIGHT_AT_ONCE and after in ("none", None, "")) or after == "R2"


def extract(run_dir: Path, tally: Path, out: Path) -> None:
    from strata.ai import heldout_v11 as H
    v10 = {r["key"]: r for r in json.loads(V10_VERDICTS.read_text())}
    v11 = {r["key"]: r for r in json.loads(tally.read_text())}
    state = json.loads((run_dir / "state.json").read_text())
    rows, gold = [], 0
    for f in sorted(HELDOUT.glob("*.jsonl")):
        for it in H.load_authored(f):
            key = f"{f.stem}/{it['id']}"
            for i, t in enumerate(it["turns"]):
                tk = f"{key}#{i + 1}"
                a, b = v10.get(tk) or {}, v11.get(tk) or {}
                rec = (state["records"].get(tk) or {"stages": []})
                plans = []
                if b and right(b.get("v"), b.get("after")) and rec["stages"]:
                    for p in rec["stages"][-1].get("plans_run") or []:
                        if p.get("status") in ("confirmed", "empty", "withheld") and isinstance(p.get("json"), dict):
                            plans.append({"kind": p.get("kind"), "plan": p["json"], "reading_then": p.get("reading"), "status_then": p.get("status")})
                gold += len(plans)
                rows.append({"key": tk, "conversation_before": [x["text"] for x in it["turns"][:i]], "user": t["text"],
                             "author": {k: t.get(k) for k in H.AUTHOR_FIELDS},
                             "v10": {"verdict": a.get("v"), "after_reply": a.get("after"), "failed": bool(a) and not right(a.get("v"), a.get("after")) and bool(a.get("in_scope"))},
                             "v11_regression_run": {"verdict": b.get("v"), "after_reply": b.get("after"), "in_scope": b.get("in_scope")},
                             "gold_plans": plans})
    out.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n")
    print(f"{len(rows)} turns, {sum(1 for r in rows if r['v10']['failed'])} that V10 failed in scope, {sum(1 for r in rows if r['gold_plans'])} with a known-right plan ({gold} plans) -> {out}")


def _kit():
    from strata.data.store import MarketStore
    from strata.plan import toolkit as T
    return T.Toolkit(store=MarketStore(), results=Path(tempfile.mkdtemp(prefix="strata-regression-")))


def brief(r: dict) -> dict:
    """What of a result must stay the same from one version to the next."""
    if r.get("error"):
        return {"error": r["error"].get("kind"), "message": str(r["error"].get("message"))[:300]}
    f = r.get("figures") or {}
    out = {"status": r.get("status"), "headline": r.get("headline"), "reading": r.get("reading")}
    if r.get("kind") == "backtest":
        out["trades"] = f.get("trades") if r.get("status") != "withheld" else None
        out["net_pnl"] = round(f["net_pnl"], 2) if f.get("net_pnl") is not None else None
    else:
        out["sessions_meeting_conditions"] = r.get("selected")
    return out


def run(out: Path, shard: str) -> None:
    i, k = (int(x) for x in shard.split("/"))
    kit = _kit()
    # a plan that builds on an earlier result ("the losing days of result X") cannot be run alone: it has no `expect`
    jobs = [(r["key"], n, p) for r in map(json.loads, out.read_text().splitlines()) for n, p in enumerate(r["gold_plans"]) if '"from_result"' not in json.dumps(p["plan"])]
    mine = [j for idx, j in enumerate(jobs) if idx % k == i - 1]
    part = out.with_suffix(f".shard-{i}.json")
    done = json.loads(part.read_text()) if part.exists() else {}
    for key, n, p in mine:
        tag = f"{key}|{n}"
        if tag in done:
            continue
        r = kit.call("run_backtest" if p["kind"] == "backtest" else "run_study", {"plan": p["plan"]})
        done[tag] = brief(r)
        part.write_text(json.dumps(done, indent=0))
        print(tag, done[tag].get("status") or done[tag].get("error"), flush=True)
    print(f"shard {shard}: {len(mine)} plans")


def merge(out: Path, k: int) -> None:
    got: dict = {}
    for i in range(1, k + 1):
        part = out.with_suffix(f".shard-{i}.json")
        if part.exists():
            got.update(json.loads(part.read_text()))
    rows = [json.loads(x) for x in out.read_text().splitlines()]
    n = miss = 0
    for r in rows:
        for j, p in enumerate(r["gold_plans"]):
            e = got.get(f"{r['key']}|{j}")
            if e is None:
                miss += 1
                continue
            p["expect"] = e
            n += 1
    out.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n")
    from collections import Counter
    print(f"{n} plans with a recorded result, {miss} without; statuses: {dict(Counter((p.get('expect') or {}).get('status') or 'error' for r in rows for p in r['gold_plans']))}")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["extract"] and len(a) == 4:
        extract(Path(a[1]), Path(a[2]), Path(a[3]))
    elif a[:1] == ["run"] and len(a) == 4 and a[2] == "--shard":
        run(Path(a[1]), a[3])
    elif a[:1] == ["merge"] and len(a) == 3:
        merge(Path(a[1]), int(a[2]))
    else:
        sys.exit(__doc__)

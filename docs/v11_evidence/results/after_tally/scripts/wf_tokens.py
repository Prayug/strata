"""Token use of a workflow's agents, summed by the first part of each agent's label (assistant, user, judge, ...).

    wf_tokens.py <workflow transcript dir> [<dir> ...]

Reads journal.jsonl for the labels and each agent's own transcript for the usage the client recorded with every model
reply. Prints totals only (no message text). A reply's usage is counted once: transcripts repeat a message id when a reply
has several parts, and the largest output count recorded for that id is the one taken."""
import collections
import json
import sys
from pathlib import Path

tot = collections.defaultdict(lambda: collections.Counter())
for d in sys.argv[1:]:
    d = Path(d)
    labels = {}
    for line in (d / "journal.jsonl").read_text().splitlines():
        try:
            j = json.loads(line)
        except ValueError:
            continue
        if j.get("type") == "started":
            labels[j["agentId"]] = j.get("label", "?")
    for f in sorted(d.glob("agent-*.jsonl")):
        aid = f.stem.split("-", 1)[1]
        kind = labels.get(aid, "?").split(":")[0]
        best: dict = {}  # message id -> the usage of that reply; a reply written in several parts repeats its id, and the
        for line in f.read_text().splitlines():  # part written last carries the whole reply's output count: keep the largest
            try:
                j = json.loads(line)
            except ValueError:
                continue
            m = j.get("message") or {}
            u = m.get("usage")
            if j.get("type") != "assistant" or not u:
                continue
            k = m.get("id") or f"line{len(best)}"
            if k not in best or int(u.get("output_tokens") or 0) > int(best[k][0].get("output_tokens") or 0):
                best[k] = (u, m.get("model"))
        c = tot[kind]
        for u, model in best.values():
            c["replies"] += 1
            c["input"] += int(u.get("input_tokens") or 0)
            c["cache_write"] += int(u.get("cache_creation_input_tokens") or 0)
            c["cache_read"] += int(u.get("cache_read_input_tokens") or 0)
            c["output"] += int(u.get("output_tokens") or 0)
            c["model:" + str(model)] += 1
        tot[kind]["agents"] += 1
for kind, c in sorted(tot.items()):
    models = {k[6:]: v for k, v in c.items() if k.startswith("model:")}
    print(f"{kind}: agents {c['agents']}, model replies {c['replies']}, input {c['input']:,} + cache write {c['cache_write']:,} + cache read {c['cache_read']:,}, output {c['output']:,}; models {models}")

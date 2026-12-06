"""round_tokens.py <workflows folder> <out.json> <id=name> ...

For each named run of agents, from the agents' own records kept by the desktop application: agents, model replies (by message
id), tokens in not cached, written to cache, read from cache, tokens out, tool calls, the models named, the local time of the
first and of the last record that carries a time, and the sum over the agents of the size of the conversation at its last
reply. The last is what the application reports for a run as its "subagent tokens".

Several runs are counted as one row when their ids are joined with "+": id1+id2=name."""
import glob, json, os, sys
from datetime import datetime
from zoneinfo import ZoneInfo

P, OUT, pairs = sys.argv[1], sys.argv[2], sys.argv[3:]
LOCAL = ZoneInfo("America/Los_Angeles")
rows = []
for pair in pairs:
    wids, name = pair.split("=", 1)
    wids = wids.split("+")
    r = {"run": name, "runs": len(wids), "agents": 0, "replies": 0, "in_not_cached": 0, "written_to_cache": 0, "read_from_cache": 0, "out": 0,
         "tool_calls": 0, "conversation_sizes_at_the_end": 0, "models": [], "first_record": None, "last_record": None}
    models, times = set(), []
    for wid in wids:
        files = sorted(glob.glob(os.path.join(P, wid, "agent-*.jsonl")))
        assert files, "no agent records for " + wid
        for p in files:
            seen, last, tools = {}, None, set()
            for line in open(p, encoding="utf-8", errors="replace"):
                try:
                    o = json.loads(line)
                except Exception:
                    continue
                if isinstance(o.get("timestamp"), str):
                    times.append(o["timestamp"])
                m = o.get("message") or {}
                if o.get("type") != "assistant" or not isinstance(m, dict) or not m.get("usage"):
                    continue
                seen[m.get("id")] = m["usage"]
                last = m["usage"]
                if m.get("model"):
                    models.add(m["model"])
                for c in m.get("content") or []:
                    if isinstance(c, dict) and c.get("type") == "tool_use":
                        tools.add(c.get("id"))
            if not seen:
                continue
            r["agents"] += 1
            r["replies"] += len(seen)
            r["tool_calls"] += len(tools)
            for u in seen.values():
                r["in_not_cached"] += u.get("input_tokens", 0) or 0
                r["written_to_cache"] += u.get("cache_creation_input_tokens", 0) or 0
                r["read_from_cache"] += u.get("cache_read_input_tokens", 0) or 0
                r["out"] += u.get("output_tokens", 0) or 0
            r["conversation_sizes_at_the_end"] += (last.get("input_tokens", 0) or 0) + (last.get("cache_creation_input_tokens", 0) or 0) + (last.get("cache_read_input_tokens", 0) or 0)
    r["models"] = sorted(models)
    if times:
        loc = lambda t: datetime.fromisoformat(t.replace("Z", "+00:00")).astimezone(LOCAL).strftime("%Y-%m-%d %H:%M:%S")
        r["first_record"], r["last_record"] = loc(min(times)), loc(max(times))
    rows.append(r)
json.dump(rows, open(OUT, "w"), indent=1)
for r in rows:
    print(r["run"], r["runs"], r["agents"], r["replies"], f'{r["read_from_cache"]:,}', f'{r["out"]:,}', f'{r["conversation_sizes_at_the_end"]:,}', r["first_record"], r["last_record"])

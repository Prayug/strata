"""session_tokens.py <session transcript .jsonl> <session folder> <out.json> [<tables.md>]

Counts, from the desktop application's own records of this session, the tokens of every model reply since the V11 brief was
given: the developer's own replies (the main conversation), the agents started one at a time, and the agents of the workflows.
A reply is counted once, by its message id. Tokens written to the cache are also split by how long the cache entry is kept
(5 minutes or 1 hour), which each reply's usage record states. Nothing here is a bill: the session ran on a subscription plan.
The cost "at list price" is a comparison only: token counts multiplied by the prices in PRICES below.

With a fourth argument the tables are also written as Markdown."""
import glob, json, os, sys, time

T, B, OUT = sys.argv[1:4]
TABLES = sys.argv[4] if len(sys.argv) > 4 else None
MARK = "Strata V11 — AI-Native Market Research"
COUNTS = ("in_not_cached", "written_to_cache", "written_kept_5_minutes", "written_kept_1_hour", "written_class_not_stated", "read_from_cache", "out")
# US dollars per million tokens, from the Claude API reference bundled with the client (version 2.1.335, read 2026-12-06):
# shared/models.md ("Claude Fable 5.2 ... $8 / $40 per MTok; cache reads $0.20/MTok ...; 5-minute cache writes $10, 1-hour $16",
# "Claude Opus 5.5 ... $4 / $20 per MTok; cache reads $0.20") and shared/prompt-caching.md ("Cache writes cost 1.25x for
# 5-minute TTL, 2x for 1-hour TTL").
PRICES = {
    "claude-fable-5-2": {"in": 8.0, "out": 40.0, "read": 0.20, "write_5m": 10.0, "write_1h": 16.0},
    "claude-opus-5-5": {"in": 4.0, "out": 20.0, "read": 0.20, "write_5m": 5.0, "write_1h": 8.0},
}


def blank():
    d = {"agents": 0, "replies": 0}
    d.update({k: 0 for k in COUNTS})
    d["models"] = {}
    return d


def split(u):
    w = u.get("cache_creation_input_tokens", 0) or 0
    cc = u.get("cache_creation") if isinstance(u.get("cache_creation"), dict) else {}
    w5 = cc.get("ephemeral_5m_input_tokens", 0) or 0
    w1 = cc.get("ephemeral_1h_input_tokens", 0) or 0
    if w5 + w1 > w:  # never count more than the reply reports as written
        w5, w1 = 0, 0
    return {"in_not_cached": u.get("input_tokens", 0) or 0, "written_to_cache": w, "written_kept_5_minutes": w5,
            "written_kept_1_hour": w1, "written_class_not_stated": w - w5 - w1,
            "read_from_cache": u.get("cache_read_input_tokens", 0) or 0, "out": u.get("output_tokens", 0) or 0}


def add(acc, usage_by_id, model_by_id):
    acc["replies"] += len(usage_by_id)
    for mid, u in usage_by_id.items():
        s = split(u)
        m = model_by_id.get(mid) or "?"
        acc["models"][m] = acc["models"].get(m, 0) + 1
        pm = acc.setdefault("by_model", {}).setdefault(m, dict({"replies": 0}, **{k: 0 for k in COUNTS}))
        pm["replies"] += 1
        for k in COUNTS:
            acc[k] += s[k]
            pm[k] += s[k]


start = None
main_u, main_m = {}, {}
with open(T, encoding="utf-8", errors="replace") as f:
    for line in f:
        if start is None:
            if MARK in line and '"type":"user"' in line:
                try:
                    o = json.loads(line)
                except Exception:
                    continue
                if o.get("type") == "user" and not o.get("isCompactSummary"):
                    start = o.get("timestamp")
            continue
        if '"usage"' not in line or '"type":"assistant"' not in line:
            continue
        try:
            o = json.loads(line)
        except Exception:
            continue
        m = o.get("message") or {}
        if o.get("type") == "assistant" and isinstance(m, dict) and m.get("usage") and m.get("id"):
            main_u[m["id"]] = m["usage"]
            main_m[m["id"]] = m.get("model")
res = {"counted_from": start, "main_conversation": blank(), "agents_started_one_at_a_time": blank(), "workflow_agents": blank()}
add(res["main_conversation"], main_u, main_m)


def agent_file(p, acc):
    u_by, m_by = {}, {}
    for line in open(p, encoding="utf-8", errors="replace"):
        if '"usage"' not in line:
            continue
        try:
            o = json.loads(line)
        except Exception:
            continue
        if (o.get("timestamp") or "") < (start or ""):
            continue
        m = o.get("message") or {}
        if o.get("type") == "assistant" and isinstance(m, dict) and m.get("usage") and m.get("id"):
            u_by[m["id"]] = m["usage"]
            m_by[m["id"]] = m.get("model")
    if u_by:
        acc["agents"] += 1
        add(acc, u_by, m_by)


for p in sorted(glob.glob(os.path.join(B, "subagents", "agent-*.jsonl"))):
    agent_file(p, res["agents_started_one_at_a_time"])
nwf = 0
for d in sorted(glob.glob(os.path.join(B, "subagents", "workflows", "wf_*"))):
    before = res["workflow_agents"]["agents"]
    for p in sorted(glob.glob(os.path.join(d, "agent-*.jsonl"))):
        agent_file(p, res["workflow_agents"])
    if res["workflow_agents"]["agents"] > before:
        nwf += 1
res["workflow_agents"]["workflows"] = nwf
tot = blank()
for k in ("main_conversation", "agents_started_one_at_a_time", "workflow_agents"):
    for f in ("agents", "replies") + COUNTS:
        tot[f] += res[k][f]
    for m, c in res[k]["models"].items():
        tot["models"][m] = tot["models"].get(m, 0) + c
    for m, pm in res[k].get("by_model", {}).items():
        tm = tot.setdefault("by_model", {}).setdefault(m, dict({"replies": 0}, **{x: 0 for x in COUNTS}))
        for f in tm:
            tm[f] += pm[f]
res["all"] = tot


def cost(pm, pr):
    """Dollars at list price. Tokens written to the cache whose class a record does not state are costed at both prices."""
    c = {"in_not_cached": pm["in_not_cached"] * pr["in"] / 1e6,
         "written_kept_5_minutes": pm["written_kept_5_minutes"] * pr["write_5m"] / 1e6,
         "written_kept_1_hour": pm["written_kept_1_hour"] * pr["write_1h"] / 1e6,
         "written_class_not_stated_low": pm["written_class_not_stated"] * pr["write_5m"] / 1e6,
         "written_class_not_stated_high": pm["written_class_not_stated"] * pr["write_1h"] / 1e6,
         "read_from_cache": pm["read_from_cache"] * pr["read"] / 1e6,
         "out": pm["out"] * pr["out"] / 1e6}
    base = c["in_not_cached"] + c["written_kept_5_minutes"] + c["written_kept_1_hour"] + c["read_from_cache"] + c["out"]
    c["all_low"] = base + c["written_class_not_stated_low"]
    c["all_high"] = base + c["written_class_not_stated_high"]
    return {k: round(v, 2) for k, v in c.items()}


res["list_prices_usd_per_million_tokens"] = PRICES
res["at_list_price_usd"] = {}
not_priced = []
for m, pm in sorted(tot.get("by_model", {}).items()):
    if m in PRICES:
        res["at_list_price_usd"][m] = cost(pm, PRICES[m])
    elif any(pm[k] for k in COUNTS):
        not_priced.append(m)
res["models_with_tokens_and_no_price"] = not_priced
res["at_list_price_usd"]["all"] = {k: round(sum(v[k] for mm, v in res["at_list_price_usd"].items() if mm != "all"), 2)
                                    for k in ("in_not_cached", "written_kept_5_minutes", "written_kept_1_hour",
                                              "written_class_not_stated_low", "written_class_not_stated_high",
                                              "read_from_cache", "out", "all_low", "all_high")}
res["counted_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
json.dump(res, open(OUT, "w"), indent=1)
for k in ("main_conversation", "agents_started_one_at_a_time", "workflow_agents", "all"):
    r = res[k]
    print(k, {x: (f"{r[x]:,}" if isinstance(r[x], int) else r[x]) for x in r if x != "by_model"})
    for m, pm in sorted(r.get("by_model", {}).items()):
        print("    ", m, {x: f"{v:,}" for x, v in pm.items()})
print("at list price", json.dumps(res["at_list_price_usd"]))
print("no price for", not_priced)
print("counted from", start, "at", res["counted_at"])

if TABLES:
    n = lambda v: f"{v:,}"
    d = lambda v: f"${v:,.2f}"
    L = []
    L.append("| | agents | model replies | tokens in, not cached | written to cache | read from cache | tokens out |")
    L.append("| --- | --- | --- | --- | --- | --- | --- |")
    names = (("main_conversation", "the developer's own conversation"),
             ("agents_started_one_at_a_time", "agents started on their own" if res["agents_started_one_at_a_time"]["agents"] != 1 else "an agent started on its own"),
             ("workflow_agents", f"the agents of the {nwf} runs of agents"), ("all", "all"))
    for key, name in names:
        r = res[key]
        L.append(f"| {name} | {n(r['agents']) if key != 'main_conversation' else ''} | {n(r['replies'])} | {n(r['in_not_cached'])} | {n(r['written_to_cache'])} | {n(r['read_from_cache'])} | {n(r['out'])} |")
    L.append("")
    L.append("@@BY_MODEL@@")
    L.append("| model | model replies | tokens in, not cached | written to cache, kept 5 minutes | written to cache, kept 1 hour | read from cache | tokens out |")
    L.append("| --- | --- | --- | --- | --- | --- | --- |")
    for m, pm in sorted(tot.get("by_model", {}).items()):
        if not any(pm[k] for k in COUNTS):
            continue
        L.append(f"| `{m}` | {n(pm['replies'])} | {n(pm['in_not_cached'])} | {n(pm['written_kept_5_minutes'])} | {n(pm['written_kept_1_hour'])} | {n(pm['read_from_cache'])} | {n(pm['out'])} |")
    L.append("")
    L.append("@@COST@@")
    L.append("| at list price | tokens in, not cached | written to cache, kept 5 minutes | written to cache, kept 1 hour | read from cache | tokens out | all |")
    L.append("| --- | --- | --- | --- | --- | --- | --- |")
    for m, c in res["at_list_price_usd"].items():
        allc = d(c["all_low"]) if c["all_low"] == c["all_high"] else d(c["all_low"]) + " to " + d(c["all_high"])
        L.append(f"| {'`' + m + '`' if m != 'all' else 'both'} | {d(c['in_not_cached'])} | {d(c['written_kept_5_minutes'])} | {d(c['written_kept_1_hour'])} | {d(c['read_from_cache'])} | {d(c['out'])} | {allc} |")
    L.append("")
    L.append("@@FACTS@@")
    L.append(json.dumps({"runs": nwf, "records_without_model": tot["models"].get("?", 0) + sum(c for m, c in tot["models"].items() if m not in PRICES and m != "?"),
                         "class_not_stated": tot["written_class_not_stated"], "counted_at": res["counted_at"], "counted_from": start}))
    open(TABLES, "w").write("\n".join(L) + "\n")

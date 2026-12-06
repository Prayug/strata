"""For each turn the run tool marks as handed out a second time: how the assistant agent that answered it came to ask twice.

    handed_out_twice_trace.py <measures.json> <workflow transcript dir> [<dir> ...]

The transcripts are the desktop application's own records of the agents that played the outside assistant; they are kept
outside the repository. An agent's commands are read in order. The reply to a turn is the `xsubmit` whose output says
`"recorded": "<turn>"`. Between that reply and the agent's reply before it (or its start), every `xnext` it ran is a
request for its next message: the first hands the message out, any further one asks for the same message again. Prints
the count of such requests for each marked turn, the seconds from the first to the last of them, and the tool calls the
agent made between them. No message text is printed."""
import glob, json, os, re, sys
from datetime import datetime

again = [r["key"] for r in json.load(open(sys.argv[1])) if r.get("handed_out_again")]
found = {}
for d in sys.argv[2:]:
    lab = {}
    for line in open(os.path.join(d, "journal.jsonl"), errors="replace"):
        try:
            o = json.loads(line)
        except ValueError:
            continue
        if o.get("type") == "started":
            lab[o.get("agentId")] = o.get("label")
    for f in sorted(glob.glob(os.path.join(d, "agent-*.jsonl"))):
        label = lab.get(os.path.basename(f)[6:-6], "?")
        if not label.startswith("assistant"):
            continue
        agent = ":".join(label.split(":")[2:])
        uses, ev = {}, []  # ev: (time, "next" | "tool" | "submit", recorded key or None), in order
        for line in open(f, errors="replace"):
            try:
                o = json.loads(line)
            except ValueError:
                continue
            c = (o.get("message") or {}).get("content")
            if not isinstance(c, list):
                continue
            for b in c:
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "tool_use":
                    uses[b.get("id")] = ((b.get("input") or {}).get("command") or "", o.get("timestamp", ""))
                elif b.get("type") == "tool_result":
                    cmd, ts = uses.get(b.get("tool_use_id"), ("", ""))
                    cc = b.get("content")
                    s = cc if isinstance(cc, str) else " ".join(x.get("text", "") for x in cc if isinstance(x, dict))
                    rec = re.search(r'"recorded":\s*"([a-z]+/[a-z]{2}-\d\d#\d)"', s)
                    for sub in re.findall(r"ho11\s+(xnext|xsubmit|xtool)", cmd):  # in the order the command ran them
                        ev.append((ts, {"xnext": "next", "xsubmit": "submit", "xtool": "tool"}[sub], rec.group(1) if rec and sub == "xsubmit" else None))
        for i, e in enumerate(ev):
            if e[1] == "submit" and e[2] in again and e[2] not in found:
                j = i - 1
                while j >= 0 and ev[j][1] != "submit":
                    j -= 1
                span = ev[j + 1:i]  # after the reply before; a command that replied and asked in one go puts its `next` here
                nexts = [x for x in span if x[1] == "next"]
                if len(nexts) >= 2:
                    t = [datetime.fromisoformat(x[0].replace("Z", "+00:00")) for x in nexts]
                    a, b = span.index(nexts[0]), span.index(nexts[-1])
                    found[e[2]] = (agent, len(nexts), round((t[-1] - t[0]).total_seconds()), sum(1 for x in span[a:b] if x[1] == "tool"))
gaps = []
for k in again:
    if k in found:
        agent, n, gap, tools = found[k]
        gaps.append(gap)
        print(f"{k}: agent {agent} asked for its next message {n} times before replying to this turn, {gap} seconds from first to last, tool calls between them: {tools}")
    else:
        print(f"{k}: not traced to one agent")
print(f"turns marked: {len(again)}; traced to one agent asking again: {len(found)}" + (f"; seconds from the first request to the last: {min(gaps)} to {max(gaps)}" if gaps else ""))

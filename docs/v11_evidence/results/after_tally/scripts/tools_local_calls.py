"""Why a run's own database records more model calls than the run tool counted for its turns.

    tools_local_calls.py <run_root> <config>

The database (`<run_root>/<config>/sandbox/app.db`, table `llm_usage`, opened read-only) holds one row for every request
the application sent to the model and got an answer to. The run tool's count for a turn is the tool agent's own: one for
every call it made, and a call that asks the model a second time (its first reply came back empty) is still one call,
with both requests' tokens. Prints the two totals, the number of calls that were asked again, and the database rows whose
tokens are in no turn's total."""
import json
import sqlite3
import sys
from pathlib import Path

root = Path(sys.argv[1]) / sys.argv[2]
con = sqlite3.connect(f"file:{root / 'sandbox' / 'app.db'}?mode=ro", uri=True)
rows = con.execute("select input_tokens, output_tokens, created_at from llm_usage order by id").fetchall()
con.close()
st = json.loads((root / "state.json").read_text())
ms = json.loads((root / "measures.json").read_text())
db = (len(rows), sum(r[0] or 0 for r in rows), sum(r[1] or 0 for r in rows))
own = (sum(r.get("model_calls") or 0 for r in ms), sum(r.get("input_tokens") or 0 for r in ms), sum(r.get("output_tokens") or 0 for r in ms))
again = sum(json.dumps(v).count("(asked again)") for rec in st["records"].values() for v in rec["stages"])
print(f"database: {db[0]:,} requests, {db[1]:,} tokens in, {db[2]:,} out")
print(f"run tool, summed over the turns: {own[0]:,} calls, {own[1]:,} tokens in, {own[2]:,} out")
print(f"difference: {db[0] - own[0]} requests, {db[1] - own[1]:,} tokens in, {db[2] - own[2]:,} out")
print(f"calls in which the model was asked a second time, as the turns' own records note them: {again}")
left = db[0] - own[0] - again
print(f"requests left over: {left}")
match = [r for r in rows if (r[0] or 0) == db[1] - own[1] and (r[1] or 0) == db[2] - own[2]]
for r in match:
    print(f"a database row with exactly the tokens of the difference: {r[0]:,} in, {r[1]:,} out, recorded {r[2]}")

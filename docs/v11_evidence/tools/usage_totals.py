"""Model calls and tokens that a configuration's run recorded in its own database, as totals.

    usage_totals.py <run_root> [<config> ...]

Every run of the evaluation has a data folder of its own (`<run_root>/<config>/sandbox`), and the application records each
model call it makes in the table `llm_usage` of the database there. The run tool notes tokens per turn only for the tool
agent; the earlier model reader's calls are found here. The database is opened read-only. Prints totals only."""
import sqlite3
import sys
from pathlib import Path

root = Path(sys.argv[1])
names = sys.argv[2:] or sorted(p.name for p in root.iterdir() if (p / "sandbox" / "app.db").is_file())
for name in names:
    db = root / name / "sandbox" / "app.db"
    if not db.is_file():
        print(f"{name}: no database")
        continue
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        rows = con.execute("select provider, model, purpose, count(*), coalesce(sum(input_tokens), 0), coalesce(sum(output_tokens), 0), min(created_at), max(created_at) "
                           "from llm_usage group by provider, model, purpose order by 4 desc").fetchall()
    except sqlite3.Error as e:
        print(f"{name}: {e}")
        continue
    finally:
        con.close()
    if not rows:
        print(f"{name}: no model call recorded")
    for provider, model, purpose, n, tin, tout, first, last in rows:
        print(f"{name}: {provider} {model} ({purpose or 'no purpose'}): {n:,} calls, {tin:,} tokens in, {tout:,} tokens out, first {first}, last {last}")

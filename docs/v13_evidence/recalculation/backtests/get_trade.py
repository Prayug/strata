"""Fetch single trades from stored Strata results on the SANDBOX (get_trade)."""
import json, os, sys
data = "<scratch>/sandbox/recompute-backtests"
assert os.path.realpath(data) != os.path.realpath("<repo>/data")
os.environ.update(STRATA_DATA_DIR=data, STRATA_NO_DOTENV="1", STRATA_OFFLINE="1", STRATA_SECRET_STORE="file", STRATA_INSTANCE_GUARD="0", POLARS_MAX_THREADS="2")
sys.path.insert(0, "<repo>/backend")
from strata import mcp_server as M
tk, pool = M.build_toolkit(M._parse(["--data-dir", data, "--workers", "1"]))
try:
    for arg in sys.argv[1:]:
        rid, n = arg.split(":")
        print(json.dumps(tk.call("get_trade", {"result_id": rid, "trade": int(n)}), indent=1, default=str)[:4000])
finally:
    pool.close()

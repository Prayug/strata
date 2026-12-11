"""cProfile of one plan through a tree (PERF-engine). Usage: prof1.py ref|work <plan name> [out prefix]"""
import cProfile
import os
import pstats
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
import diff  # noqa: E402

tree, name = sys.argv[1], sys.argv[2]
pre = sys.argv[3] if len(sys.argv) > 3 else f"{diff.S}/perf/prof_{tree}_{name}"
os.environ.update(STRATA_DATA_DIR=diff.DATA, STRATA_NO_DOTENV="1", STRATA_OFFLINE="1", STRATA_SECRET_STORE="file", POLARS_MAX_THREADS="2")
sys.path.insert(0, diff.TREES[tree])
from pathlib import Path  # noqa: E402

from strata.data.store import MarketStore  # noqa: E402
from strata.plan import backtest as B, schema as SC  # noqa: E402

st = MarketStore(Path(diff.DATA) / "market")
plan = SC.Backtest.model_validate(diff.plans()[name])
t0 = time.perf_counter()
B.run(plan, st)
print("unprofiled warm-up run", round(time.perf_counter() - t0, 2), "s")
pr = cProfile.Profile()
pr.enable()
B.run(plan, st)
pr.disable()
pr.dump_stats(pre + ".prof")
with open(pre + "_tottime.txt", "w") as f:
    pstats.Stats(pr, stream=f).sort_stats("tottime").print_stats(45)
with open(pre + "_cumulative.txt", "w") as f:
    pstats.Stats(pr, stream=f).sort_stats("cumulative").print_stats(70)
print("written", pre)

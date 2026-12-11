"""The research laboratory (V13): intraday hypotheses tested on the stored history under a fixed protocol.

The protocol (splits, embargo, execution, costs, statistics, classes) is in `protocol.py` as code. Everything a researcher
calls goes through `strategy.evaluate`, which gives the strategy only the sessions its split allows and writes every
evaluation to the append-only registry before it returns. See docs/LAB.md.
"""

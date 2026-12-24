"""Strata Futures (V13): futures as a second asset class of the same application.

    types       the shared definitions: column names, instrument specifications, series identity, plan models, trade fields
    specs       the instrument specifications (built in and user-added) and the contract-month arithmetic        (F1)
    sessions    the CME Globex week, the trade date, named sessions and user windows in their own time zones     (F1)
    store       reading and writing futures bars in the market store, fingerprints, the catalogue of series      (F1)
    continuous  a continuous series built from dated contracts; roll detection in a provider's own series        (F1)
    quality     the data-quality report of one dataset                                                           (F1)
    providers   fetching from free sources;  importers  reading a user's CSV or Parquet file                    (F1)
    engine      the execution engine;  engine_ref  the same trades recalculated by plain loops                   (F2)
    studies     path and session studies;  studies_ref  the same studies recalculated by plain loops            (F3)
    feasible    what a plan asks that can never happen, said before it runs: one check for every way in          (V14)
    intervals   the 95% interval of a result over its trade dates                                                (V14)
    sides       a backtest's own entries held always long, always short and by coin flips                        (V14)
    changed     whether the stored bars a result was calculated from are still the ones stored                   (V14)
    plan, render, guide, run, tools   the plan language, its reading, the guide and what the tools call          (F4)
    web         what the pages under /api/futures show

The design is docs/FUTURES_DESIGN.md. Nothing here touches the option structures of strata.data.store or strata.engine.
"""

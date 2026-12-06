"""The research plan (V11): one typed description of a piece of research, and everything that is done with it.

    schema      the plan itself: instruments, periods, moments of a session, values, conditions, what is measured, option
                positions with their entries, exits and size. The only representation: tools take it, the application
                stores it, the reading shown to the user is written from it, and both calculations run from it.
    conventions how a price, a session and a moment are defined on the stored data (one text, shown to models and people)
    render      the plan in plain English, written from the plan and nothing else
    study       the calculation of a price-history plan (Polars, whole columns at a time)
    recheck     the same plan calculated a second time by different code (one session at a time), and the comparison
    backtest    an options plan compiled to the existing backtester's settings, read back, and checked against the plan
    toolkit     the small set of typed tools a language model (or a person with a JSON file) drives all of this with
"""

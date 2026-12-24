"""Blind Replay (V14): a past futures session is shown up to one moment, the owner chooses long, short or skip, and only then sees the rest.

    settings   the settings of a set: completed, checked, said in money
    bars       which stored prices are read, which dates can be practised, the bars of one date
    draw       which dates a set gets, from a seed
    keep       files that are written once, whole, and never replaced
    outcome    both sides of one date, calculated by strata.futures.engine
    sets       a set from its first round to its last: the only module that decides what may be told, and when
    review     did the directions beat a coin, and did skipping help
    account    the decisions under a set of account rules (strata.account)
    library    the sets as entries of the Library

One rule goes before every other: until the decision of a round is on disk, nothing that depends on a price at or after its moment and
nothing that names its date leaves the server, in no answer, error, count, header, log line or file name. docs/PRACTICE.md says how.
"""

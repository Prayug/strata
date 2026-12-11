"""Account constraints (V13): how a strategy's historical trades behave inside an account that has rules.

    rules       the rule set, typed and validated: balance, target, drawdown, daily loss limit, position limit, consistency,
                trading days, fees, payouts. No firm's rules are built in: a rule set is entered and checked by the user.
    simulate    one account followed over a trade path in the order things happen, with a conservative and an optimistic
                reading wherever the order inside a bar or a trade is not known
    passrate    an account started on every historical start day: passed, failed, or unresolved when the data ended
    montecarlo  resampled and parametric simulations, each stating its assumptions; the dependence in the history is measured first
    analytic    closed forms the simulations are checked against (reaching +a before -b, expected duration)
    tools       the three functions the application exposes (plain JSON in and out) and the adapter from a stored backtest

Everything here is research on recorded or simulated trades. Nothing places an order, and nothing helps to get around a rule
or to hide trading behaviour: a rule is modelled as it is written, and a rule that cannot be decided from the data given is
reported as not decided.
"""

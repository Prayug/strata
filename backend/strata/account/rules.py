"""The rules of an account: one typed, validated description that the simulator follows and nothing else.

Every amount is in dollars of the account. Unknown fields are refused: a rule that has no place here must stop the request,
never disappear from it. No firm's rules are built in and no preset exists: the rules of a real account are entered by the
user from the firm's current terms, and `source` and `checked_on` record where they were read and when (the simulator does
not check them against anything).

Vocabulary
  balance    the closed balance: the starting balance plus the result of every closed trade (fees are paid outside it)
  equity     the balance plus the unrealised profit or loss of the open trade
  threshold  the level the drawdown rule sets: equity at or below it ends the account (and so does equity at or below $0, whatever
             the rules say: there is no money left to trade with)
  trading day  a day on which the account took at least one trade (the trade's `trade_date`). A day without a trade is not one, so a
             minimum or a maximum of trading days is reached later on the calendar the less often the strategy trades
"""
from __future__ import annotations

from datetime import date
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator


# The largest dollar amount a rule may hold. Far above any real account, and small enough that sums of trades stay exact in
# floating point; a number beyond it (1e400 reads as infinity) is refused before anything is calculated (users r1 #7, #8).
MAX_DOLLARS = 1_000_000_000.0
MAX_DAYS = 100_000


class Node(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Drawdown(Node):
    """The most the account may lose, measured from a reference that depends on `kind`.
    static: the threshold is the starting balance minus `amount` and never moves.
    trailing_end_of_day: the threshold is the highest CLOSING balance of any finished day (or the starting balance) minus
    `amount`; it moves only when a day ends. trailing_intraday: the threshold is the highest EQUITY ever reached, unrealised
    profit included, minus `amount`; it moves the moment a new high is made. In all three the account ends the moment equity
    (balance plus unrealised) touches the threshold."""
    kind: Literal["static", "trailing_end_of_day", "trailing_intraday"]
    amount: float = Field(gt=0, le=MAX_DOLLARS, description="Dollars below the reference at which the account ends.")
    stops_rising_at: Optional[float] = Field(None, le=MAX_DOLLARS, description="For a trailing drawdown: the threshold stops rising once it reaches the starting balance plus this many dollars "
                                                               "(0 = it locks at the starting balance, 100 = at the starting balance plus $100). Omit for a threshold that trails without limit.")

    @model_validator(mode="after")
    def _check(self) -> "Drawdown":
        if self.stops_rising_at is not None:
            if self.kind == "static":
                raise ValueError("a static drawdown does not move, so `stops_rising_at` has no meaning for it")
            if self.stops_rising_at <= -self.amount:
                raise ValueError("`stops_rising_at` is below where the threshold starts (the starting balance minus the amount), so the threshold could never be there")
        return self


class DailyLossLimit(Node):
    """The most the account may lose in one trading day, measured on the day's closed result plus the unrealised result of the
    open trade, from the balance the day started with. `on_breach` has no default: what a breach does differs between accounts."""
    amount: float = Field(gt=0, le=MAX_DOLLARS)
    on_breach: Literal["stop_for_day", "fail"] = Field(description="stop_for_day: the open trade is closed and no more trades are taken that day. fail: the account ends.")


class PositionLimit(Node):
    contracts: float = Field(gt=0, le=MAX_DOLLARS, description="The most contracts that may be open at one time.")
    over_limit: Literal["reject_trade", "fail"] = Field("reject_trade", description="reject_trade: a trade that would go over the limit is not taken (and is counted). fail: it ends the account.")


class Consistency(Node):
    """At the moment of passing, no single day's profit may be more than this share of the total profit. While it is, the
    target does not count and the account goes on trading."""
    max_day_percent: float = Field(gt=0, le=100, description="The largest share of the total profit one day may hold, in percent (for example 50).")


class EvaluationFee(Node):
    amount: float = Field(ge=0, le=MAX_DOLLARS)
    billing: Literal["one_time", "monthly"] = Field(description="one_time: paid once at the start. monthly: paid at the start and again every 30 calendar days the account is still running.")


class Fees(Node):
    commission_per_contract: float = Field(0.0, ge=0, le=MAX_DOLLARS, description="Dollars per contract for a round turn (in and out), taken off every trade. ONLY for costs the trades do not already include: "
                                                                  "a trade's `pnl` is taken as net of its own `costs`.")
    evaluation: Optional[EvaluationFee] = None
    reset: float = Field(0.0, ge=0, le=MAX_DOLLARS, description="What starting again after a failed account costs. Reported with a failure; never taken off the balance.")
    activation: float = Field(0.0, ge=0, le=MAX_DOLLARS, description="Paid once when the account passes.")


class Payout(Node):
    """Withdrawals from an account that has no profit target (a funded account, or any account with limits). At the end of a
    trading day, when the balance is above the starting balance plus `buffer` by at least `threshold` and enough trading
    days have gone by since the last payout, everything above the buffer is withdrawn: the trader keeps `profit_split_percent`
    of it. A trailing threshold is not lowered by a withdrawal, so a payout that leaves the balance at or under the drawdown
    threshold ends the account that day (a `buffer` of at least the drawdown distance keeps it above)."""
    profit_split_percent: float = Field(gt=0, le=100)
    threshold: float = Field(0.0, ge=0, le=MAX_DOLLARS, description="The least that can be withdrawn at one time, in dollars.")
    min_trading_days_between: int = Field(0, ge=0, le=MAX_DAYS, description="Days with a trade that must pass between two payouts (and before the first).")
    buffer: float = Field(0.0, ge=0, le=MAX_DOLLARS, description="Dollars above the starting balance that must stay in the account.")


class Rules(Node):
    name: Optional[str] = Field(None, max_length=120, description="The user's own label for this rule set.")
    source: Optional[str] = Field(None, max_length=400, description="Where the user read these rules (for the user's record; nothing is fetched or checked).")
    checked_on: Optional[date] = Field(None, description="The date the user last checked these rules against the account's current terms.")
    starting_balance: float = Field(gt=0, le=MAX_DOLLARS)
    profit_target: Optional[float] = Field(None, gt=0, le=MAX_DOLLARS, description="Dollars of profit on the closed balance at which the account passes, once every condition of passing holds.")
    drawdown: Optional[Drawdown] = None
    daily_loss_limit: Optional[DailyLossLimit] = None
    position_limit: Optional[PositionLimit] = None
    consistency: Optional[Consistency] = None
    min_trading_days: int = Field(0, ge=0, le=MAX_DAYS, description="Days with a trade the account must have before the target counts.")
    max_trading_days: Optional[int] = Field(None, ge=1, le=MAX_DAYS, description="The account fails if it has not passed by the end of this many days with a trade (days without one are not counted).")
    max_calendar_days: Optional[int] = Field(None, ge=1, le=MAX_DAYS, description="The account fails if it has not passed within this many calendar days, the start day being day 1.")
    fees: Fees = Field(default_factory=Fees)
    payout: Optional[Payout] = None

    @model_validator(mode="after")
    def _check(self) -> "Rules":
        if self.payout is not None and self.profit_target is not None:
            raise ValueError("a profit target (an evaluation) and payouts (a funded account) are two rule sets: simulate each with its own rules")
        if self.consistency is not None and self.profit_target is None:
            raise ValueError("a consistency rule is a condition of passing, so it needs a `profit_target`")
        if self.max_trading_days is not None and self.max_trading_days < self.min_trading_days:
            raise ValueError("`max_trading_days` is below `min_trading_days`: the account could never pass")
        return self


class RulesError(ValueError):
    """Rules that cannot be read. `problems` name each place and say what is wrong, in the words pydantic gave."""

    def __init__(self, problems: list[dict]):
        super().__init__("; ".join(f"{p['path']}: {p['message']}" for p in problems))
        self.problems = problems


def parse_rules(data: Any) -> Rules:
    """A rule set from plain JSON (or a Rules object, returned as it is). Raises RulesError with every problem found."""
    if isinstance(data, Rules):
        return data
    if not isinstance(data, dict):
        raise RulesError([{"path": "rules", "message": "the rules are one JSON object; `starting_balance` is the only field every account needs"}])
    try:
        return Rules.model_validate(data)
    except ValidationError as e:
        raise RulesError([{"path": "rules" + "".join(f".{x}" for x in err["loc"]), "message": plain_message(err)} for err in e.errors()]) from None


def _n(v: Any) -> str:
    return f"{v:,.0f}" if isinstance(v, (int, float)) and float(v).is_integer() else f"{v:g}"


def plain_message(err: dict) -> str:
    """pydantic's words for a refused field, as a sentence a beginner can act on: what is allowed (users r1 #8, #15, #20)."""
    t, ctx = err.get("type", ""), err.get("ctx") or {}
    if t == "greater_than":
        return f"must be more than {_n(ctx.get('gt'))}"
    if t == "greater_than_equal":
        return f"must be {_n(ctx.get('ge'))} or more"
    if t == "less_than_equal":
        return f"must be at most {_n(ctx.get('le'))}"
    if t == "finite_number":
        return "must be an ordinary number (this one is too large to calculate with)"
    if t in ("float_parsing", "float_type", "int_parsing", "int_type", "int_from_float"):
        return "must be a number" + (" of whole days" if t.startswith("int") else ", written with a point for decimals" if "," in str(err.get("input")) else "")
    if t == "missing":
        return "is needed"
    if t == "extra_forbidden":
        return "not a rule Strata can simulate, so nothing was run"
    if t == "literal_error":
        return f"must be one of {ctx.get('expected', 'the listed choices')}"
    return str(err.get("msg", "")).removeprefix("Value error, ")


def _count(n: int) -> str:
    return f"{n} day{'' if n == 1 else 's'}"


def _money(x: float) -> str:
    return f"{'-' if x < 0 else ''}${abs(x):,.2f}".removesuffix(".00")


def reading(r: Rules) -> str:
    """The rule set in plain English, written from the rules and nothing else, for the user to check against the account's terms."""
    s = [f"An account that starts with {_money(r.starting_balance)}."]
    if r.profit_target is not None:
        cond = []
        if r.min_trading_days:
            cond.append(f"it has traded on at least {r.min_trading_days} day{'s' if r.min_trading_days != 1 else ''}")
        if r.consistency is not None:
            cond.append(f"no single day holds more than {r.consistency.max_day_percent:g}% of the total profit")
        s.append(f"It passes when its closed balance is up {_money(r.profit_target)}" + (", provided " + " and ".join(cond) if cond else "") +
                 "; the target is looked at each time a trade is closed, never on unrealised profit, and the account stops trading when it passes.")
    else:
        s.append("It has no profit target, so it never passes: it either ends by a rule or is still open when the trades end.")
    d = r.drawdown
    if d is not None:
        lock = "" if d.stops_rising_at is None else f"; the threshold stops rising at {_money(r.starting_balance + d.stops_rising_at)}"
        how = {"static": f"a fixed threshold at {_money(r.starting_balance - d.amount)}",
               "trailing_end_of_day": f"a threshold {_money(d.amount)} below the highest closing balance of any finished day (it moves only when a day ends){lock}",
               "trailing_intraday": f"a threshold {_money(d.amount)} below the highest equity ever reached, unrealised profit included (it moves the moment a new high is made){lock}"}[d.kind]
        s.append(f"Drawdown: {how}. The account ends the moment its equity (closed balance plus unrealised) touches the threshold.")
        if d.amount > r.starting_balance:
            s.append("The drawdown is larger than the starting balance, so " + ("the threshold is never reached: the account" if d.kind == "static" else
                                                                               "until the threshold has risen above $0 the account") + " ends when no money is left, at $0.")
    else:
        s.append("It has no drawdown rule: it ends when no money is left, at $0.")
    if r.daily_loss_limit is not None:
        what = "the open trade is closed and no more trades are taken that day" if r.daily_loss_limit.on_breach == "stop_for_day" else "the account ends"
        s.append(f"Daily loss limit: when a day's closed result plus the unrealised result of the open trade is down {_money(r.daily_loss_limit.amount)}, {what}.")
    if r.position_limit is not None:
        what = "is not taken" if r.position_limit.over_limit == "reject_trade" else "ends the account"
        s.append(f"Position limit: a trade that would put more than {r.position_limit.contracts:g} contract{'' if r.position_limit.contracts == 1 else 's'} on at one time {what}.")
    over = "It fails if it has not passed after" if r.profit_target is not None else "It ends, as a failure, after"  # with no target nothing passes
    if r.max_trading_days is not None:
        s.append(f"{over} {_count(r.max_trading_days)} with a trade; days without a trade are not counted.")
    if r.max_calendar_days is not None:
        s.append(f"{over} {r.max_calendar_days} calendar day{'s' if r.max_calendar_days != 1 else ''}, weekends and the day it starts included.")
    f = r.fees
    fees = []
    if f.commission_per_contract:
        fees.append(f"{_money(f.commission_per_contract)} per contract a round turn is taken off every trade, on top of the costs already inside the trades")
    if f.evaluation is not None:
        fees.append(f"an evaluation fee of {_money(f.evaluation.amount)} " + ("paid once" if f.evaluation.billing == "one_time" else "at the start and every 30 calendar days after"))
    if f.activation:
        fees.append(f"{_money(f.activation)} on passing")
    if f.reset:
        fees.append(f"{_money(f.reset)} to start again after a failure")
    if fees:
        s.append("Fees (paid outside the account, never taken off its balance, except the commission): " + "; ".join(fees) + ".")
    p = r.payout
    if p is not None:
        s.append(f"Payouts: at the end of a day with a trade, when the balance is at least {_money(p.threshold)} above {_money(r.starting_balance + p.buffer)}"
                 + (f" and there have been {_count(p.min_trading_days_between)} with a trade since the last payout (or the start)" if p.min_trading_days_between else "")
                 + f", everything above {_money(r.starting_balance + p.buffer)} is withdrawn and the trader keeps {p.profit_split_percent:g}% of it. A trailing threshold is not lowered by a withdrawal"
                 + (", so a payout that leaves the balance at or under the drawdown threshold ends the account." if r.drawdown is not None else "."))
    s.append("These rules are as entered" + (f" (source: {r.source})" if r.source else "") +
             (f", checked by the user on {r.checked_on.isoformat()}." if r.checked_on else "; they are not marked as checked against the account's current terms."))
    return " ".join(s)

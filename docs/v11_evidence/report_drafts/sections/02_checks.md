## From the plan to the number: what is checked

The brief asked for this: "Every interpreted condition must survive compilation into the calculation. A validated plan
must not be converted into an engine configuration that silently drops fields. Add explicit checks between the research
plan, compiled configuration, selected historical observations, and final answer. Independently verifying the same
incorrect interpretation is not sufficient." This section says what Strata V11 checks between a plan and the figure it
shows, what each check refuses, and what is not checked.

<!-- sources: docs/v11_evidence/brief.md:77-80 (section 4 of the brief, word for word) -->

### Before anything runs: what the plan check refuses

A plan is refused before it is calculated when it breaks a static rule (`strata.plan.validate`), when the backtest
compiler cannot execute it as written (`backtest.refusals`), or when the stored data cannot serve it (`backtest.scope`).
`Toolkit.parse` applies the static rules, then, when they find nothing, the compiler's refusals, and always the data
checks; `check_plan`, `run_study`, `run_backtest` and the command line's `check` all go through it. Until the last review before the code was frozen, three kinds of backtest plan passed `check_plan` and were
then refused by `run_backtest`: an exit clock time that is inside the session at two different New York times, a target
and a stop that are both multiples on the same side of 1, and an exit on the underlying's move on end-of-day prices.
`parse` now applies the compiler's refusals as well, so a reading is not shown, and a go-ahead is not asked, for a plan the
compiler refuses before it has looked for entries. One refusal still comes only from the run, because it depends on
what the run finds: more than 10,000 sessions that meet the entry conditions. The test sends each of the three through `check_plan` and `run_backtest`, requires the same
refusal from both and no stored result, and requires that a plan the compiler accepts still passes.

<!-- sources: backend/strata/plan/toolkit.py:440-462, 547-574; backend/strata/plan/backtest.py:385-420; backend/strata/plan/__main__.py:109-118; docs/PLAN_BACKTEST.md:357-361; backend/tests/test_v11_toolkit_backtest.py::test_what_the_compiler_refuses_is_said_when_the_plan_is_checked_not_first_when_it_is_run; from the developer (fact 8a: made before the freeze, after read-only reviews) -->

### Studies: one plan, two calculators

A price-history plan is calculated twice. `strata.plan.study` works a whole column at a time with NumPy and Polars.
`strata.plan.recheck` is a small recursive interpreter that takes one session at a time and follows the text of
`docs/PLAN_CALCULATION.md` rule by rule, its blocks headed by the sections they follow. The two modules share no calculation code; of
Strata's own modules, both import only the plan schema, the market calendar and the store reader. The document is the reference: where it and
either program differ, the program is wrong.

<!-- sources: backend/strata/plan/study.py:1-28; backend/strata/plan/recheck.py:1-38 (described, not quoted); docs/PLAN_CALCULATION.md:3-5 -->

`agree.compare` sets the two results side by side. It compares the period and session counts, the true, false and
unknown count of every condition, the list of selected sessions and of sessions that could not be evaluated, and every
field of the measure, session by session where the measure has per-session values. Two numbers agree when they differ by at
most one part in a billion (one billionth, for numbers near zero); a missing value agrees only with a missing value; not-a-number and infinity never agree, themselves included;
a yes or no is never equal to 1 or 0. A session repeated, or listed in another order, is a difference. When the
field-by-field rules find nothing, a second pass walks every field of both results whatever its name, so a field added
later, or reported by one side only, is a difference from the day it appears.

<!-- sources: backend/strata/plan/agree.py:19-33; agree.py:36-44; agree.py:62-150; agree.py:153-181; agree.py:190-211; backend/tests/test_v11_agree.py::test_two_calculations_of_a_plan_agree_and_no_single_changed_field_is_missed; test_v11_agree.py::test_not_a_number_is_never_agreement; test_v11_agree.py::test_a_yes_or_no_is_not_a_number; test_v11_agree.py::test_a_repeated_session_or_another_order_is_a_difference; test_v11_agree.py::test_a_field_only_one_side_has_and_a_list_of_another_length_are_differences -->

| status | when | what is shown |
| --- | --- | --- |
| `confirmed` | the two agree, and at least one session was selected (or the measure is a count, or the plan has groups) | the headline, the figures, the notes |
| `empty` | the two agree, and no session was selected | the headline, the figures and the notes, built from the empty result |
| `withheld` | any difference | no figure. The headline says in plain words what the two calculations differ in, and a note says that the disagreement is a defect to report, not a result. Both calculations' figures and the differences between them are kept apart as unconfirmed values: under the key `unconfirmed` of a tool result and under the technical details of an answer. (As evaluated, the headline gave the number of differences and the first of them with both calculations' values, and a tool result carried both calculations' figures under `figures`, beside a line telling the model not to report any of them as the answer; see "Changed after the evaluation".) |

A plan with several measures runs once per measure, and one withheld measure withholds the whole result. A withheld
study's sessions cannot be listed, charted or compared: `get_rows`, `chart_data` and `compare_results` answer
`unconfirmed`. A later plan that takes its dates from a withheld result is refused as `invalid_plan`, with the reason
that the result is withheld.

<!-- sources: backend/strata/plan/result.py:306-328; result.py:331-367; backend/strata/plan/toolkit.py:507-513, 520-524, 622-626, 669-675, 756-763, 849-853; backend/tests/test_v11_toolkit.py::test_when_the_two_calculations_disagree_nothing_is_presented_as_the_answer -->

Both calculators read the same plan. The comparison catches errors of arithmetic and of data handling; it cannot catch a
plan that says something other than what the user meant. That is the job of the reading shown before a run and of the
judges of the evaluation. The calculators are also tested on their own: `test_v11_recheck.py` checks the second calculator, and `test_v11_edges.py`
checks both, against figures worked out by hand from tiny stores. `test_v11_fuzz.py` generates 300 plans for a store
built for awkward cases (clock changes on different dates in New York and Europe, early closes, a session without bars,
gaps in the VIX record) and 100 more for a variant with nulls; plans that the schema or the static rules refuse, or that both
calculators refuse, are skipped; at least half of each set must pass the schema and the static rules; and any
disagreement, or a crash on one side only, fails the test. Its list of known open
disagreements is empty, and the test asserts that it stays so.

<!-- sources: backend/strata/plan/agree.py:8-9; backend/tests/test_v11_recheck.py:1-6; backend/tests/test_v11_edges.py:1-7; backend/tests/test_v11_fuzz.py:1-13, 26, 74, 93-123, 197-200 -->

### Backtests: from the plan to the trades

`strata.plan.backtest.run` does the following in order. A difference in step 1 stops it with a withheld result, and a
difference in step 3 stops it with an error; a failed check in step 5 or 6 withholds the result.

1. **Entry moments, twice.** Each entry of the plan becomes a study whose rows are the sessions and minutes to enter. Both
   calculators run it and `agree.compare` compares them. A difference withholds the result before anything is compiled:
   no configuration, no trades, no figures.
2. **Compile.** The plan becomes one configuration of the existing options engine with every field explicit. The engine is
   told the exact minutes to enter, and every form of expiration is reduced to a number of days from each entry.
3. **Read back.** `read_back` turns the configuration back into plan terms and compares it with the plan: the price
   source, commissions, slippage and the order in which its two parts apply, a look once a minute (once a session on
   end-of-day quotes) at prices at most five minutes old, no size or volume limit on fills, exact strikes, settlement and shares, the account, `max_open`, every
   leg's side, right, quantity, strike rule and expiration on every entry date, every exit, the size, and every entry
   moment. A difference raises `CompileDefect`: the run returns no record, because it is a defect of the compiler.
4. **The engine** runs in memory; nothing is written.
5. **The run's own checks.** Every entry moment is a trade or a skip with a stated reason; with no `max_open`, no moment was
   skipped because a position was open; with a `multiple`, each trade was a credit or a debit as the multiple implies; no
   size reached the engine's cap; no trade was closed by the end of the stored prices.
6. **The audit** (below), then a comparison of the audit's own totals with the record's: trades, winners, losers, net
   result, commissions and slippage to the cent, average cash to open and close a unit, the trades beyond their maximum
   loss and the largest such loss, and the largest fall of the account when no trade is held overnight.

<!-- sources: backend/strata/plan/backtest.py:3-19; backtest.py:210-255; backtest.py:648-833; backtest.py:1084-1273; docs/PLAN_BACKTEST.md:355-397; backend/tests/test_v11_backtest.py::test_moments_come_from_both_calculators_and_agree; test_v11_backtest.py::test_a_disagreement_of_the_calculators_withholds_before_anything_runs; test_v11_backtest.py::test_a_compiled_configuration_reads_back_as_the_plan; test_v11_backtest.py::test_the_read_back_catches_a_corrupted_configuration; test_v11_backtest.py::test_a_difference_found_by_the_read_back_stops_the_run; test_v11_backtest.py::test_every_moment_is_a_trade_or_a_counted_skip; test_v11_backtest.py::test_the_audit_figures_must_equal_the_records -->

The audit (`strata.plan.audit`) is written from the plan, the engine's trade records and the stored prices. It does not
import the compiler and does not call the engine's margin, payoff or sizing functions; every figure is worked out again.

| check | compares | failing means |
| --- | --- | --- |
| `entries` | each trade's start with the plan's entry moments (fill at most five minutes later) | a trade at a moment the plan does not have, or two trades at one moment |
| `structure` | each trade's legs with the position's: side, call or put, contracts, shares | a leg missing, added or reversed, or the wrong count |
| `expirations` | each leg's expiration with the plan's rule recomputed from the entry date and the stored expirations | the wrong expiration was traded |
| `strikes` | each strike with its rule (dollar offsets from another leg on every trade, the rest on the sampled trades) | the wrong strike was traded |
| `exits` | each exit's rule and moment with the plan's | an exit the plan does not have, a time exit decided before or after the plan's time, a target or stop short of its level |
| `late_exits` | the session an exit was filled on with the session it was decided on | a position held past the session the plan closes it on |
| `missed_exits` | the sampled trades minute by minute (session by session on end-of-day quotes) | a target, stop or underlying level was passed before the exit |
| `size` | units with the plan's size, recomputed from the budget and the risk of one unit | the wrong number of units |
| `profit_and_loss` | each trade's result recomputed from its legs' prices less commissions | the record's money is wrong |
| `maximum_loss` | the maximum loss at expiration recomputed from strikes and entry cash | the record's maximum loss is wrong, or a trade held to expiration lost more |
| `prices` | on the sampled trades, each fill with the stored price made worse by the plan's slippage; settlements with the official close; shares with the underlying's price | a fill not at the price the plan implies |
| `costs_conformance` | each trade's slippage and total costs with the record's | the record's costs are wrong |
| `summary` | trades, winners, losers and net result from the trade records alone | (informational; its totals are compared with the record's in step 6) |

<!-- sources: backend/strata/plan/audit.py:1-21; audit.py:378-455; docs/PLAN_BACKTEST.md:375-392; backend/tests/test_v11_plan_audit.py::test_a_faithful_butterfly_passes_every_check and the tests of each check listed in that file (lines 190-901) -->

| status | when | what is shown |
| --- | --- | --- |
| `confirmed` | every check passed and there is at least one trade | headline and figures |
| `empty` | every check passed and there is no trade | a headline saying no session met the conditions, or the most common reason moments were skipped |
| `withheld` | any check failed | `figures` is empty. When the two calculations of the entry moments disagree, nothing is run, and the headline says so and where the first difference lies. Otherwise the headline names each failed check (the first three, then how many more) with how many items failed it and what share of those checked that is ("all of those checked failed", with no number, when every item checked failed; for the check that compares the audit's figures with the record's, how many figures differ). In no case does it hold a value that was compared. When only `late_exits` failed, it says how many trades could not be closed on the session the plan closes them on and what share of the exits checked that is (no number when every exit checked failed). (As evaluated, it named the first failed check only, in that check's own words; see "Changed after the evaluation".) |

The trades of a withheld backtest can still be read, to look into the failed check. `get_trades` and `get_trade` hand
them over under the key `unconfirmed`, below a line that says they are not a result, and nothing else in their reply
holds a value of the record. The figures worked out before the failure are kept in the record under
`unconfirmed_figures` and are handed over the same way. The model inside the application is given none of it: whatever
is under `unconfirmed` is replaced by one fixed sentence before a tool result reaches that model. (As evaluated, the
trades were listed at the top level of the reply under a warning; see "Changed after the evaluation".)

<!-- sources: backend/strata/plan/backtest.py:1252-1273; docs/PLAN_BACKTEST.md:402-411; backend/strata/plan/toolkit.py:607-628, 663-667, 986-991; backend/tests/test_v11_backtest.py::test_an_exit_with_no_recent_price_waits_until_the_close_of_its_session_and_no_longer; test_v11_backtest.py::test_the_audit_figures_must_equal_the_records; backend/tests/test_v11_toolkit_backtest.py::test_the_trades_of_a_withheld_backtest_are_never_handed_over_as_a_result -->

### What the audit cannot check, and the conventions a result depends on

An item a check could not look at is counted in its detail as "not checkable", with the reason, and not as passed. Two
cases in the code are otherwise: the check of the maximum loss counts a trade that has no defined maximum (legs with
more than one expiration, or a sold call or short shares left uncovered) as passed, and says in its detail how many
such trades there were; and the check of missed exits leaves a trade that matches no position of the plan out of its
counts. A check that looked at nothing still passes, so a confirmed backtest can carry such counts; the detail is in the record. Among
the cases in the code are a delta strike on intraday prices (no delta is stored); fills on modeled prices (nothing recorded
to compare with); a session whose stored prices cannot be read; a target or stop whose fill was deferred (the prices at
the decision are not in the record); an exit decided on the day a leg expires, with no leg left to fill, when the plan
has a target or a stop (the record does not say which decided it); and a size set as a percentage of a reinvested
account when another position was open at entry.
Counting a deferred target or stop as "not checkable", including a same-session decision whose filled legs name a target
or a stop, is a documented policy that was kept.

<!-- sources: backend/strata/plan/audit.py:9-10, 58-65, 779-812, 855-860, 1158-1174, 1338-1342, 1419; docs/PLAN_BACKTEST.md:398-401, 296-301; backend/tests/test_v11_plan_audit.py::test_a_delta_strike_on_trade_prints_is_not_checkable_and_never_counted_as_passed; test_v11_plan_audit.py::test_prices_not_stored_are_not_checkable_and_modeled_prices_are_never_compared; test_v11_plan_audit.py::test_a_target_or_an_underlying_exit_decided_on_the_day_a_leg_expires_is_judged_by_that_rule; from the developer (fact 8, known limits kept) -->

A result depends on these conventions, written in `docs/PLAN_BACKTEST.md`. The first three are checked by the audit
(`prices`, `late_exits`); the price source is decided before the run:

- **Settlement.** An option open at its expiration is settled at its value against the underlying's official close; an
  exit at the close of the expiration day is that settlement, on a 13:00 close as on any other.
- **An exit that waits for a price.** When a leg has not traded in the five minutes before the exit's moment, the exit
  waits for its next trade in the same session, and at the close takes each leg's last trade of the session. Such exits
  are flagged and counted in a note.
- **The late exit.** When a leg has no stored price at all on that session, the exit can only be filled on a later
  session. `late_exits` fails and the whole result is withheld, rather than giving figures for positions held longer than
  the plan says.
- **One price source.** Intraday option trades, end-of-day quotes or, when the plan asks for an estimate, modeled prices
  are chosen from the plan alone and never mixed in one result.

<!-- sources: docs/PLAN_BACKTEST.md:271-308, 384-392; backend/strata/plan/prices.py:1-5; backend/tests/test_v11_plan_audit.py::test_settled_legs_are_checked_against_the_official_close; backend/tests/test_v11_backtest.py::test_an_exit_at_the_close_of_a_short_session_is_an_expiration_like_on_any_other_day; test_v11_backtest.py::test_an_exit_with_no_recent_price_waits_until_the_close_of_its_session_and_no_longer; backend/tests/test_v11_plan_audit.py::test_a_target_or_an_exit_on_the_underlying_filled_on_a_later_session_fails_like_a_late_time_exit -->

### What is not independently verified

- **Whether the plan is what the user meant.** Every check here starts from the plan. A wrong plan is calculated twice,
  compiled faithfully and audited clean.
- **The definition itself.** Both study calculators are written from one document. A rule that is wrong in
  `PLAN_CALCULATION.md` is wrong in both, and they agree.
- **Who saw both.** Each calculator was written by an agent of its own and corrected by an agent given only that file,
  and the developer wrote neither. The developer read the first freely and, while fitting the two together on
  2026-12-04, saw parts of the second: the names of its functions, classes and constants, its lines 150 to 182, its
  import lines, its last five lines, and 8 lines returned by a search for something else. The two programs share no
  author and none of their own calculation code (both use the shared modules of the next point), but the one who
  directed their corrections had seen pieces of both.
- **Shared code.** Both calculators, the compiler and the audit import the same market calendar (`strata.core.calendar`)
  and the same plan schema, and read prices through the same store reader. A fault there is not caught by comparing
  them.
- **The read-back** lives in the same module as the compiler (`strata.plan.backtest`).
- **The audit's entry check** compares trades with the entry moments the two calculators produced; it does not work the
  moments out a third time.
- **The audit's rules about prices** (a price is the last trade bar that ended by the minute, at most 300 seconds old; how
  commissions and slippage are charged) were learnt from the engine's trade records, as its docstring says.
- **Sampling.** Stored option prices are read for at most 200 trades spread over the period, so `strikes` (other than
  dollar offsets), `missed_exits`, `prices` and, on end-of-day quotes, `expirations` look at a sample when there are more
  trades.
- **Zone times.** The plan check decides about a clock time in another zone from one sample year (2025), while the reading
  describes it over 2016 to 2030.

<!-- sources: backend/strata/plan/agree.py:8-9; docs/PLAN_CALCULATION.md:3-5; backend/strata/plan/study.py:26-28; backend/strata/plan/recheck.py:36-38; backend/strata/plan/audit.py:11-21, 31-32, 37, 127-135, 576, 634; backend/strata/plan/backtest.py:29-30, 521, 648; backend/strata/plan/validate.py:24, 80; backend/strata/plan/render.py:140; from the developer (fact 8, known limits kept); docs/v11_evidence/eval/scoring_log.md, entry of 2026-12-06 00:39, point 6 (who saw both) -->

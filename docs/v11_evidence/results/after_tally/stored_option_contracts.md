# What the stored option trades hold (counted from the index files after the tally)

Source: `data/market/datasets/alpaca/<SYMBOL>/options/trade/1m/v1/index.parquet` (one row per session and contract
that was fetched; status `ok` or `empty`), sessions 2024-01-18 to 2026-11-27. Counted with polars on 2026-12-05.

## Days to expiration

Rows by calendar days from the session to the contract's expiration:

| symbol | rows | 0 to 7 days | longer |
| --- | --- | --- | --- |
| SPY | 335,734 | 333,171 | 971 at 8 to 12 days, 14 at 23 to 24, 1,536 at 25 to 35, 42 at 87 to 94 (scattered; the engine prices intraday only up to 7 days) |
| QQQ | 303,809 | 303,809 | none |
| IWM | 136,154 | 136,066 | 88 put rows at exactly 14 days, on 7 sessions |

SPY also has end-of-day bid/ask quotes of the whole chain (`github_eod`), 2020-01-02 to 2025-12-12, one snapshot at the
close. QQQ and IWM have none. So an options trade more than 7 days out can be tested only on SPY, only entered and
exited at a close, and only through 2025-12-12.

## A contract that leaves the stored band

The collector stores, for each session, a band of strikes around that session's price. A contract bought or sold on one
session can therefore have no row on a later one, when the price has moved and the strike lies outside the later band.

Definition used here: a contract's first stored session is the earliest session with a row for it. For every contract
first stored 1 to 7 calendar days before its expiration, each later session of the symbol's index up to and including
the expiration is a "later contract-session".

| symbol | contracts | later contract-sessions | no row at all | row marked empty (fetched, no trades) |
| --- | --- | --- | --- | --- |
| SPY | 72,958 | 315,554 | 61,837 (19.6%) | 11,336 (3.6%) |
| QQQ | 73,678 | 307,390 | 80,824 (26.3%) | 8,518 (2.8%) |
| IWM | 32,091 | 135,517 | 33,171 (24.5%) | 2,578 (1.9%) |

Share with no row by the number of sessions after the first: SPY 14.8%, 18.6%, 21.3%, 21.8%, 23.4%; QQQ 18.7%, 24.4%,
28.1%, 30.7%, 34.0%; IWM 18.9%, 23.4%, 25.6%, 27.5%, 29.8%.

The two agents that examined the withheld results counted the same thing under a slightly different definition
(contracts first stored 5 to 9 days out) and did not agree with each other (IWM 19.8% and 23.7%; QQQ 22.4% and 25.7%);
the table above is the count made for this file. All three say the same thing: a position held for several sessions
with a leg away from the money often has a leg with no stored price on the session it should be closed, and Strata then
withholds the result (as it did for harper/hp-11#1 and quinn/qn-22#1) or, where the plan check sees it beforehand,
refuses the plan.

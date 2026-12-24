# Practice a hidden session (Blind Replay, V14)

A past futures session is shown up to one moment. The owner decides: long, short or skip. Only then is the rest of the day shown, with what both sides would have
made. After a set of days three questions are answered: did the directions do better than a coin, did skipping help, and what would the decisions have done to an
account with rules. The code is `backend/strata/practice/`, the routes are `backend/strata/api/practice_api.py`.

Nothing here predicts, connects to a market, places an order or invents a price.

## The one rule

Until the decision of a round is on the disk, nothing that depends on a price at or after its moment, and nothing that names its date, leaves the server: in no answer,
error, count, id, header, log line, file name or Library entry. How that is kept:

- The bars are cut on the server: only bars that END at or before the moment are sent, numbered in minutes before it. No time stamp, no contract month, no clock of another city.
- The decision is written and flushed to the disk, under a name that can be taken only once, before its outcome is calculated. Drawing, deciding and ending a set never happen at the same moment, so a
  day that is free again cannot be told by a late decision while a new set holds it.
- The seed and the dates stay in the set's private file. The seed of the coin flips (told with the review) is another number.
- What counts would give away is not counted: a round that is still open is never shown as seen, and a date that waits in an unfinished set is told only as a number ("5 days wait"), never by
  which settings it fits. Whether another set can be drawn is decided for the worst place those dates could be.
- Two unfinished sets never hold the same date, whatever their symbols. The end of a round in one would tell the future of the other.
- That a day was already seen, or that its stored prices have changed since the draw, is told with the day, not before.
- An unexpected error answers with a fixed sentence. The log gets the kind of the error and its place in the code, not its text.
- A set that is over shows how it was drawn, with the seed. The same days come out of that seed again only while the same days can be used; days already seen are left out unless they are allowed. If the set was ended early, or passed over dates that still wait elsewhere, the seed is kept back until those dates have been decided.

## Which days can be practised

Only whether bars EXIST decides, never a price. The moment is a clock time in the session's own zone on the trade date (18:00 the evening before to 17:00 New York time). A stored day can be practised when

1. at least 80% of the warm-up minutes have a bar, and so has the last minute before the moment;
2. the bar that starts at the moment is stored: the fill is its open, plus slippage;
3. at least 90% of the minutes up to the flat time have a bar, and one of the last five has;
4. it is one contract (or one ready-made continuous history, said as such, also when its older prices were changed to join the contracts), not made-up prices, and the trading day is over.

Every other day is left out with its reason (`practice/bars.py`, `WHY`). A day is **seen** when its round was decided in the same session of the same price (NQ and MNQ are one price), **partly seen**
when another session of it was, or when it was looked at in a set that was then ended; otherwise it is new. A set takes new days, or any with "allow days I have seen".

The draw: the days in the order of `sha256("seed|date")`, the first ones are taken. For days in a row the first day of an unbroken run is drawn that way. A stored day that cannot be practised does
not break a run (it is shown at the end); a day already seen, or a weekday that is simply missing, does.

## What is kept, and where

`<data>/practice/<id>/`, readable by the owner alone and part of every backup. Nothing is ever deleted, and no route changes a decision.

| file | what |
|---|---|
| `set.json` | written once: settings, the prices read, seed, dates, which days could be practised and which not, a hash of every drawn day's bars |
| `shown-<n>.json` | when round n was first looked at |
| `decision-<n>.json` | written once: choice, reason, confidence, the price shown, the time |
| `outcome-<n>.json` | both sides, calculated after the decision; calculated again if it is missing, never when prices change later (the round then says that they did) |
| `note-<n>.json` | later notes, each with its date |
| `stopped.json` | the set was ended early |

## How the three answers are calculated

Both sides of a day come from the futures engine (`strata.futures.engine`, which calculates every trade twice and gives no result when the two differ). Everything is after costs. When a stop and a target
lie inside one bar and no finer bar settles it, the stop is counted. The round says so for either side, the one not taken and a skipped day included, with what that side would have made with the target
first; the coin and what skipping did are made of both sides, so the review counts those days and says how far the target first would move them. (Of a target at least as far away as the stop, only one side
can have reached its own first.) A day without a result is in none of the answers.

- **Direction.** A coin makes (long + short) / 2 on a day, so its average over the traded days is exact. It is also drawn 10,000 times, and for up to 16 trades every possible set is counted; if these
  disagree by more than drawing can explain, a fault is shown and no figure. The range beside the difference holds at least 95 of 100 coin-flip sets.
- **Skipping.** A skipped day makes $0. Told without the directions in it: what a coin would have made on the days passed on. Direction plus skipping is exactly your result minus a coin on every day.
- **Account.** Days in a row are one account (`strata.account.simulate`, with the worst and best of every bar), opened on the first day offered; a skipped or left-out day is a day of its life without a trade.
  Days in random order are not an account: each is only held against the limits that look at one day. Whether an intraday trailing drawdown was used up can depend on which came first inside a bar, the best
  or the worst price; where it does, the day is counted as one that cannot be told, not as used up.

## What it cannot do

- **Hide everything.** Someone who knows where the market traded can guess the month from the price. In a row, the next day is easy to guess. In random order a day already told can lie right after a hidden
  one, and then its prices hint at where the hidden day ended. If nearly every stored day has been practised, the last ones are what is left. ES and NQ move together, and a day seen in one still counts as
  new in the other. Whoever gives a set its seed can work out its days, and whether a day waits in another open set; the pages never give one, and the set says so when it is over. And the days are written
  in a file on this Mac: nothing keeps its owner from opening it.
- **Show skill in a few days.** Five right out of five happens by coin flip once in 32 sets, and the review says so under 20 trades. Many sets with the best one picked out show nothing either.
- **Replace the real thing.** One decision a session at a fixed time, one stop, one target, a fill at the next open: no queue, no nerves, no news.

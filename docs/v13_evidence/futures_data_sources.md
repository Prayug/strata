# V13 evidence: where historical futures data can come from, tonight, for free

Scout run of 2026-12-11, 03:47 to 04:22 PST (11:47 to 12:22 UTC). Instruments asked for: NQ, MNQ, ES, MES, RTY, M2K,
YM, MYM, and NQ against BTC. Nothing was bought, no account was created, no key or credential was used, and no
access control was worked around: where a site answered with a block, a bot check or a rate limit, the probe stopped
there and the block is reported as the result.

Every request is in `$S/futures_raw/probes/probe_log.jsonl` (time, URL, status, bytes); raw answers are in
`$S/futures_raw/probes/` and `$S/futures_raw/evidence/` ($S = /private/tmp/claude-501/s/257825369439/scratchpad).
Scripts: `$S/futures_raw/scripts/` (net.py polite client, fetch_cnbc.py, fetch_btc.py, probe_cnbc.py, probe2.py, quality.py).
Quality numbers below come from `$S/futures_raw/probes/quality_report.json`, written by quality.py.

Marks: **V** = verified tonight by a request (time in UTC); **R** = read in documentation (URL given); **?** = not
established.

## 1. Providers

| Provider | Instruments | Depth | Resolution | Contracts or continuous | Quality | Trades | Quotes | Price | Authentication | Usage restrictions | Commercial use |
|---|---|---|---|---|---|---|---|---|---|---|---|
| **CNBC chart back-end** (`ts-api.cnbc.com/harmony/app/bars`) | NQ, ES, RTY, YM front aliases and dated contracts; MYM dated only. MNQ, MES, M2K: no symbol found **V** (12:00) | Daily stitched: NQ from 2005-12-14, ES 1997-09-09, RTY 2007-10-19, YM 1997-10-07 **V**. Intraday: only the current dated contract's own history, from about Jan-May 2026 (by root and interval), thin until the Sep 2026 roll **V**. Expired contracts: only the last one (U26) **V** | 1, 5, 10, 30, 60 min, 1 day, 1 week; 2 and 15 min return nothing **V** | Both: front alias (@ND.1 ...) and dated (NQZ26 ...). Daily alias is stitched and unadjusted; intraday alias is one dated contract **V** | See section 3: no duplicates or broken bars; stray post-close prints on weekends and in the daily halt **V** | Bars only (OHLCV), no tick trades **V** | None **V** | Free **V** | None (no key, no cookie) **V** | Undocumented endpoint behind a public web page; no published API terms; can change or block without notice. The CNBC terms page read grants personal, non-commercial licences for its services and says "You may not scrape, repackage, reproduce, republish..." its content; a separate Market Data Terms page is referenced but was not read (**R** https://www.cnbc.com/nbcuniversal-terms-of-service/). Whether bars are delayed is not stated: treat as delayed/unknown, never as real-time | Not permitted (**R**, same page) |
| **Yahoo Finance chart** (`query1/2.finance.yahoo.com/v8/finance/chart/NQ=F`) | NQ=F etc. (not measured) | **?** | **?** | **?** | **?** | **?** | **?** | Free | None | Every request tonight (7 between 11:47 and 11:59 UTC, from two hosts and two clients) answered **HTTP 429 "Edge: Too Many Requests"** **V**. Not retried further. Yahoo terms forbid collecting data "using any automated means" without prior permission, section 2(d)(ix) (**R** https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html) | No commercial use, section 2(e) (**R**) |
| **Stooq** (`stooq.com/q/d/l/?s=nq.f&i=d`) | **?** | **?** | **?** | **?** | **?** | **?** | **?** | Free | Answers a JavaScript proof-of-work browser check instead of the CSV (11:48 UTC) **V**. Not circumvented | **?** | **?** |
| **CME Group website** (settlement JSON, settlement files, FTP listing) | All CME products | Settlements on product pages are delayed until midnight CT, then free to view (**R** https://www.cmegroup.com/trading/about-settlements.html via search snippet) | Daily settlement | Dated contracts | Official | No | No | Free to view | Automated requests (11:52 UTC, three URLs) answered: "This IP address is blocked due to suspected web scraping ... prohibited by CME Group's website Data Terms of Use" **V** | Automated access forbidden by CME's Data Terms of Use **V** (the block text) | Not permitted |
| **CME DataMine** (official archive) | All CME Globex products | End-of-day from 1982-01-01 or contract inception; tick/time-and-sales and order book also sold (**R** https://cmegroup.com/market-data/datamine-faq.html) | Tick (trades), MBP/MBO, daily | Dated contracts (+ CME continuous price series product) | Official | Yes | Yes (book products) | Priced per data type and duration; "some data is free"; 30-day trial may be offered (**R**, same FAQ; https://www.cmegroup.com/markets/fixing-prices) | CME account | CME licence terms | Separate CME licence fees for commercial/redistribution (**?** amount) |
| **Databento** (GLBX.MDP3) | All CME Globex futures and options incl. NQ, MNQ, ES, MES, RTY, M2K, YM, MYM | From June 2010; MDP 3.0 from 2017-05-21 (**R** https://databento.com/docs/venues-and-datasets/glbx-mdp3) | Nanosecond events; MBO, MBP-10, MBP-1, trades, BBO-1s/1m, OHLCV (1s/1m/1h/1d), statistics (incl. open interest/settlement), definitions (**R**, same page) | Dated contracts (ESZ3 style) and parent symbols (ES.FUT); continuous symbology documented separately (**R**) | Exchange feed, high (**R**, not tested) | Yes | Yes | Usage-based, billed per byte; dataset listed "from $0.50/GB"; $125 free credit for new users, expires after 6 months (**R** https://databento.com/docs/faqs/usage-pricing-and-data-credits); Standard plan $179/month (**R** https://databento.com/blog/introducing-new-cme-pricing-plans) | API key (account) | Databento + CME licence terms | CME licensing applies for commercial/redistribution (**?** amount; not on the pages read) |
| **Alpaca** (the user's existing entitlement) | US stocks/ETFs, US options, crypto. **No futures** mentioned (**R** https://docs.alpaca.markets/docs/about-market-data-api) | Stocks since 2016 (**R**); crypto bars from 2021-01-01 without a key **V** (11:55 UTC, BTC/USD 1d) | 1 min and up | n/a | n/a | n/a | n/a | Included | Key for stocks/options; none for historical crypto (**R**, **V**) | Alpaca terms | Alpaca terms |
| **Nasdaq.com API** (`api.nasdaq.com/api/quote/NQ/historical?assetclass=...`) | none | n/a | n/a | n/a | n/a | n/a | n/a | n/a | assetclass=futures and =commodities both answer 400 "Bad or No parameter" (11:54 UTC) **V** | n/a | n/a |
| **Hugging Face datasets search** ("futures") | none found | | | | | | | | Search answered an empty list (11:54 UTC) **V** | | |
| **FirstRate Data** (vendor, low cost) | 130 most active futures incl. NQ, MNQ, ES, MES, RTY, YM | 1-min from 2007/2008 to Jul 2026 (**R** https://firstratedata.com/b/29/, https://firstratedata.com/i/futures/NQ) | 1, 5, 30 min, 1 h, 1 day (**R**) | Continuous and every individual contract (**R** https://firstratedata.com/ai/datasets/futures-intraday) | Vendor-built, not tested | Bars only | No | One-time bundle price not confirmed on its own site; a third-party listing says $299; updates $59.95/month (**R**, conflicting) | Purchase | Vendor licence | Vendor licence |
| **UW institutional** (Foster: WRDS, Bloomberg terminals) | Bloomberg: all futures incl. intraday on terminal; WRDS: futures via LSEG Datastream (daily, monthly updates) (**R** https://guides.lib.uw.edu/research/business/bloomberg, https://ask.lib.uw.edu/business/faq/439846) | Bloomberg intraday on terminal is limited (about 140 days of 1-min is typical, **?** not checked); Datastream daily decades | Daily (Datastream); intraday (terminal) | Both | Good | Terminal only | Terminal only | Free to affiliates | UW affiliation; WRDS account via Foster; terminals on site, personal terminal account (**R**) | Academic use (**?** licence terms not read) | **?** (normally not permitted) |
| **BTC: Coinbase Exchange** (`api.exchange.coinbase.com/products/BTC-USD/candles`) | BTC-USD | 1d from 2015-07-20 **V**; 1m/5m/1h page back freely (300 candles a request) **V** | 1m, 5m, 1h, 1d **V** (15m, 6h also offered per its API, not checked) | Spot | No duplicates, no gaps in what was fetched **V** | **?** (candles only fetched) | **?** | Free | None **V** | Public API, rate limited | Coinbase terms |
| **BTC: Bitstamp** (`www.bitstamp.net/api/v2/ohlc/btcusd/`) | BTC-USD | 1d from 2011-08-18 **V** | 1m and up, 1000 a request **V** | Spot | 33 zero-volume days in early years **V** | | | Free | None **V** | Public API | Bitstamp terms |
| **BTC: Kraken / Binance** | XBTUSD / BTCUSDT | Kraken OHLC returns only the latest 720 bars (12 h of 1m) **V**; Binance.com: "Service unavailable from a restricted location" **V** (not circumvented); Binance.US 1m works **V** | | Spot | | | | Free | None | | |

## 2. What was downloaded

Folder: `$S/futures_raw/` (Parquet, zstd). Columns: ts (UTC, bar start), open, high, low, close, volume, symbol,
interval, provider, fetched_at. No bar was filled, interpolated or invented.

Requests tonight (probe_log.jsonl): CNBC 554 (547 answered 200; 7 answered 503 and all succeeded on retry, so no
window was lost), Coinbase 911 (all 200), Bitstamp 6, Yahoo 4 logged plus 3 earlier unlogged tries (saved as files in probes/; all 429), plus the
Stooq, CME, Nasdaq, Alpaca-crypto and Hugging Face probes listed in section 1. Paging: CNBC intraday in 5-day (1m),
20-day (5m), 40-day (10m), 90-day (30m) and 120-day (1h) windows backwards until two windows in a row were empty;
Coinbase 290 candles a request; Bitstamp 1,000.

Naming: `<ROOT>_cnbc_front_<iv>` is CNBC's front alias (@ND.1 = NQ, @SP.1 = ES, @TFS.1 = RTY, @DJ.1 = YM). Its intraday
files are the history of one dated contract, the December 2026 contract (NQZ26, ESZ26, RTYZ26, YMZ26), and are the
front month only from 2026-09-14. Its daily files are a stitched front-month series. `<ROOT><M><YY>` files are dated
contracts. YMZ26_* intraday files are the same contract as YM_cnbc_front_* (downloaded for the MYM comparison). Daily ts
is 00:00 America/New_York of the trade date (not the 18:00 session start); intraday ts is the bar start. BTC 1m and 5m
depths are what was fetched tonight (92 and 100 days), not the endpoint's limit: Coinbase pages back further.
Not downloaded: MNQ, MES, M2K (no free source), 2m and 15m (CNBC returns nothing), any Yahoo data (429).

| File | Symbol | Interval | Provider | First bar (UTC) | Last bar (UTC) | Bars |
|---|---|---|---|---|---|---|
| BTC-USD_1d_bitstamp.parquet | BTC-USD | 1d | bitstamp | 2011-08-18 00:00 | 2026-12-10 00:00 | 5,594 |
| BTC-USD_1d_coinbase.parquet | BTC-USD | 1d | coinbase | 2015-07-20 00:00 | 2026-12-10 00:00 | 4,162 |
| BTC-USD_1h_coinbase.parquet | BTC-USD | 1h | coinbase | 2023-12-27 11:00 | 2026-12-11 10:00 | 25,920 |
| BTC-USD_1m_coinbase.parquet | BTC-USD | 1m | coinbase | 2026-09-10 12:14 | 2026-12-11 12:13 | 132,480 |
| BTC-USD_5m_coinbase.parquet | BTC-USD | 5m | coinbase | 2026-09-02 12:10 | 2026-12-11 12:05 | 28,800 |
| ESH27_1d_cnbc.parquet | ESH27 | 1d | cnbc | 2023-08-18 04:00 | 2026-12-10 05:00 | 832 |
| ESU26_1d_cnbc.parquet | ESU26 | 1d | cnbc | 2023-08-18 04:00 | 2026-09-18 04:00 | 774 |
| ESZ26_1d_cnbc.parquet | ESZ26 | 1d | cnbc | 2021-09-16 04:00 | 2026-12-10 05:00 | 1,316 |
| ES_cnbc_front_10m_cnbc.parquet | ES_cnbc_front | 10m | cnbc | 2026-02-04 16:50 | 2026-12-11 12:00 | 17,694 |
| ES_cnbc_front_1d_cnbc.parquet | ES_cnbc_front | 1d | cnbc | 1997-09-09 04:00 | 2026-12-10 05:00 | 7,331 |
| ES_cnbc_front_1h_cnbc.parquet | ES_cnbc_front | 1h | cnbc | 2026-04-06 01:00 | 2026-12-11 11:00 | 3,246 |
| ES_cnbc_front_1m_cnbc.parquet | ES_cnbc_front | 1m | cnbc | 2026-04-01 16:05 | 2026-12-11 12:05 | 121,155 |
| ES_cnbc_front_30m_cnbc.parquet | ES_cnbc_front | 30m | cnbc | 2026-04-06 01:00 | 2026-12-11 12:00 | 6,884 |
| ES_cnbc_front_5m_cnbc.parquet | ES_cnbc_front | 5m | cnbc | 2026-01-08 05:30 | 2026-12-11 12:00 | 31,681 |
| MYMH27_1d_cnbc.parquet | MYMH27 | 1d | cnbc | 2026-03-19 04:00 | 2026-12-10 05:00 | 150 |
| MYMU26_1d_cnbc.parquet | MYMU26 | 1d | cnbc | 2025-09-18 04:00 | 2026-09-18 04:00 | 251 |
| MYMZ26_1d_cnbc.parquet | MYMZ26 | 1d | cnbc | 2025-12-18 05:00 | 2026-12-10 05:00 | 211 |
| MYMZ26_1h_cnbc.parquet | MYMZ26 | 1h | cnbc | 2026-06-18 08:00 | 2026-12-11 12:00 | 2,583 |
| MYMZ26_1m_cnbc.parquet | MYMZ26 | 1m | cnbc | 2026-06-18 08:08 | 2026-12-11 12:10 | 104,390 |
| MYMZ26_5m_cnbc.parquet | MYMZ26 | 5m | cnbc | 2026-06-18 08:05 | 2026-12-11 12:05 | 25,874 |
| NQH27_1d_cnbc.parquet | NQH27 | 1d | cnbc | 2025-09-18 04:00 | 2026-12-10 05:00 | 310 |
| NQU26_1d_cnbc.parquet | NQU26 | 1d | cnbc | 2025-03-20 04:00 | 2026-09-18 04:00 | 377 |
| NQZ26_1d_cnbc.parquet | NQZ26 | 1d | cnbc | 2022-05-23 04:00 | 2026-12-10 05:00 | 1,144 |
| NQ_cnbc_front_10m_cnbc.parquet | NQ_cnbc_front | 10m | cnbc | 2026-03-09 00:20 | 2026-12-11 12:00 | 17,932 |
| NQ_cnbc_front_1d_cnbc.parquet | NQ_cnbc_front | 1d | cnbc | 2005-12-14 05:00 | 2026-12-10 05:00 | 5,292 |
| NQ_cnbc_front_1h_cnbc.parquet | NQ_cnbc_front | 1h | cnbc | 2026-04-08 14:00 | 2026-12-11 11:00 | 3,147 |
| NQ_cnbc_front_1m_cnbc.parquet | NQ_cnbc_front | 1m | cnbc | 2026-04-08 14:17 | 2026-12-11 12:03 | 123,080 |
| NQ_cnbc_front_30m_cnbc.parquet | NQ_cnbc_front | 30m | cnbc | 2026-02-04 16:30 | 2026-12-11 12:00 | 6,743 |
| NQ_cnbc_front_5m_cnbc.parquet | NQ_cnbc_front | 5m | cnbc | 2026-02-04 16:30 | 2026-12-11 12:00 | 32,230 |
| RTYH27_1d_cnbc.parquet | RTYH27 | 1d | cnbc | 2025-12-18 05:00 | 2026-12-10 05:00 | 217 |
| RTYU26_1d_cnbc.parquet | RTYU26 | 1d | cnbc | 2025-06-20 04:00 | 2026-09-18 04:00 | 314 |
| RTYZ26_1d_cnbc.parquet | RTYZ26 | 1d | cnbc | 2025-04-28 04:00 | 2026-12-10 05:00 | 409 |
| RTY_cnbc_front_10m_cnbc.parquet | RTY_cnbc_front | 10m | cnbc | 2026-05-05 13:10 | 2026-12-11 12:00 | 12,906 |
| RTY_cnbc_front_1d_cnbc.parquet | RTY_cnbc_front | 1d | cnbc | 2007-10-19 04:00 | 2026-12-10 05:00 | 4,144 |
| RTY_cnbc_front_1h_cnbc.parquet | RTY_cnbc_front | 1h | cnbc | 2026-05-14 13:00 | 2026-12-11 12:00 | 2,541 |
| RTY_cnbc_front_1m_cnbc.parquet | RTY_cnbc_front | 1m | cnbc | 2026-05-05 13:17 | 2026-12-11 12:06 | 98,598 |
| RTY_cnbc_front_30m_cnbc.parquet | RTY_cnbc_front | 30m | cnbc | 2026-05-05 13:00 | 2026-12-11 12:00 | 5,063 |
| RTY_cnbc_front_5m_cnbc.parquet | RTY_cnbc_front | 5m | cnbc | 2026-05-05 13:15 | 2026-12-11 12:00 | 23,378 |
| YMH27_1d_cnbc.parquet | YMH27 | 1d | cnbc | 2026-03-19 04:00 | 2026-12-10 05:00 | 156 |
| YMU26_1d_cnbc.parquet | YMU26 | 1d | cnbc | 2025-09-18 04:00 | 2026-09-18 04:00 | 252 |
| YMZ26_1d_cnbc.parquet | YMZ26 | 1d | cnbc | 2025-12-18 05:00 | 2026-12-10 05:00 | 246 |
| YMZ26_1h_cnbc.parquet | YMZ26 | 1h | cnbc | 2026-05-06 18:00 | 2026-12-11 12:00 | 2,547 |
| YMZ26_1m_cnbc.parquet | YMZ26 | 1m | cnbc | 2026-05-06 18:15 | 2026-12-11 12:10 | 98,464 |
| YMZ26_5m_cnbc.parquet | YMZ26 | 5m | cnbc | 2026-05-06 18:15 | 2026-12-11 12:05 | 23,329 |
| YM_cnbc_front_10m_cnbc.parquet | YM_cnbc_front | 10m | cnbc | 2026-05-06 18:10 | 2026-12-11 12:00 | 12,855 |
| YM_cnbc_front_1d_cnbc.parquet | YM_cnbc_front | 1d | cnbc | 1997-10-07 04:00 | 2026-12-10 05:00 | 7,350 |
| YM_cnbc_front_1h_cnbc.parquet | YM_cnbc_front | 1h | cnbc | 2026-05-06 18:00 | 2026-12-11 12:00 | 2,547 |
| YM_cnbc_front_1m_cnbc.parquet | YM_cnbc_front | 1m | cnbc | 2026-05-06 18:15 | 2026-12-11 12:08 | 98,462 |
| YM_cnbc_front_30m_cnbc.parquet | YM_cnbc_front | 30m | cnbc | 2026-05-06 18:00 | 2026-12-11 12:00 | 5,082 |
| YM_cnbc_front_5m_cnbc.parquet | YM_cnbc_front | 5m | cnbc | 2026-05-06 18:15 | 2026-12-11 12:00 | 23,328 |

## 3. What the quality checks found

All times below are America/New_York unless marked UTC. "Liquid period" = 2026-09-14 onward (the day CNBC's front alias
moved to the December 2026 contract, verified in 3.4).

### 3.1 Intraday bars (CNBC, all four roots, MYM)
- Duplicate timestamps: 0 in every file. High below low: 0. Open or close outside high-low: 0. Zero-volume bars: 0
  (CNBC emits no bar for a minute without a trade; it does not pad).
- Overnight is included: NQ 1-minute has 82,161 of 123,080 bars before 09:30 or after 16:00. A full Globex weekday is
  1,380 one-minute bars (23 hours); Sunday evenings 360 (18:00-24:00); Fridays about 1,020 (to 17:00).
- Daily halt 17:00-18:00: 0 to 9 bars per file over the whole history (e.g. NQ 5m at 2026-09-15 17:10, 2026-10-06
  17:00): stray prints, not trading.
- Outside the Globex week (Friday after 17:00, Saturday, Sunday before 18:00): 57 to 149 bars per file. Inspected on NQ
  5m: one-tick bars at Friday 17:35-17:55 and odd Saturday times, price equal to Friday's last price, volume 1 to 12.
  These are not Globex trades (post-close or reporting prints). A provider must drop them.
- Gaps inside trading hours, liquid period: NQ and ES 1m, and every 5m/10m/30m/1h file: none. RTY 1m: 734 gaps,
  838 missing minutes; YM 1m: 753 gaps, 857 minutes; MYM 1m: 352 gaps, 370 minutes. Every one is 2 to 6 minutes long and all
  but one per file (YM, MYM; none for RTY) fall outside 09:30-16:00: minutes with no trade, which must stay missing.
- Holidays: Thanksgiving 2026-11-26 has 1,140 one-minute bars (trading stops at 13:00 and resumes 18:00) and Friday
  2026-11-27 has 797 (early close 13:15) for NQ and ES. Holidays are visible by bar counts; no calendar is supplied.
- Depth by month (NQ 1m bars): Apr 464, May 1,342, Jun 5,518, Jul 10,886, Aug 9,546, Sep 24,944, Oct 30,022,
  Nov 28,890, Dec (to the 11th) 11,468. Before the September roll the series is the deferred December contract and is
  thin; RTY and YM 1m start only in May 2026 with a few hundred bars a month.

### 3.2 1-minute bars aggregated against CNBC's own 5m, 30m and 60m bars (liquid period)
| Root | vs | Bars joined | Open equal | High equal | Low equal | Close equal | Volume equal | Largest close difference |
|---|---|---|---|---|---|---|---|---|
| NQ | 5m | 17,754 | 99.88% | 99.99% | 99.99% | 99.86% | 99.72% | 26.75 pts |
| NQ | 60m | 1,511 | 99.14% | 100% | 99.93% | 99.34% | 97.75% | 1.75 pts |
| ES | 5m | 17,760 | 99.88% | 100% | 99.99% | 99.83% | 99.22% | 3.25 pts |
| ES | 60m | 1,516 | 99.87% | 100% | 100% | 99.93% | 98.68% | 0.25 pts |
| RTY | 5m | 17,752 | 99.96% | 100% | 99.99% | 99.94% | 99.84% | 0.4 pts |
| YM | 5m | 17,746 | 99.99% | 100% | 99.99% | 99.99% | 99.95% | 3 pts |
| YM | 60m | 1,509 | 100% | 99.93% | 99.93% | 99.80% | 99.20% | 38 pts |
30m results are in quality_report.json (same picture). The bars are built from one trade record; the rare
disagreements are a few bars, probably late corrections that reached one resolution and not the other.

### 3.3 Daily bar against the intraday session (63 sessions, liquid period, session = 18:00 prior day to 17:00)
- High equals the session high on 100% of days (NQ, ES, RTY), low on 97-98%, open on 81%.
- Close never equals the last 1-minute close of the session (NQ median difference 27.75 pts). It is closest to the price
  at 16:00 (NQ median 4.75 pts from the 15:59 bar's close): consistent with the daily close being CME's settlement
  price, not the last trade. Not proven; a provider must not treat it as the 17:00 last trade.
- Volume never equals the summed 1-minute volume (NQ median difference 10,157 contracts), so the daily volume counts
  something the bars do not (for example block or spread-leg trades). Not established which.
- Older daily bars are internally inconsistent: open/close outside high-low or high below low in 97 to 227 bars a year
  for NQ 2006-2014, RTY 2008-2014, ES 2008 and 2014; YM on almost every day 1998-2010, with prices off YM's 1-point tick
  in 2006-2014 (e.g. 2012-02-08: O 12565.17 H 12566.17 L 12568.17). Since 2015 only single bars (about 1 a year) and
  7-12 in 2026. Pre-2015 daily OHLC (and all YM before 2015) is not usable as is; closes may be usable after checking.
- Dated-contract daily files contain many days with volume 0 and close outside high-low (e.g. NQZ26: 977 of 1,144
  days): days without trades carry a settlement-like close. Filter on volume > 0 for traded prices.

### 3.4 Quarterly rolls (daily series)
Measured with dated contracts (V): from the roll day on, CNBC's daily alias equals the new contract's close on every
day checked (Z26: 63 of 63 days; U26: 58 of 58 days to 2026-09-11); in September it equals U26 on the day before
(M26 is not served, so the June 'old' side could not be checked):
| Root | Roll | Alias last on old | Alias first on new | New minus old on the last old day |
|---|---|---|---|---|
| NQ | U26 -> Z26 | Fri 2026-09-11 | Mon 2026-09-14 | +297.25 pts (+1.01%) |
| ES | U26 -> Z26 | 2026-09-11 | 2026-09-14 | +67.75 (+0.88%) |
| RTY | U26 -> Z26 | 2026-09-11 | 2026-09-14 | +21.5 (+0.74%) |
| YM | U26 -> Z26 | 2026-09-11 | 2026-09-14 | +417 (+0.79%) |
| NQ | M26 -> U26 | Thu 2026-06-18 (expiry; M26's last close 30263.35, volume 12,220) | Mon 2026-06-22 | U26 was 311.25 pts (1.05%) above the alias on 2026-06-17 |
So CNBC rolled four days before expiry in September 2026 but only at expiry in June 2026: the roll rule is not
constant, and in June the alias kept the expiring contract for a week after volume had moved (U26 volume passed the
alias on 2026-06-15). The alias is stitched without adjustment: each roll is a price step of about +0.7% to +1.0%.

Earlier rolls, estimated (no dated contracts are served for them): the NQ alias's daily return minus QQQ's daily
return (QQQ from Strata's own Yahoo daily store, sandbox copy), largest value in the 10 sessions before each expiry,
against a day-to-day standard deviation of 0.153% since 2024:
Dec 2024: 2024-12-16 +1.34% (8.7 sd); Mar 2025: 03-17 +1.00% (6.5 sd); Jun 2025: 06-16 +1.01%; Sep 2025: 09-15 +0.95%;
Dec 2025: 12-15 +1.02%; Mar 2026: 03-16 +0.90%; Jun 2026: no step before expiry (largest 06-18, -0.56%); Sep 2026:
09-14 +1.01% (matches the measured +1.01%). Seven of the eight show a step of about +1% on the Monday of expiry week,
four days before expiry; QQQ's own ex-dividend days sit near these dates and add up to roughly 0.15% of noise.

### 3.5 Micro against mini (MYM Z26 against YM Z26; MNQ is not available from any source tonight)
| Resolution | Bars joined | Close equal | Within 1 pt | Within 5 pts | Median difference | Largest |
|---|---|---|---|---|---|---|
| 1m | 93,991 | 24.98% | 58.4% | 93.42% | 1 pt | 282 pts |
| 5m | 21,950 | 21.74% | 51.54% | 84.45% | 1 pt | 282 pts |
| 60m | 2,424 | 16.25% | 39.6% | 69.35% | 2 pts | 220 pts |
The two contracts track each other to a point or two (separate books, last trades at different moments); a few bars
differ by hundreds of points, which should be examined before any MYM-against-YM study. This says nothing directly
about MNQ against NQ.

### 3.6 BTC (Coinbase, Bitstamp)
No duplicate timestamps, no high below low, no missing bar at 1m/5m/1h/1d in what was fetched. Coinbase 1h has 10
zero-volume bars (longest run 5); Bitstamp daily has 33 zero-volume days in its early years.

## 4. What this data can and cannot support

Can support (exploratory, personal research, labeled with its source):
- Daily studies of the NQ, ES, RTY and YM front month over 19 to 29 years (gaps, ranges, day-of-week, trends), once the
  roll jumps are handled: the CNBC daily series is stitched without adjustment, so every quarterly roll adds a step of
  roughly the carry (about +1% for NQ, section 3). Returns across a roll day must be removed or the series
  back-adjusted with the dated-contract spread, which is known only for the rolls where both contracts were downloaded.
- Intraday studies of the liquid front contract for NQ, ES, RTY and YM over the full Globex session (Sunday 18:00 ET to
  Friday 17:00 ET, overnight included) from the September 2026 roll to today: about 63 sessions of 1-minute bars.
  Overnight-versus-regular-session questions, opening range, the 17:00 ET halt and holiday sessions are all present.
- NQ against BTC: daily over 2015-2026 (Coinbase) or 2011-2026 (Bitstamp) against the 2005-2026 NQ daily series;
  hourly and 1-minute over the same ~3-month liquid window. Note the session mismatch: BTC trades 24/7, NQ does not.

Cannot support:
- Any multi-year intraday backtest: there is no free intraday history before about February-May 2026, and before
  2026-09-14 the intraday bars are a deferred, thinly traded contract (NQZ26 while NQU26 was the front), not the front
  month. These early bars must not be presented as NQ front-month history.
- MNQ, MES, M2K at all (no source answered); MYM only as one dated contract. Using NQ prices with the micro multiplier is
  arithmetic on NQ, not MNQ data, and must be labeled so.
- Which contract traded on a given day of the daily series (CNBC gives the current contract's name only), contract
  expirations, settlement prices (CNBC's daily close is not proven to be CME's settlement), open interest.
- Tick trades, bid/ask quotes, spreads, queue position: no slippage or fill model can be calibrated from these bars.
- Any commercial use, redistribution or a product feature built on CNBC or Yahoo data: their terms forbid it.
- Claims of timeliness: the bars are historical; whether CNBC's latest bars are delayed is unknown, and nothing here is
  real-time.

## 5. Options for deep history later, ranked

1. **Databento, usage-based, with the $125 new-user credit** (R). CME Globex from June 2010 with every dated contract
   for all eight roots including the micros, OHLCV-1m/1h/1d, trades, top-of-book quotes, statistics (settlement, open
   interest) and instrument definitions (multipliers, tick sizes, expirations). Requires the user to create an account
   and API key (we did not). Billed per byte; the exact cost of, say, OHLCV-1m for the eight roots since 2010 is
   priced by their free `metadata.get_cost` call once an account exists. Not established tonight whether the credit
   covers that request in full. Licence: research use; CME fees apply to commercial use or redistribution (amounts not
   read). Best fit for Strata's dated-contract architecture (section 24 of the brief).
2. **FirstRate Data bundle** (R, price conflicting): 1-minute bars from 2007/2008 for the most active futures incl. NQ,
   MNQ, ES, MES, RTY, YM, with individual contracts and continuous series, delivered as files. One purchase (a
   third-party listing says $299; its own page mentions $59.95/month updates). Bars only, no quotes. Fits Strata's
   "user-imported CSV/Parquet" path.
3. **UW institutional access** (R): free to affiliates. WRDS (via Foster; LSEG Datastream futures, daily, updated
   monthly) and Bloomberg terminals in the Foster Business Library (on site, personal account on the terminal). Good for
   daily history, settlements and open interest; intraday export from a terminal is limited and academic-use only.
4. **CME DataMine** (R): the official archive, end-of-day from 1982, tick and book data; priced per product and period
   through CME; a free trial may be offered. Most authoritative for settlements and open interest; costlier and slower.
5. **Free, fragile, personal research only**: (a) CNBC (what was downloaded tonight): stitched daily since 1997-2007
   and about three months of liquid 1-minute front-contract bars; intraday depth could only grow by collecting it going
   forward, and its terms forbid scraping and commercial use. (b) Yahoo chart endpoint: rate-limited tonight; its terms
   forbid automated collection without permission. Neither has micros (CNBC) or was measurable (Yahoo).

6. **User-imported CSV/Parquet or platform exports**: if the user already has a futures platform account (for example a
   broker or charting platform that permits exporting its history), files they export themselves can be imported in the
   layout of section 2, with the provider and licence recorded per file. Not investigated per platform tonight; each
   platform's export terms decide whether this is permitted.

What it does NOT make sense to do: present QQQ (or NDX) as NQ. If an ETF is used for exploratory work it must be labeled
as a proxy, and the result is not a futures backtest (no roll, no overnight session, no multiplier, no margin).

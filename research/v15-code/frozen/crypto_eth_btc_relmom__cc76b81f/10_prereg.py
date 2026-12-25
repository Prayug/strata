"""Registers the four families of the desk before any result is computed."""
import sys; sys.path.insert(0, "@V15_WORK@/work/crypto-direction")
import v15kit as K
from cryptodir_specs import *
KR = "Kraken BTC/USD and ETH/USD one-hour bars (dense from 2016), Bitstamp BTC daily 2011-2015"
r = K.prereg(TEAM, "crypto_trend_ensemble", block=60, asset="BTC and ETH spot, long or cash", data=KR,
    mechanism="Slow information and slow money: news about adoption spreads over weeks, small investors buy after prices rose and sell after they fell, and leveraged longs are liquidated in falls, so a move under way tends to go on. "
              "The seller is the holder who anchors on the old price and the late buyer near the top. Known at 00:00 UTC: all daily closes. The share of the 5, 10, 20, 50 and 100-day averages below the price is the weight, scaled to 40% volatility, never above 1.",
    primary=TREND[0], variations=TREND[1:], metric="daily net return of one unit of capital; EXCESS over the benchmark decides, not the raw return",
    benchmark="the same coin held all the time at the rule's own average exposure, free of cost; second benchmark at the rule's own volatility; third the same path of positions at a random other time (circular shift, same switches)",
    falsifier="one-sided p of the excess over equal exposure is 0.05 or more, or over equal volatility, or against the shifted positions; or the family-wise p of the EXCESS is 0.05 or more; or negative at 20 bp a side; or the excess is gone without the best single bear market (then it is one event, not a rule)",
    expected="excess of 5 to 15% a year in BTC, mostly from 2014 and 2018; standard error about 5% a year, so borderline", source="averages of 5 to 100 days: Detzel, Liu, Strauss, Zhou, Zhu (Financial Management 2021, bitcoin 2010 to mid 2018, from memory); momentum over 1 to 4 weeks: Liu and Tsyvinski (RFS 2021). Development is therefore a replication; 2019-2021 is the part those papers did not see")
print(r["seq"], r["family"], len(r["hashes"]))
r = K.prereg(TEAM, "crypto_clock", block=14, asset="BTC (and ETH) spot", data=KR + "; Kraken BTC one-minute bars from 2016 on a half-hour grid",
    mechanism="From Friday 16:00 to Sunday 17:00 Chicago the only regulated US hedge, CME bitcoin futures, is shut. Whoever holds or makes markets in coins then carries a risk he cannot lay off and depth is thin, so holding through the closure should earn a premium over other hours. "
              "Payer: holders who sell before the weekend. The other clocks are few and each has its reason: Monday's reopening (institutions return), the New York cash session and its complement (US money and its hours off), the last two hours of the UTC day (daily bar and funding stamp), month and quarter turn (regular purchases).",
    primary=CLOCK[0], variations=CLOCK[1:], metric="daily net return of one unit of capital, full position while the clock is on, cash otherwise",
    benchmark="the same coin held at the same average time in the market (share of hours) on every day, free of cost: the test is hours held against all other hours",
    falsifier="excess over equal time in the market not above zero at 5%; or the same premium before CME futures existed (placebo 2016-01 to 2017-12): then the closure is not the reason; or negative at 20 bp a side",
    expected="weak: a weekend moves about 4.5%, 209 weekends give a standard error near 30 bp, so only a premium of about 75 bp a weekend would be seen", source="last hours of the UTC day: Vojtko and Padysak (Quantpedia, 2015-2021, from memory): a replication")
print(r["seq"], r["family"], len(r["hashes"]))
r = K.prereg(TEAM, "crypto_weekend_fade", block=14, asset="BTC and ETH, long or short", data=KR,
    mechanism="On weekends banks, funds and CME are away and books are thin, so impatient orders move the price further than information warrants. When depth returns on Monday the excess is bought back. Fade a move from Friday 21:00 to Sunday 23:00 UTC larger than one trailing standard deviation of weekend moves; "
              "enter at the first trade from Sunday 23:00, leave at Tuesday 00:00. The weekend's impatient traders pay.",
    primary=WEEKEND[0], variations=WEEKEND[1:], metric="net return of one unit of capital, booked on the Monday, idle days 0",
    benchmark="matched control: the mean net result of fading the five midweek moves (50 hours ending Wednesday or Thursday 23:00, held equally long) of the most similar absolute size in the same coin",
    falsifier="midweek moves of equal size revert as much; or the mean net trade is not above zero at 5%; or weekend moves go on instead of reverting",
    expected="unclear sign; about 80 trades, standard error near 45 bp a trade, so only an edge above 1.1% a trade would be seen", source="folk belief in the closing of the CME gap")
print(r["seq"], r["family"], len(r["hashes"]))
r = K.prereg(TEAM, "crypto_eth_btc_relmom", block=40, asset="ETH against BTC, beta-neutral", data=KR,
    mechanism="Attention and new money move from one coin to the other over weeks (new issues on Ethereum in 2017, lending in 2020, layer competition in 2021), and holders rotate late. So the return of ETH beyond its beta to BTC should go on for one to four weeks. The late rotator pays.",
    primary=RELMOM[0], variations=RELMOM[1:], metric="daily net return on gross exposure of at most one unit of capital (both legs), both legs' costs",
    benchmark="the same beta-neutral pair held all the time at the rule's own average signed exposure, free of cost; and the same positions shifted to a random other time",
    falsifier="excess over the constant pair not above zero at 5%, or not better than shifted positions, or negative at 20 bp a side; or all of it from the first half of 2017",
    expected="gross perhaps 10% a year, costs about 5%", source="cross-sectional momentum of coins over 1 to 4 weeks: Liu, Tsyvinski, Wu (JF 2022, sample 2014 to 2020, from memory): largely a replication")
print(r["seq"], r["family"], len(r["hashes"]))

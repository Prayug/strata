import sys; sys.path.insert(0, "@V15_WORK@/work/bond-flow")
import v15kit as K
B = lambda auction="10y", inst="UST10", hold=5, short_before=0: {"rule": "after_auction_long", "auction": auction, "instrument": inst, "hold": hold, "short_before": short_before}
FAM2 = "bf_auction_cycle_bond"; PRIMARY2 = B(); VAR2 = [B(short_before=5), B(hold=3), B(hold=8), B("30y", "USTL"), B("5y", "UST5"), B("10y", "IEF"), B("30y", "TLT")]
E = lambda auction="2y", hold=5, y0=2009, y1=9999, short_before=0: {"rule": "spy_after_auction", "auction": auction, "instrument": "SPY", "hold": hold, "from_year": y0, "to_year": y1, "short_before": short_before}
FAM3 = "bf_auction_cycle_equity"; PRIMARY3 = E(); VAR3 = [E(y0=1993, y1=2008), E(y0=1993), E(hold=3), E(short_before=5), E("10y")]
if __name__ == "__main__":
    a = K.prereg("bond-flow", FAM2, primary=PRIMARY2, variations=VAR2, block=10, min_trades=100,
        mechanism="Primary dealers must bid for every Treasury auction on a date announced days before. Their capital is limited, so they sell and hedge ahead of it and ask a discount; once the issue is placed the hedges come off and the price recovers. Rule: long the ten-year from the close of the auction day of a nominal ten-year note (new issue or reopening, remaining term 9.0 to 10.2 years) for five sessions. Payers: the Treasury and whoever sells into the auction. The before leg (variation) is short from the later of the fifth session before the auction and the close of the announcement day, to the auction day's close.",
        benchmark="The same bond on all OTHER sessions of the same calendar quarter with the same number of position-days, spread evenly, without cost",
        metric="bp of capital per day, one portfolio, 1.5 bp a side, 30 bp a year on a short, idle days 0; reported per auction too",
        falsifier="Net or matched excess with one-sided p of 0.05 or more; or nothing in 2009-2021, which the paper never saw; or the five sessions before are not the weaker ones; or no such recovery after thirty-year auctions in the long bond",
        asset="US Treasuries 5, 10, 20/30 years (par bonds rebuilt from H.15 yields); IEF and TLT closes from 2002 if they arrive", data="Treasury Fiscal Data auctions_query (dates, terms, announcements), work/bond-flow/auctions_dev.parquet; K.load_bonds", expected="about +10 bp per auction before cost; with about 290 auctions only a mean near 15 bp is detectable with 80% power, so a failure can also mean too little data",
        source="Lou, Yan, Zhang 2013, Anticipated and Repeated Shocks in Liquid Markets, sample 1980-2008: a replication to 2008, new after it")
    b = K.prereg("bond-flow", FAM3, primary=PRIMARY3, variations=VAR3, block=10, min_trades=100,
        mechanism="The same dealers carry the risk of stocks and bonds on one balance sheet. When a two-year note auction ties up their capital they ask more for every risk, so shares are pressed in the sessions before it and recover after it. Rule: long SPY from the close of the day of a two-year note auction for five sessions. The dates are announced before. Rival explanation to be tested directly: since the nineties these auctions fall three to six sessions before the month ends, so the five sessions after them are the turn of the month.",
        benchmark="SPY in the five (three) sessions that end at the close of the auction day: same fund, same length, same drift. For the long-short variation the same fund on the other sessions of the quarter at the rule's net exposure",
        metric="bp of capital per day, SPY total return over bills, 0.5 bp a side, idle days 0; reported per auction too",
        falsifier="Net or paired excess with one-sided p of 0.05 or more on 2009-2021, or the excess disappears once each session's place in the month is held fixed",
        asset="SPY daily closes with dividends", data="us_daily through K.load_daily; Treasury Fiscal Data auction dates; H.15 three-month bill", expected="their working paper reports 49 bp between the five sessions after and before; on 156 auctions the standard error of that difference is about 27 bp, so even a true 49 bp would be missed four times in ten",
        source="Lou, Yan, Zhang, working paper version of Anticipated and Repeated Shocks in Liquid Markets (their sample ends in 2008)")
    print(a["seq"], a["hashes"]); print(b["seq"], b["hashes"])

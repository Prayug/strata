import sys; sys.path.insert(0, "@V15_WORK@/work/bond-flow")
import v15kit as K
S = lambda inst="UST10", enter=3, months="all": {"rule": "month_end_long", "instrument": inst, "enter": enter, "exit": 0, "months": months}
FAM = "bf_month_end_duration"; PRIMARY = S()
VAR = [S("USTL"), S(enter=5), S(enter=2), S(enter=1), S(months="refunding"), S("UST5"), S("IEF"), S("TLT")]
if __name__ == "__main__":
    r = K.prereg("bond-flow", FAM, primary=PRIMARY, variations=VAR, block=6, min_trades=100,
        mechanism="Bond indexes are re-struck at the close of the last business day of the month: new, longer issues enter and those that fell under a year leave, so the index lengthens. Index funds, insurers and liability-matched accounts are measured against that mark and must own the longer basket by then whatever the price. Dealers sell it to them and raise the price for it over the last days. The calendar is known years ahead. Rule: long the ten-year from the close of the third session before the last to the close of the last session of every month, nothing else. The bill rate is deducted. UST20 with UST30 where the 20-year yield is missing (1987 to 1993-09) stands for TLT. refunding = February, May, August, November, when the new ten- and thirty-year issues of the 15th enter the index and the extension is largest.",
        benchmark="The same bond on all OTHER sessions of the same month with the same number of position-days (three), spread evenly, without cost: every other three-day window of the month, same duration, same carry",
        metric="bp of capital per day, one portfolio, 1.5 bp a side on the bond fund, idle days 0; reported per monthly trade too",
        falsifier="Net or matched excess with one-sided p of 0.05 or more; or no excess in the years outside the published sample (1981-09 to 1989, 2019 to 2021); or no larger for the 20-year than for the five-year; or fully explained by the stock market's return on the same days; or absent in traded IEF and TLT closes",
        asset="US Treasuries 5, 10, 20/30 years (par bonds rebuilt from Federal Reserve H.15 yields); IEF and TLT closes from 2002 if they arrive", data="ext/part1 fed_h15_treasury_cmt through K.load_bonds; ext/part2 ETF daily if present", expected="+10 to +25 bp a month on the ten-year before cost; with about 484 months a mean of roughly 9 bp would be detectable with 80% power",
        source="Hartley and Schwarz 2019, Predictable End-of-Month Treasury Returns, sample 1990-2018: that part of development is a replication. Proposed independently by three colleagues of this run.")
    print(r["seq"], r["family"], r["hashes"])

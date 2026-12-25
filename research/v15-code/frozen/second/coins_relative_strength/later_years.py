# made-up changes to the development table: do the paths that later years may need work? proves arithmetic only
import importlib.util, numpy as np
B="@V15_WORK@/"; W=B+"work/repl-Q/"
sp=importlib.util.spec_from_file_location("r",W+"repl_coins_relative_strength.py"); R=importlib.util.module_from_spec(sp); sp.loader.exec_module(R)
base=R.load; a=R.run(B+"dev"); days,names,P,C,rate,info=base(B+"dev",("dev",))
def with_end(coin,last):
    def g(*z):
        d,n,p,c,r,i=base(*z); p=p.copy(); c=c.copy(); k=int((np.datetime64(last)-d[0]).astype(int))+1; p[k:,n.index(coin)]=np.nan; c[k:,n.index(coin)]=np.nan; return d,n,p,c,r,i
    return g
# a coin held in the week of the trade 2021-08-03: find one
l=[q for q in a["lists"] if q["decision"]=="2021-08-02"][0]; c=[x for x,s in zip(l["listed"],l["sign"]) if s>0][0]; print("coin held",c)
for last,why in (("2021-08-05","ends in mid-week, held"),("2021-08-01","ends on Sunday s, before the trade"),("2021-08-02","last price is that of the trade")):
    R.load=with_end(c,last); b=R.run(B+"dev"); k=np.flatnonzero(np.abs(b["net"]-a["net"])>1e-9)
    print(why,"| missing",b["missing"],"| carried",[(t["row"],t["asset"],round(t["from"],4),t["to"]) for t in b["trades"] if t["carried"]],"| finite",np.isfinite(b["net"]).all(),"| first day changed",str(b["dates"][k[0]]),"| amount",round(b["amount"],4))
R.load=base
b=R.run(B+"dev",judge=("2019-01-01","2021-12-31")); print("judged 2019-2021: amount",b["amount"],"net same",np.array_equal(b["net"],a["net"]),"bench mean",b["bench"].mean())
yes="usdt_sol usdc_sol usdc_base pyusd_eth fdusd_eth usde_eth susde_eth usds_eth eurc_eth tbtc_eth cbbtc_eth steth_lido_eth steth_lido wsteth_eth reth_eth cbeth_eth weeth_eth ezeth_eth wbeth msol jitosol bnsol ust ustc rlusd_xrp gho_eth buidl_eth xaut_eth usd1_eth usdd_trx ageur_eth lbtc wbtc_eth frax_eth".split()
no="sol ton_eth trx trx_eth luna lunc ldo apt arb op pepe_eth wld inj near atom fil hbar kas tao imx sei sui stx grt rune theta ape btt ethw ethfi etc btg bch bsv neo gas dot pol_eth matic_eth uni link okb mnt_eth ena usual wif bonk jup eul dydx mkr sky wtc eth_cl".split()
print("pegs missed",[x for x in yes if not R.is_peg(x)],"| real coins taken for pegs",[x for x in no if R.is_peg(x)])
print("coin names",{x:R.coin_of(x) for x in ("usdt_sol","trx_eth","steth_lido","avaxp","leo_eos","pol_eth","eth_cl")})

from datetime import date, datetime, timezone
def tr(day, pnl, mae=None, mfe=None, h0=14, h1=15):
    d = date.fromisoformat(day)
    t = {"entry_time": datetime(d.year, d.month, d.day, h0, tzinfo=timezone.utc).isoformat(), "exit_time": datetime(d.year, d.month, d.day, h1, tzinfo=timezone.utc).isoformat(),
         "trade_date": day, "pnl": pnl, "costs": 0, "contracts": 1}
    if mae is not None: t["mae"], t["mfe"] = mae, mfe
    return t

"""Runtime settings, read from environment variables (see .env.example)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

# 7.4.0: V15, after stored answers were replayed against the raw prices (plan/affected.py names what each changes). A strike is refused for a
#        hole in the stored strikes only where one can be: the provider's list of contracts, on which two neighbouring strikes stood side by side,
#        shows that nothing is listed between them. Before, a half dollar anywhere in the expiration made the rule ask for strikes that did
#        not exist, and 570 of its 573 refusals at the money were wrong, mostly on Fridays; so was the example the rule was made for (7.2.2:
#        SPY 2025-03-31, where 547 and 550 were the strikes there were). The other way round, an entry is left out where the list names a
#        nearer strike that is not stored, or the strikes beside it lie closer together than the rest. The engine and its check now ask one
#        implementation (core/ladder.py): their two copies had judged one ladder differently, and an answer was withheld for it. A position
#        closed for more than it can ever be worth (its legs' last trades, not made at one moment) brings in no more than that; before, the
#        rest was a gain. A report says how many fills had less than a cent of slippage and what the trades make with a cent on each;
#        costs.slippage_at_least makes that the rule.
# 7.3.0: V14. Every correction of V14 that can change a stored figure carries this number, whatever part it is in (options, futures,
#        studies, account rules); plan/affected.py names each one and tells the stored results it applies to. Statistics (review2 E2-7):
#        the 95% range of a study whose outcome spans several sessions is 3 to 6% wider, because sessions on either side of a block's
#        edge share outcomes and that part of the spread was in no block. Point in time: an entry is decided only from what was known
#        at its moment (before, a strike whose prices were asked for because of a later signal of the same session could decide an
#        earlier entry).
# 7.2.4: the second adversarial review of V13 (review2/engine2, fixes/w7-eng.md; plan/affected.py names what each changes). Sizing by
#        the loss at the stop counts the money a unit loses when its stop fires: the stop's level at recorded prices plus the slippage
#        of the entry fills and of the closing fills at the stop's prices (before, value% of the premium after slippage: for a credit
#        position the higher the slippage the more units, $600 of budget lost $1,200 at $0.01 a share); every dollar figure of such a
#        backtest with slippage changes. A late price exit keeps the first minute each rule was met, so the record of a stop names
#        the minute the STOP was met (before, the minute any target or stop was), and names every leg it waited for. A target or
#        stop met on the legs' last known prices that is never carried out (another rule or settlement ends the trade first) is
#        recorded (price_exit_unfilled) and counted in late_price_exits.
# 7.2.3: targets and stops on recorded prices (users r1 A1, fixes/w5-ENG-exits.md). Every price-based exit of a position (profit
#        target, stop, trailing stop, exit stage, leg rule, a custom exit on the position's profit, the side a multiple presumes) compares
#        the position's value at the recorded prices a fill starts from with its entry at the recorded prices its entry fills started
#        from, before slippage and commissions; until 7.2.2 both were after slippage, so stops fired early and targets late (one cent a
#        leg: a put spread sold at 0.09 / 0.01 whose short leg went to 0.11 was stopped as down 100%; it was down 25%). The same plan at
#        other costs now has the same exits. Account limits (daily loss limit, buying power, sizing) still use money after costs. A price
#        exit that waited for a leg with no recent trade (A2) is no longer reported as made on time: the record names the minute its
#        condition was first met on the legs' last known prices of that session, the minute it was carried out, and the leg it waited
#        for (exit kind "delayed"); its fills are unchanged. The trade record gains trigger_basis, entry_rec_cash, trigger_premium,
#        fill_slippage, fill_shares and price_exit.
# 7.2.2: the third fix wave's engine review (docs/V13_AUDIT.md and plan/affected.py name each correction). A strike in a hole
#        of the stored strike ladder (the money, a percent target or a fixed strike with no stored strike within half the
#        ladder's median spacing, or a count of strikes across a wider gap) gives no trade, with words saying a nearer strike may
#        exist that is not stored; before, the nearest stored strike was traded however far away (SPY 2025-03-31 09:35, asked
#        549, traded 550). The audit treats a waiting exit that reaches the close of a leg's last session as its settlement
#        (before, it withheld such a correct run). A dollar trailing stop after an exit stage is armed by the profit of one
#        unit still open, not by the stage's realised cash. A roll reopens after every strategy's exits of that minute (before,
#        the order of the strategies decided whether the re-entry had the buying power).
# 7.2.1: the second wave of V13 and the statistics review (docs/V13_AUDIT.md and plan/affected.py name each correction). The
#        engine: a position settled at expiration settles against the official close, snapped to the cent when the stored
#        value is within float noise of one (closes are stored as float32; a half-cent or fractional close stays as recorded); a recorded price's
#        age counts from the start of its bar; a VIX value is used only when it is dated on or after the previous session (before,
#        a record of any age); the benchmark's return starts from the close before the first session. Studies: a run of three or
#        more minutes with no bar inside a whole session makes an outcome that needs those minutes unknown (before, "did not
#        happen" or the last price before the hole); three or more frequency groups get one chi-square test. Statistics: an
#        outcome read over several sessions (rolling, a period's close, a streak, an open to a later close) gets ranges from
#        blocks three times its window and no z-test; a session chosen through one part of an `any` while another part is unknown
#        is not evaluable; an expected count under 10 gets the exact test; overlapping backtests are compared on session sums;
#        a backtest's standard error of the average trade is the one its t-statistic uses; the optimizer scores a run with fewer
#        trades than its minimum as unusable.
# 7.2.0: the corrections of the V13 audit (docs/V13_AUDIT.md names each one and the stored results it can change).
#        A backtest: at one minute every group's exits come before any group's entries (before, the order of the groups
#        decided whether an entry was taken); a percent-out-of-the-money or fixed strike is the listed strike nearest it
#        or no trade; the maximum drawdown counts the fall from the starting capital; the chance figures of trades that
#        overlap are worked out on per-session sums; a dollar target or stop after a staged exit is measured on the units
#        still open; an option bar stamped outside the session is not used; an end-of-day or modeled backtest is audited
#        by its own kind of price (before, always withheld).
#        A study: a session on which a condition could not be checked is in neither the count nor the baseline; an
#        outcome that spans several sessions gets ranges from resampled blocks and no z-test; small expected counts
#        get the exact test. Records stored by 7.1.0 or earlier keep their figures and say so when read; asking again
#        stores a new record beside the old one.
# 7.1.0: how a backtest executes and what its records say (V12): every trade records its exit kind (on_time, older_trade,
#        delayed, settlement, unavailable), the instant its exit was decided and the age of each leg's recorded prices; a research
#        plan's position left without an exit price when the stored data ends is reported apart and in no figure; "at the money"
#        is counted over the listed strikes; a leg is valued at the official close at or after its last close; a position open
#        on a session stored in part is priced from what is stored; the older path settles at intrinsic value by default.
# 7.0.3: a clock exit set for the session's closing minute is carried out at the close; before, the position was not sold
#        and an expiring option was exercised or expired (V11, after its evaluation). Results stored under 7.0.2 are
#        calculated again when asked for.
# 7.0.2: a study horizon that ends at a session close ends at the official close (V9)
ENGINE_VERSION = "7.4.0"


REPO_ROOT = Path(__file__).resolve().parents[2]  # the code that runs
# V14: an application can carry its own copy of the code and the pages (macos/build.sh --candidate). The Python environment, the .env
# file and the data folder stay those of the installed copy, which it names here; everywhere else the two are one folder.
HOME_ROOT = Path(os.environ["STRATA_HOME"]).expanduser().resolve() if os.environ.get("STRATA_HOME") else REPO_ROOT
CARRIED = HOME_ROOT != REPO_ROOT


def _load_dotenv() -> None:
    """Minimal .env loader so the app works without python-dotenv. STRATA_NO_DOTENV=1 skips it: the processes that serve
    research tools to a language model must not load provider keys at all. The file of the folder a command is typed in comes
    first, and Strata's own is always read: it holds the offline switch and the data folder (V14)."""
    if os.environ.get("STRATA_NO_DOTENV") == "1":
        return
    for candidate in (Path.cwd() / ".env", HOME_ROOT / ".env"):
        if candidate.is_file():
            for line in candidate.read_text().splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv()
from strata.core import instance as _instance, offline as _offline  # noqa: E402

_offline.net()  # V14: after .env, which may hold the switch: from here on an offline process cannot reach another computer
_instance.inherit()  # V14: nor does a process started by a server make the server's data folder again while it is away


def _data_dir() -> Path:
    """STRATA_DATA_DIR; relative paths are resolved against the repository root so the
    API, CLI and workers agree regardless of the current working directory."""
    raw = os.environ.get("STRATA_DATA_DIR") or "data"
    p = Path(raw).expanduser()
    return (p if p.is_absolute() else HOME_ROOT / p).resolve()


@dataclass(frozen=True)
class Settings:
    data_dir: Path = field(default_factory=_data_dir)
    max_workers: int = int(os.environ.get("STRATA_MAX_WORKERS") or max(1, min((os.cpu_count() or 2) - 2, 8)))
    risk_free_rate: float = float(os.environ.get("STRATA_RISK_FREE_RATE", "0.04"))
    # Strata's own development page (port 5199) only. http://localhost:5173 was listed too: it is the default port of every Vite
    # project, so another project's page could read and change everything here (V13, api-db-security-8 / ai-bridge-4).
    cors_origins: tuple[str, ...] = tuple(o for o in os.environ.get("STRATA_CORS_ORIGINS", "http://localhost:5199,http://127.0.0.1:5199").split(",") if o)
    thetadata_url: str = os.environ.get("THETADATA_BASE_URL", "http://127.0.0.1:25510")
    polygon_api_key: str = os.environ.get("POLYGON_API_KEY", "")
    polygon_base_url: str = os.environ.get("POLYGON_BASE_URL", "https://api.polygon.io")
    databento_api_key: str = os.environ.get("DATABENTO_API_KEY", "")
    orats_api_key: str = os.environ.get("ORATS_API_KEY", "")
    orats_base_url: str = os.environ.get("ORATS_BASE_URL", "https://api.orats.io/datav2")

    @property
    def market_dir(self) -> Path:
        return self.data_dir / "market"

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache"

    @property
    def results_dir(self) -> Path:
        return self.data_dir / "results"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "app.db"


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def override_settings(**kw) -> Settings:
    """Used by tests and the CLI to point the app at another data directory."""
    global _settings
    base = get_settings()
    vals = {f: getattr(base, f) for f in base.__dataclass_fields__}
    vals.update(kw)
    if "data_dir" in kw:
        vals["data_dir"] = Path(kw["data_dir"]).expanduser().resolve()
    _settings = Settings(**vals)
    return _settings

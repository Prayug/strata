"""Runtime settings, read from environment variables (see .env.example)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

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
ENGINE_VERSION = "7.2.0"


def _load_dotenv() -> None:
    """Minimal .env loader so the app works without python-dotenv. STRATA_NO_DOTENV=1 skips it: the processes that serve
    research tools to a language model must not load provider keys at all."""
    if os.environ.get("STRATA_NO_DOTENV") == "1":
        return
    for candidate in (Path.cwd() / ".env", Path(__file__).resolve().parents[2] / ".env"):
        if candidate.is_file():
            for line in candidate.read_text().splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
            break


_load_dotenv()


REPO_ROOT = Path(__file__).resolve().parents[2]


def _data_dir() -> Path:
    """STRATA_DATA_DIR; relative paths are resolved against the repository root so the
    API, CLI and workers agree regardless of the current working directory."""
    raw = os.environ.get("STRATA_DATA_DIR") or "data"
    p = Path(raw).expanduser()
    return (p if p.is_absolute() else REPO_ROOT / p).resolve()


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

"""Explicit chronological boundaries for the proposal's BTC-USD history."""

import tomllib
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

HOUR = 3600
SPLITS = ("train", "validation", "test")
SOURCE = "coinbase_advanced_trade_public"
ENDPOINT = "https://api.coinbase.com/api/v3/brokerage/market/products/BTC-USD/candles"
DOCUMENTATION = (
    "https://docs.cdp.coinbase.com/api-reference/advanced-trade-api/"
    "rest-api/public/get-public-product-candles"
)


class DataError(ValueError):
    """Invalid plan, market data, or dataset integrity."""


def utc_text(timestamp: int) -> str:
    return datetime.fromtimestamp(timestamp, UTC).isoformat().replace("+00:00", "Z")


def parse_utc(value: str) -> int:
    if not isinstance(value, str) or not value.endswith("Z"):
        raise DataError("Dates must be UTC strings ending in Z.")
    try:
        date = datetime.fromisoformat(value)
    except ValueError as error:
        raise DataError(f"Invalid UTC date: {value}") from error
    if date.utcoffset().total_seconds() != 0 or date.microsecond:
        raise DataError("Dates must use UTC and whole seconds.")
    timestamp = int(date.timestamp())
    if timestamp < 0 or timestamp % HOUR:
        raise DataError("Period boundaries must be aligned to whole UTC hours.")
    return timestamp


@dataclass(frozen=True)
class Period:
    name: str
    start: int
    end: int


@dataclass(frozen=True)
class DataPlan:
    periods: tuple[Period, ...]
    source_text: str
    gap_policy: str = "error"

    @property
    def start(self) -> int:
        return self.periods[0].start

    @property
    def end(self) -> int:
        return self.periods[-1].end

    @classmethod
    def from_text(cls, text: str) -> "DataPlan":
        try:
            config = tomllib.loads(text)
        except tomllib.TOMLDecodeError as error:
            raise DataError(f"Invalid data configuration: {error}") from error
        required = {"source", "product", "granularity", *SPLITS}
        if not required <= config.keys() or config.keys() - required - {"gap_policy"}:
            raise DataError(
                "Configuration must contain source, product, granularity and three splits."
            )
        if (config["source"], config["product"], config["granularity"]) != (
            SOURCE,
            "BTC-USD",
            "ONE_HOUR",
        ):
            raise DataError("This pipeline supports Coinbase Advanced Trade BTC-USD hourly data.")
        gap_policy = config.get("gap_policy", "error")
        if gap_policy not in ("error", "segment"):
            raise DataError("gap_policy must be error or segment.")
        periods = []
        for name in SPLITS:
            item = config[name]
            if not isinstance(item, dict) or set(item) != {"start", "end"}:
                raise DataError(f"{name} must have exactly start and end.")
            period = Period(name, parse_utc(item["start"]), parse_utc(item["end"]))
            if period.start >= period.end:
                raise DataError(f"{name} must have a positive duration.")
            if periods and periods[-1].end != period.start:
                raise DataError("Splits must be chronological, adjacent, and non-overlapping.")
            periods.append(period)
        return cls(tuple(periods), text, gap_policy)

    @classmethod
    def read(cls, path: Path) -> "DataPlan":
        return cls.from_text(path.read_text(encoding="utf-8"))

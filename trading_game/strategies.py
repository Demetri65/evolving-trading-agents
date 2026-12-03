"""Deterministic seed policies. Outputs are desired exposure, never executed orders."""

import json
import tomllib
from dataclasses import asdict, dataclass
from decimal import Decimal, localcontext
from pathlib import Path
from typing import ClassVar

from trading_game.data_plan import HOUR, DataError
from trading_game.market_data import Candle, digest

ZERO = Decimal(0)
ONE = Decimal(1)
IMPLEMENTATION_VERSION = "baseline-v1"
COST_FILTER_VERSION = "baseline-cost-filter-v2"


def validate_filter(value: int) -> None:
    if type(value) is not int or not 0 <= value <= 1000:
        raise DataError("filter_bps must be a whole number between 0 and 1000.")


def hours(value: int, name: str, minimum: int = 1) -> None:
    if type(value) is not int or not minimum <= value <= 8760:
        raise DataError(f"{name} must be an integer between {minimum} and 8760 hours.")


def decimal_value(value: Decimal, name: str) -> None:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise DataError(f"{name} must be a finite Decimal.")


@dataclass(frozen=True)
class Decision:
    target_fraction: Decimal | None
    reason: str

    @property
    def ready(self) -> bool:
        return self.target_fraction is not None


class Policy:
    family: ClassVar[str]

    @property
    def required_history(self) -> int:
        raise NotImplementedError

    def specification(self) -> dict:
        parameters = {
            key: format(value, "f") if isinstance(value, Decimal) else value
            for key, value in asdict(self).items()
            if key != "filter_bps" or value != 0
        }
        return {
            "implementation": (
                COST_FILTER_VERSION if getattr(self, "filter_bps", 0) else IMPLEMENTATION_VERSION
            ),
            "family": self.family,
            "parameters": parameters,
        }

    @property
    def policy_id(self) -> str:
        fingerprint = digest(json.dumps(self.specification(), sort_keys=True).encode())
        return f"{self.family}-{fingerprint[:12]}"

    def decide(
        self,
        history: list[Candle],
        decision_time: int,
        previous_target: Decimal = ZERO,
    ) -> Decision:
        """Use one continuous sequence of observable completed bars.

        previous_target is prior policy intent, not an account balance or a fill.
        The live adapter must additionally enforce actual receipt/availability times.
        """
        decimal_value(previous_target, "previous_target")
        if not ZERO <= previous_target <= ONE:
            raise DataError("Previous target must be between zero and one; spot only.")
        if type(decision_time) is not int or decision_time < 0:
            raise DataError("Decision time must be a nonnegative integer Unix timestamp.")
        for index, candle in enumerate(history):
            if candle.timestamp % HOUR or candle.available_at > decision_time:
                raise DataError("Policies may only see aligned, completed hourly candles.")
            if index and candle.timestamp - history[index - 1].timestamp != HOUR:
                raise DataError(
                    "Policy history must be chronological and continuous; reset at gaps."
                )
            for name in ("open", "high", "low", "close", "volume"):
                value = getattr(candle, name)
                decimal_value(value, name)
                if value < 0 or (name != "volume" and value == 0):
                    raise DataError("Invalid candle price or volume.")
            if not (
                candle.low <= candle.open <= candle.high
                and candle.low <= candle.close <= candle.high
            ):
                raise DataError("Inconsistent candle prices.")
        if history and decision_time - history[-1].available_at >= HOUR:
            return Decision(None, "stale_history")
        if len(history) < self.required_history:
            return Decision(None, "warmup")
        with localcontext() as context:
            context.prec = 28
            return self._signal(history[-self.required_history :], previous_target)

    def _signal(self, history: list[Candle], previous_target: Decimal) -> Decision:
        raise NotImplementedError


@dataclass(frozen=True)
class TrendFollowing(Policy):
    fast_hours: int
    slow_hours: int
    filter_bps: int = 0
    family: ClassVar[str] = "trend_following"

    def __post_init__(self) -> None:
        validate_filter(self.filter_bps)
        hours(self.fast_hours, "fast_hours")
        hours(self.slow_hours, "slow_hours", 2)
        if self.fast_hours >= self.slow_hours:
            raise DataError("Trend fast_hours must be smaller than slow_hours.")

    @property
    def required_history(self) -> int:
        return self.slow_hours

    def _signal(self, history: list[Candle], previous_target: Decimal) -> Decision:
        fast = sum(c.close for c in history[-self.fast_hours :]) / self.fast_hours
        slow = sum(c.close for c in history) / self.slow_hours
        band = Decimal(self.filter_bps) / 10000
        if fast > slow * (ONE + band):
            return Decision(ONE, "fast_average_above_slow")
        if fast <= slow * (ONE - band):
            return Decision(ZERO, "fast_average_not_above_slow")
        return Decision(previous_target, "inside_cost_band_keep_request")


@dataclass(frozen=True)
class MeanReversion(Policy):
    lookback_hours: int
    entry_z: Decimal
    exit_z: Decimal
    filter_bps: int = 0
    family: ClassVar[str] = "mean_reversion"

    def __post_init__(self) -> None:
        validate_filter(self.filter_bps)
        hours(self.lookback_hours, "lookback_hours", 2)
        decimal_value(self.entry_z, "entry_z")
        decimal_value(self.exit_z, "exit_z")
        if not ZERO < self.entry_z <= Decimal(10) or not ZERO <= self.exit_z < self.entry_z:
            raise DataError("Mean reversion requires 0 <= exit_z < entry_z <= 10.")

    @property
    def required_history(self) -> int:
        return self.lookback_hours + 1

    def _signal(self, history: list[Candle], previous_target: Decimal) -> Decision:
        reference = [c.close for c in history[:-1]]
        mean = sum(reference) / self.lookback_hours
        variance = sum((close - mean) ** 2 for close in reference) / self.lookback_hours
        if variance == 0:
            return Decision(previous_target, "zero_reference_variance")
        z = (history[-1].close - mean) / variance.sqrt()
        if z <= -self.entry_z:
            # The distance back to the mean is a hurdle, not a return forecast.
            if mean / history[-1].close - ONE < Decimal(self.filter_bps) / 10000:
                return Decision(previous_target, "recovery_smaller_than_cost_hurdle")
            return Decision(ONE, "price_below_lower_band")
        if z >= self.exit_z:
            return Decision(ZERO, "price_recovered_to_exit_band")
        return Decision(previous_target, "inside_bands_keep_request")


@dataclass(frozen=True)
class Breakout(Policy):
    entry_hours: int
    exit_hours: int
    filter_bps: int = 0
    family: ClassVar[str] = "breakout"

    def __post_init__(self) -> None:
        validate_filter(self.filter_bps)
        hours(self.entry_hours, "entry_hours", 2)
        hours(self.exit_hours, "exit_hours")
        if self.exit_hours > self.entry_hours:
            raise DataError("Breakout exit_hours must not exceed entry_hours.")

    @property
    def required_history(self) -> int:
        return self.entry_hours + 1

    def _signal(self, history: list[Candle], previous_target: Decimal) -> Decision:
        reference = history[:-1]
        upper = max(c.high for c in reference)
        lower = min(c.low for c in reference[-self.exit_hours :])
        band = Decimal(self.filter_bps) / 10000
        if history[-1].close > upper * (ONE + band):
            return Decision(ONE, "close_above_previous_range")
        if history[-1].close < lower * (ONE - band):
            return Decision(ZERO, "close_below_exit_range")
        return Decision(previous_target, "inside_range_keep_request")


def load_policies(path: Path) -> tuple[Policy, ...]:
    """Require explicit settings for exactly the three submitted policy families."""
    try:
        config = tomllib.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)
        if set(config) != {"schema_version", "trend_following", "mean_reversion", "breakout"}:
            raise DataError("Policy config must specify schema_version and all three families.")
        if type(config["schema_version"]) is not int or config["schema_version"] != 1:
            raise DataError("Unsupported policy configuration schema.")
        return (
            TrendFollowing(**config["trend_following"]),
            MeanReversion(**config["mean_reversion"]),
            Breakout(**config["breakout"]),
        )
    except (tomllib.TOMLDecodeError, TypeError) as error:
        raise DataError(f"Invalid policy configuration: {error}") from error

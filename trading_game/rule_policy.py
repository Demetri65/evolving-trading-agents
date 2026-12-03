"""A bounded, declarative language for model-authored spot trading rules.

Rules are data, never Python, shell commands, imports, or model-generated orders.
Each side is an OR of AND groups. Exit wins; otherwise preserve prior intent.
"""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import ClassVar

from trading_game.data_plan import DataError
from trading_game.strategies import Decision, Policy

D = Decimal
FEATURES = ("return", "sma_ratio", "zscore", "range_position", "volatility", "volume_ratio")


@dataclass(frozen=True, order=True)
class Predicate:
    feature: str
    window: int
    slow_window: int
    operator: str
    threshold: Decimal

    def __post_init__(self):
        if self.feature not in FEATURES or self.operator not in ("gt", "lt"):
            raise DataError("Unknown rule feature or comparison.")
        for value in (self.window, self.slow_window):
            if type(value) is not int or not 2 <= value <= 336:
                raise DataError("Rule windows must be integers from 2 to 336 hours.")
        if self.feature == "sma_ratio":
            if self.window >= self.slow_window:
                raise DataError("sma_ratio requires window < slow_window.")
        elif self.slow_window != self.window:
            raise DataError("Unused slow_window must equal window.")
        if (
            not isinstance(self.threshold, D)
            or not self.threshold.is_finite()
            or not -10 <= self.threshold <= 10
            or not -8 <= self.threshold.as_tuple().exponent <= 2
            or len(self.threshold.as_tuple().digits) > 12
        ):
            raise DataError(
                "Rule thresholds must be finite in [-10, 10], at most 8 decimal places."
            )

    def spec(self):
        return {
            "feature": self.feature,
            "window": self.window,
            "slow_window": self.slow_window,
            "operator": self.operator,
            "threshold": format((self.threshold or D(0)).normalize(), "f"),
        }

    def value(self, bars):
        n, close = self.window, bars[-1].close
        previous = bars[-n - 1 : -1]
        if self.feature == "return":
            return close / bars[-n - 1].close - 1
        if self.feature == "sma_ratio":
            fast = sum(c.close for c in bars[-n:]) / n
            slow = sum(c.close for c in bars[-self.slow_window :]) / self.slow_window
            return fast / slow - 1
        if self.feature == "zscore":
            mean = sum(c.close for c in previous) / n
            variance = sum((c.close - mean) ** 2 for c in previous) / n
            return (close - mean) / variance.sqrt() if variance else D(0)
        if self.feature == "range_position":
            low, high = min(c.low for c in previous), max(c.high for c in previous)
            return (close - low) / (high - low) if high != low else D("0.5")
        if self.feature == "volume_ratio":
            mean = sum(c.volume for c in previous) / n
            return bars[-1].volume / mean if mean else D(0)
        prices = bars[-n - 1 :]
        returns = [b.close / a.close - 1 for a, b in zip(prices, prices[1:], strict=False)]
        mean = sum(returns) / n
        return (sum((r - mean) ** 2 for r in returns) / n).sqrt()

    def matches(self, bars):
        value = self.value(bars)
        return value > self.threshold if self.operator == "gt" else value < self.threshold


def read_groups(value):
    if not isinstance(value, list) or not 1 <= len(value) <= 3:
        raise DataError("Each rule side needs one to three OR groups.")
    groups = []
    for group in value:
        if not isinstance(group, dict) or set(group) != {"all"}:
            raise DataError("Each rule group must contain only 'all'.")
        rows = group["all"]
        if not isinstance(rows, list) or not 1 <= len(rows) <= 3:
            raise DataError("Each rule group needs one to three predicates.")
        predicates = []
        for row in rows:
            if not isinstance(row, dict) or set(row) != {
                "feature",
                "window",
                "slow_window",
                "operator",
                "threshold",
            }:
                raise DataError("Invalid predicate fields.")
            if not isinstance(row["threshold"], str) or len(row["threshold"]) > 24:
                raise DataError("Thresholds must be short decimal strings.")
            try:
                predicates.append(Predicate(**{**row, "threshold": D(row["threshold"])}))
            except (TypeError, InvalidOperation) as error:
                raise DataError("Invalid rule predicate.") from error
        # Commutative reordering and duplicate predicates do not create a new identity.
        groups.append(tuple(sorted(set(predicates))))
    return tuple(sorted(set(groups)))


@dataclass(frozen=True)
class RulePolicy(Policy):
    entry: tuple[tuple[Predicate, ...], ...]
    exit: tuple[tuple[Predicate, ...], ...]
    family: ClassVar[str] = "generated_rule"

    def __post_init__(self):
        for groups in (self.entry, self.exit):
            if not isinstance(groups, tuple) or not 1 <= len(groups) <= 3:
                raise DataError("Invalid rule groups.")
            for group in groups:
                if not isinstance(group, tuple) or not 1 <= len(group) <= 3:
                    raise DataError("Invalid rule group.")
                if any(not isinstance(p, Predicate) for p in group):
                    raise DataError("Invalid rule predicates.")

    @classmethod
    def restore(cls, parameters):
        if not isinstance(parameters, dict) or set(parameters) != {"entry", "exit"}:
            raise DataError("Generated policies require entry and exit rules only.")
        return cls(read_groups(parameters["entry"]), read_groups(parameters["exit"]))

    @property
    def required_history(self):
        return max(
            p.slow_window + 1
            for groups in (self.entry, self.exit)
            for group in groups
            for p in group
        )

    def specification(self):
        return {
            "implementation": "rule-language-v1",
            "family": self.family,
            "parameters": {
                side: [{"all": [p.spec() for p in group]} for group in getattr(self, side)]
                for side in ("entry", "exit")
            },
        }

    def _signal(self, history, previous_target):
        def matches(groups):
            return any(all(p.matches(history) for p in group) for group in groups)

        if matches(self.exit):
            return Decision(D(0), "generated_exit")
        if matches(self.entry):
            return Decision(D(1), "generated_entry")
        return Decision(previous_target, "generated_hold")


def proposal_schema():
    def obj(properties):
        return {
            "type": "object",
            "properties": properties,
            "required": list(properties),
            "additionalProperties": False,
        }

    predicate = obj(
        {
            "feature": {"type": "string", "enum": list(FEATURES)},
            "window": {"type": "integer"},
            "slow_window": {"type": "integer"},
            "operator": {"type": "string", "enum": ["gt", "lt"]},
            "threshold": {"type": "string"},
        }
    )
    groups = {"type": "array", "items": obj({"all": {"type": "array", "items": predicate}})}
    return obj(
        {
            "name": {"type": "string"},
            "rationale": {"type": "string"},
            "entry": groups,
            "exit": groups,
            "request_fraction": {"type": "string", "enum": ["0.5", "0.75", "1"]},
        }
    )

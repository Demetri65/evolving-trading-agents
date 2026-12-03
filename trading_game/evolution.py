"""Past-only empirical fitness, replicator selection and evaluated parameter mutation."""

import json
import random
import tomllib
from dataclasses import asdict, dataclass, replace
from decimal import Decimal
from pathlib import Path

import numpy as np
from scipy.integrate import solve_ivp

from trading_game.accounting import PaperConfig
from trading_game.data_plan import HOUR, DataError
from trading_game.game_analysis import distribution, matrix, replicator_rhs
from trading_game.market_data import digest
from trading_game.research import episode
from trading_game.rule_policy import RulePolicy
from trading_game.strategies import Breakout, MeanReversion, Policy, TrendFollowing

CONDITIONS = ("fixed_agents", "fixed_mixture", "selection_only", "selection_mutation")
# Fixed across all conditions, including members not yet proposed.
COMMON_WARMUP = 337
GRIDS = {
    "trend_following": {"fast_hours": (6, 12, 24, 48, 72), "slow_hours": (72, 168, 336)},
    "mean_reversion": {
        "lookback_hours": (12, 24, 48, 72),
        "entry_z": tuple(Decimal(v) for v in ("1", "1.5", "2", "2.5", "3")),
        "exit_z": tuple(Decimal(v) for v in ("0", "0.5", "1")),
    },
    "breakout": {"entry_hours": (24, 72, 168, 336), "exit_hours": (6, 12, 24, 48, 72)},
}
FRACTIONS = (Decimal("0.5"), Decimal("0.75"), Decimal(1))


@dataclass(frozen=True)
class ExperimentConfig:
    seeds: tuple[int, ...] = (17, 29, 43)
    allocation_rules: tuple[str, ...] = ("proportional", "uniform")
    round_hours: int = 168
    evaluation_block_hours: int = 168
    selection_time: float = 10.0
    max_population: int = 6
    mutation_share: float = 0.05
    minimum_admission_gain: float = 0.0005
    maximum_candidate_drawdown: float = 0.15
    mutation_mode: str = "parameters"
    codex_model: str = "gpt-6-luna"
    codex_reasoning: str = "low"
    codex_max_calls: int = 160
    codex_timeout_seconds: int = 120
    codex_feedback: str = "basic"
    cost_aware_admission: bool = False

    def __post_init__(self):
        if self.codex_feedback not in ("basic", "cost_aware", "behavioral", "regime_examples"):
            raise DataError(
                "codex_feedback must be basic, cost_aware, behavioral or regime_examples."
            )
        if type(self.cost_aware_admission) is not bool:
            raise DataError("cost_aware_admission must be a boolean.")
        if self.mutation_mode not in ("parameters", "codex"):
            raise DataError("mutation_mode must be parameters or codex.")
        if self.codex_model not in ("gpt-6-luna", "gpt-6.1-sol", "gpt-6.2-sol"):
            raise DataError("Choose an explicitly supported Codex model.")
        if self.codex_reasoning not in ("low", "medium"):
            raise DataError("Use low or medium reasoning for bounded generation.")
        for key, lower, upper in (("codex_max_calls", 1, 1000), ("codex_timeout_seconds", 10, 300)):
            value = getattr(self, key)
            if type(value) is not int or not lower <= value <= upper:
                raise DataError(f"{key} must be an integer in [{lower}, {upper}].")
        if (
            not 1 <= len(self.seeds) <= 10
            or len(set(self.seeds)) != len(self.seeds)
            or any(type(s) is not int or s < 0 for s in self.seeds)
        ):
            raise DataError("Use one to ten distinct nonnegative integer random seeds.")
        if (
            not self.allocation_rules
            or len(set(self.allocation_rules)) != len(self.allocation_rules)
            or set(self.allocation_rules) - {"proportional", "uniform"}
        ):
            raise DataError("Select distinct proportional/uniform allocation rules.")
        for key in ("round_hours", "evaluation_block_hours"):
            if type(getattr(self, key)) is not int or not 24 <= getattr(self, key) <= 8760:
                raise DataError(f"{key} must be 24 to 8760 whole hours.")
        if self.round_hours < self.evaluation_block_hours:
            raise DataError("Round spacing must prevent overlap between admission windows.")
        if type(self.max_population) is not int or not 3 <= self.max_population <= 8:
            raise DataError("Population capacity must be 3 to 8 policies.")
        for key, lower, upper in (
            ("selection_time", 0, 100),
            ("mutation_share", 0, 0.25),
            ("minimum_admission_gain", 0, 1),
            ("maximum_candidate_drawdown", 0, 1),
        ):
            value = getattr(self, key)
            if isinstance(value, bool) or not np.isfinite(value) or not lower < value <= upper:
                raise DataError(f"{key} must be finite in ({lower}, {upper}].")

    @property
    def history_hours(self):
        return COMMON_WARMUP + 3 * self.evaluation_block_hours

    @property
    def retained_hours(self):
        extra = 12 * self.evaluation_block_hours if self.codex_feedback == "regime_examples" else 0
        return self.history_hours + extra

    @classmethod
    def read(cls, path: Path):
        try:
            data = tomllib.loads(path.read_text())
            schema = data.pop("schema_version")
            if type(schema) is not int or schema != 1:
                raise DataError("Unsupported experiment schema.")
            for key in ("seeds", "allocation_rules"):
                if key in data:
                    data[key] = tuple(data[key])
            return cls(**data)
        except (KeyError, TypeError, tomllib.TOMLDecodeError) as error:
            raise DataError(f"Invalid experiment configuration: {error}") from error


@dataclass(frozen=True)
class Member:
    policy: Policy
    request_fraction: Decimal = Decimal(1)

    def __post_init__(self):
        if (
            not isinstance(self.request_fraction, Decimal)
            or not self.request_fraction.is_finite()
            or self.request_fraction not in FRACTIONS
        ):
            raise DataError("Mutation exposure fractions must be 0.5, 0.75 or 1.")
        if self.policy.required_history > COMMON_WARMUP:
            raise DataError("Policy exceeds the fixed common warmup budget.")
        if isinstance(self.policy, RulePolicy):
            return
        if self.policy.family not in GRIDS:
            raise DataError("Unknown policy family.")
        for key, allowed in GRIDS[self.policy.family].items():
            if getattr(self.policy, key) not in allowed:
                raise DataError(f"{self.policy.family}.{key} is outside the frozen mutation grid.")

    def spec(self):
        if isinstance(self.policy, RulePolicy):
            return {
                **self.policy.specification(),
                "request_fraction": format(self.request_fraction.normalize(), "f"),
            }
        parameters = {
            key: format(value.normalize(), "f") if isinstance(value, Decimal) else value
            for key, value in asdict(self.policy).items()
            if key != "filter_bps" or value != 0
        }
        return {
            **self.policy.specification(),
            "parameters": parameters,
            "request_fraction": format(self.request_fraction.normalize(), "f"),
        }

    @property
    def id(self):
        return (
            f"{self.policy.family}-{digest(json.dumps(self.spec(), sort_keys=True).encode())[:16]}"
        )

    @classmethod
    def restore(cls, spec):
        if spec["family"] == RulePolicy.family:
            if spec.get("implementation") != "rule-language-v1":
                raise DataError("Unknown generated rule implementation.")
            return cls(RulePolicy.restore(spec["parameters"]), Decimal(spec["request_fraction"]))
        classes = {p.family: p for p in (TrendFollowing, MeanReversion, Breakout)}
        parameters = spec["parameters"].copy()
        for key in ("entry_z", "exit_z"):
            if key in parameters:
                parameters[key] = Decimal(parameters[key])
        return cls(classes[spec["family"]](**parameters), Decimal(spec["request_fraction"]))


def generator(seed, round_index, stream):
    value = digest(f"{seed}:{round_index}:{stream}".encode())
    return random.Random(int(value, 16))


def sample_member(ids, shares, value):
    weights = distribution(shares, len(ids))
    cumulative = 0.0
    for member_id, weight in zip(ids, weights, strict=True):
        cumulative += float(weight)
        if value < cumulative:
            return member_id
    return ids[-1]


def propose_mutation(parent, existing, rng):
    candidates = []
    for key, grid in {**GRIDS[parent.policy.family], "request_fraction": FRACTIONS}.items():
        old = parent.request_fraction if key == "request_fraction" else getattr(parent.policy, key)
        index = grid.index(old)
        for adjacent in (index - 1, index + 1):
            if not 0 <= adjacent < len(grid):
                continue
            try:
                child = (
                    replace(parent, request_fraction=grid[adjacent])
                    if key == "request_fraction"
                    else replace(parent, policy=replace(parent.policy, **{key: grid[adjacent]}))
                )
            except DataError:
                continue
            if child.id not in existing:
                candidates.append(
                    (child, {"parameter": key, "from": str(old), "to": str(grid[adjacent])})
                )
    return rng.choice(candidates) if candidates else None


def select_shares(payoffs, shares, duration):
    """Integrate raw-return replicator payoffs for the same frozen time in both arms."""
    a = matrix(payoffs)
    x = distribution(shares, len(a))
    if not np.isfinite(duration) or not 0 < duration <= 100:
        raise DataError("Selection duration must be finite in (0, 100].")
    result = solve_ivp(
        lambda _, y: replicator_rhs(a, y),
        (0, duration),
        x,
        method="DOP853",
        rtol=1e-9,
        atol=1e-11,
        max_step=0.5,
    )
    if not result.success or np.min(result.y[:, -1]) < -1e-8:
        raise DataError("Selection failed to preserve nonnegative population shares.")
    updated = np.maximum(result.y[:, -1], 0)
    return (updated / updated.sum()).tolist()


def transition_cost_reserve(account):
    """One capped outgoing sale, in the same initial-seat-funding payoff units.

    Fresh evaluation episodes already charge a candidate's incoming trades, but
    do not liquidate the outgoing owner's inventory. This conservative reserve
    prices one such sale; it is not a bound on all later switches or price risk.
    """
    fee, slip = account.fee_bps / 10000, account.slippage_bps / 10000
    return float(
        account.per_agent_exposure_cap_usd
        * (slip + fee * (1 - slip))
        / (account.initial_cash_usd / 2)
    )


def mutation_admission(
    child_payoffs, incumbent_tables, shares, parent_index, drawdowns, config, account=None
):
    tables = np.asarray(incumbent_tables, dtype=float)
    child = np.asarray(child_payoffs, dtype=float)
    if tables.ndim != 3 or tables.shape[0] != 3:
        raise DataError("Admission requires three matched finite past-window games.")
    x = distribution(shares, tables.shape[1])
    if (
        tables.shape != (3, len(x), len(x))
        or child.shape != (3, len(x))
        or not np.isfinite(tables).all()
        or not np.isfinite(child).all()
        or not np.isfinite(drawdowns).all()
    ):
        raise DataError("Admission requires three matched finite past-window games.")
    expected = child @ x
    parent = tables[:, parent_index, :] @ x
    population = np.einsum("i,wij,j->w", x, tables, x)
    development_gain = float(np.mean(expected[:2] - parent[:2]))
    holdout_parent_gain = float(expected[2] - parent[2])
    holdout_population_gain = float(expected[2] - population[2])
    checks = {
        "screening_beats_parent": development_gain > config.minimum_admission_gain,
        "admission_beats_parent": holdout_parent_gain > config.minimum_admission_gain,
        "admission_beats_population": holdout_population_gain > config.minimum_admission_gain,
        "admission_nonnegative_after_costs": bool(expected[2] >= 0),
        "drawdown_within_limit": bool(np.max(drawdowns) <= config.maximum_candidate_drawdown),
    }
    extra = {}
    if config.cost_aware_admission:
        if account is None:
            raise DataError("Cost-aware admission requires the actual paper cost configuration.")
        reserve = transition_cost_reserve(account)
        hurdle = config.minimum_admission_gain + reserve
        checks.update(
            screening_covers_transition=development_gain > hurdle,
            admission_parent_covers_transition=holdout_parent_gain > hurdle,
            admission_population_covers_transition=holdout_population_gain > hurdle,
            screening_consistent=bool(np.all(expected[:2] > parent[:2])),
            admission_covers_cash_and_transition=bool(expected[2] >= reserve),
        )
        extra = {"transition_cost_reserve": reserve, "required_gain_with_transition": hurdle}
    return {
        "accepted": all(checks.values()),
        "checks": checks,
        "opponent_shares": list(shares),
        "child_expected_payoffs": expected.tolist(),
        "parent_expected_payoffs": parent.tolist(),
        "population_expected_payoffs": population.tolist(),
        "screening_gain": development_gain,
        "admission_parent_gain": holdout_parent_gain,
        "admission_population_gain": holdout_population_gain,
        "maximum_pair_account_drawdown": float(np.max(drawdowns)),
        **extra,
        "claim": "Past-only screening, not a statistical or forward-profit guarantee.",
    }


class PastEvaluator:
    """Common windows/costs, fixed funding, actual swapped seats, no scored-future data."""

    def __init__(self, candles, cutoff, config):
        if not candles or any(c.available_at > cutoff for c in candles):
            raise DataError("Fitness evaluation only accepts completed observations available now.")
        self.cutoff, self.config = cutoff, config
        self.windows = []
        end = candles[-1].available_at
        for index in range(3):
            stop = end - (2 - index) * config.evaluation_block_hours * HOUR
            start = stop - (config.evaluation_block_hours + COMMON_WARMUP) * HOUR
            bars = [c for c in candles if start <= c.timestamp < stop]
            if len(bars) != config.evaluation_block_hours + COMMON_WARMUP or any(
                b.timestamp - a.timestamp != HOUR for a, b in zip(bars, bars[1:], strict=False)
            ):
                raise DataError("Insufficient continuous, matched history for past-window fitness.")
            self.windows.append(bars)
        self.episode_windows = list(self.windows)
        self.regime_examples = []
        if config.codex_feedback == "regime_examples":
            block = config.evaluation_block_hours
            boundary = self.windows[0][COMMON_WARMUP].timestamp
            older = {c.timestamp: c for c in candles if c.available_at <= boundary}
            counts = {"up": 0, "down": 0, "sideways": 0}
            for age in range(1, 13):
                stop = boundary - (age - 1) * block * HOUR
                start = stop - (COMMON_WARMUP + block) * HOUR
                timestamps = range(start, stop, HOUR)
                if not all(t in older for t in timestamps):
                    continue
                sample = [older[t] for t in timestamps]
                move = sample[-1].close / sample[COMMON_WARMUP].open - 1
                direction = "sideways"
                if move > Decimal("0.02"):
                    direction = "up"
                elif move < Decimal("-0.02"):
                    direction = "down"
                if counts[direction] < 2:
                    self.regime_examples.append((direction, age, move, len(self.episode_windows)))
                    self.episode_windows.append(sample)
                    counts[direction] += 1
        self.signals, self.results = {}, {}

    def signal(self, member, window):
        key = (member.id, window)
        if key not in self.signals:
            bars, previous, targets = self.episode_windows[window], Decimal(0), []
            for index, candle in enumerate(bars):
                target = None
                if index + 1 >= COMMON_WARMUP:
                    target = member.policy.decide(
                        bars[index + 1 - COMMON_WARMUP : index + 1], candle.available_at, previous
                    ).target_fraction
                    previous = target
                targets.append(target)
            self.signals[key] = targets
        return self.signals[key]

    def pair(self, left, right, window, account):
        # Evaluation accounts always start fresh; execution accounts never reset here.
        key = (left.id, right.id, window, account)
        if key not in self.results:
            signals = {m.id: self.signal(m, window) for m in (left, right)}
            self.results[key] = episode(
                self.episode_windows[window],
                signals,
                ((left.id, left.request_fraction), (right.id, right.request_fraction)),
                account,
            )
        return self.results[key]

    def table(self, members, account: PaperConfig):
        tables, drawdowns = [], []
        for window in range(3):
            results = [[self.pair(a, b, window, account) for b in members] for a in members]
            tables.append(
                [
                    [
                        (float(results[i][j]["payoffs"][0]) + float(results[j][i]["payoffs"][1]))
                        / 2
                        for j in range(len(members))
                    ]
                    for i in range(len(members))
                ]
            )
            drawdowns.append([[float(x["max_drawdown"]) for x in row] for row in results])
        return np.asarray(tables), np.asarray(drawdowns)

    def window_description(self):
        return [
            {
                "context_start": w[0].timestamp,
                "score_start": w[COMMON_WARMUP].timestamp,
                "end_exclusive": w[-1].available_at,
            }
            for w in self.windows
        ]

"""Two-seat paper account with shared cash, capped requests and explicit costs."""

import tomllib
from dataclasses import dataclass
from decimal import ROUND_DOWN, Decimal
from pathlib import Path

from trading_game.data_plan import HOUR, DataError

ZERO = Decimal(0)
ONE = Decimal(1)
BPS = Decimal(10000)
EPSILON = Decimal("1e-18")
SEATS = ("agent_a", "agent_b")


def amount(value: Decimal, name: str, *, positive: bool = False) -> None:
    if not isinstance(value, Decimal) or not value.is_finite() or value < 0:
        raise DataError(f"{name} must be a finite nonnegative Decimal.")
    if positive and value == 0:
        raise DataError(f"{name} must be positive.")


@dataclass(frozen=True)
class PaperConfig:
    initial_cash_usd: Decimal
    shared_exposure_cap_usd: Decimal
    per_agent_exposure_cap_usd: Decimal
    cash_reserve_usd: Decimal
    fee_bps: Decimal
    slippage_bps: Decimal
    btc_step: Decimal
    execution_delay_hours: int
    agent_a: str
    agent_b: str
    allocation_rule: str = "proportional"

    def __post_init__(self) -> None:
        for key in (
            "initial_cash_usd",
            "shared_exposure_cap_usd",
            "per_agent_exposure_cap_usd",
            "btc_step",
        ):
            amount(getattr(self, key), key, positive=True)
        for key in ("cash_reserve_usd", "fee_bps", "slippage_bps"):
            amount(getattr(self, key), key)
        if (
            not self.per_agent_exposure_cap_usd
            <= self.shared_exposure_cap_usd
            <= self.initial_cash_usd
        ):
            raise DataError("Exposure caps must satisfy agent <= shared <= initial paper cash.")
        if self.cash_reserve_usd >= self.initial_cash_usd:
            raise DataError("Cash reserve must be smaller than initial paper cash.")
        if self.fee_bps > 1000 or self.slippage_bps > 500:
            raise DataError("Paper model supports fees <= 1000 bps and slippage <= 500 bps.")
        if self.btc_step > ONE:
            raise DataError("BTC quantity step cannot exceed one BTC.")
        if type(self.execution_delay_hours) is not int or not 1 <= self.execution_delay_hours <= 24:
            raise DataError("Execution delay must be 1 to 24 whole hours after the decision.")
        families = {"trend_following", "mean_reversion", "breakout"}
        if self.agent_a not in families or self.agent_b not in families:
            raise DataError("Each seat must name one of the three seed policy families.")
        if self.allocation_rule not in ("proportional", "uniform"):
            raise DataError("Allocation rule must be proportional or uniform.")

    @classmethod
    def read(cls, path: Path) -> "PaperConfig":
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)
            version = data.pop("schema_version")
            if type(version) is not int or version != 1:
                raise DataError("Unsupported paper configuration schema.")
            for key in cls.__dataclass_fields__:
                if key not in data:
                    continue
                if key not in ("agent_a", "agent_b", "execution_delay_hours", "allocation_rule"):
                    if type(data[key]) is int:
                        data[key] = Decimal(data[key])
            return cls(**data)
        except (tomllib.TOMLDecodeError, KeyError, TypeError) as error:
            raise DataError(f"Invalid paper configuration: {error}") from error


@dataclass(frozen=True)
class Allocation:
    requested_usd: dict[str, Decimal]
    granted_usd: dict[str, Decimal]
    shared_budget_usd: Decimal


def allocate(
    requests: dict[str, Decimal | None],
    equity: Decimal,
    current_exposure: dict[str, Decimal],
    config: PaperConfig,
) -> Allocation:
    """Requests use each seat's fixed dollar cap and the configured rationing rule.

    None preserves current exposure as demand, subject to the same shared limits.
    No score, strategy name, seat order, or future price affects allocation.
    """
    if set(requests) != set(SEATS) or set(current_exposure) != set(SEATS):
        raise DataError("Allocation requires exactly agent_a and agent_b.")
    amount(equity, "equity")
    desired = {}
    for seat in SEATS:
        amount(current_exposure[seat], "current exposure")
        request = requests[seat]
        if request is None:
            desired[seat] = min(current_exposure[seat], config.per_agent_exposure_cap_usd)
        else:
            amount(request, "exposure request")
            if request > ONE:
                raise DataError("Exposure requests must be between zero and one; no borrowing.")
            desired[seat] = request * config.per_agent_exposure_cap_usd
    budget = min(config.shared_exposure_cap_usd, max(ZERO, equity - config.cash_reserve_usd))
    total = sum(desired.values())
    if total <= budget:
        granted = desired.copy()
    elif config.allocation_rule == "proportional":
        scale = budget / total
        granted = {seat: desired[seat] * scale for seat in SEATS}
    else:
        # Uniform rationing: cap each demand at a common water level, redistributing
        # unused shares of smaller requests. This is not a blanket 50/50 split.
        granted, remaining, active = {}, budget, list(SEATS)
        while active:
            level = remaining / len(active)
            small = [seat for seat in active if desired[seat] <= level]
            if not small:
                granted.update(dict.fromkeys(active, level))
                break
            for seat in small:
                granted[seat] = desired[seat]
                remaining -= desired[seat]
                active.remove(seat)
    return Allocation(desired, granted, budget)


@dataclass(frozen=True)
class Fill:
    timestamp: int
    decision_at: int | None
    seat: str
    side: str
    btc: Decimal
    reference_price: Decimal
    fill_price: Decimal
    fee_usd: Decimal
    slippage_usd: Decimal
    cash_change_usd: Decimal


class PaperAccount:
    """A single cash pool with attributed BTC lots and a reconcilable cash-flow ledger."""

    def __init__(self, config: PaperConfig):
        self.config = config
        self.cash = config.initial_cash_usd
        self.btc = dict.fromkeys(SEATS, ZERO)
        self.net_cash_flow = dict.fromkeys(SEATS, ZERO)
        self.fees = dict.fromkeys(SEATS, ZERO)
        self.slippage = dict.fromkeys(SEATS, ZERO)
        self.fills: list[Fill] = []
        self._last_event = -1
        self._last_rebalance = -1

    def _check_time(self, timestamp: int) -> None:
        if type(timestamp) is not int or timestamp < 0 or timestamp < self._last_event:
            raise DataError("Account events must use nonnegative, chronological Unix timestamps.")

    def mark(self, timestamp: int, price: Decimal) -> dict:
        self._check_time(timestamp)
        amount(price, "mark price", positive=True)
        equity = self.cash + sum(self.btc.values()) * price
        contributions = {seat: self.net_cash_flow[seat] + self.btc[seat] * price for seat in SEATS}
        if (
            abs(self.cash - self.config.initial_cash_usd - sum(self.net_cash_flow.values()))
            > EPSILON
        ):
            raise DataError("Shared cash does not reconcile with attributed cash flows.")
        if abs(equity - self.config.initial_cash_usd - sum(contributions.values())) > EPSILON:
            raise DataError("Account equity does not reconcile with agent contributions.")
        self._last_event = timestamp
        return {
            "timestamp": timestamp,
            "reference_price": price,
            "cash_usd": self.cash,
            "equity_usd": equity,
            "net_pnl_usd": equity - self.config.initial_cash_usd,
            "fees_usd": sum(self.fees.values()),
            "slippage_usd": sum(self.slippage.values()),
            "cash_reserve_shortfall_usd": max(ZERO, self.config.cash_reserve_usd - self.cash),
            **{f"{seat}_btc": self.btc[seat] for seat in SEATS},
            **{f"{seat}_pnl_usd": contributions[seat] for seat in SEATS},
        }

    def _quantity(self, value: Decimal) -> Decimal:
        step = self.config.btc_step
        return (value / step).to_integral_value(rounding=ROUND_DOWN) * step

    def rebalance(
        self,
        timestamp: int,
        price: Decimal,
        requests: dict[str, Decimal | None],
        *,
        decision_at: int | None = None,
        reset_seats: frozenset[str] = frozenset(),
    ) -> tuple[Allocation, list[Fill]]:
        self._check_time(timestamp)
        if timestamp <= self._last_rebalance:
            raise DataError("An account may rebalance only once at each timestamp.")
        amount(price, "execution reference price", positive=True)
        if not reset_seats <= set(SEATS) or (reset_seats and decision_at is None):
            raise DataError("A seat transition requires valid seats and a delayed policy decision.")
        if decision_at is None:
            if any(value is not None for value in requests.values()):
                raise DataError("A policy request needs its decision timestamp.")
        elif (
            type(decision_at) is not int
            or decision_at < 0
            or timestamp < decision_at + self.config.execution_delay_hours * HOUR
        ):
            raise DataError("Cannot execute a request before its configured delay.")
        equity = self.cash + sum(self.btc.values()) * price
        allocation = allocate(
            requests, equity, {s: self.btc[s] * price for s in SEATS}, self.config
        )
        targets = {seat: self._quantity(allocation.granted_usd[seat] / price) for seat in SEATS}
        fee_rate, slip_rate = self.config.fee_bps / BPS, self.config.slippage_bps / BPS
        cash, positions = self.cash, self.btc.copy()
        planned = []

        def fill(seat: str, side: str, quantity: Decimal) -> None:
            nonlocal cash
            if not quantity:
                return
            signed = ONE if side == "buy" else -ONE
            fill_price = price * (ONE + signed * slip_rate)
            notional = quantity * fill_price
            fee = notional * fee_rate
            cash_change = -signed * notional - fee
            positions[seat] += signed * quantity
            cash += cash_change
            planned.append(
                Fill(
                    timestamp,
                    decision_at,
                    seat,
                    side,
                    quantity,
                    price,
                    fill_price,
                    fee,
                    quantity * abs(fill_price - price),
                    cash_change,
                )
            )

        # Sells settle into the shared cash pool before any purchase is funded.
        for seat in SEATS:
            quantity = (
                positions[seat]
                if seat in reset_seats
                else max(ZERO, positions[seat] - targets[seat])
            )
            fill(seat, "sell", quantity)
        buys = {seat: max(ZERO, targets[seat] - positions[seat]) for seat in SEATS}
        buy_unit_cost = price * (ONE + slip_rate) * (ONE + fee_rate)
        total_cost = sum(buys.values()) * buy_unit_cost
        available = max(ZERO, cash - self.config.cash_reserve_usd)
        scale = min(ONE, available / total_cost) if total_cost else ZERO
        for seat in SEATS:
            fill(seat, "buy", self._quantity(buys[seat] * scale))
        # Commit the batch only after all cash/position invariants pass.
        if cash < 0 or any(quantity < 0 for quantity in positions.values()):
            raise DataError("Paper batch would borrow cash or sell unowned BTC.")
        if sum(positions.values()) * price > self.config.shared_exposure_cap_usd + EPSILON:
            raise DataError("Paper batch exceeds the shared exposure cap.")
        if any(
            q * price > self.config.per_agent_exposure_cap_usd + EPSILON for q in positions.values()
        ):
            raise DataError("Paper batch exceeds an agent exposure cap.")
        self.cash, self.btc = cash, positions
        for trade in planned:
            self.net_cash_flow[trade.seat] += trade.cash_change_usd
            self.fees[trade.seat] += trade.fee_usd
            self.slippage[trade.seat] += trade.slippage_usd
        self.fills.extend(planned)
        self._last_rebalance = self._last_event = timestamp
        self.mark(timestamp, price)
        return allocation, planned

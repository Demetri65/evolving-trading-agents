"""Matched historical windows for allocation and restricted-game experiments."""

import json
from collections import deque
from dataclasses import asdict, replace
from datetime import UTC, datetime
from decimal import ROUND_DOWN, Decimal
from importlib.metadata import version
from pathlib import Path

import numpy as np

from trading_game import accounting, game_analysis, strategies
from trading_game.accounting import SEATS, PaperAccount, PaperConfig, allocate
from trading_game.data_plan import HOUR, DataError, utc_text
from trading_game.game_analysis import analyze_game, deviation_gains
from trading_game.market_data import contiguous_segments, digest, load_segments, save_json
from trading_game.paper_replay import plain
from trading_game.strategies import ZERO, load_policies


def allocation_sweep(config: PaperConfig) -> dict:
    result = []
    grid = [Decimal(x) / 4 for x in range(5)]
    for rule in ("proportional", "uniform"):
        for a in grid:
            for b in grid:
                allocation = allocate(
                    dict(zip(SEATS, (a, b), strict=True)),
                    config.initial_cash_usd,
                    dict.fromkeys(SEATS, ZERO),
                    replace(config, allocation_rule=rule),
                )
                result.append({"rule": rule, "requests": [a, b], **asdict(allocation)})
    return plain(
        {
            "cases": result,
            "scope": "Allocation effects only; no assumed private true demand or profit.",
        }
    )


def quarterly_windows(segments):
    result = {}
    for segment in segments:
        for candle in segment:
            date = datetime.fromtimestamp(candle.timestamp, UTC)
            key = f"{date.year}-Q{(date.month - 1) // 3 + 1}"
            result.setdefault(key, []).append(candle)
    return result


def prepare_signals(candles, policies, warmup):
    signals = {p.family: [] for p in policies}
    for segment in contiguous_segments(candles):
        history = deque(maxlen=warmup)
        previous = {p.family: ZERO for p in policies}
        for candle in segment:
            history.append(candle)
            for policy in policies:
                target = None
                if len(history) >= warmup:
                    target = policy.decide(
                        list(history), candle.available_at, previous[policy.family]
                    ).target_fraction
                    if target is not None:
                        previous[policy.family] = target
                signals[policy.family].append(target)
    return signals


def episode(candles, signals, variants, config):
    account = PaperAccount(config)
    pending = deque()
    prior = None
    peak = config.initial_cash_usd
    drawdown = ZERO
    granted, requested = dict.fromkeys(SEATS, ZERO), dict.fromkeys(SEATS, ZERO)
    last = None
    for index, candle in enumerate(candles):
        if prior is not None and candle.timestamp != prior:
            pending.clear()
        eligible = None
        while pending and pending[0][0] + config.execution_delay_hours * HOUR <= candle.timestamp:
            eligible = pending.popleft()
        when, requests = eligible if eligible else (None, dict.fromkeys(SEATS))
        allocation, _ = account.rebalance(candle.timestamp, candle.open, requests, decision_at=when)
        for seat in SEATS:
            granted[seat] += allocation.granted_usd[seat]
            requested[seat] += allocation.requested_usd[seat]
        last = account.mark(candle.available_at, candle.close)
        peak = max(peak, last["equity_usd"])
        drawdown = max(drawdown, 1 - last["equity_usd"] / peak)
        targets = {}
        for seat, (family, fraction) in zip(SEATS, variants, strict=True):
            raw = signals[family][index]
            targets[seat] = None if raw is None else raw * fraction
        if any(target is not None for target in targets.values()):
            pending.append((candle.available_at, targets))
        prior = candle.available_at
    if last is None:
        raise DataError("Cannot evaluate an empty window.")
    denominator = config.initial_cash_usd / 2
    return plain(
        {
            "payoffs": [last[f"{seat}_pnl_usd"] / denominator for seat in SEATS],
            "account_return": last["net_pnl_usd"] / config.initial_cash_usd,
            "max_drawdown": drawdown,
            "turnover_both_sides": sum(t.btc * t.fill_price for t in account.fills)
            / config.initial_cash_usd,
            "fees_usd": last["fees_usd"],
            "slippage_usd": last["slippage_usd"],
            "mean_requested_usd": [requested[s] / len(candles) for s in SEATS],
            "mean_granted_usd": [granted[s] / len(candles) for s in SEATS],
            "fills": len(account.fills),
            "seat_fees_usd": [account.fees[s] for s in SEATS],
            "seat_slippage_usd": [account.slippage[s] for s in SEATS],
            "seat_turnover": [
                sum(t.btc * t.fill_price for t in account.fills if t.seat == s) / denominator
                for s in SEATS
            ],
        }
    )


def benchmark(candles, signals, config, *, use_initial_cap):
    pending, prior, entry = deque(), None, None
    for index, candle in enumerate(candles):
        if prior is not None and candle.timestamp != prior:
            pending.clear()
        if pending and pending[0] + config.execution_delay_hours * HOUR <= candle.timestamp:
            entry = candle
            break
        if all(values[index] is not None for values in signals.values()):
            pending.append(candle.available_at)
        prior = candle.available_at
    if entry is None:
        return {"return": 0.0, "status": "no_eligible_entry"}
    available = config.initial_cash_usd
    if use_initial_cap:
        available = min(config.shared_exposure_cap_usd, available - config.cash_reserve_usd)
    fill_price = entry.open * (1 + config.slippage_bps / 10000)
    quantity = (
        available / (fill_price * (1 + config.fee_bps / 10000)) / config.btc_step
    ).to_integral_value(rounding=ROUND_DOWN) * config.btc_step
    spent = quantity * fill_price * (1 + config.fee_bps / 10000)
    cash = config.initial_cash_usd - spent
    peak = config.initial_cash_usd
    drawdown = ZERO
    for candle in candles:
        if candle.timestamp >= entry.timestamp:
            value = cash + quantity * candle.close
            peak = max(peak, value)
            drawdown = max(drawdown, 1 - value / peak)
    return plain(
        {
            "return": (cash + quantity * candles[-1].close) / config.initial_cash_usd - 1,
            "max_drawdown": drawdown,
            "status": "marked_without_terminal_sale",
            "entry": utc_text(entry.timestamp),
            "ongoing_exposure_caps": False,
        }
    )


def block_bootstrap(samples, *, seed=2026, draws=500, block_length=2):
    data = np.asarray(samples, dtype=float)
    if (
        data.ndim != 3
        or len(data) < 2
        or data.shape[1] != data.shape[2]
        or not np.isfinite(data).all()
    ):
        raise DataError("Bootstrap requires at least two finite window payoff tables.")
    if (
        type(draws) is not int
        or draws < 2
        or type(block_length) is not int
        or not 1 <= block_length <= len(data)
    ):
        raise DataError("Use at least two draws and a block length within the window count.")
    rng = np.random.default_rng(seed)
    means = []
    for _ in range(draws):
        starts = rng.integers(0, len(data), size=(len(data) + block_length - 1) // block_length)
        indices = np.concatenate(
            [(start + np.arange(block_length)) % len(data) for start in starts]
        )[: len(data)]
        means.append(data[indices].mean(axis=0))
    means = np.asarray(means)
    return means, {
        "method": "paired circular window-block bootstrap",
        "draws": draws,
        "block_length_windows": block_length,
        "lower_2_5_percent": np.quantile(means, 0.025, axis=0).tolist(),
        "upper_97_5_percent": np.quantile(means, 0.975, axis=0).tolist(),
        "limitation": (
            "Exploratory sampling sensitivity; historical regimes "
            "are not stationary or independent."
        ),
    }


def run_research(dataset: Path, policies_path: Path, account_path: Path, output: Path) -> dict:
    config = PaperConfig.read(account_path)
    policies = load_policies(policies_path)
    variants = [(p.family, fraction) for p in policies for fraction in (Decimal("0.5"), Decimal(1))]
    names = [f"{family}@{fraction}" for family, fraction in variants]
    segments = load_segments(dataset, "train")
    windows = quarterly_windows(segments)
    warmup = max(p.required_history for p in policies)
    if len(windows) < 2 or any(
        len(c) <= warmup + config.execution_delay_hours for c in windows.values()
    ):
        raise DataError(
            "Research requires at least two training quarters with usable common warmup."
        )
    source = json.loads((dataset / "manifest.json").read_text())
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "schema_version": 1,
        "status": "running",
        "course": "ECE-GY 6263 Game Theory",
        "split": "train",
        "primary_evaluation": "forward_shadow_trading",
        "interpretation": (
            "Development-only finite empirical games; not a forward test "
            "or a global equilibrium claim."
        ),
        "strategy_library": names,
        "variants": [{"family": f, "request_fraction": str(x)} for f, x in variants],
        "base_policies": [p.specification() for p in policies],
        "common_warmup": warmup,
        "payoff_definition": (
            "Seat net P&L divided by fixed initial_cash/2, averaged over seat swaps "
            "and independent-reset quarters."
        ),
        "reset_policy": (
            "Fresh equal funding at each calendar-quarter experiment; "
            "carry holdings over gaps inside a quarter."
        ),
        "config": plain(asdict(config)),
        "train_csv_sha256": source["splits"]["train"]["sha256"],
        "source_sha256": {
            name: digest(Path(path).read_bytes())
            for name, path in {
                "research": __file__,
                "accounting": accounting.__file__,
                "strategies": strategies.__file__,
                "analysis": game_analysis.__file__,
                "policies_config": policies_path,
                "account_config": account_path,
            }.items()
        },
        "package_versions": {name: version(name) for name in ("numpy", "scipy")},
        "allocation_sweep": allocation_sweep(config),
        "windows": [],
        "allocation_rules": {},
    }
    manifest = output / "manifest.json"
    save_json(manifest, report)
    tables = {rule: [] for rule in ("proportional", "uniform")}
    records = []
    try:
        for name, candles in windows.items():
            signals = prepare_signals(candles, policies, warmup)
            report["windows"].append(
                {
                    "name": name,
                    "start": utc_text(candles[0].timestamp),
                    "end": utc_text(candles[-1].available_at),
                    "rows": len(candles),
                    "benchmarks": {
                        "cash_return": 0,
                        "buy_hold_full": benchmark(candles, signals, config, use_initial_cap=False),
                        "buy_hold_initial_cap": benchmark(
                            candles, signals, config, use_initial_cap=True
                        ),
                    },
                }
            )
            for rule in tables:
                results = {}
                for i, left in enumerate(variants):
                    for j, right in enumerate(variants):
                        result = episode(
                            candles, signals, (left, right), replace(config, allocation_rule=rule)
                        )
                        results[i, j] = result
                        records.append(
                            {"window": name, "rule": rule, "row": i, "column": j, **result}
                        )
                table = [
                    [
                        (float(results[i, j]["payoffs"][0]) + float(results[j, i]["payoffs"][1]))
                        / 2
                        for j in range(len(variants))
                    ]
                    for i in range(len(variants))
                ]
                tables[rule].append(table)
            save_json(output / "episodes.json", records)
            save_json(manifest, report)
            print(f"Estimated both allocation games for {name}", flush=True)
        for rule, samples in tables.items():
            mean = np.mean(samples, axis=0)
            resampled, uncertainty = block_bootstrap(samples)
            analysis = analyze_game(mean)
            for equilibrium in analysis["equilibria"]:
                regrets = [
                    deviation_gains(m, equilibrium["shares"])["population_regret"]
                    for m in resampled
                ]
                equilibrium["bootstrap_regret_95_percentile"] = float(np.quantile(regrets, 0.95))
            analysis["window_payoff_tables"] = samples
            analysis["payoff_uncertainty"] = uncertainty
            analysis["larger_request_deviations"] = [
                {
                    "family": p.family,
                    "opponent": names[j],
                    "net_payoff_change_half_to_full": float(mean[2 * k + 1, j] - mean[2 * k, j]),
                    "bootstrap_interval_95": np.quantile(
                        resampled[:, 2 * k + 1, j] - resampled[:, 2 * k, j], [0.025, 0.975]
                    ).tolist(),
                }
                for k, p in enumerate(policies)
                for j in range(len(variants))
            ]
            # Solve regimes separately rather than equating a pooled mean with a stationary market.
            analysis["yearly_games"] = {}
            for year in sorted({w["name"][:4] for w in report["windows"]}):
                table = np.mean(
                    [
                        m
                        for w, m in zip(report["windows"], samples, strict=True)
                        if w["name"].startswith(year)
                    ],
                    axis=0,
                )
                analysis["yearly_games"][year] = {
                    **game_analysis.symmetric_equilibria(table),
                    "payoff_matrix": table.tolist(),
                }
            report["allocation_rules"][rule] = analysis
        report["status"] = "complete"
        report["episodes_sha256"] = digest((output / "episodes.json").read_bytes())
        save_json(manifest, report)
        return report
    except BaseException as error:
        report.update(status="failed", error=str(error), error_type=type(error).__name__)
        save_json(manifest, report)
        raise

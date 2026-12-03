"""Four proposal conditions sharing observations, with separate simulated accounts."""

import csv
import json
from collections import deque
from dataclasses import asdict, replace
from decimal import ROUND_DOWN, Decimal
from importlib.metadata import version
from pathlib import Path

import numpy as np

from trading_game.accounting import SEATS, PaperAccount, PaperConfig
from trading_game.data_plan import HOUR, DataError, utc_text
from trading_game.evolution import (
    COMMON_WARMUP,
    CONDITIONS,
    ExperimentConfig,
    Member,
    PastEvaluator,
    generator,
    mutation_admission,
    propose_mutation,
    sample_member,
    select_shares,
)
from trading_game.game_analysis import deviation_gains, symmetric_equilibria
from trading_game.market_data import contiguous_segments, digest, load_segments, save_json
from trading_game.paper_replay import plain
from trading_game.strategies import load_policies

D = Decimal
ZERO = D(0)


def source_hashes():
    # Freeze transitive helpers too: changing candle timing, collection or Decimal
    # serialization must not silently alter a study already in progress.
    return {
        path.stem: digest(path.read_bytes()) for path in sorted(Path(__file__).parent.glob("*.py"))
    }


class Arm:
    def __init__(self, condition, seed, account_config, members, fixed):
        self.condition, self.seed = condition, seed
        self.rule = account_config.allocation_rule
        self.id = f"{self.rule}/{seed}/{condition}"
        self.members = [m.id for m in members]
        self.shares = [1 / len(members)] * len(members)
        if condition == "fixed_agents":
            self.shares = [sum(m.id == p for p in fixed.values()) / 2 for m in members]
        self.account = PaperAccount(account_config)
        self.owners, self.desired = fixed.copy(), fixed.copy()
        self.pending = []
        self.peak = account_config.initial_cash_usd
        self.drawdown, self.turnover = ZERO, ZERO
        self.cash_flows, self.positions = {}, {}
        self.last_mark = None
        self.cancelled = 0
        self.fill_count = 0

    def advance(self, when, price, *, gap=False, expiry=None, spread=ZERO):
        if gap:
            self.cancelled += len(self.pending)
            self.pending = []
        eligible, retained = None, []
        for item in self.pending:
            due = item["decision_at"] + self.account.config.execution_delay_hours * HOUR
            if expiry is not None and when > due + expiry:
                self.cancelled += 1
            elif when >= due:
                eligible = item
            else:
                retained.append(item)
        self.pending = retained
        next_owners = eligible["owners"] if eligible else self.owners
        changed = frozenset(s for s in SEATS if next_owners[s] != self.owners[s])
        requests = (
            {s: D(v) for s, v in eligible["requests"].items()} if eligible else dict.fromkeys(SEATS)
        )
        config = self.account.config
        self.account.config = replace(config, slippage_bps=max(config.slippage_bps, spread))
        allocation, fills = self.account.rebalance(
            when,
            price,
            requests,
            decision_at=eligible["decision_at"] if eligible else None,
            reset_seats=changed,
        )
        self.account.config = config
        records = []
        for fill in fills:
            owner = self.owners[fill.seat] if fill.side == "sell" else next_owners[fill.seat]
            self.cash_flows[owner] = self.cash_flows.get(owner, ZERO) + fill.cash_change_usd
            self.positions[owner] = self.positions.get(owner, ZERO) + (
                fill.btc if fill.side == "buy" else -fill.btc
            )
            self.turnover += fill.btc * fill.fill_price / config.initial_cash_usd
            records.append({"arm": self.id, "strategy_id": owner, **asdict(fill)})
        self.fill_count += len(fills)
        self.owners = next_owners.copy()
        self.account.fills.clear()  # Caller persists each batch; cumulative ledger stays intact.
        return plain(
            {
                "arm": self.id,
                "allocation": asdict(allocation),
                "fills": records,
                "transitioned_seats": sorted(changed),
                "owners": self.owners,
            }
        )

    def mark(self, when, price):
        mark = self.account.mark(when, price)
        self.peak = max(self.peak, mark["equity_usd"])
        self.drawdown = max(self.drawdown, 1 - mark["equity_usd"] / self.peak)
        contributions = {
            m: self.cash_flows.get(m, ZERO) + self.positions.get(m, ZERO) * price
            for m in sorted(self.cash_flows.keys() | self.positions.keys())
        }
        if abs(sum(contributions.values()) - mark["net_pnl_usd"]) > D("1e-16"):
            raise DataError("Strategy identities do not reconcile to the shared account.")
        if abs(sum(self.positions.values()) - sum(self.account.btc.values())) > D("1e-18"):
            raise DataError("Strategy holdings do not reconcile to seat holdings.")
        self.last_mark = plain(
            {
                **mark,
                "arm": self.id,
                "seed": self.seed,
                "rule": self.rule,
                "condition": self.condition,
                "net_return": mark["net_pnl_usd"] / self.account.config.initial_cash_usd,
                "max_drawdown": self.drawdown,
                "turnover_both_sides": self.turnover,
                "strategy_pnl_usd": contributions,
                "fills": self.fill_count,
                "cancelled_decisions": self.cancelled,
            }
        )
        return self.last_mark

    def snapshot(self):
        return plain(
            {
                "members": self.members,
                "shares": self.shares,
                "owners": self.owners,
                "desired": self.desired,
                "pending": self.pending,
                "peak": self.peak,
                "drawdown": self.drawdown,
                "turnover": self.turnover,
                "cancelled": self.cancelled,
                "fill_count": self.fill_count,
                "cash_flows": self.cash_flows,
                "positions": self.positions,
                "last_mark": self.last_mark,
                "account": {
                    key: getattr(self.account, key)
                    for key in (
                        "cash",
                        "btc",
                        "net_cash_flow",
                        "fees",
                        "slippage",
                        "_last_event",
                        "_last_rebalance",
                    )
                },
            }
        )

    def restore(self, data):
        for key, value in data.items():
            if key == "account":
                for field, item in value.items():
                    if isinstance(item, dict):
                        item = {k: D(v) for k, v in item.items()}
                    elif field == "cash":
                        item = D(item)
                    setattr(self.account, field, item)
            else:
                if key in ("peak", "drawdown", "turnover"):
                    value = D(value)
                if key in ("cash_flows", "positions"):
                    value = {k: D(v) for k, v in value.items()}
                setattr(self, key, value)


class HoldBenchmark:
    """One entry, same decision delay/quote; no later exposure trimming or free exit."""

    def __init__(self, config, capped):
        self.config, self.capped = config, capped
        self.cash, self.btc = config.initial_cash_usd, ZERO
        self.fee, self.slippage, self.turnover, self.drawdown = ZERO, ZERO, ZERO, ZERO
        self.peak = config.initial_cash_usd
        self.pending = self.entry_at = None

    def advance(self, when, price, *, gap=False, expiry=None, spread=ZERO):
        if gap:
            self.pending = None
        if self.pending is None or self.entry_at is not None:
            return None
        due = self.pending + self.config.execution_delay_hours * HOUR
        if expiry is not None and when > due + expiry:
            self.pending = None
            return None
        if when < due:
            return None
        budget = self.cash
        if self.capped:
            budget = min(self.config.shared_exposure_cap_usd, budget - self.config.cash_reserve_usd)
        fill_price = price * (1 + max(spread, self.config.slippage_bps) / 10000)
        self.btc = (
            budget / (fill_price * (1 + self.config.fee_bps / 10000)) / self.config.btc_step
        ).to_integral_value(rounding=ROUND_DOWN) * self.config.btc_step
        notional = self.btc * fill_price
        self.fee = notional * self.config.fee_bps / 10000
        self.slippage = self.btc * (fill_price - price)
        self.cash -= notional + self.fee
        self.turnover = notional / self.config.initial_cash_usd
        self.entry_at, self.pending = when, None
        return plain(
            {
                "entry_at": when,
                "btc": self.btc,
                "fill_price": fill_price,
                "fee_usd": self.fee,
                "slippage_usd": self.slippage,
            }
        )

    def mark(self, when, price):
        equity = self.cash + self.btc * price
        self.peak = max(self.peak, equity)
        self.drawdown = max(self.drawdown, 1 - equity / self.peak)
        return plain(
            {
                "timestamp": when,
                "equity_usd": equity,
                "net_return": equity / self.config.initial_cash_usd - 1,
                "max_drawdown": self.drawdown,
                "turnover_both_sides": self.turnover,
                "fees_usd": self.fee,
                "slippage_usd": self.slippage,
                "entry_at": self.entry_at,
                "ongoing_exposure_caps": False,
            }
        )

    def snapshot(self):
        return plain({k: v for k, v in vars(self).items() if k not in ("config", "capped")})

    def restore(self, data):
        for key, value in data.items():
            setattr(self, key, value if key in ("pending", "entry_at") else D(value))


class Cohort:
    def __init__(self, config, account, policies, *, proposer=None):
        self.config, self.account_config = config, account
        self.proposer = proposer
        initial = [Member(p) for p in policies]
        self.registry = {m.id: m for m in initial}
        families = {m.policy.family: m.id for m in initial}
        fixed = {s: families[getattr(account, s)] for s in SEATS}
        self.arms = [
            Arm(c, seed, replace(account, allocation_rule=rule), initial, fixed)
            for rule in config.allocation_rules
            for seed in config.seeds
            for c in CONDITIONS
        ]
        self.benchmarks = {
            "buy_hold_full": HoldBenchmark(account, False),
            "buy_hold_initial_cap": HoldBenchmark(account, True),
        }
        self.round_index, self.next_update, self.start = -1, None, None
        self.signal_states = {}
        self.last_decision_bar = None
        self.last_observation = None

    def learn(self, history, decision_at, *, evaluator_factory=PastEvaluator):
        if any(c.available_at > decision_at for c in history):
            raise DataError("A round cannot learn from future or incomplete candles.")
        if self.next_update is not None and decision_at < self.next_update:
            return None
        try:
            evaluator = evaluator_factory(history, decision_at, self.config)
        except DataError as error:
            if "continuous, matched history" not in str(error):
                raise
            if self.start is None:
                return None
            evaluator = None
        self.round_index += 1
        self.next_update = decision_at + self.config.round_hours * HOUR
        self.start = self.start if self.start is not None else decision_at
        report = {
            "round": self.round_index,
            "information_cutoff": decision_at,
            "status": "updated" if evaluator else "fitness_skipped_due_to_gap",
            "windows": evaluator.window_description() if evaluator else [],
            "arms": [],
        }
        generated, generation = None, None
        if evaluator and self.config.mutation_mode == "codex":
            from trading_game.codex_proposer import screening_context

            if self.proposer is None:
                raise DataError("Codex mutation requires a recorded proposal provider.")
            generated, generation = self.proposer.propose(
                screening_context(
                    evaluator,
                    self.registry,
                    self.arms,
                    cost_aware=self.config.codex_feedback
                    in ("cost_aware", "behavioral", "regime_examples"),
                ),
                round_index=self.round_index,
                screening_cutoff=evaluator.windows[1][-1].available_at,
            )
            report["generation"] = generation
        for arm in self.arms:
            before = arm.shares.copy()
            members_before = arm.members.copy()
            selection_table = None
            mutation = None
            tables = None
            if evaluator:
                tables, _ = evaluator.table(
                    [self.registry[i] for i in arm.members], arm.account.config
                )
                selection_table = tables[:2].mean(axis=0).tolist()
                if arm.condition in ("selection_only", "selection_mutation"):
                    arm.shares = select_shares(
                        tables[:2].mean(axis=0), arm.shares, self.config.selection_time
                    )
                if arm.condition == "selection_mutation":
                    mutation = {"status": "capacity_reached", "accepted": False}
                    proposal = None
                    if self.config.mutation_mode == "codex":
                        values = tables[:2].mean(axis=0) @ arm.shares
                        parent_id = arm.members[int(np.argmax(values))]
                        mutation = {"status": generation["status"], "accepted": False}
                        if generated is not None:
                            if generated.id in arm.members:
                                mutation["status"] = "duplicate_active_rule"
                            else:
                                proposal = (
                                    generated,
                                    {
                                        "kind": "ai_generated_rule",
                                        "request_sha256": generation["request_sha256"],
                                    },
                                )
                    elif len(arm.members) < self.config.max_population:
                        rng = generator(arm.seed, self.round_index, "mutation")
                        parent_id = sample_member(arm.members, arm.shares, rng.random())
                        proposal = propose_mutation(self.registry[parent_id], arm.members, rng)
                        mutation = {"status": "no_new_neighbor", "accepted": False}
                    if proposal:
                        child, change = proposal
                        self.registry[child.id] = child
                        expanded, drawdowns = evaluator.table(
                            [self.registry[i] for i in arm.members] + [child], arm.account.config
                        )
                        mutation = {
                            "status": "evaluated",
                            "parent_id": parent_id,
                            "child_id": child.id,
                            "child_spec": child.spec(),
                            "change": change,
                            "child_payoffs_against_incumbents": expanded[:, -1, :-1].tolist(),
                            **mutation_admission(
                                expanded[:, -1, :-1],
                                tables,
                                arm.shares,
                                arm.members.index(parent_id),
                                drawdowns[:, -1, :-1],
                                self.config,
                                arm.account.config,
                            ),
                        }
                        if mutation["accepted"]:
                            retained = list(range(len(arm.members)))
                            if len(arm.members) >= self.config.max_population:
                                # Retire lowest screening-payoff member, deterministic ties.
                                # Positions remain with their owner until a costed seat switch.
                                retired = min(
                                    retained,
                                    key=lambda i: (
                                        float((tables[:2].mean(axis=0) @ arm.shares)[i]),
                                        arm.members[i],
                                    ),
                                )
                                mutation["retired_id"] = arm.members[retired]
                                retained.remove(retired)
                            weights = np.asarray([arm.shares[i] for i in retained])
                            if len(retained) != len(arm.members):
                                weights = (
                                    weights / weights.sum()
                                    if weights.sum()
                                    else (np.ones(len(retained)) / len(retained))
                                )
                            arm.members = [arm.members[i] for i in retained] + [child.id]
                            arm.shares = (weights * (1 - self.config.mutation_share)).tolist()
                            arm.shares.append(self.config.mutation_share)
                            indices = retained + [expanded.shape[1] - 1]
                            tables = expanded[:, indices, :][:, :, indices]
            if arm.condition != "fixed_agents":
                rng = generator(arm.seed, self.round_index, "seats")
                arm.desired = {
                    s: sample_member(arm.members, arm.shares, rng.random()) for s in SEATS
                }
            diagnostics = {}
            if tables is not None:
                average = tables[:2].mean(axis=0)
                diagnostics = {
                    "diagnostic_game": "two_screening_windows",
                    "window_payoff_tables": tables.tolist(),
                    "mean_payoff_table": average.tolist(),
                    "equilibria": symmetric_equilibria(average),
                    "distribution_deviations": deviation_gains(average, arm.shares),
                    "admission_window_deviations": deviation_gains(tables[2], arm.shares),
                }
                if arm.condition == "fixed_agents":
                    diagnostics["fixed_seat_deviations"] = {}
                    for seat, other in (("agent_a", "agent_b"), ("agent_b", "agent_a")):
                        values = average[:, arm.members.index(arm.desired[other])]
                        diagnostics["fixed_seat_deviations"][seat] = float(
                            values.max() - values[arm.members.index(arm.desired[seat])]
                        )
            report["arms"].append(
                {
                    "arm": arm.id,
                    "members": arm.members.copy(),
                    "members_before": members_before,
                    "selection_payoff_table": selection_table,
                    "shares_before": before,
                    "shares_after": arm.shares.copy(),
                    "desired_seats": arm.desired.copy(),
                    "mutation": mutation,
                    **diagnostics,
                }
            )
        return report

    def advance(self, when, price, *, gap=False, expiry=None, spread=ZERO):
        if gap:
            self.signal_states.clear()
        executions = [
            a.advance(when, price, gap=gap, expiry=expiry, spread=spread) for a in self.arms
        ]
        benchmark_entries = {
            name: b.advance(when, price, gap=gap, expiry=expiry, spread=spread)
            for name, b in self.benchmarks.items()
        }
        self.last_observation = when
        return {"executions": executions, "benchmark_entries": benchmark_entries}

    def observe(self, history, decision_at):
        if self.start is None or not history or history[-1].timestamp == self.last_decision_bar:
            return []
        if any(c.available_at > decision_at for c in history):
            raise DataError("Policy decisions cannot use future candles.")
        segment = contiguous_segments(history[-self.config.history_hours :])[-1]
        if len(segment) < COMMON_WARMUP or decision_at - segment[-1].available_at >= HOUR:
            return []
        latest = segment[-1].timestamp
        decisions, cache = [], {}
        for arm in self.arms:
            targets = {}
            # Each account owns its policy memory. All admitted members keep
            # observing while off-seat; another condition cannot prime their state.
            for member_id in arm.members:
                member = self.registry[member_id]
                state_key = f"{arm.id}:{member_id}"
                state = self.signal_states.get(state_key)
                previous = state["target"] if state and state["bar"] == latest - HOUR else None
                cache_key = (member_id, previous)
                if state and state["bar"] == latest:
                    target = D(state["target"])
                elif cache_key in cache:
                    target = cache[cache_key]
                elif previous is not None:
                    target = member.policy.decide(
                        segment[-COMMON_WARMUP:], decision_at, D(previous)
                    ).target_fraction
                else:
                    target = ZERO
                    for index in range(COMMON_WARMUP - 1, len(segment)):
                        target = member.policy.decide(
                            segment[index + 1 - COMMON_WARMUP : index + 1],
                            segment[index].available_at,
                            target,
                        ).target_fraction
                if not state or state["bar"] != latest:
                    cache[cache_key] = target
                self.signal_states[state_key] = {"bar": latest, "target": str(target)}
                targets[member_id] = target * member.request_fraction
            item = {
                "decision_at": decision_at,
                "owners": arm.desired.copy(),
                "requests": {s: str(targets[i]) for s, i in arm.desired.items()},
            }
            arm.pending.append(item)
            decisions.append({"arm": arm.id, **item})
        for benchmark in self.benchmarks.values():
            if benchmark.entry_at is None and benchmark.pending is None:
                benchmark.pending = decision_at
        self.last_decision_bar = latest
        return decisions

    def mark(self, when, price):
        return {
            "accounts": [a.mark(when, price) for a in self.arms],
            "benchmarks": {
                "cash": {"net_return": "0", "max_drawdown": "0"},
                **{n: b.mark(when, price) for n, b in self.benchmarks.items()},
            },
        }

    def snapshot(self):
        return {
            "registry": {i: m.spec() for i, m in self.registry.items()},
            "arms": {a.id: a.snapshot() for a in self.arms},
            "benchmarks": {n: b.snapshot() for n, b in self.benchmarks.items()},
            "round_index": self.round_index,
            "next_update": self.next_update,
            "start": self.start,
            "signal_states": self.signal_states,
            "last_decision_bar": self.last_decision_bar,
            "last_observation": self.last_observation,
        }

    def restore(self, data):
        self.registry = {i: Member.restore(spec) for i, spec in data["registry"].items()}
        if any(i != m.id for i, m in self.registry.items()):
            raise DataError("Saved policy identity does not match its specification.")
        for arm in self.arms:
            arm.restore(data["arms"][arm.id])
        for name, benchmark in self.benchmarks.items():
            benchmark.restore(data["benchmarks"][name])
        for key in (
            "round_index",
            "next_update",
            "start",
            "signal_states",
            "last_decision_bar",
            "last_observation",
        ):
            setattr(self, key, data[key])


def summarize(cohort, marks):
    result = {"accounts": marks["accounts"], "benchmarks": marks["benchmarks"], "comparisons": []}
    for rule in cohort.config.allocation_rules:
        for left, right in (
            ("selection_only", "fixed_mixture"),
            ("selection_mutation", "selection_only"),
            ("fixed_mixture", "fixed_agents"),
        ):
            differences = []
            for seed in cohort.config.seeds:
                arms = {a.condition: a for a in cohort.arms if a.rule == rule and a.seed == seed}
                differences.append(
                    float(arms[left].last_mark["net_return"])
                    - float(arms[right].last_mark["net_return"])
                )
            result["comparisons"].append(
                {
                    "rule": rule,
                    "difference": f"{left} minus {right}",
                    "paired_seed_differences": differences,
                    "mean_difference": float(np.mean(differences)),
                }
            )
    result["interpretation"] = (
        "Paired random-seed variation on one shared market path; not independent market trials."
    )
    return result


def write_report(output, report):
    summary = report["summary"]
    columns = (
        "arm",
        "rule",
        "seed",
        "condition",
        "equity_usd",
        "net_return",
        "max_drawdown",
        "turnover_both_sides",
        "fees_usd",
        "slippage_usd",
        "fills",
    )
    with (output / "comparison.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows({k: account[k] for k in columns} for account in summary["accounts"])
    lines = [
        "# Four-condition development experiment",
        "",
        "ECE-GY 6263 Game Theory. Paper money only; training history, not forward evidence.",
        "",
        f"Scored from {utc_text(report['first_scored_decision'])} to "
        f"{utc_text(report['final_timestamp'])}. {report['rounds']} population rounds.",
        f"Evaluated {report['mutation_evaluations']} candidates; "
        f"admitted {report['mutations_admitted']}.",
        "",
        "Each row averages equally funded accounts across random seeds on the same price path.",
        "",
        "| Allocation | Condition | Mean net return | Mean max drawdown | Mean turnover |",
        "| --- | --- | ---: | ---: | ---: |",
    ]
    for rule in report["config"]["allocation_rules"]:
        for condition in CONDITIONS:
            values = [
                a for a in summary["accounts"] if a["rule"] == rule and a["condition"] == condition
            ]
            means = {
                key: float(np.mean([float(a[key]) for a in values]))
                for key in ("net_return", "max_drawdown", "turnover_both_sides")
            }
            lines.append(
                f"| {rule} | {condition} | {means['net_return']:.2%} | "
                f"{means['max_drawdown']:.2%} | {means['turnover_both_sides']:.2f}x |"
            )
    lines += ["", "| Benchmark | Net return |", "| --- | ---: |"]
    for name, benchmark in summary["benchmarks"].items():
        lines.append(f"| {name} | {float(benchmark['net_return']):.2%} |")
    lines += [
        "",
        "Buy-and-hold pays entry costs but does not enforce ongoing exposure caps.",
        "Cash earns no interest. Terminal BTC is marked, not sold for free.",
        "",
        "These seed repetitions are not independent market histories. "
        "Mutation admission is historical screening, not proof of future profit.",
        "Do not choose a winner from this development run or expose the reserved test data.",
        "",
    ]
    (output / "report.md").write_text("\n".join(lines), encoding="utf-8")


def run_experiment(
    dataset,
    policies_path,
    account_path,
    experiment_path,
    output,
    *,
    max_rounds=None,
    replay_proposals=None,
    seed_proposals=None,
):
    config, account = ExperimentConfig.read(experiment_path), PaperConfig.read(account_path)
    policies = load_policies(policies_path)
    if max_rounds is not None and (type(max_rounds) is not int or max_rounds < 1):
        raise DataError("max_rounds must be a positive integer.")
    segments = load_segments(dataset, "train")
    candles = [c for segment in segments for c in segment]
    source = json.loads((dataset / "manifest.json").read_text())
    cohort = Cohort(config, account, policies)
    if seed_proposals is not None and (replay_proposals or config.mutation_mode != "codex"):
        raise DataError("Seeding requires a live Codex mutation run.")
    output.mkdir(parents=True, exist_ok=False)
    if config.mutation_mode == "codex":
        from trading_game.codex_proposer import CodexProposer

        cohort.proposer = CodexProposer(
            replay_proposals or output / "proposals",
            config,
            replay=replay_proposals is not None,
            seed=seed_proposals,
        )
    elif replay_proposals is not None:
        raise DataError("Proposal replay requires codex mutation mode.")
    for name, path in (
        ("experiment.toml", experiment_path),
        ("account.toml", account_path),
        ("policies.toml", policies_path),
    ):
        (output / name).write_bytes(path.read_bytes())
    report = {
        "schema_version": 1,
        "status": "running",
        "mode": "historical_training_walk_forward",
        "course": "ECE-GY 6263 Game Theory",
        "primary_evaluation": "forward_shadow_trading",
        "split": "train",
        "real_orders_enabled": False,
        "config": asdict(config),
        "account": plain(asdict(account)),
        "source_sha256": source_hashes(),
        "config_sha256": {
            n: digest((output / n).read_bytes())
            for n in ("experiment.toml", "account.toml", "policies.toml")
        },
        "package_versions": {n: version(n) for n in ("numpy", "scipy")},
        "train_csv_sha256": source["splits"]["train"]["sha256"],
        "common_warmup": COMMON_WARMUP,
        "max_rounds": max_rounds,
        "conditions": list(CONDITIONS),
        "accounts": len(cohort.arms),
        "rounds": 0,
        "mutation_evaluations": 0,
        "mutations_admitted": 0,
        "scored_observations": 0,
        "missing_scored_hours": 0,
        "proposal_replay": str(replay_proposals) if replay_proposals else None,
    }
    manifest = output / "manifest.json"
    save_json(manifest, report)
    history = deque(maxlen=config.retained_hours)
    previous, marks = None, None
    fields = (
        "timestamp",
        "arm",
        "net_return",
        "equity_usd",
        "net_pnl_usd",
        "cash_usd",
        "max_drawdown",
        "turnover_both_sides",
        "fees_usd",
        "slippage_usd",
        "fills",
    )
    try:
        with (
            (output / "rounds.jsonl").open("w") as rounds,
            (output / "events.jsonl").open("w") as events,
            (output / "equity.csv").open("w", newline="") as equity,
        ):
            writer = csv.DictWriter(equity, fieldnames=fields, lineterminator="\n")
            writer.writeheader()
            for candle in candles:
                if (
                    max_rounds is not None
                    and cohort.start is not None
                    and candle.timestamp >= cohort.start + max_rounds * config.round_hours * HOUR
                ):
                    break
                gap = previous is not None and candle.timestamp != previous
                executions = None
                if cohort.start is not None:
                    executions = cohort.advance(candle.timestamp, candle.open, gap=gap)
                    marks = cohort.mark(candle.available_at, candle.close)
                    for mark in marks["accounts"]:
                        writer.writerow({key: mark[key] for key in fields})
                    report["scored_observations"] += 1
                    if gap:
                        report["missing_scored_hours"] += (candle.timestamp - previous) // HOUR
                history.append(candle)
                update = None
                # Do not select an extra round at the exclusive end of a bounded smoke run.
                at_end = (
                    max_rounds is not None
                    and cohort.start is not None
                    and candle.available_at >= cohort.start + max_rounds * config.round_hours * HOUR
                )
                if len(history) >= config.history_hours and not at_end:
                    update = cohort.learn(list(history), candle.available_at)
                if update:
                    rounds.write(json.dumps(update) + "\n")
                    report["rounds"] += 1
                    for arm in update["arms"]:
                        mutation = arm["mutation"]
                        if mutation and mutation.get("status") == "evaluated":
                            report["mutation_evaluations"] += 1
                            report["mutations_admitted"] += int(mutation["accepted"])
                    report["first_scored_decision"] = cohort.start
                    save_json(manifest, report)
                    print(
                        f"Round {update['round']}: {utc_text(candle.available_at)}; "
                        f"{report['mutations_admitted']} admissions / "
                        f"{report['mutation_evaluations']} evaluated candidates",
                        flush=True,
                    )
                decisions = cohort.observe(list(history), candle.available_at) if not at_end else []
                if executions is not None or decisions:
                    events.write(
                        json.dumps(
                            {
                                "bar": candle.timestamp,
                                "gap": gap,
                                "executions": executions,
                                "decisions": decisions,
                            }
                        )
                        + "\n"
                    )
                previous = candle.available_at
        if marks is None:
            raise DataError(
                "Training data contains no complete scoring interval after fitness warmup."
            )
        report.update(
            status="complete",
            final_timestamp=marks["accounts"][0]["timestamp"],
            summary=summarize(cohort, marks),
            strategy_registry=cohort.snapshot()["registry"],
            final_populations={
                a.id: {"members": a.members, "shares": a.shares} for a in cohort.arms
            },
            output_sha256={
                n: digest((output / n).read_bytes())
                for n in ("rounds.jsonl", "events.jsonl", "equity.csv")
            },
        )
        if config.mutation_mode == "codex":
            proposal_files = sorted(cohort.proposer.directory.glob("*.json"))
            receipts = [json.loads(p.read_text()) for p in proposal_files]
            report["generation"] = {
                "successful_proposals": sum(r["status"] == "proposed" for r in receipts),
                "unique_proposals": len(
                    {r["member_id"] for r in receipts if r["status"] == "proposed"}
                ),
                "recorded_calls_attempted": sum(r["call_attempted"] for r in receipts),
                "live_calls_this_run": cohort.proposer.live_attempts,
                "receipt_sha256": {p.name: digest(p.read_bytes()) for p in proposal_files},
                "historical_limitation": "Model pretraining may contain these dates. "
                "Anonymization cannot establish unseen historical performance.",
            }
        save_json(output / "final_state.json", cohort.snapshot())
        write_report(output, report)
        report["output_sha256"].update(
            {
                n: digest((output / n).read_bytes())
                for n in ("comparison.csv", "report.md", "final_state.json")
            }
        )
        save_json(manifest, report)
        return report
    except BaseException as error:
        report.update(status="failed", error=str(error), error_type=type(error).__name__)
        save_json(manifest, report)
        raise

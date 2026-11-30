"""Training-only integration of two policies, shared allocation and paper accounting."""

import csv
import json
from collections import deque
from contextlib import ExitStack
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path

from trading_game import accounting, strategies
from trading_game.accounting import SEATS, PaperAccount, PaperConfig
from trading_game.data_plan import HOUR, utc_text
from trading_game.market_data import digest, load_segments, save_json
from trading_game.strategies import ZERO, load_policies


def plain(value):
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, dict):
        return {key: plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(item) for item in value]
    return value


def replay_training(dataset: Path, policies_path: Path, account_path: Path, output: Path) -> dict:
    config = PaperConfig.read(account_path)
    families = {policy.family: policy for policy in load_policies(policies_path)}
    policies = {seat: families[getattr(config, seat)] for seat in SEATS}
    warmup = max(policy.required_history for policy in policies.values())
    segments = load_segments(dataset, "train")
    source = json.loads((dataset / "manifest.json").read_text(encoding="utf-8"))
    account = PaperAccount(config)
    output.mkdir(parents=True, exist_ok=False)
    for path, name in [(policies_path, "policies.toml"), (account_path, "account.toml")]:
        (output / name).write_bytes(path.read_bytes())
    report = {
        "schema_version": 1,
        "status": "running",
        "mode": "offline_paper_training",
        "split": "train",
        "cost_rates_are_assumptions": True,
        "config": asdict(config),
        "policies": {
            seat: {"id": p.policy_id, **p.specification()} for seat, p in policies.items()
        },
        "common_warmup_bars": warmup,
        "train_csv_sha256": source["splits"]["train"]["sha256"],
        "data_plan_sha256": source["plan_sha256"],
        "config_sha256": digest((output / "account.toml").read_bytes()),
        "policies_config_sha256": digest((output / "policies.toml").read_bytes()),
        "accounting_code_sha256": digest(Path(accounting.__file__).read_bytes()),
        "policies_code_sha256": digest(Path(strategies.__file__).read_bytes()),
        "replay_code_sha256": digest(Path(__file__).read_bytes()),
        "terminal_treatment": "Mark remaining BTC at the last close; no forced terminal sale.",
        "rows": 0,
        "warmup_rows": 0,
        "gap_hours": 0,
        "canceled_pending_decisions": 0,
    }
    manifest = output / "manifest.json"
    save_json(manifest, plain(report))
    try:
        with ExitStack() as stack:

            def writer(name, fields):
                stream = stack.enter_context(
                    (output / name).open("w", newline="", encoding="utf-8")
                )
                result = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
                result.writeheader()
                return result

            fills_writer = writer("fills.csv", list(accounting.Fill.__dataclass_fields__))
            allocation_writer = writer(
                "allocations.csv",
                [
                    "timestamp",
                    "decision_at",
                    "segment_id",
                    "seat",
                    "request_fraction",
                    "requested_usd",
                    "granted_usd",
                    "actual_exposure_usd",
                    "shared_budget_usd",
                ],
            )
            equity_writer = writer(
                "equity.csv",
                [
                    "timestamp",
                    "reference_price",
                    "cash_usd",
                    "equity_usd",
                    "net_pnl_usd",
                    "fees_usd",
                    "slippage_usd",
                    "cash_reserve_shortfall_usd",
                    "agent_a_btc",
                    "agent_b_btc",
                    "agent_a_pnl_usd",
                    "agent_b_pnl_usd",
                    "segment_id",
                    "gap_hours_before_bar",
                    "elapsed_hours",
                ],
            )
            last_close = None
            pending = deque()
            final_mark = None
            for segment_id, candles in enumerate(segments):
                report["canceled_pending_decisions"] += len(pending)
                pending.clear()
                history = deque(maxlen=warmup)
                previous_target = dict.fromkeys(SEATS, ZERO)
                for candle in candles:
                    gap_hours = (candle.timestamp - last_close) // HOUR if last_close else 0
                    report["gap_hours"] += gap_hours
                    eligible = None
                    while (
                        pending
                        and pending[0][0] + config.execution_delay_hours * HOUR <= candle.timestamp
                    ):
                        eligible = pending.popleft()
                    decision_at, requests = eligible if eligible else (None, dict.fromkeys(SEATS))
                    allocation, fills = account.rebalance(
                        candle.timestamp, candle.open, requests, decision_at=decision_at
                    )
                    for fill in fills:
                        row = asdict(fill)
                        row["timestamp"] = utc_text(fill.timestamp)
                        row["decision_at"] = (
                            utc_text(fill.decision_at) if fill.decision_at is not None else ""
                        )
                        fills_writer.writerow(plain(row))
                    for seat in SEATS:
                        allocation_writer.writerow(
                            plain(
                                {
                                    "timestamp": utc_text(candle.timestamp),
                                    "decision_at": utc_text(decision_at)
                                    if decision_at is not None
                                    else "",
                                    "segment_id": segment_id,
                                    "seat": seat,
                                    "request_fraction": requests[seat]
                                    if requests[seat] is not None
                                    else "",
                                    "requested_usd": allocation.requested_usd[seat],
                                    "granted_usd": allocation.granted_usd[seat],
                                    "actual_exposure_usd": account.btc[seat] * candle.open,
                                    "shared_budget_usd": allocation.shared_budget_usd,
                                }
                            )
                        )
                    final_mark = account.mark(candle.available_at, candle.close)
                    equity_writer.writerow(
                        plain(
                            {
                                **final_mark,
                                "timestamp": utc_text(candle.available_at),
                                "segment_id": segment_id,
                                "gap_hours_before_bar": gap_hours,
                                "elapsed_hours": gap_hours + 1,
                            }
                        )
                    )
                    last_close = candle.available_at
                    report["rows"] += 1
                    history.append(candle)
                    if len(history) < warmup:
                        report["warmup_rows"] += 1
                        continue
                    targets = {}
                    for seat, policy in policies.items():
                        signal = policy.decide(
                            list(history), candle.available_at, previous_target[seat]
                        )
                        targets[seat] = signal.target_fraction
                        if signal.ready:
                            previous_target[seat] = signal.target_fraction
                    pending.append((candle.available_at, targets))
        report.update(
            status="complete",
            segments=len(segments),
            fills=len(account.fills),
            unexecuted_terminal_decisions=len(pending),
            final_account=final_mark,
            output_sha256={
                name: digest((output / name).read_bytes())
                for name in ("fills.csv", "allocations.csv", "equity.csv")
            },
        )
        save_json(manifest, plain(report))
        return plain(report)
    except BaseException as error:
        report.update(status="failed", error_type=type(error).__name__, error=str(error))
        save_json(manifest, plain(report))
        raise

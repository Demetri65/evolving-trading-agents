"""Training-period signal traces. No allocations, fills, returns, or strategy fitting."""

import csv
import json
from collections import deque
from pathlib import Path

from trading_game import strategies
from trading_game.data_plan import utc_text
from trading_game.market_data import digest, load_segments, save_json
from trading_game.strategies import ZERO, load_policies

TRACE_FIELDS = (
    "segment_id",
    "bar_start",
    "decision_at",
    "ready",
    "target_fraction",
    "reason",
)


def preview_strategies(dataset: Path, config: Path, output: Path) -> dict:
    policies = load_policies(config)
    # Deliberately no validation/test switch: this command is development wiring only.
    segments = load_segments(dataset, "train")
    source = json.loads((dataset / "manifest.json").read_text(encoding="utf-8"))
    output.mkdir(parents=True, exist_ok=False)
    config_bytes = config.read_bytes()
    (output / "policies.toml").write_bytes(config_bytes)
    report = {
        "schema_version": 1,
        "status": "writing",
        "purpose": "Training-only signal preview; no strategy performance or executed trades.",
        "split": "train",
        "data_plan_sha256": source["plan_sha256"],
        "train_csv_sha256": source["splits"]["train"]["sha256"],
        "policy_config_sha256": digest(config_bytes),
        "policy_code_sha256": digest(Path(strategies.__file__).read_bytes()),
        "preview_code_sha256": digest(Path(__file__).read_bytes()),
        "segments": len(segments),
        "policies": [],
    }
    manifest_path = output / "manifest.json"
    save_json(manifest_path, report)
    try:
        for policy in policies:
            path = output / f"{policy.family}.csv"
            counts = {"rows": 0, "ready_rows": 0, "warmup_rows": 0, "request_changes": 0}
            with path.open("w", newline="", encoding="utf-8") as stream:
                writer = csv.DictWriter(stream, fieldnames=TRACE_FIELDS, lineterminator="\n")
                writer.writeheader()
                for segment_id, candles in enumerate(segments):
                    history = deque(maxlen=policy.required_history)
                    previous_target = ZERO
                    for candle in candles:
                        history.append(candle)
                        decision = policy.decide(
                            list(history), candle.available_at, previous_target
                        )
                        counts["rows"] += 1
                        counts["ready_rows" if decision.ready else "warmup_rows"] += 1
                        if decision.ready:
                            counts["request_changes"] += decision.target_fraction != previous_target
                            previous_target = decision.target_fraction
                        writer.writerow(
                            {
                                "segment_id": segment_id,
                                "bar_start": utc_text(candle.timestamp),
                                "decision_at": utc_text(candle.available_at),
                                "ready": str(decision.ready).lower(),
                                "target_fraction": (
                                    format(decision.target_fraction, "f") if decision.ready else ""
                                ),
                                "reason": decision.reason,
                            }
                        )
            report["policies"].append(
                {
                    "policy_id": policy.policy_id,
                    **policy.specification(),
                    **counts,
                    "path": path.name,
                    "sha256": digest(path.read_bytes()),
                }
            )
        report["status"] = "complete"
        save_json(manifest_path, report)
        return report
    except BaseException as error:
        report.update(status="failed", error_type=type(error).__name__, error=str(error))
        save_json(manifest_path, report)
        raise

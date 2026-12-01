"""Check a completed bounded replay against the corresponding historical-run prefix."""

import argparse
import csv
import json
from itertools import islice
from pathlib import Path


def check_prefix(full, replay):
    reference = json.loads((full / "manifest.json").read_text())
    bounded = json.loads((replay / "manifest.json").read_text())
    if bounded["status"] != "complete" or not bounded["max_rounds"]:
        raise ValueError("Expected a completed bounded replay.")
    if not bounded["proposal_replay"] or bounded["generation"]["live_calls_this_run"] != 0:
        raise ValueError("Replay made model calls or lacks a frozen proposal source.")
    for key in ("config", "account", "source_sha256", "train_csv_sha256", "config_sha256"):
        if reference[key] != bounded[key]:
            raise ValueError(f"Replay setting differs: {key}.")
    with (replay / "rounds.jsonl").open() as stream:
        rounds = [json.loads(line) for line in stream]
    with (full / "rounds.jsonl").open() as stream:
        original_rounds = [json.loads(line) for line in islice(stream, len(rounds))]
    if rounds != original_rounds:
        raise ValueError("Replayed round records differ.")
    with (replay / "equity.csv").open() as stream:
        equity = list(csv.DictReader(stream))
    with (full / "equity.csv").open() as stream:
        original_equity = list(islice(csv.DictReader(stream), len(equity)))
    if equity != original_equity:
        raise ValueError("Replayed equity differs.")
    count, terminal_omissions = 0, 0
    with (full / "events.jsonl").open() as original, (replay / "events.jsonl").open() as stream:
        for line in stream:
            event, before = json.loads(line), json.loads(next(original))
            if event["bar"] + 3600 == bounded["final_timestamp"]:
                if event["decisions"]:
                    raise ValueError("Replay generated requests past its exclusive end.")
                terminal_omissions = len(before["decisions"])
                before["decisions"] = []
            if before != event:
                raise ValueError("Replayed executions or decisions differ.")
            count += 1
    return {
        "status": "verified",
        "rounds": len(rounds),
        "equity_rows": len(equity),
        "events": count,
        "live_model_calls": 0,
        "terminal_requests_intentionally_omitted": terminal_omissions,
        "source_sha256": bounded["source_sha256"],
        "replay_output_sha256": bounded["output_sha256"],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("full", type=Path)
    parser.add_argument("replay", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = check_prefix(args.full, args.replay)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({k: v for k, v in result.items() if not k.endswith("sha256")}, indent=2))

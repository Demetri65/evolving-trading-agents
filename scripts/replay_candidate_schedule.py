"""Offline admission ablation using a fixed, previously recorded candidate schedule.

This deliberately holds old proposals fixed even when the new admission decisions
change the population. It is NOT exact prompt replay and NOT a fresh model run.
No model executable or authentication is used. Original cutoffs and hashes must match.
"""

import argparse
import json
from pathlib import Path
from unittest.mock import patch

from trading_game.codex_proposer import proposal_member
from trading_game.data_plan import DataError
from trading_game.experiment import run_experiment
from trading_game.market_data import digest, save_json


def run(args):
    original = json.loads((args.source / "manifest.json").read_text())
    if original["status"] != "complete":
        raise DataError("Candidate source must be a completed experiment.")
    receipts = {}
    for name, expected in original["generation"]["receipt_sha256"].items():
        path = args.source / "proposals" / name
        if digest(path.read_bytes()) != expected:
            raise DataError("Original proposal receipt changed.")
        receipt = json.loads(path.read_text())
        if (
            digest(json.dumps(receipt["request"], sort_keys=True).encode())
            != receipt["request_sha256"]
        ):
            raise DataError("Original request hash mismatch.")
        if (
            receipt.get("response") is not None
            and digest(json.dumps(receipt["response"], sort_keys=True).encode())
            != receipt["response_sha256"]
        ):
            raise DataError("Original response hash mismatch.")
        receipts[receipt["request"]["round"]] = receipt

    class FrozenSchedule:
        def __init__(self, directory, config, *, replay):
            if replay:
                raise DataError("Use the frozen schedule, not --replay-proposals.")
            self.directory = directory
            self.directory.mkdir(exist_ok=False)

        def propose(self, context, *, round_index, screening_cutoff):
            source = receipts[round_index]
            if source["request"]["screening_cutoff"] != screening_cutoff:
                raise DataError("Frozen proposal does not match this information cutoff.")
            request = {
                "protocol": "frozen-candidate-schedule-v1",
                "round": round_index,
                "screening_cutoff": screening_cutoff,
                "source_request_sha256": source["request_sha256"],
                "current_unused_context_sha256": digest(
                    json.dumps(context, sort_keys=True).encode()
                ),
            }
            fingerprint = digest(json.dumps(request, sort_keys=True).encode())
            receipt = {
                "request": request,
                "request_sha256": fingerprint,
                "status": source["status"],
                "call_attempted": False,
                "source_response_sha256": source.get("response_sha256"),
            }
            member = None
            if source["status"] == "proposed":
                member = proposal_member(source["response"])
                receipt.update(
                    response=source["response"],
                    response_sha256=source["response_sha256"],
                    member_id=member.id,
                )
            save_json(self.directory / f"{round_index:04d}-{fingerprint[:16]}.json", receipt)
            return member, {k: v for k, v in receipt.items() if k not in ("request", "response")}

    with patch("trading_game.codex_proposer.CodexProposer", FrozenSchedule):
        report = run_experiment(
            args.dataset, args.policies, args.account, args.experiment, args.output
        )
    note = (
        "Frozen prior-candidate schedule, no model calls. This isolates admission changes "
        "conditional on the recorded proposals; it is not a fresh adaptive AI search or "
        "exact prompt replay. Candidate availability dates are unchanged."
    )
    report["candidate_schedule"] = {
        "source_manifest_sha256": digest((args.source / "manifest.json").read_bytes()),
        "script_sha256": digest(Path(__file__).read_bytes()),
        "interpretation": note,
    }
    path = args.output / "report.md"
    path.write_text("# Frozen-candidate admission ablation\n\n" + note + "\n\n" + path.read_text())
    report["output_sha256"]["report.md"] = digest(path.read_bytes())
    save_json(args.output / "manifest.json", report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--experiment", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, default=Path("data/btc-usd-hourly-v2"))
    parser.add_argument("--policies", type=Path, default=Path("configs/baseline_policies.toml"))
    parser.add_argument("--account", type=Path, default=Path("configs/paper_account.toml"))
    run(parser.parse_args())

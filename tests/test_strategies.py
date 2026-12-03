import csv
import json
import subprocess
import sys
from dataclasses import FrozenInstanceError
from decimal import Decimal
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

from trading_game.data_plan import HOUR, DataError, parse_utc, utc_text
from trading_game.market_data import Candle, fetch_dataset
from trading_game.strategies import Breakout, MeanReversion, TrendFollowing, load_policies
from trading_game.strategy_preview import preview_strategies

START = parse_utc("2024-01-01T00:00:00Z")
ROOT = Path(__file__).resolve().parents[1]
POLICIES = (
    TrendFollowing(2, 3),
    MeanReversion(3, Decimal(2), Decimal(0)),
    Breakout(3, 2),
)


def candles(prices):
    return [
        Candle(START + i * HOUR, Decimal(p), Decimal(p + 1), Decimal(p - 1), Decimal(p), Decimal(5))
        for i, p in enumerate(prices)
    ]


def decision(policy, prices, previous="0"):
    rows = candles(prices)
    return policy.decide(rows, rows[-1].available_at, Decimal(previous))


def test_trend_follows_rise_and_exits_fall_or_tie():
    policy = POLICIES[0]
    assert decision(policy, [100, 101, 102]).target_fraction == 1
    assert decision(policy, [102, 101, 100], "1").target_fraction == 0
    assert decision(policy, [100, 100, 100], "1").target_fraction == 0


def test_mean_reversion_enters_dip_holds_intent_and_exits_recovery():
    policy = POLICIES[1]
    # Prior mean = 100 and population standard deviation = sqrt(2/3).
    assert decision(policy, [99, 100, 101, 98]).target_fraction == 1
    assert decision(policy, [99, 100, 101, 99], "1").target_fraction == 1
    assert decision(policy, [99, 100, 101, 99], "0").target_fraction == 0
    assert decision(policy, [99, 100, 101, 100], "1").target_fraction == 0
    flat = decision(policy, [100, 100, 100, 90], "0.4")
    assert flat.target_fraction == Decimal("0.4")
    assert flat.reason == "zero_reference_variance"


def test_mean_reversion_includes_exact_entry_threshold():
    policy = MeanReversion(2, Decimal(2), Decimal(0))
    # Prior mean = 100, population standard deviation = 1, so 98 is exactly -2 SD.
    assert decision(policy, [99, 101, 98]).target_fraction == 1


def test_breakout_uses_previous_range_not_current_high_and_has_exit():
    policy = POLICIES[2]
    assert decision(policy, [100, 101, 102, 104]).target_fraction == 1
    assert decision(policy, [100, 101, 102, 103]).target_fraction == 0  # Equality is no break.
    assert decision(policy, [100, 101, 102, 102], "1").target_fraction == 1
    assert decision(policy, [100, 101, 102, 99], "1").target_fraction == 0
    assert decision(policy, [100, 101, 102, 100], "1").target_fraction == 1


def test_cost_filter_ignores_small_crossings_but_keeps_meaningful_trend_changes():
    policy = TrendFollowing(2, 3, filter_bps=131)
    assert decision(policy, [100, 101, 102]).target_fraction == 0
    assert decision(policy, [102, 101, 100], "1").target_fraction == 1
    assert decision(policy, [100, 110, 120]).target_fraction == 1
    assert decision(policy, [120, 110, 100], "1").target_fraction == 0
    boundary = TrendFollowing(2, 4, filter_bps=200)
    assert decision(boundary, [98, 98, 102, 102]).target_fraction == 0
    assert decision(boundary, [102, 102, 98, 98], "1").target_fraction == 0


def test_mean_reversion_requires_economic_move_not_only_standard_deviations():
    policy = MeanReversion(2, Decimal(2), Decimal(0), filter_bps=131)
    # Both are exactly -2 SD, but a recovery of 1000/998 - 1 cannot pay the costs.
    assert decision(policy, [999, 1001, 998]).target_fraction == 0
    assert decision(policy, [999, 1001, 998], "1").target_fraction == 1
    assert decision(policy, [99, 101, 98]).target_fraction == 1
    assert decision(policy, [99, 101, 100], "1").target_fraction == 0


def test_breakout_cost_band_damps_small_breaks_in_both_directions():
    policy = Breakout(3, 2, filter_bps=131)
    assert decision(policy, [100, 101, 102, 104]).target_fraction == 0
    assert decision(policy, [100, 101, 102, 106]).target_fraction == 1
    assert decision(policy, [100, 101, 102, 99], "1").target_fraction == 1
    assert decision(policy, [100, 101, 102, 98], "1").target_fraction == 0


@pytest.mark.parametrize("value", [-1, 1001, True, 1.5, "131", Decimal(131)])
@pytest.mark.parametrize("factory", [TrendFollowing, MeanReversion, Breakout])
def test_cost_filters_reject_invalid_parameters(value, factory):
    args = (24, Decimal(2), Decimal(0)) if factory is MeanReversion else (24, 168)
    with pytest.raises(DataError, match="filter_bps"):
        factory(*args, filter_bps=value)


def test_profile_cost_hurdle_covers_exact_modeled_round_trip():
    from trading_game.accounting import PaperConfig

    account = PaperConfig.read(ROOT / "configs/paper_account.toml")
    f, s = account.fee_bps / 10000, account.slippage_bps / 10000
    # Paying for one BTC at entry vs the proceeds from selling it later.
    buy_cost = (1 + s) * (1 + f)
    for policy in load_policies(ROOT / "configs/cost_aware_policies.toml"):
        band = Decimal(policy.filter_bps) / 10000
        assert (1 + band) * (1 - s) * (1 - f) >= buy_cost
        assert (1 + band - Decimal(".0001")) * (1 - s) * (1 - f) < buy_cost
        assert policy.specification()["implementation"] == "baseline-cost-filter-v2"


@pytest.mark.parametrize("policy", POLICIES)
def test_warmup_is_no_decision_not_liquidation(policy):
    rows = candles([100] * (policy.required_history - 1))
    result = policy.decide(rows, rows[-1].available_at, Decimal(1))
    assert not result.ready
    assert result.target_fraction is None
    assert result.reason == "warmup"


@pytest.mark.parametrize("policy", POLICIES)
def test_rejects_future_unfinished_gapped_duplicate_and_reversed_bars(policy):
    rows = candles([100, 101, 102, 103, 104])
    with pytest.raises(DataError, match="completed"):
        policy.decide(rows, rows[-1].available_at - 1)
    for invalid in (rows[:2] + rows[3:], rows + [rows[-1]], list(reversed(rows))):
        with pytest.raises(DataError, match="continuous"):
            policy.decide(invalid, rows[-1].available_at)
    stale = policy.decide(rows, rows[-1].available_at + HOUR)
    assert stale.target_fraction is None
    assert stale.reason == "stale_history"


@pytest.mark.parametrize("target", [Decimal(-1), Decimal("1.01"), Decimal("NaN"), 1.0])
def test_rejects_non_spot_or_invalid_previous_intent(target):
    rows = candles([100, 101, 102])
    with pytest.raises(DataError):
        POLICIES[0].decide(rows, rows[-1].available_at, target)


@pytest.mark.parametrize(
    "factory",
    [
        lambda: TrendFollowing(3, 3),
        lambda: TrendFollowing(True, 24),
        lambda: TrendFollowing(1.5, 24),
        lambda: MeanReversion(1, Decimal(2), Decimal(0)),
        lambda: MeanReversion(24, Decimal(0), Decimal(0)),
        lambda: MeanReversion(24, Decimal(2), Decimal(2)),
        lambda: MeanReversion(24, Decimal("NaN"), Decimal(0)),
        lambda: Breakout(24, 25),
        lambda: Breakout(8761, 24),
    ],
)
def test_invalid_candidate_parameters_are_rejected(factory):
    with pytest.raises(DataError):
        factory()


def test_defaults_are_versioned_immutable_and_ids_track_changes():
    loaded = load_policies(ROOT / "configs/baseline_policies.toml")
    assert [p.required_history for p in loaded] == [168, 25, 169]
    assert loaded[0].policy_id == TrendFollowing(24, 168).policy_id
    assert loaded[0].policy_id != TrendFollowing(12, 168).policy_id
    with pytest.raises(FrozenInstanceError):
        loaded[0].fast_hours = 12


@pytest.mark.parametrize("change", ["unknown", "missing", "boolean_version", "unknown_parameter"])
def test_config_rejects_ambiguous_or_misspelled_settings(tmp_path, change):
    text = (ROOT / "configs/baseline_policies.toml").read_text()
    if change == "unknown":
        text += "\n[other]\nunused = 1\n"
    elif change == "missing":
        text = text.replace("fast_hours = 24", "")
    elif change == "boolean_version":
        text = text.replace("schema_version = 1", "schema_version = true")
    else:
        text = text.replace("fast_hours", "fast_hour")
    path = tmp_path / "bad.toml"
    path.write_text(text)
    with pytest.raises(DataError):
        load_policies(path)


def preview_fixture(tmp_path, tail=100):
    config = tmp_path / "data-plan.toml"
    config.write_text(
        'source = "coinbase_advanced_trade_public"\nproduct = "BTC-USD"\n'
        'granularity = "ONE_HOUR"\ngap_policy = "segment"\n'
        + "\n".join(
            f'[{name}]\nstart = "{utc_text(START + a * HOUR)}"\n'
            f'end = "{utc_text(START + b * HOUR)}"'
            for name, a, b in [("train", 0, 10), ("validation", 10, 12), ("test", 12, 14)]
        )
    )

    def fetch(url):
        query = parse_qs(urlparse(url).query)
        start, end = int(query["start"][0]), int(query["end"][0])
        prices = [100, 101, 102, 103, 104, 105, 106, 107, tail, tail, 500, 500, 800, 800]
        return json.dumps(
            {
                "candles": [
                    {
                        "start": str(c.timestamp),
                        **{
                            k: str(getattr(c, k))
                            for k in ("open", "high", "low", "close", "volume")
                        },
                    }
                    for c in candles(prices)
                    if start <= c.timestamp <= end and c.timestamp != START + 4 * HOUR
                ]
            }
        ).encode()

    dataset = tmp_path / "dataset"
    fetch_dataset(config, dataset, fetch=fetch, pause=lambda _: None)
    policy_config = tmp_path / "policies.toml"
    policy_config.write_text(
        "schema_version = 1\n[trend_following]\nfast_hours = 2\nslow_hours = 3\n"
        "[mean_reversion]\nlookback_hours = 3\nentry_z = 2.0\nexit_z = 0.0\n"
        "[breakout]\nentry_hours = 3\nexit_hours = 2\n"
    )
    return dataset, policy_config


def traces(output, family):
    with (output / f"{family}.csv").open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def test_preview_resets_at_gap_respects_train_boundary_and_is_reproducible(tmp_path):
    dataset, config = preview_fixture(tmp_path)
    before = {p.name: p.read_bytes() for p in (dataset / "splits").iterdir()}
    output = tmp_path / "preview"
    report = preview_strategies(dataset, config, output)
    assert report["status"] == "complete" and report["split"] == "train"
    assert report["segments"] == 2
    for policy in report["policies"]:
        rows = traces(output, policy["family"])
        assert len(rows) == 9
        assert all(parse_utc(r["decision_at"]) <= START + 10 * HOUR for r in rows)
        assert rows[4]["segment_id"] == "1"
        assert rows[4]["ready"] == "false" and rows[4]["target_fraction"] == ""
    repeated = preview_strategies(dataset, config, tmp_path / "repeat")
    assert repeated == report
    assert before == {p.name: p.read_bytes() for p in (dataset / "splits").iterdir()}
    with pytest.raises(FileExistsError):
        preview_strategies(dataset, config, output)


def test_future_price_changes_do_not_change_earlier_decisions(tmp_path):
    outputs = []
    for name, tail in [("rise", 200), ("fall", 50)]:
        directory = tmp_path / name
        directory.mkdir()
        dataset, config = preview_fixture(directory, tail=tail)
        output = directory / "preview"
        preview_strategies(dataset, config, output)
        outputs.append(output)
    for policy in POLICIES:
        assert traces(outputs[0], policy.family)[:7] == traces(outputs[1], policy.family)[:7]


def test_cli_logs_collection_errors_without_traceback_on_stderr(tmp_path):
    log = tmp_path / "collector.log"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "trading_game",
            "collect-data",
            "--config",
            str(tmp_path / "missing.toml"),
            "--log-file",
            str(log),
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 2
    assert "Data error:" in result.stderr
    assert "Traceback" not in result.stderr
    assert "Collection failed" in log.read_text()

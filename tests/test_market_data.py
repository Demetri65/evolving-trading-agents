import json
from datetime import UTC, datetime
from decimal import Decimal
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlparse

import pytest

from trading_game.data_plan import HOUR, DataError, DataPlan, parse_utc, utc_text
from trading_game.market_data import (
    available_history,
    decode_page,
    digest,
    fetch_dataset,
    load_segments,
    load_split,
    parse_candle,
    request_page,
    verify_dataset,
)

START = parse_utc("2024-01-01T00:00:00Z")


def row(timestamp, **updates):
    return {
        "start": str(timestamp),
        "open": "100",
        "high": "102",
        "low": "99",
        "close": "101",
        "volume": "2.5",
        **updates,
    }


def plan_text(hours=6):
    return f'''source = "coinbase_advanced_trade_public"
product = "BTC-USD"
granularity = "ONE_HOUR"
[train]
start = "{utc_text(START)}"
end = "{utc_text(START + (hours - 2) * HOUR)}"
[validation]
start = "{utc_text(START + (hours - 2) * HOUR)}"
end = "{utc_text(START + (hours - 1) * HOUR)}"
[test]
start = "{utc_text(START + (hours - 1) * HOUR)}"
end = "{utc_text(START + hours * HOUR)}"
'''


def fake_fetch(url):
    query = parse_qs(urlparse(url).query)
    start, end = int(query["start"][0]), int(query["end"][0])
    return json.dumps({"candles": [row(t) for t in reversed(range(start, end + 1, HOUR))]}).encode()


def snapshot(tmp_path, fetch=fake_fetch, hours=6, gap_policy="error"):
    config = tmp_path / "plan.toml"
    config.write_text(f'gap_policy = "{gap_policy}"\n' + plan_text(hours), encoding="utf-8")
    output = tmp_path / "snapshot"
    manifest = fetch_dataset(
        config, output, fetch=fetch, pause=lambda _: None, now=datetime(2026, 11, 29, tzinfo=UTC)
    )
    return output, manifest


def test_split_boundaries_and_explicit_test_opt_in(tmp_path):
    output, manifest = snapshot(tmp_path)
    assert manifest["status"] == "complete"
    assert [s["rows"] for s in manifest["splits"].values()] == [4, 1, 1]
    train = load_split(output, "train")
    validation = load_split(output, "validation")
    assert train[-1].timestamp == START + 3 * HOUR
    assert validation[0].timestamp == START + 4 * HOUR
    with pytest.raises(DataError, match="reserved"):
        load_split(output, "test")
    assert load_split(output, "test", allow_test=True)[0].timestamp == START + 5 * HOUR


def test_incomplete_hour_is_not_visible_to_policy():
    candle = parse_candle(row(START))
    assert available_history([candle], START) == []
    assert available_history([candle], START + HOUR - 1) == []
    assert available_history([candle], START + HOUR) == [candle]


def test_pagination_has_no_boundary_loss(tmp_path):
    requests = []

    def fetch(url):
        requests.append(parse_qs(urlparse(url).query))
        return fake_fetch(url)

    output, manifest = snapshot(tmp_path, fetch=fetch, hours=352)
    assert len(requests) == 2
    assert int(requests[0]["end"][0]) + 1 == int(requests[1]["start"][0])
    assert sum(s["rows"] for s in manifest["splits"].values()) == 352
    verify_dataset(output)


def test_order_duplicates_and_out_of_window_rows():
    body = json.dumps(
        {"candles": [row(START + HOUR), row(START), row(START), row(START - HOUR)]}
    ).encode()
    candles, duplicates, outside = decode_page(body, START, START + 2 * HOUR)
    assert [c.timestamp for c in candles] == [START, START + HOUR]
    assert (duplicates, outside) == (1, 1)
    with pytest.raises(DataError, match="Conflicting duplicate"):
        decode_page(
            json.dumps({"candles": [row(START), row(START, close="100")]}).encode(),
            START,
            START + HOUR,
        )


@pytest.mark.parametrize(
    "updates",
    [
        {"open": "NaN"},
        {"close": "Infinity"},
        {"volume": "-1"},
        {"low": "0"},
        {"high": "99"},
        {"close": "103"},
        {"open": "1e400"},
        {"low": "1e-400"},
        {"start": str(START + 1)},
        {"start": "1704067200.5"},
        {"open": True},
    ],
)
def test_invalid_market_rows_are_rejected(updates):
    with pytest.raises(DataError):
        parse_candle(row(START, **updates))


def test_zero_volume_is_preserved():
    assert parse_candle(row(START, volume="0")).volume == Decimal(0)


def test_gap_is_recorded_and_never_filled(tmp_path):
    def fetch(url):
        payload = json.loads(fake_fetch(url))
        payload["candles"] = [r for r in payload["candles"] if int(r["start"]) != START + HOUR]
        return json.dumps(payload).encode()

    output, manifest = snapshot(tmp_path, fetch=fetch)
    assert manifest["status"] == "incomplete"
    assert manifest["splits"]["train"]["rows"] == 3
    assert manifest["splits"]["train"]["missing_ranges"] == [
        {"start": utc_text(START + HOUR), "end": utc_text(START + 2 * HOUR), "hours": 1}
    ]
    with pytest.raises(DataError, match="not complete"):
        load_split(output, "train")


def test_approved_gaps_are_explicit_segments_not_continuous_returns(tmp_path):
    def fetch(url):
        payload = json.loads(fake_fetch(url))
        payload["candles"] = [r for r in payload["candles"] if int(r["start"]) != START + HOUR]
        return json.dumps(payload).encode()

    output, manifest = snapshot(tmp_path, fetch=fetch, gap_policy="segment")
    assert manifest["status"] == "complete_with_gaps"
    assert manifest["splits"]["train"]["missing_hours"] == 1
    assert [s["rows"] for s in manifest["splits"]["train"]["segments"]] == [1, 2]
    verify_dataset(output)
    segments = load_segments(output, "train")
    assert [[c.timestamp for c in part] for part in segments] == [
        [START],
        [START + 2 * HOUR, START + 3 * HOUR],
    ]
    with pytest.raises(DataError, match="contains gaps"):
        load_split(output, "train")
    with pytest.raises(DataError, match="must not bridge"):
        available_history(segments[0] + segments[1], START + 4 * HOUR)
    assert available_history(segments[1], START + 3 * HOUR) == [segments[1][0]]
    with pytest.raises(DataError, match="reserved"):
        load_segments(output, "test")


def test_an_entire_missing_split_remains_unusable(tmp_path):
    def fetch(url):
        payload = json.loads(fake_fetch(url))
        payload["candles"] = [r for r in payload["candles"] if int(r["start"]) >= START + 4 * HOUR]
        return json.dumps(payload).encode()

    output, manifest = snapshot(tmp_path, fetch=fetch, gap_policy="segment")
    assert manifest["status"] == "incomplete"
    with pytest.raises(DataError, match="not complete"):
        load_segments(output, "train")


def test_csv_segment_labels_are_verified(tmp_path):
    output, manifest = snapshot(tmp_path)
    path = output / "splits/train.csv"
    path.write_text(path.read_text().replace("\n0,", "\n1,"), encoding="utf-8")
    manifest["splits"]["train"]["sha256"] = digest(path.read_bytes())
    (output / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(DataError, match="segment IDs"):
        verify_dataset(output)


def test_unknown_gap_policy_is_rejected():
    with pytest.raises(DataError, match="gap_policy"):
        DataPlan.from_text('gap_policy = "fill"\n' + plan_text())


@pytest.mark.parametrize("relative", ["raw/0000.json", "splits/train.csv", "plan.toml"])
def test_changed_snapshot_files_fail_verification(tmp_path, relative):
    output, _ = snapshot(tmp_path)
    path = output / relative
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(DataError, match="[Cc]hecksum mismatch"):
        verify_dataset(output)


def test_existing_snapshot_is_not_overwritten(tmp_path):
    output, _ = snapshot(tmp_path)
    before = (output / "manifest.json").read_bytes()
    with pytest.raises(FileExistsError):
        snapshot(tmp_path)
    assert (output / "manifest.json").read_bytes() == before


def test_normalized_data_must_match_original_responses(tmp_path):
    output, manifest = snapshot(tmp_path)
    path = output / "splits/train.csv"
    path.write_text(path.read_text().replace(",101,", ",100,"), encoding="utf-8")
    manifest["splits"]["train"]["sha256"] = digest(path.read_bytes())
    (output / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(DataError, match="does not match original"):
        verify_dataset(output)


def test_teammates_can_check_matching_fingerprints(tmp_path):
    output, manifest = snapshot(tmp_path)
    reference = tmp_path / "reference.json"
    reference.write_text(json.dumps(manifest), encoding="utf-8")
    verify_dataset(output, reference)
    manifest["splits"]["test"]["sha256"] = "different"
    reference.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(DataError, match="differs from the reference"):
        verify_dataset(output, reference)


def test_failed_response_preserves_raw_evidence(tmp_path):
    with pytest.raises(DataError, match="candles list"):
        snapshot(tmp_path, fetch=lambda _: b'{"message":"unexpected response"}')
    output = tmp_path / "snapshot"
    assert (output / "raw/0000.json").exists()
    assert json.loads((output / "manifest.json").read_text())["status"] == "failed"


@pytest.mark.parametrize(
    "change",
    [
        lambda s: s.replace('granularity = "ONE_HOUR"', 'granularity = "ONE_MINUTE"'),
        lambda s: s.replace('product = "BTC-USD"', 'product = "BTC-USDT"'),
        lambda s: s.replace("[train]", "extra = 1\n[train]"),
        lambda s: s.replace("2024-01-01T04:00:00Z", "2024-01-01T04:30:00Z"),
        lambda s: s.replace(
            '[validation]\nstart = "2024-01-01T04:00:00Z"',
            '[validation]\nstart = "2024-01-01T03:00:00Z"',
        ),
    ],
)
def test_invalid_plan_is_rejected(change):
    with pytest.raises(DataError):
        DataPlan.from_text(change(plan_text()))


def test_future_or_unfinished_candles_are_rejected_before_output(tmp_path):
    config = tmp_path / "plan.toml"
    config.write_text(plan_text(), encoding="utf-8")
    with pytest.raises(DataError, match="unfinished or future"):
        fetch_dataset(
            config,
            tmp_path / "snapshot",
            fetch=fake_fetch,
            now=datetime(2024, 1, 1, 5, 59, tzinfo=UTC),
        )
    assert not (tmp_path / "snapshot").exists()


def test_retries_rate_limit_but_not_client_error(monkeypatch):
    attempts, delays = [], []

    def rate_limited(*args, **kwargs):
        attempts.append(1)
        raise HTTPError("https://example.test", 429, "limited", {"Retry-After": "2"}, None)

    monkeypatch.setattr("trading_game.market_data.urlopen", rate_limited)
    monkeypatch.setattr("trading_game.market_data.time.sleep", delays.append)
    with pytest.raises(DataError, match="four attempts"):
        request_page("https://example.test")
    assert len(attempts) == 4
    assert delays == [2, 2, 4]

    def forbidden(*args, **kwargs):
        raise HTTPError("https://example.test", 403, "forbidden", {}, None)

    monkeypatch.setattr("trading_game.market_data.urlopen", forbidden)
    with pytest.raises(DataError, match="HTTP 403"):
        request_page("https://example.test")
    assert delays == [2, 2, 4]

import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlparse

import pytest

from trading_game.collector import collection_status, sync_history
from trading_game.data_plan import HOUR, DataError, parse_utc, utc_text

START = parse_utc("2026-11-01T00:00:00Z")


def clock(hours, seconds=120):
    return lambda: datetime.fromtimestamp(START + hours * HOUR + seconds, UTC)


def response(url, *, skip=(), close="101"):
    query = parse_qs(urlparse(url).query)
    start, end = int(query["start"][0]), int(query["end"][0])
    return json.dumps(
        {
            "candles": [
                {
                    "start": str(t),
                    "open": "100",
                    "high": "102",
                    "low": "99",
                    "close": close,
                    "volume": "2.5",
                }
                for t in reversed(range(start, end + 1, HOUR))
                if t not in skip
            ]
        }
    ).encode()


def sync(database, hours, fetch=response, seconds=120):
    return sync_history(
        database, START, fetch=fetch, pause=lambda _: None, clock=clock(hours, seconds)
    )


def test_incremental_restart_dedup_and_no_unfinished_hour(tmp_path):
    db = tmp_path / "history.sqlite3"
    first = sync(db, 3, seconds=119)
    assert first["rows"] == 2  # Wait until two minutes after the third hour closes.
    second = sync(db, 3)
    assert second["rows"] == 3
    assert second["added"] == 1
    assert second["latest_candle_start"] == utc_text(START + 2 * HOUR)
    unchanged = sync(db, 3)
    assert unchanged["requests_this_run"] == 0
    assert unchanged["added"] == 0
    # A new invocation after downtime picks up the hours that elapsed.
    resumed = sync(db, 30)
    assert resumed["rows"] == 30
    assert resumed["added"] == 27
    assert resumed["missing_hours"] == 0


def test_failed_page_keeps_progress_and_resumes_at_overlap(tmp_path):
    db = tmp_path / "history.sqlite3"
    calls = []

    def fail_second(url):
        calls.append(url)
        if len(calls) == 2:
            raise DataError("Temporary network failure")
        return response(url)

    with pytest.raises(DataError, match="network"):
        sync(db, 705, fetch=fail_second)
    status = collection_status(db)
    assert status["rows"] == 350
    assert status["last_success_at"] is None
    assert status["requested_through_exclusive"] == utc_text(START + 350 * HOUR)
    resumed_calls = []

    def fetch(url):
        resumed_calls.append(parse_qs(urlparse(url).query))
        return response(url)

    resumed = sync(db, 705, fetch=fetch)
    assert int(resumed_calls[0]["start"][0]) == START + 326 * HOUR
    assert int(resumed_calls[0]["end"][0]) + 1 == int(resumed_calls[1]["start"][0])
    assert resumed["rows"] == 705
    assert resumed["added"] == 355
    assert resumed["saved_responses"] == 3


def test_gaps_remain_segments_and_late_arrivals_have_actual_receipt_time(tmp_path):
    db = tmp_path / "history.sqlite3"
    first = sync(db, 4, fetch=lambda url: response(url, skip=(START + HOUR,)))
    assert first["rows"] == 3
    assert first["missing_hours"] == 1
    assert [segment["rows"] for segment in first["segments"]] == [1, 2]
    assert first["missing_ranges"] == [
        {"start": utc_text(START + HOUR), "end": utc_text(START + 2 * HOUR), "hours": 1}
    ]
    second = sync(db, 4, seconds=420)
    assert second["rows"] == 4
    assert second["missing_hours"] == 0
    assert second["added"] == 1
    with closing(sqlite3.connect(db)) as connection:
        observed = connection.execute(
            "SELECT r.received_at FROM candles c JOIN requests r ON c.first_request = r.id "
            "WHERE timestamp = ?",
            (START + HOUR,),
        ).fetchone()[0]
    assert observed == clock(4, 420)().isoformat()


def test_old_missing_records_are_rechecked_daily(tmp_path):
    db = tmp_path / "history.sqlite3"

    def omit(url):
        return response(url, skip=(START + HOUR,))

    assert sync(db, 60, fetch=omit)["missing_hours"] == 1
    assert sync(db, 61)["missing_hours"] == 1  # Outside the rolling 24-hour overlap.
    recovered = sync(db, 84)
    assert recovered["missing_hours"] == 0
    assert recovered["rows"] == 84
    assert recovered["requests_this_run"] == 2  # New history plus the old hole.


def test_empty_page_advances_attempted_window_but_is_retried(tmp_path):
    db = tmp_path / "history.sqlite3"
    first = sync(db, 3, fetch=lambda _: b'{"candles": []}')
    assert first["rows"] == 0
    assert first["missing_hours"] == 3
    assert first["segments"] == []
    assert sync(db, 3)["rows"] == 3


def test_revised_source_values_are_audited_without_rewriting_first_observation(tmp_path):
    db = tmp_path / "history.sqlite3"
    sync(db, 2)
    revised = sync(db, 3, fetch=lambda url: response(url, close="100"))
    assert revised["source_revisions"] == 2
    assert sync(db, 4, fetch=lambda url: response(url, close="100"))["source_revisions"] == 2
    with closing(sqlite3.connect(db)) as connection:
        assert (
            connection.execute(
                "SELECT close FROM candles WHERE timestamp = ?", (START,)
            ).fetchone()[0]
            == "101"
        )
        bodies = connection.execute(
            "SELECT body FROM requests WHERE id IN (SELECT request_id FROM revisions)"
        ).fetchall()
        assert len(bodies) == 1
        assert all(r["close"] == "100" for r in json.loads(bodies[0][0])["candles"])


def test_bad_response_is_preserved_without_advancing_cursor(tmp_path):
    db = tmp_path / "history.sqlite3"
    with pytest.raises(DataError, match="invalid JSON"):
        sync(db, 2, fetch=lambda _: b"broken response")
    status = collection_status(db)
    assert status["rows"] == 0
    assert status["saved_responses"] == 1
    assert status["requested_through_exclusive"] == utc_text(START)
    assert sync(db, 2)["rows"] == 2


def test_refuses_changed_start_or_backwards_clock(tmp_path):
    db = tmp_path / "history.sqlite3"
    sync(db, 3)
    with pytest.raises(DataError, match="start does not match"):
        sync_history(db, START + HOUR, clock=clock(4))
    with pytest.raises(DataError, match="clock is behind"):
        sync(db, 2)
    with pytest.raises(DataError, match="later than"):
        sync(db, 0, seconds=0)
    assert collection_status(db)["rows"] == 3


def test_status_is_read_only_and_does_not_create_missing_database(tmp_path):
    db = tmp_path / "missing.sqlite3"
    with pytest.raises(sqlite3.OperationalError):
        collection_status(db)
    assert not db.exists()

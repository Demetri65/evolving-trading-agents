"""Incremental public BTC-USD history, separate from frozen research snapshots."""

import json
import logging
import sqlite3
import time
from contextlib import closing
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

from trading_game.data_plan import HOUR, SOURCE, DataError, utc_text
from trading_game.market_data import (
    FIELDS,
    PAGE_SIZE,
    decode_page,
    digest,
    missing_ranges,
    page_url,
    parse_candle,
    request_page,
    segment_records,
)

FINALIZATION_DELAY = 120
OVERLAP = 24 * HOUR


def connect(database: Path) -> sqlite3.Connection:
    database.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize(connection: sqlite3.Connection, start: int) -> None:
    if start < 0 or start % HOUR:
        raise DataError("Collection must start at a whole UTC hour.")
    with connection:
        connection.execute("CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT)")
        expected = {"schema": "1", "source": SOURCE, "start": str(start)}
        for key, value in expected.items():
            connection.execute("INSERT OR IGNORE INTO metadata VALUES (?, ?)", (key, value))
            if (
                connection.execute("SELECT value FROM metadata WHERE key = ?", (key,)).fetchone()[0]
                != value
            ):
                raise DataError(f"Collector database {key} does not match this configuration.")
        connection.execute(
            "CREATE TABLE IF NOT EXISTS requests (id INTEGER PRIMARY KEY, url TEXT NOT NULL, "
            "received_at TEXT NOT NULL, sha256 TEXT NOT NULL, body BLOB NOT NULL)"
        )
        connection.execute(
            "CREATE TABLE IF NOT EXISTS candles (timestamp INTEGER PRIMARY KEY, "
            "open TEXT, high TEXT, low TEXT, close TEXT, volume TEXT, "
            "first_request INTEGER NOT NULL REFERENCES requests(id))"
        )
        connection.execute(
            "CREATE TABLE IF NOT EXISTS revisions (timestamp INTEGER, sha256 TEXT, "
            "request_id INTEGER NOT NULL REFERENCES requests(id), PRIMARY KEY(timestamp, sha256))"
        )
        connection.execute(
            "INSERT OR IGNORE INTO metadata VALUES ('requested_through', ?)", (str(start),)
        )
        connection.execute("INSERT OR IGNORE INTO metadata VALUES ('gap_recheck_at', '0')")


def metadata(connection: sqlite3.Connection) -> dict[str, str]:
    return dict(connection.execute("SELECT key, value FROM metadata"))


def absent(connection: sqlite3.Connection, start: int, end: int) -> list[int]:
    observed = {
        row[0]
        for row in connection.execute(
            "SELECT timestamp FROM candles WHERE timestamp >= ? AND timestamp < ?", (start, end)
        )
    }
    return [timestamp for timestamp in range(start, end, HOUR) if timestamp not in observed]


def windows(timestamps: list[int]) -> list[tuple[int, int]]:
    """Group missing hours into contiguous requests of at most 350 hours."""
    result = []
    for timestamp in timestamps:
        if result and result[-1][1] == timestamp and timestamp - result[-1][0] < PAGE_SIZE * HOUR:
            result[-1] = (result[-1][0], timestamp + HOUR)
        else:
            result.append((timestamp, timestamp + HOUR))
    return result


def store_page(connection, start, end, *, fetch, clock, advance) -> int:
    url = page_url(start, end)
    body = fetch(url)
    received_at = clock().isoformat()
    # Save even a malformed response for diagnosis. No cursor advances until validation succeeds.
    with connection:
        request_id = connection.execute(
            "INSERT INTO requests (url, received_at, sha256, body) VALUES (?, ?, ?, ?)",
            (url, received_at, digest(body), body),
        ).lastrowid
    candles, _, _ = decode_page(body, start, end)
    added = 0
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        for candle in candles:
            values = tuple(format(getattr(candle, field), "f") for field in FIELDS)
            old = connection.execute(
                "SELECT timestamp, open, high, low, close, volume FROM candles WHERE timestamp = ?",
                (candle.timestamp,),
            ).fetchone()
            if old is None:
                connection.execute(
                    "INSERT INTO candles VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (candle.timestamp, *values, request_id),
                )
                added += 1
            elif parse_candle({"start": old["timestamp"], **dict(old)}) != candle:
                # Keep the first observed values. Audit revised source values instead of
                # silently changing what a future shadow-trading policy could have seen.
                fingerprint = digest(json.dumps(candle.csv_row(), sort_keys=True).encode())
                connection.execute(
                    "INSERT OR IGNORE INTO revisions VALUES (?, ?, ?)",
                    (candle.timestamp, fingerprint, request_id),
                )
        if advance:
            connection.execute(
                "UPDATE metadata SET value = CAST(MAX(CAST(value AS INTEGER), ?) AS TEXT) "
                "WHERE key = 'requested_through'",
                (end,),
            )
    return added


def sync_history(
    database: Path,
    start: int,
    *,
    fetch=request_page,
    pause=time.sleep,
    clock=lambda: datetime.now(UTC),
) -> dict:
    now = clock()
    if now.tzinfo is None:
        raise DataError("Collection clock must be timezone aware.")
    # Leave two minutes after closing for publication. Actual receipt time is also recorded.
    end = (int(now.timestamp()) - FINALIZATION_DELAY) // HOUR * HOUR
    if start > end:
        raise DataError("Collection start is later than the latest eligible completed hour.")
    with closing(connect(database)) as connection:
        initialize(connection, start)
        state = metadata(connection)
        cursor = int(state["requested_through"])
        if cursor > end:
            raise DataError("System clock is behind the saved collection cursor.")
        recent_start = max(start, cursor - OVERLAP)
        tasks = []
        if cursor < end or absent(connection, recent_start, cursor):
            tasks.extend(
                (a, min(a + PAGE_SIZE * HOUR, end), True)
                for a in range(recent_start, end, PAGE_SIZE * HOUR)
            )
        recheck_due = int(now.timestamp()) - int(state["gap_recheck_at"]) >= 24 * HOUR
        if recheck_due:
            tasks.extend((a, b, False) for a, b in windows(absent(connection, start, recent_start)))
        added = 0
        for index, (a, b, advance) in enumerate(tasks):
            if index:
                pause(1.0)
            added += store_page(connection, a, b, fetch=fetch, clock=clock, advance=advance)
        with connection:
            connection.execute(
                "INSERT OR REPLACE INTO metadata VALUES ('last_success_at', ?)",
                (clock().isoformat(),),
            )
            if recheck_due:
                connection.execute(
                    "UPDATE metadata SET value = ? WHERE key = 'gap_recheck_at'",
                    (str(int(now.timestamp())),),
                )
        report = status_from_connection(connection)
        report.update(added=added, requests_this_run=len(tasks))
        return report


def status_from_connection(connection: sqlite3.Connection) -> dict:
    state = metadata(connection)
    start, end = int(state["start"]), int(state["requested_through"])
    candles = [
        parse_candle({"start": row["timestamp"], **dict(row)})
        for row in connection.execute("SELECT * FROM candles ORDER BY timestamp")
    ]
    missing = absent(connection, start, end)
    return {
        "source": SOURCE,
        "product": "BTC-USD",
        "granularity": "ONE_HOUR",
        "start": utc_text(start),
        "requested_through_exclusive": utc_text(end),
        "latest_candle_start": utc_text(candles[-1].timestamp) if candles else None,
        "rows": len(candles),
        "missing_hours": len(missing),
        "missing_ranges": missing_ranges(missing),
        "segments": segment_records(candles),
        "source_revisions": connection.execute("SELECT COUNT(*) FROM revisions").fetchone()[0],
        "saved_responses": connection.execute("SELECT COUNT(*) FROM requests").fetchone()[0],
        "last_success_at": state.get("last_success_at"),
    }


def collection_status(database: Path) -> dict:
    # Read-only URI prevents a typo from creating a new, empty database.
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        with connection:
            connection.execute("BEGIN")
            return status_from_connection(connection)


def collection_logger(path: Path) -> logging.Logger:
    path.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("trading_game.collector")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    if not logger.handlers:
        handler = RotatingFileHandler(path, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logger.addHandler(handler)
    return logger

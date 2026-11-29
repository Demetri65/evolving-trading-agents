"""Public historical candles, auditable snapshots, and guarded split loading.

No orders, account endpoints, credentials, strategy fitting, or trading results.
"""

import csv
import hashlib
import json
import math
import platform
import subprocess
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from trading_game.data_plan import (
    DOCUMENTATION,
    ENDPOINT,
    HOUR,
    SOURCE,
    DataError,
    DataPlan,
    utc_text,
)

FIELDS = ("open", "high", "low", "close", "volume")
CSV_FIELDS = ("timestamp", "available_at", *FIELDS)
PAGE_SIZE = 350


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def save_json(path: Path, value: object) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


@dataclass(frozen=True)
class Candle:
    timestamp: int
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal

    @property
    def available_at(self) -> int:
        # OHLCV for an hour cannot be observed at that hour's opening timestamp.
        return self.timestamp + HOUR

    def csv_row(self) -> dict[str, str]:
        return {
            "timestamp": utc_text(self.timestamp),
            "available_at": utc_text(self.available_at),
            **{field: format(getattr(self, field), "f") for field in FIELDS},
        }


def parse_candle(row: object) -> Candle:
    if not isinstance(row, dict) or not {"start", *FIELDS} <= row.keys():
        raise DataError("A candle is missing required fields.")
    timestamp_text = str(row["start"])
    if not timestamp_text.isascii() or not timestamp_text.isdigit():
        raise DataError("Candle start must be an integer Unix timestamp.")
    timestamp = int(timestamp_text)
    if timestamp % HOUR:
        raise DataError("Candle timestamp is not aligned to a UTC hour.")
    values = {}
    for field in FIELDS:
        try:
            number = Decimal(str(row[field]))
        except InvalidOperation as error:
            raise DataError(f"Invalid {field} at {timestamp}.") from error
        if not number.is_finite() or not math.isfinite(float(number)):
            raise DataError(f"Nonfinite or out-of-range {field} at {timestamp}.")
        if (field != "volume" and number <= 0) or (field == "volume" and number < 0):
            raise DataError(f"Invalid sign for {field} at {timestamp}.")
        if number != 0 and float(number) == 0:
            raise DataError(f"{field} is too small to represent at {timestamp}.")
        values[field] = number
    if not (
        values["low"] <= values["open"] <= values["high"]
        and values["low"] <= values["close"] <= values["high"]
    ):
        raise DataError(f"Inconsistent open/high/low/close at {timestamp}.")
    return Candle(timestamp=timestamp, **values)


def page_url(start: int, end: int) -> str:
    # Ask through the last second of the half-open window. Coinbase can include
    # a candle at its `end`; a boundary candle must not consume the 350-row limit.
    return (
        ENDPOINT
        + "?"
        + urlencode({"start": start, "end": end - 1, "granularity": "ONE_HOUR", "limit": PAGE_SIZE})
    )


def request_page(url: str) -> bytes:
    request = Request(url, headers={"User-Agent": "evolving-trading-agents/0.1 research-data"})
    for attempt in range(4):
        delay = 2**attempt
        try:
            with urlopen(request, timeout=30) as response:
                body = response.read(2_000_001)
            if len(body) > 2_000_000:
                raise DataError("Unexpectedly large candle response.")
            return body
        except HTTPError as error:
            if error.code != 429 and not 500 <= error.code < 600:
                raise DataError(f"Coinbase returned HTTP {error.code} for {url}.") from error
            retry_after = error.headers.get("Retry-After", "")
            if retry_after.isdigit():
                delay = max(delay, min(int(retry_after), 60))
        except (URLError, TimeoutError):
            pass
        if attempt < 3:
            time.sleep(delay)
    raise DataError(f"Coinbase request failed after four attempts: {url}")


def decode_page(body: bytes, start: int, end: int) -> tuple[list[Candle], int, int]:
    try:
        payload = json.loads(body)
    except (ValueError, UnicodeDecodeError) as error:
        raise DataError("Coinbase returned invalid JSON.") from error
    if not isinstance(payload, dict) or not isinstance(payload.get("candles"), list):
        raise DataError("Coinbase response must contain a candles list.")
    candles = {}
    duplicates = outside = 0
    for row in payload["candles"]:
        candle = parse_candle(row)
        if not start <= candle.timestamp < end:
            outside += 1
            continue
        previous = candles.get(candle.timestamp)
        if previous is not None:
            if candle != previous:
                raise DataError(f"Conflicting duplicate candle at {utc_text(candle.timestamp)}.")
            duplicates += 1
        candles[candle.timestamp] = candle
    return sorted(candles.values(), key=lambda candle: candle.timestamp), duplicates, outside


def missing_ranges(missing: list[int]) -> list[dict[str, object]]:
    ranges = []
    for timestamp in missing:
        if ranges and ranges[-1]["end_timestamp"] == timestamp:
            ranges[-1]["end_timestamp"] += HOUR
            ranges[-1]["hours"] += 1
        else:
            ranges.append(
                {"start_timestamp": timestamp, "end_timestamp": timestamp + HOUR, "hours": 1}
            )
    return [
        {
            "start": utc_text(item["start_timestamp"]),
            "end": utc_text(item["end_timestamp"]),
            "hours": item["hours"],
        }
        for item in ranges
    ]


def write_csv(path: Path, candles: list[Candle]) -> None:
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=CSV_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(candle.csv_row() for candle in candles)


def fetch_dataset(
    config_path: Path,
    output: Path,
    *,
    fetch=request_page,
    pause=time.sleep,
    now: datetime | None = None,
) -> dict:
    plan = DataPlan.read(config_path)
    now = now or datetime.now(UTC)
    if now.tzinfo is None or plan.end > int(now.timestamp()) // HOUR * HOUR:
        raise DataError("The plan includes an unfinished or future hourly candle.")
    output.mkdir(parents=True, exist_ok=False)
    (output / "raw").mkdir()
    (output / "splits").mkdir()
    config_bytes = plan.source_text.encode("utf-8")
    (output / "plan.toml").write_bytes(config_bytes)
    revision = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=Path(__file__).resolve().parent,
        capture_output=True,
        text=True,
        check=False,
    )
    manifest = {
        "schema_version": 1,
        "status": "fetching",
        "source": SOURCE,
        "endpoint": ENDPOINT,
        "documentation": DOCUMENTATION,
        "product": "BTC-USD",
        "granularity": "ONE_HOUR",
        "timezone": "UTC",
        "started_at": now.isoformat(),
        "python": platform.python_version(),
        "git_revision": revision.stdout.strip() if revision.returncode == 0 else None,
        "plan_sha256": digest(config_bytes),
        "pipeline_sha256": digest(Path(__file__).read_bytes()),
        "data_plan_code_sha256": digest(Path(__file__).with_name("data_plan.py").read_bytes()),
        "pages": [],
        "splits": {},
        "availability": "Hourly OHLCV is available at timestamp + 3600 seconds, never at the open.",
        "test_use": "Reserved historical holdout; quality checks only until evaluation is frozen.",
    }
    manifest_path = output / "manifest.json"
    save_json(manifest_path, manifest)
    try:
        all_candles = []
        starts = range(plan.start, plan.end, PAGE_SIZE * HOUR)
        for index, start in enumerate(starts):
            if index:
                pause(1.0)
            end = min(start + PAGE_SIZE * HOUR, plan.end)
            url = page_url(start, end)
            body = fetch(url)
            relative = f"raw/{index:04d}.json"
            (output / relative).write_bytes(body)
            page = {
                "path": relative,
                "url": url,
                "sha256": digest(body),
                "retrieved_at": datetime.now(UTC).isoformat(),
            }
            manifest["pages"].append(page)
            candles, duplicates, outside = decode_page(body, start, end)
            page.update(rows=len(candles), identical_duplicates=duplicates, outside_window=outside)
            all_candles.extend(candles)
            save_json(manifest_path, manifest)
            if (index + 1) % 10 == 0 or index + 1 == len(starts):
                print(f"Downloaded {index + 1}/{len(starts)} pages", flush=True)
        all_candles.sort(key=lambda candle: candle.timestamp)
        for period in plan.periods:
            rows = [c for c in all_candles if period.start <= c.timestamp < period.end]
            observed = {c.timestamp for c in rows}
            missing = sorted(set(range(period.start, period.end, HOUR)) - observed)
            relative = f"splits/{period.name}.csv"
            write_csv(output / relative, rows)
            manifest["splits"][period.name] = {
                "start": utc_text(period.start),
                "end_exclusive": utc_text(period.end),
                "rows": len(rows),
                "expected_rows": (period.end - period.start) // HOUR,
                "missing_hours": len(missing),
                "missing_ranges": missing_ranges(missing),
                "zero_volume_hours": sum(c.volume == 0 for c in rows),
                "path": relative,
                "sha256": digest((output / relative).read_bytes()),
            }
        manifest["status"] = (
            "incomplete"
            if any(s["missing_hours"] for s in manifest["splits"].values())
            else "complete"
        )
        manifest["finished_at"] = datetime.now(UTC).isoformat()
        save_json(manifest_path, manifest)
        return manifest
    except BaseException as error:
        manifest.update(
            status="failed",
            error_type=type(error).__name__,
            error=str(error),
            finished_at=datetime.now(UTC).isoformat(),
        )
        save_json(manifest_path, manifest)
        raise


def verify_dataset(output: Path, reference: Path | None = None) -> dict:
    """Verify bytes, periods, row validity, and continuity without reporting prices or returns."""
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("schema_version") != 1 or manifest.get("status") != "complete":
        raise DataError("Dataset is not complete. Inspect manifest.json before using it.")
    plan_bytes = (output / "plan.toml").read_bytes()
    if digest(plan_bytes) != manifest["plan_sha256"]:
        raise DataError("Data plan checksum mismatch.")
    plan = DataPlan.from_text(plan_bytes.decode("utf-8"))
    if (manifest["source"], manifest["endpoint"], manifest["product"], manifest["granularity"]) != (
        SOURCE,
        ENDPOINT,
        "BTC-USD",
        "ONE_HOUR",
    ):
        raise DataError("Manifest source does not match this data protocol.")
    starts = range(plan.start, plan.end, PAGE_SIZE * HOUR)
    if len(manifest["pages"]) != len(starts):
        raise DataError("Missing raw request records.")
    raw_candles = []
    for start, page in zip(starts, manifest["pages"], strict=True):
        path = Path(page["path"])
        if path.parent != Path("raw") or path.suffix != ".json":
            raise DataError("Invalid raw-page path in manifest.")
        body = (output / path).read_bytes()
        if digest(body) != page["sha256"]:
            raise DataError(f"Raw-page checksum mismatch: {path}")
        end = min(start + PAGE_SIZE * HOUR, plan.end)
        if page["url"] != page_url(start, end):
            raise DataError("Raw request windows do not match the data plan.")
        raw_candles.extend(decode_page(body, start, end)[0])
    for period in plan.periods:
        info = manifest["splits"][period.name]
        path = output / "splits" / f"{period.name}.csv"
        if digest(path.read_bytes()) != info["sha256"]:
            raise DataError(f"Checksum mismatch for {period.name}.")
        rows = read_csv(path)
        if [c.timestamp for c in rows] != list(range(period.start, period.end, HOUR)):
            raise DataError(
                f"Missing, duplicate, unsorted, or out-of-period rows in {period.name}."
            )
        if info["rows"] != len(rows) or info["expected_rows"] != len(rows):
            raise DataError(f"Row count mismatch for {period.name}.")
        if rows != [c for c in raw_candles if period.start <= c.timestamp < period.end]:
            raise DataError(f"CSV does not match original Coinbase responses for {period.name}.")
        if (info["start"], info["end_exclusive"], info["missing_hours"]) != (
            utc_text(period.start),
            utc_text(period.end),
            0,
        ):
            raise DataError(f"Split metadata mismatch for {period.name}.")
    if reference is not None:
        expected = json.loads(reference.read_text(encoding="utf-8"))
        if expected["plan_sha256"] != manifest["plan_sha256"] or any(
            expected["splits"][name]["sha256"] != manifest["splits"][name]["sha256"]
            for name in ("train", "validation", "test")
        ):
            raise DataError(
                "Snapshot differs from the reference. Investigate before combining results."
            )
    return manifest


def read_csv(path: Path) -> list[Candle]:
    from trading_game.data_plan import parse_utc

    with path.open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != list(CSV_FIELDS):
            raise DataError("Unexpected candle CSV columns.")
        rows = []
        for row in reader:
            candle = parse_candle(
                {"start": parse_utc(row["timestamp"]), **{f: row[f] for f in FIELDS}}
            )
            if parse_utc(row["available_at"]) != candle.available_at:
                raise DataError("Candle availability must follow the full completed hour.")
            rows.append(candle)
        return rows


def load_split(output: Path, split: str, *, allow_test: bool = False) -> list[Candle]:
    """The test split needs explicit opt-in; this is a workflow guard, not access control."""
    if split not in ("train", "validation", "test"):
        raise DataError("Split must be train, validation, or test.")
    if split == "test" and not allow_test:
        raise DataError(
            "The test split is reserved. Freeze evaluation before setting allow_test=True."
        )
    verify_dataset(output)
    return read_csv(output / "splits" / f"{split}.csv")


def available_history(candles: list[Candle], decision_time: int) -> list[Candle]:
    """Expose only completed bars at a decision time; execution modeling comes later."""
    return [c for c in candles if c.available_at <= decision_time]

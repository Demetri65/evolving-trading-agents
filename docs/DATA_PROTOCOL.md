# BTC-USD data and evaluation periods

Protocol v1, chosen on 29 November 2026 before running any strategy comparison.

## Relationship to the submitted proposal

The 17 October proposal specifies BTC-USD spot, chronological historical development, and subsequent forward live-feed testing. It names Coinbase Advanced Trade for execution. It does not prescribe historical dates, sampling frequency, or a train/validation/test ratio.

This step uses **Coinbase Advanced Trade's public BTC-USD candles** and fixes the historical boundaries below. Public market-data access requires no account credentials. Only a public GET endpoint is used. This does not implement orders or replace the proposal's later forward shadow-trading evaluation.

## Fixed periods

All boundaries are UTC. Starts are included and ends are excluded. See `configs/btc_usd_hourly.toml`.

| Split | Start | End, exclusive | Purpose |
| --- | --- | --- | --- |
| Train / development | 2022-01-01 | 2025-01-01 | Develop policies and fit any learned components |
| Validation | 2025-01-01 | 2026-01-01 | Select parameters, evolution settings, and other design choices |
| Reserved historical test | 2026-01-01 | 2026-11-01 | Evaluate the frozen experimental protocol |

Hourly open, high, low, close, and volume records are a manageable first data resolution. These dates give development a longer history, leave a full calendar year for validation, and reserve a recent period ending at the last complete month before this protocol was written. Neither the dates nor the hourly interval were chosen by looking for profitable results. They are engineering and study-design choices, not findings that hourly trading is optimal.

The dataset interval does not settle the agents' eventual decision cadence. Fix that with the execution model before evaluating the reserved test. Changes to this protocol need a new documented version before evaluating affected results. Historical familiarity means this holdout is not equivalent to observing genuinely new market prices.

## Download and check

After the shared environment setup, run from the repository root:

```sh
uv run --locked trading-game data-plan
uv run --locked trading-game fetch-data
uv run --locked trading-game verify-data
```

The download makes sequential, bounded requests. It waits one second between pages and retries temporary network/server errors and rate limits. It requests at most 350 hourly buckets per page, respecting Coinbase's documented maximum. A multi-year download may take several minutes.

The default output is `data/btc-usd-hourly-v1/`. It contains:

- `plan.toml`: an exact copy of the selected periods.
- `raw/`: original response bytes for each request.
- `splits/train.csv`, `validation.csv`, `test.csv`: normalized records sorted chronologically.
- `manifest.json`: source URLs, retrieval times, code and plan fingerprints, raw/CSV checksums, row counts, duplicates, and missing intervals.

Generated data stays outside Git. An existing snapshot is never overwritten. Reuse it with `verify-data`, or select a new `--output data/another-snapshot` for a fresh download. On an interrupted or failed download, inspect its manifest and retain it for diagnosis; retry into a new output directory. Resume of a partial download is not implemented.

`verify-data` is offline. It checks saved files and row validity, not investment performance. Data retrieval timestamps describe when these historical records were downloaded, not when they were originally published. An exchange can revise historical records; compare fingerprints before pooling results from different downloads.

## Quality and information timing

Each CSV row contains `timestamp`, `available_at`, `open`, `high`, `low`, `close`, and `volume`. `timestamp` is the opening of the hour. `available_at` is the end of that hour. Prices are USD per BTC; volume is the candle's reported BTC volume.

For example, the 10:00 row describes 10:00–11:00. Its high, low, close, and volume must not enter a decision made at 10:00. The `available_history` helper exposes this row only at or after 11:00. That is the earliest theoretical completed-bar time; actual feed latency still needs to be modeled for live use.

The loader rejects nonfinite numbers, nonpositive prices, negative volume, inconsistent price ranges, timestamps off the hourly grid, and conflicting duplicates. Identical duplicates are counted and removed. Response rows outside the requested window are counted and excluded. Zero-volume candles remain genuine source records.

Every missing hourly record is reported. Missing data is **not forward-filled or interpolated**. A snapshot with gaps is marked `incomplete`, the download command returns an error status, and the research loader refuses it. The team must investigate the gap and explicitly decide on a revised source/period/segmentation protocol before research use. A schema or network failure is marked `failed` and retains the evidence already downloaded.

Candle prices and volume do not reveal historical bid/ask spreads, available order-book depth, latency, or actual fills. They cannot establish tradable liquidity or exact execution costs. Those limitations must inform the later cost and execution model.

## Using the splits without leakage

1. Keep timestamps in order. Do not randomly shuffle bars into train and test.
2. Fit scalers, thresholds, and learned components using training data only. Select settings using validation data. No test-set parameter selection or repeated searching for a better test outcome.
3. Freeze the four-condition comparison, allocation rule, costs, risk limits, evolution/mutation procedure, and seeds before evaluating the test. Selection/mutation may operate inside evaluation only through that predeclared procedure using information already available at each point; do not manually retune from test outcomes.
4. `load_split(path, "train")` and `load_split(path, "validation")` provide development inputs. Loading `"test"` requires `allow_test=True`. This is a guard against accidental use, not security: the CSV and raw responses remain readable. Quality-only checks can inspect all splits without measuring returns or ranking strategies.
5. Rolling signals may use earlier completed history to warm up a later split. Warm-up rows are not scored as part of that later split. Later implementation must reset or explicitly document starting capital/positions consistently across conditions. Supervised labels must not use future outcomes across a split boundary; any required purge depends on the chosen forecast/holding horizon.
6. All four experimental conditions and cash/buy-and-hold comparisons must use the same approved data and scoring periods. Research-result calculations are not implemented in this step.

**Forward testing starts only after the relevant policies and evaluation rules are frozen and new prices arrive.** Downloading a recent historical period later does not make it a forward test. The historical holdout is an additional check, not a substitute for the submitted proposal's forward feed/shadow-trading stage.

## Sources

- Submitted proposal: *Evolving Trading Agents in Real Crypto Markets*, Lopez and Mangalapalli, 17 October 2026, sections 3–6.
- [Coinbase public candle endpoint](https://docs.cdp.coinbase.com/api-reference/advanced-trade-api/rest-api/public/get-public-product-candles): request fields, hourly granularity, candle fields, and 350-bucket limit.
- [Coinbase Advanced Trade public endpoints](https://docs.cdp.coinbase.com/coinbase-app/advanced-trade-apis/rest-api): public market-data access does not require a JWT.
- [Deprez and Frömmel (2024)](https://biblio.ugent.be/publication/01HY3C3S169G1N6QNYR55NZMFB): motivates separating rule selection from later out-of-sample evaluation while accounting for transaction costs and data-mining effects. It does not establish the optimal dates/interval for this project or its profitability.

# BTC-USD data and evaluation periods

Protocol v2, chosen on 29 November 2026 before running any strategy comparison. Dates and hourly resolution are unchanged from v1. After 13 absent hours were confirmed by direct re-requests, the project owner approved preserving the dates and marking continuous segments instead of requiring gap-free history.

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
uv run --locked trading-game verify-data --reference docs/DATA_SNAPSHOT.json
```

The download makes sequential, bounded requests. It waits one second between pages and retries temporary network/server errors and rate limits. It requests at most 350 hourly buckets per page, respecting Coinbase's documented maximum. A multi-year download may take several minutes.

The default output is `data/btc-usd-hourly-v2/`. It contains:

- `plan.toml`: an exact copy of the selected periods.
- `raw/`: original response bytes for each request.
- `splits/train.csv`, `validation.csv`, `test.csv`: normalized records sorted chronologically.
- `manifest.json`: source URLs, retrieval times, code and plan fingerprints, raw/CSV checksums, row counts, duplicates, missing intervals, and segment boundaries.

Generated data stays outside Git. An existing snapshot is never overwritten. Reuse it with `verify-data`, or select a new `--output data/another-snapshot` for a fresh download. On an interrupted or failed download, inspect its manifest and retain it for diagnosis; retry into a new output directory. Resume of a partial download is not implemented.

`verify-data` is offline. It checks saved files and row validity, not investment performance. Data retrieval timestamps describe when these historical records were downloaded, not when they were originally published. An exchange can revise historical records; compare fingerprints before pooling results from different downloads.

The `--reference` option compares the saved plan and each normalized split's SHA-256 fingerprint against the checked-in [snapshot receipt](DATA_SNAPSHOT.json). Different retrieval times are expected, but different normalized data must be investigated. Without `--reference`, verification checks the snapshot's own integrity and source derivation only.

## Verified source coverage

The 29 November 2026 snapshot was downloaded from the public endpoint and verified against all 122 preserved responses. The three gaps were also requested directly; no missing bars were recovered. Only data quality was evaluated.

| Split | Actual hourly records | Missing hours | Continuous segments |
| --- | ---: | ---: | ---: |
| Train | 26,301 | 3 | 2 |
| Validation | 8,755 | 5 | 2 |
| Reserved test | 7,291 | 5 | 2 |
| Total | 42,347 | 13 | 6 |

Missing intervals, with exclusive ends: 2023-03-04 18:00–21:00 UTC, 2025-10-25 16:00–21:00 UTC, and 2026-05-08 02:00–07:00 UTC. These are observed omissions from the source; the pipeline does not infer their cause. The snapshot is explicitly `complete_with_gaps` under the approved segmentation policy. Initial strict-mode data and direct gap-recheck responses were preserved locally as separate evidence.

## Quality and information timing

Each CSV row contains `segment_id`, `timestamp`, `available_at`, `open`, `high`, `low`, `close`, and `volume`. Segment IDs restart at zero within each split and increase after a gap. `timestamp` is the opening of the hour. `available_at` is the end of that hour. Prices are USD per BTC; volume is the candle's reported BTC volume.

For example, the 10:00 row describes 10:00–11:00. Its high, low, close, and volume must not enter a decision made at 10:00. The `available_history` helper exposes this row only at or after 11:00. That is the earliest theoretical completed-bar time; actual feed latency still needs to be modeled for live use.

The loader rejects nonfinite numbers, nonpositive prices, negative volume, inconsistent price ranges, timestamps off the hourly grid, and conflicting duplicates. Identical duplicates are counted and removed. Response rows outside the requested window are counted and excluded. Zero-volume candles remain genuine source records.

Every missing hourly record is reported. Missing data is **not forward-filled or interpolated**. The approved `gap_policy = "segment"` keeps actual source candles and labels each continuous stretch. A verified snapshot with gaps is explicitly marked `complete_with_gaps`, not gap-free. `load_segments` returns separate lists; `load_split` refuses to flatten a split containing multiple segments. `available_history` also rejects a list that bridges a gap. If a whole split has no records, the snapshot remains `incomplete` and unusable. The optional strict `gap_policy = "error"` rejects any missing hour. Schema/network failures are marked `failed` and retain the evidence already downloaded.

For later strategy tests, restart rolling-signal warm-up within each continuous segment and do not compute a one-hour return across a missing interval. Segment boundaries are data-quality boundaries, not a trading signal to sell before an outage. This step does not invent liquidation prices, reset capital, or decide what happens to an open position during missing data. The execution/evaluation step must define a common position/accounting rule and disclose excluded intervals and warm-up rows before any strategy comparison. All four conditions must receive identical segmentation and scoring coverage.

Step 4 now defines that rule for the **offline paper replay**: carry cash and BTC across gaps, cancel pending decisions when a gap is observed, restart a common warmup, and label the longer valuation interval explicitly. No gap is filled with fabricated data. See [Paper protocol](PAPER_PROTOCOL.md); forward execution still requires its own observed-feed handling.

Candle prices and volume do not reveal historical bid/ask spreads, available order-book depth, latency, or actual fills. They cannot establish tradable liquidity or exact execution costs. Those limitations must inform the later cost and execution model.

## Using the splits without leakage

1. Keep timestamps in order. Do not randomly shuffle bars into train and test.
2. Fit scalers, thresholds, and learned components using training data only. Select settings using validation data. No test-set parameter selection or repeated searching for a better test outcome.
3. Freeze the four-condition comparison, allocation rule, costs, risk limits, evolution/mutation procedure, and seeds before evaluating the test. Selection/mutation may operate inside evaluation only through that predeclared procedure using information already available at each point; do not manually retune from test outcomes.
4. `load_segments(path, "train")` and `load_segments(path, "validation")` provide development inputs as separate continuous sequences. Loading `"test"` requires `allow_test=True`. This is a guard against accidental use, not security: the CSV and raw responses remain readable. Quality-only checks can inspect all splits without measuring returns or ranking strategies.
5. Rolling signals may use earlier completed history to warm up a later split only if that history is contiguous with the later segment. Warm-up rows are not scored as part of that later split. Later implementation must reset or explicitly document starting capital/positions consistently across conditions. Supervised labels must not use future outcomes across a split or gap boundary; any required purge depends on the chosen forecast/holding horizon.
6. All four experimental conditions and cash/buy-and-hold comparisons must use the same approved data and scoring periods. Research-result calculations are not implemented in this step.

**Forward testing starts only after the relevant policies and evaluation rules are frozen and new prices arrive.** Downloading a recent historical period later does not make it a forward test. The historical holdout is an additional check, not a substitute for the submitted proposal's forward feed/shadow-trading stage.

## Growing history alongside frozen experiments

The owner requested continuous collection on a Mac mini on 29 November 2026, with transfer deferred until that machine is ready. `collect-data` maintains a separate SQLite database beginning at the fixed plan's exclusive end, 1 November 2026. It does not extend or overwrite train/validation/test files. Explicit `--start` is available for a separate new database; an existing database rejects a changed start.

The Mac job checks every five minutes. Only whole, completed hours are requested, with a two-minute publication allowance. The API's 350-candle limit and existing HTTP retries apply. Each successful page commits independently; after interruption, collection resumes with a 24-hour overlap, discards identical timestamp duplicates, and preserves omissions as segment breaks. Recent gaps are retried each scheduled run; older gaps in the growing database are retried daily. The original snapshot's 13 gaps stay documented in that immutable version. No missing record is synthesized, and catch-up is limited to records Coinbase actually serves.

Original response bytes, request URLs, SHA-256 hashes and actual UTC receipt times are stored in the database. `candles.first_request` links each row to the request that first supplied its accepted values. Source revisions are recorded in `revisions` with a link to their original response; they do not silently overwrite the first observed values. A growing database is not a frozen experiment input. Future experiment exports must fix the data version and explicitly resolve any recorded revisions.

For eventual forward policies, an hour's closing time is only the earliest possible availability. A record first received later, including a recovered gap, cannot be used before its stored receipt time. Decisions, policy freezes, and execution are not implemented by this collector. Backfilling after downtime reconstructs available history; it does not recreate missed real-time decisions or fills.

See [Mac mini collection setup](MAC_MINI_COLLECTOR.md) for scheduling, status, logging and transfer instructions. The Mac mini job remains uninstalled until that machine is available.

## Sources

- Submitted proposal: *Evolving Trading Agents in Real Crypto Markets*, Lopez and Mangalapalli, 17 October 2026, sections 3–6.
- [Coinbase public candle endpoint](https://docs.cdp.coinbase.com/api-reference/advanced-trade-api/rest-api/public/get-public-product-candles): request fields, hourly granularity, candle fields, and 350-bucket limit.
- [Coinbase Advanced Trade public endpoints](https://docs.cdp.coinbase.com/coinbase-app/advanced-trade-apis/rest-api): public market-data access does not require a JWT.
- [Deprez and Frömmel (2024)](https://biblio.ugent.be/publication/01HY3C3S169G1N6QNYR55NZMFB): motivates separating rule selection from later out-of-sample evaluation while accounting for transaction costs and data-mining effects. It does not establish the optimal dates/interval for this project or its profitability.

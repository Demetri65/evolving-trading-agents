# Project checklist

Shared setup, data, seed policies and the offline shared-capital paper account are implemented. Policy tuning, pairwise/evolutionary experiments and forward/live execution remain open. Ownership remains with the team's existing arrangements; the proposal does not define an implementation ownership map.

- [x] Set up the shared Python environment, locked dependencies, setup check, and repository workflow. See [README](../README.md) and [Contributing](../CONTRIBUTING.md).
- [ ] Both teammates confirm `uv run --locked trading-game check-setup` succeeds on their own computer.
- [x] Define chronological train/validation/test periods and data provenance. See [Data protocol](DATA_PROTOCOL.md).
- [x] Add the historical BTC-USD market-data pipeline, quality checks, and separate split files.
- [x] Verify a real Coinbase snapshot and record fingerprints and approved gap segmentation. See [Snapshot receipt](DATA_SNAPSHOT.json).
- [ ] Both teammates verify matching snapshot fingerprints before combining research results.
- [x] Add incremental hourly BTC-USD collection, interruption recovery, gap retries, and a macOS background-job installer.
- [ ] Move the repository to the Mac mini and verify its scheduled collection, sleep settings, and restart behavior. See [Mac mini setup](MAC_MINI_COLLECTOR.md). SSH setup is deferred.
- [x] Implement the trend-following, mean-reversion, and breakout baseline policy families with versioned settings and a training-only signal preview. See [Strategy protocol](STRATEGY_PROTOCOL.md).
- [ ] Define and run train-only policy tuning; use validation for predeclared choices and keep the final historical test reserved.
- [x] Implement the shared-capital allocator, paper costs, reconciled accounting and fixed simulated limits. See [Paper protocol](PAPER_PROTOCOL.md).
- [ ] Calibrate execution assumptions against available quotes/fills and the actual Coinbase account fee tier before any live pilot or execution-accuracy claim.
- [ ] Implement pairwise payoff experiments and deviation-gain metrics.
- [ ] Add the four conditions: fixed agents, fixed mixture, selection only, selection + mutation.
- [ ] Evaluate new variants before admission.
- [ ] Measure net returns, drawdown and turnover against cash/buy-and-hold.
- [ ] Track population shares and best responses over time.
- [ ] Add tests and reproducibility checks with the implementation.
- [ ] Collect forward shadow observations; evaluate pilot feasibility separately.
- [ ] Compare simulated and actual fills only if actual fills are available.
- [ ] Produce payoff tables, evolution curves, IEEE report and demo.

## Proposal milestones

Week 1: exchange feed and baselines. Week 2: allocator and payoff experiments. Weeks 3–4: selection, mutation and forward trials. Week 5: capped spot pilot if feasible. Final: analysis, report and demo.

These are relative milestones, not calendar deadlines. Versioned paper limits and execution assumptions are recorded in the paper protocol. Actual live limits/costs, mutation rules and execution controls remain separate decisions; simulation settings are not live-trading authorization.

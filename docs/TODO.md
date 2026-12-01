# Project checklist

Shared setup, data, policies, both allocation rules, the paper account, matched empirical games, replicator analysis and a fixed-pair forward paper pilot are implemented. The four-condition scheduler, evaluated parameter mutation and the full forward adapter are now implemented. Further tuning, Mac mini activation and collection of the primary forward results remain open. Ownership remains with the team's existing arrangements; the proposal does not define an implementation ownership map.

- [x] Set up the shared Python environment, locked dependencies, setup check, and repository workflow. See [README](../README.md) and [Contributing](../CONTRIBUTING.md).
- [ ] Both teammates confirm `uv run --locked trading-game check-setup` succeeds on their own computer.
- [x] Define chronological train/validation/test periods and data provenance. See [Data protocol](DATA_PROTOCOL.md).
- [x] Add the historical BTC-USD market-data pipeline, quality checks, and separate split files.
- [x] Verify a real Coinbase snapshot and record fingerprints and approved gap segmentation. See [Snapshot receipt](DATA_SNAPSHOT.json).
- [ ] Both teammates verify matching snapshot fingerprints before combining research results.
- [x] Add incremental hourly BTC-USD collection, interruption recovery, gap retries, and a macOS background-job installer.
- [ ] Move the repository to the Mac mini and verify its scheduled collection, sleep settings, and restart behavior. See [Mac mini setup](MAC_MINI_COLLECTOR.md). SSH setup is deferred.
- [x] Implement the trend-following, mean-reversion, and breakout baseline policy families with versioned settings and a training-only signal preview. See [Strategy protocol](STRATEGY_PROTOCOL.md).
- [x] Implement past-only selection/mutation and run a bounded training integration check with retained results.
- [x] Complete the first full 2022–2024 four-condition training replay with AI-generated rules, audited accounting and retained losses. See [AI training results](AI_TRAINING_RESULTS.md).
- [ ] Freeze further research choices before validation and keep the final historical test reserved; collect the primary forward comparison.
- [x] Implement the shared-capital allocator, paper costs, reconciled accounting and fixed simulated limits. See [Paper protocol](PAPER_PROTOCOL.md).
- [ ] Calibrate execution assumptions against available quotes/fills and the actual Coinbase account fee tier before any live pilot or execution-accuracy claim.
- [x] Implement matched training-quarter payoff experiments, fixed-opponent deviation gains and paired block-bootstrap uncertainty. See [Research protocol](RESEARCH_PROTOCOL.md).
- [x] Compare proportional and uniform rationing, including half/full request incentives.
- [x] Correct the course header to ECE-GY 6263 Game Theory and make forward shadow trading primary.
- [x] Add all four conditions with matched prices/costs and paired random seeds. See [Evolution protocol](EVOLUTION_PROTOCOL.md).
- [x] Generate bounded parameter variants and evaluate them against fixed opponents before admission on a later past-data window.
- [x] Add Codex subscription generation of new rule combinations, continuing replacement at capacity, recorded proposals and offline replay. See [AI strategy protocol](AI_STRATEGY_PROTOCOL.md).
- [x] Measure training-episode net returns, drawdown and turnover against cash/buy-and-hold.
- [x] Add matched cash/buy-and-hold benchmarks and aggregate metrics to the full forward adapter.
- [x] Analyze replicator population shares, restricted best responses and local stability on estimated games.
- [x] Connect replicator selection to weekly seat sampling, costed policy transitions and identity attribution.
- [x] Add known-game, allocation, accounting, receipt-time, restart and reproducibility tests with the implementation.
- [x] Implement a frozen, restartable fixed-pair forward paper pilot with public quotes and no retrospective fills. See [Forward protocol](FORWARD_PROTOCOL.md).
- [ ] Activate the pilot on the Mac mini and review observation/fill coverage.
- [x] Implement the frozen, transactional four-condition forward study adapter and restart support.
- [ ] Choose/freeze the primary observation window on the Mac mini and collect the complete four-condition forward results.
- [ ] Consider a very small real-money pilot only if separately authorized; it is optional and disabled.
- [ ] Compare simulated and actual fills only if actual fills are available.
- [ ] Produce payoff tables, evolution curves, IEEE report and demo.

## Proposal milestones

Week 1: exchange feed and baselines. Week 2: allocator and payoff experiments. Weeks 3–4: selection, mutation and forward trials. Week 5: forward shadow evaluation; a very small capped real-money pilot is optional and separately authorized. Final: analysis, report and demo.

These are relative milestones, not calendar deadlines. Versioned paper limits and execution assumptions are recorded in the paper protocol. Initial parameter-mutation rules and simulated execution controls are now versioned. Actual live limits/costs remain separate decisions; simulation settings are not live-trading authorization.

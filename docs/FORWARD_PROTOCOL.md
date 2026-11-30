# Forward shadow trading is the primary evaluation

**All capital and fills are simulated.** The adapter reads public BTC-USD market data. It has no API-key, account-access, deposit or order-placement path.

## Implemented fixed-pair pilot

The pilot connects the two seed policies, shared allocator and reconciled ledger to observations collected in real time. It validates infrastructure before the full four-condition comparison. It cannot produce the final four-condition project claim. The complete comparison adapter is now described in the [evolution protocol](EVOLUTION_PROTOCOL.md); use `experiment-forward-*` for that study.

Run on the machine that will remain awake, after its collector has caught up:

```sh
uv run --locked trading-game collect-data
uv run --locked trading-game shadow-init --days 28
uv run --locked trading-game shadow-step
```

`shadow-init` creates a new frozen window starting at the actual initialization time, copies policy/account configurations, fingerprints relevant source files and creates a SQLite event journal. The 28-day default is a configurable pilot duration, not a statistically sufficient study length. It refuses an existing output directory. `shadow-step` performs one public observation and exits. Repeat collection and then the step approximately every five minutes; nothing in these commands installs a service or schedules the pilot. Mac mini activation remains deferred until transfer and setup. The existing launchd installer schedules **collection only**, not trading decisions.

Use matching `--output` values for initialization and subsequent steps, and `--database` for the collector database if it is outside the default path. Never restart a pilot under the same name to erase losses. Code/configuration changes require a new pilot; retain the previous results. There is no command to enable real orders.

## Information and execution timing

- Historical candles can warm up a policy. Only bars already closed **and received by this observation time** are visible. Only the most recent continuous history segment is used.
- A new decision requires 169 common warmup bars and a latest closed candle no more than 15 minutes old. It is timestamped when the observation was actually received, not backdated to the candle boundary. At most one decision is made per latest bar.
- Requests wait at least the configured execution delay, initially one hour. A later accepted observation executes eligible requests against its current quote, not an old candle's opening price. Decisions more than ten minutes past their eligibility time expire.
- A pause longer than one hour or a skipped decision bar cancels pending requests and resets policy intent. It does not clear BTC holdings or erase losses. Catch-up bars can restore context but cannot create missed historical trades.
- Quotes must name BTC-USD, contain valid uncrossed bid/ask prices and carry a timestamp no more than 30 seconds before local receipt. Future or stale quotes fail without changing the account. Keep the computer clock synchronized.
- The simulated reference is the observed midpoint. Adverse slippage is the greater of the configured amount and half the observed spread; assumed fees are also charged. This uses public top-of-book observations, not depth-aware exchange fills. No guaranteed fill/queue/impact claim follows.
- On each accepted step, existing holdings are checked against caps even without a new policy decision. Calls within five minutes of the previous observation are skipped. Observation frequency therefore affects risk trims and must be held constant across compared conditions.

The journal transaction saves the raw quote and its hash, observed history and first-receipt times, decision, requested/granted allocation, simulated fills, marked account and restart state together. A database write lock prevents concurrent steps from spending the same paper cash twice. A failed transaction cannot leave only part of a fill batch recorded. Errors fail visibly; no stale-price fill fallback exists.

At the frozen end time, new observations stop. Remaining BTC is marked at the last accepted quote, not liquidated for free. Report that valuation's time and coverage; an offline final hour is not an observed end-of-window valuation. Review interruptions and the full retained journal before interpreting any return.

## Before the primary study

The four-condition scheduler, evaluated mutation/admission, update cadence, costed seat transitions and matched benchmarks are implemented. Review their versioned settings and start a fresh common observation window on the collecting machine when ready. Compare all conditions on identical available observations and costs, report downtime and missing observations, and retain losing runs. The pilot manifest explicitly records `four_condition_study_ready = false` until that distinct stage is built. See [research protocol](RESEARCH_PROTOCOL.md).

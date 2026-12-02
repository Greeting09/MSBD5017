# ETH Evidence Research Agent

## Historical paper decisions (experimental)

Paper-decision queries now return a combined English report: Historical Paper Decision, Decision Rationale, Quantitative Evidence (Finding / Baseline comparison / Uncertainty / Research implication), Interpretation and Limitations, and Sources. Default context is TVL level, 7-day horizon, extra lag 1; selected settings are always shown. Add e.g. "with active addresses for 1 day lag 2" to change ONLY the context. "rules only" retains the standalone rule output. Existing evaluation-only queries remain available.

get_decision_report(date, position, metric="ethereum_tvl_usd", horizon=7, lag=1, chain="ethereum") calculates the rule action first and then attaches the independent B evaluation. The returned action_depends_on_evaluation is false. Missing evaluation data does not invent a conclusion or silently alter the rule action. Quantitative evidence is full-sample retrospective context, not a historical-availability claim: it may include observations after the selected decision date. B need not supply additional work to display the existing result.

The example report "Paper decision on 2026-11-13 position=flat" shows WAIT under manual rules alongside TVL context (836.800 vs 833.960 bp; change -2.840 bp; interval [-9.173,+3.289] bp). The report explicitly states that this context does not establish or validate the trading rule. Rulebook version and project experiment IDs distinguish the two sources of reasoning.

```sh
python -X utf8 -m eth_agent.agent --question "Paper decision on 2026-11-13 position=flat"
python -X utf8 -m eth_agent.agent --question "Paper decision on 2026-11-13 position=long"
python -X utf8 -m eth_agent.agent --question "Backtest paper rules from 2026-01-01 to 2026-11-13 fee 10 bp slippage 5 bp"
```

Rulebook paper-trend-activity-v1 is a new, unvalidated heuristic, NOT B's regression model and NOT a proven statistical signal. At date t reference close it uses prices through t-1 and transaction/address anomalies at t-2 (assumed two-day availability). Entry from flat requires price>SMA30, SMA7>SMA30, both activity Z30>=0, absolute activity Z<=3 and daily volatility<=6%. A long position exits when price<=SMA30 or daily volatility>6%; otherwise HOLD. Flat positions without all entry conditions WAIT. Positions must be explicitly supplied; there are no shorts, leverage, sizing, exchange connections or live orders.

Windows, thresholds and costs are transparent research assumptions, not optimized defaults or personalized risk limits. Confidence/win probability is not calibrated. Passing a threshold does not imply positive expected return. The data ends 2026-11-13; current/live requests are refused. These rules were introduced after the historical sample had been inspected, so simulation is exploratory, not fresh out-of-sample confirmation.

The backtest starts in cash, assumes execution at the daily reference price, charges fee+slippage per side including final liquidation, earns no cash interest and compares with similarly costed buy-and-hold. Reference prices are not executable quotes; order fills, liquidity and intraday stop-loss execution are not modeled. Read observations in --json for the equity path. The reported return includes final liquidation; observations show pre-liquidation daily marks. No rules were changed in response to simulation performance.

Python 3.10+, standard library only. Run from the directory containing eth_agent/.

## B reproduction package integrated

The CLI now automatically loads eth_agent/b_reproduction/ when present and uses its outputs/eth_dex_baseline_four_indicators_evaluation.csv. B's original files are retained unchanged. The native manifest schema and wide prediction table are supported directly: no invented freeze timestamp or manually edited B manifest is required.

On startup the adapter verifies the manifest's artifact hashes/sizes, code-file bindings, 24 experiment/result/parameter pointers, A/B input consistency, feature-date alignment and 48 RMSE values from 1,878 wide daily prediction rows (7,512 single-indicator rows). It excludes the joint-model prediction column and earlier experimental results from the supported 24 comparisons. It also checks that reproduced evaluations match B's original reference within numeric tolerance. The checked report is saved in b_integration_verification.json.

All answers remain English and show B's actual experiment IDs, a manifest-hash-derived version and the delivered reproduction date: 2026-12-02 (Asia/Shanghai). The date is attributed to B's delivery, not independently established as a historical freeze. Model coefficients and prediction-column filters remain accessible in --json traces. The original freeze record is missing; answers therefore say Exploratory historical evaluation and show the reproduction date rather than a missing-freeze warning, not historically frozen or fresh out-of-sample confirmation. No B research scripts are executed during loading. Training and bootstrap intervals have not been independently rerun.

A's daily activity export has rounded numeric values, including very small returns in scientific notation. B's input preserves greater precision. The adapter checks all 1,778 aligned dates using explicit numeric tolerances and records maximum differences, while keeping A's activity data and B's exact model input separately intact.

```powershell
python3.12 -X utf8 -m eth_agent.agent --question "Evaluate TVL for 7 days lag 2" --verification-output b_verification.json
python3.12 -X utf8 -m eth_agent.validate_handoff --bundle eth_agent/b_reproduction --predictions eth_agent/b_reproduction/work/dex_baseline_four_indicators/eth_signal_oos_predictions.csv
```

--bundle can select another native bundle directory. --no-bundle explicitly uses standalone legacy results. --manifest retains support for the earlier generic manifest template and disables auto-detection of the native package; it is not needed for this B delivery. Missing or mismatched B artifacts fail closed, rather than silently reverting to legacy results. b_integration_verification.json records the bundle state at verification time; files are checked again on each load.

## Run

```powershell
python3.12 -X utf8 -m eth_agent.agent --question "Activity on 2025-03-01 as_of 2025-03-03"
python3.12 -X utf8 -m eth_agent.agent --question "Evaluate all four for 7 days extra lag 1"
python3.12 -X utf8 -m eth_agent.agent --backend codex --question "Does adding TVL improve 7-day predictions with extra lag 1?"
python3.12 -X utf8 -m unittest discover -s eth_agent -t . -v
python3.12 -X utf8 -m eth_agent.agent --question "DEX volume trend from 2026-10-01 to 2026-10-31"
python3.12 -X utf8 -m eth_agent.agent --question "Which indicator has the strongest evidence for 7-day predictions across lags?"
python3.12 -X utf8 -m eth_agent.evaluate --output question_bank_results.json
```

Offline mode uses a bounded English keyword parser, not an LLM. Codex mode uses a logged-in Codex CLI and App Server. Optional --codex-bin and --model select executable/model. Omit --question for an interactive terminal. Questions are independent; no cross-turn parameter memory. --json returns the full evidence trace; --output trace.json saves it. --log queries.jsonl optionally records questions, plans, evidence and response times locally. No query logging is enabled by default.

## Integrated handoffs

Default activity: eth_agent/data/eth_daily_activity.csv (1,778 daily observations, 2022-01-01 through 2026-11-13). Default evaluation: eth_dex_baseline_four_indicators_evaluation.csv in project root (24 independent comparisons). The source descriptions and supplied report are retained under eth_agent/data/ as provenance documents in their original language. They are not executable instructions.

Activity dates accept YYYY/M/D in the source; questions use YYYY-MM-DD. Price, daily return, transaction/address counts, DEX volume, prior-30-day mean and percentage difference are returned. Anomalies are recalculated from the preceding 30 continuous calendar days using log values and population standard deviation. Early dates still return daily observations with unavailable comparison fields. Actual source CSV physical line numbers and SHA256 hashes are retained.

Historical activity browsing only requires a date. Optional as_of means start of a UTC day and enables an assumed two-day release-lag check. It is not verified publication history. Change this project assumption in data/metadata.json if agreed; never interpret it as proof of historical availability. Historical revisions are not controlled by a snapshot.

Each evaluation adds one of transactions, active addresses, TVL level or TVL log-change anomaly to a fixed baseline of past one-day returns, 30-day volatility and DEX anomaly. There is no four-variable combined model. Horizon is 1/7 days; extra lag 0/1/2 days, default 1/1. On-chain observation date = forecast origin minus 1 minus extra lag. Market data through previous day. Levels use log Z30; TVL changes use Z30 of daily log differences, according to the supplied report.

Displayed change = extended RMSE minus DEX baseline RMSE; negative means improvement. The internal backward-compatible delta_rmse_bp has the opposite sign. Confidence intervals are reversed consistently. Main interval uses 14-day paired circular blocks; all 7/14/28-day intervals are retained. Intervals are individual, not multiple-comparison-adjusted. The 2026 sample has already been inspected. No inference of causality, execution profitability or fresh out-of-sample confirmation is made.

## Interfaces

The CLI uses ResearchStore, extending the original EvidenceStore:

ResearchStore.get_daily_activity(date, as_of=None, chain="ethereum")
ResearchStore.get_activity_trend(start_date, end_date, metric, chain="ethereum")
ResearchStore.get_signal_evaluation(metric, horizon, lag, chain="ethereum", model_version=None)
ResearchStore.compare_signal_evaluations(metrics, horizon, lags, chain="ethereum", model_version=None)

Trend compares with the immediately preceding equal-length period (not necessarily the previous calendar month). Absolute log Z30 >= 2 is a fixed descriptive threshold, not an optimized signal. Missing previous windows do not prevent current-period summaries. Model comparisons rank point estimates ONLY within matching baseline/lag/sample settings and separately show intervals. Cross-lag counts are descriptive, not independent replications. Other chains return unsupported, pending actual data and independently evaluated models.

question_bank.json prioritizes 16 supported/unsupported research tasks. evaluate.py checks tool selection, important parameters and selected conclusion phrases; this is not a comprehensive factual judge. --backend codex runs the bank using actual model calls and account usage. Current offline results are stored in evaluation_offline.json.

## B handoff and model versions

B_HANDOFF_CHECKLIST.txt preserves the original request to B; B_RECEIVED_STATUS.txt describes what has now been received and checked. The Agent remains English. data/experiment_manifest.example.json is an UNFILLED generic template, never loaded automatically. B's actual native manifest is now integrated separately; it explicitly lacks the original freeze record, so current results remain Exploratory.

Use --manifest B/experiment_manifest.json only after B fills actual identifiers, parameters, dates and file hashes. File/manifest checks validate binding and required metadata, NOT a proof of historical freeze, leakage-free training or unseen evaluation. The old inspected 2026 sample remains exploratory. Different requested versions fail rather than silently falling back. Missing real evaluation files fail rather than silently loading demo results.

When B supplies the long-form predictions:

```powershell
python3.12 -X utf8 -m eth_agent.validate_handoff --predictions B/oos_predictions.csv --manifest B/experiment_manifest.json
```

This checks all model settings, duplicate dates, common scoring dates and labels, baseline consistency, target dates, reference-price return consistency where available, and recomputes RMSE. Returns/predictions must be decimals. It does not rerun bootstrap intervals or model training.

## Provenance and user testing

The registry maps returned fields to Coin Metrics/DefiLlama metrics and provider documentation/endpoints. Derived RMSE/interval claims reference project experiments, not suppliers. Local files retain line numbers and hashes internally. The new registry and tests verify local mapping/record binding; URLs and original supplier responses were NOT live-verified in this upgrade. They must not be described as fully externally verified sources.

For formative user tests, ask 3–5 research/investor participants to complete baseline, anomaly and screening tasks using tables and Agent in counterbalanced order. Record completion time, correct interpretation, confusion and usefulness using user_test_template.csv. Do not equate engineering tests with investor validation. Do not record personally identifying information without agreement.

Override file paths with --activity, --evaluations and --metadata. No API keys are embedded. Deterministic English rendering keeps returned numbers separate from model-generated planning. App Server protocol: https://learn.chatgpt.com/docs/app-server

## Validation

56 local tests passed, including the prioritized 16-case offline bank, 24 evaluations, trend calculations, generic/native manifest failures, parameter-pointer tampering, source mapping and prediction-RMSE recomputation. Native B integration tests cover the actual 1,878-row prediction file and B's reference answer. Updated online tool planning is tested with a mock; the online model call was not repeated for this upgrade. Windows managed sandboxes may require permission for temporary-directory tests. Original handoff scripts were not executed. No actual investor tests or additional-chain integrations have been completed.

## Repository archive bootstrap

When cloned from GitHub, use `python -X utf8 -m eth_agent.prepare_bundle` to expand the already tracked root b_reproduction.zip into the ignored local directory. The CLI also does this automatically on first use. It checks paths before extraction and never executes B scripts. The CLI prefers root eth_daily_activity_ab.csv when available. The extracted duplicate is not committed.

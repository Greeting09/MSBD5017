# MSBD5017 — On-chain Evidence Research Agent

通过英文自然语言查询 Ethereum 历史活动、筛选链上信号，并查看含 DEX 基准比较、置信区间和可追溯来源。Agent 与连接层已接入成员 A/B 数据和 B 的复现包。

新增历史模拟决策：`Paper decision on 2026-11-13 position=flat` 输出规则触发的 BUY/HOLD/EXIT/WAIT，并独立附上 Finding、Baseline comparison、Uncertainty、Research implication 和 Sources；`Backtest paper rules from 2026-01-01 to 2026-11-13` 模拟成本后的规则表现。规则为未验证的研究假设，不是实时指令，也不是B已检验的回归模型。具体条件见 eth_agent/README.md。

## 快速运行 Agent

Python 3.10+，Agent 与数据核查仅使用标准库，不需要先安装 numpy/pandas。
从仓库根目录执行（Windows 如有需要将 python 替换为 python3.12）：

```sh
python -X utf8 -m eth_agent.prepare_bundle
python -X utf8 -m eth_agent.agent --question "Activity on 2025-03-01"
python -X utf8 -m eth_agent.agent --question "DEX volume trend from 2026-10-01 to 2026-10-31"
python -X utf8 -m eth_agent.agent --question "Which indicator has the strongest evidence for 7-day predictions across lags?"
```

默认 offline 使用有限关键词路由，适合演示和验收，不是大模型。使用已安装并登录的 Codex CLI 接入真实自然语言规划：

```sh
python -X utf8 -m eth_agent.agent --backend codex --question "Does adding TVL improve 7-day predictions with extra lag 1?"
```

可用 --codex-bin 指定可执行文件，--model 指定账户支持的模型。省略 --question 进入交互终端；不保留跨轮参数记忆。--json 输出完整证据，--output trace.json 保存一次结果，--log queries.jsonl 选择启用本地日志。

首次启动会使用仓库已有 b_reproduction.zip，解压到被 Git 忽略的 eth_agent/b_reproduction/。不会执行其中的研究脚本。--no-bundle 可明确选择原平铺评估表，不会因 B 校验失败自动回退。

## 已完成的 Agent 功能

- 单日活动：ETH 日末参考价、收益、交易数、活跃地址、DEX 成交额及30日异常。
- 区间趋势：与此前等长时间窗比较，识别绝对对数 Z30 至少为2的日期。
- 基准比较：含 DEX 基准每次只增加一个候选指标，不把四项当作联合模型。
- 信号筛选：相同样本/期限/滞后内比较误差，分组展示滞后敏感性和区间。
- 证据核查：对应数据来源、实验编号、模型参数、文件哈希及预测列。
- 研究边界：无用户测试/实时预测/交易执行；只对 Ethereum 提供已集成的研究结果。

普通历史查询只需日期。可选 as_of 开启项目约定的可用性延迟检查，不代表已知真实发布时间。回答使用英文、标明 UTC 日期和单位，来源显示 Coin Metrics/DefiLlama；内部记录保留具体文件和行号。

## 研究版本与结果

含 DEX 的基准由过去1日收益、30日波动率、DEX异常值组成。四个单独新增候选为交易数、活跃地址、TVL水平、TVL日对数变化异常值。预测期限1/7日、额外滞后0/1/2日，共24组。链上输入日期=t−1−额外滞后，市场输入截至t−1。

RMSE差值=扩展模型−含DEX基准，负数为误差降低；收益率RMSE乘10000为bp。14日配对循环分块区间为主口径，7/28日区间也保留。TVL水平六组点估计改善，但区间均包含零，不能认定已确认预测优势。

B交付记录中的复现日期为2026-12-02（Asia/Shanghai）。这是复现日期，不是历史冻结时间。2026年样本已被查看，当前状态为 Exploratory historical evaluation。Agent启动时核对B登记文件哈希、24组实验/参数指针、1778天A/B输入一致性，并从1878行宽表预测复算48个RMSE。

## 验证

```sh
python -X utf8 -m unittest discover -s eth_agent -t . -v
python -X utf8 -m eth_agent.evaluate --output question_bank_results.json
python -X utf8 -m eth_agent.validate_handoff --bundle eth_agent/b_reproduction --predictions eth_agent/b_reproduction/work/dex_baseline_four_indicators/eth_signal_oos_predictions.csv
```

56项本地测试和16题离线题库通过。这不等于真实投资者测试或在线模型可靠性评价；本次集成未重新训练或重算bootstrap区间。GitHub Actions将运行相同的离线检查。

## 实际仓库目录

- eth_agent/：新增Agent、四个查询接口、英语回答、优先问题库、版本/来源核查及测试。
- b_reproduction.zip：仓库原有B复现包，包含实验清单、输入、逐日预测、保存参数和代码。
- eth_daily_activity_ab.csv：优先用于Agent的高精度ETH活动表。
- eth_daily_features.csv、eth_dex_baseline_four_indicators_evaluation.csv：原有ETH输入与评估结果。
- btc_daily_features.csv：已采集BTC数据；尚未作为ETH模型的证据，也尚未接入Agent查询。
- collect_eth_sources.mjs、build.py、export_ab.py、rpc.mjs、rpc_feasibility.csv：原有采集、导出及RPC研究材料。
- signal_research.py、run_*.py：原有研究迭代入口，部分依赖原实验目录结构。
- training_and_evaluation.py、raw_to_daily.py、research_core.py、prepare_b_handoff.py：原有交接/审计源码。
- data specification.md：原有B交接说明，部分B/路径为其独立交接布局，不代表本仓库已经具有该目录。

没有覆盖这些已有研究脚本或数据文件。复现B当前24组结果优先使用原ZIP内README所描述的目录，而不要假设平铺研究脚本可以直接从仓库根目录执行。B研究代码的numpy/pandas依赖仅在重跑研究时需要，版本以包内requirements.txt为准。

更多接口、能力范围和运行说明见 [eth_agent/README.md](eth_agent/README.md)。

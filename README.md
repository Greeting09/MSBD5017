# MSBD5017
链上加密资产量化研究 Agent

本项目帮助研究人员通过自然语言查询链上活动，并核查某个指标是否改善收益预测。项目已完成 ETH 数据获取、量化实验及交接审计，另已验证 Bitcoin 数据获取。Agent 的真实对话与查询连接仍待团队集成。

公开仓库为 [Greeting09/MSBD5017](https://github.com/Greeting09/MSBD5017)。

本文按现有本地项目与交接包编写。将本文复制为仓库根目录 README.md 后，还需按下方目录上传对应文件，命令才能运行。脚本归档保留 work/ 与 outputs/ 路径；成员 B 交接包解压得到 B/。目前的源码上传情况应以仓库实际文件为准。

## 1. 项目回答什么

| 用户问题 | 查询依据 | 应返回的内容 |
|---|---|---|
| 某天 Ethereum 链上发生了什么？ | 日频活动表 | 交易数、活跃地址、涨跌幅、DEX 成交额、前 30 日比较及数据来源 |
| 某个指标能改善未来 1 日／7 日收益预测吗？ | 模型评估与逐日预测 | 基准、误差差值、置信区间、样本期、滞后与实验状态 |
| 某天 Bitcoin 链上活动如何？ | BTC 日频表 | BTC 价格、收益、交易数、活跃地址、费用、算力及区块数。数据已获取，查询待集成 |

## 2. 队友先看哪些文件

| 你的任务 | 优先阅读／运行 |
|---|---|
| 对接 Agent | B/README.md、B/evaluations.csv、B/oos_predictions.csv、B/question_bank_reference.json |
| 核查量化结果 | B/code/training_and_evaluation.py、B/saved_parameters.json、B/uncertainty_method.txt |
| 查日频活动 | outputs/eth_daily_activity_ab.csv、outputs/eth_ab_data_conventions.md |
| 查看研究结论 | outputs/eth_dex_baseline_four_indicators_report.md |
| 核查数据来源 | outputs/eth_daily_features_sources.md、原始 API 缓存 |
| 扩展 Bitcoin | outputs/bitcoin/README.md、outputs/collect_bitcoin.mjs |

## 3. 现有目录与文件用途

```text
MSBD5017/
├── README.md
├── work/                         # 原研究入口，部分依赖已有实验文件
├── outputs/                      # 数据、实验结果、采集脚本与说明
│   ├── bitcoin/                  # BTC 数据、缓存和质量摘要
│   └── B/                        # 本地保留的交接包目录
└── B/                            # 解压成员 B ZIP 后的独立交接目录
    ├── evaluations.csv           # 当前 24 组结果
    ├── oos_predictions.csv       # 7,512 行长表预测
    ├── saved_parameters.json     # 真实保存的模型参数
    ├── experiment_metadata.exploratory.json
    ├── question_bank_reference.json
    ├── validation_report.json
    ├── requirements.txt
    ├── uncertainty_method.txt
    ├── data/                     # 冻结输入、原始缓存和来源说明
    └── code/                     # 独立复现与审计入口
```

B/ 与 outputs/B/ 为同一交接内容的两种摆放位置，选择一份作为团队入口即可。下方交接命令采用根目录 B/。

### 3.1 数据采集、清洗与导出

| 脚本 | 干什么 | 输入与输出 |
|---|---|---|
| outputs/collect_eth_sources.mjs | 下载 Coin Metrics 与 DefiLlama 的 ETH 数据，支持离线核对 CSV |
| 在线请求或缓存 → 原始 JSON、请求清单、SHA-256 |
| outputs/collect_bitcoin.mjs | 下载 BTC 六项 API 指标并计算日收益 |
| Coin Metrics → outputs/bitcoin 下 CSV、原始 JSON 和质量摘要 |
| work/build.py | 将 ETH 原始数据合并为日频表；rpc 子命令导出 RPC 记录与缓存包 |
| work/raw → ETH CSV／Parquet，或 RPC CSV 与原始 ZIP |
| work/export_ab.py | 为活动查询和早期预测结果查询生成两张表 | 已有 ETH 特征与实验记录 → 活动表、早期模型评估表 |

### 3.2 模型与历史实验

| 脚本 | 干什么 |
|---|---|
| work/signal_research.py | 原研究核心，负责特征计算、时间切分、参数选择、重拟合、预测与 bootstrap。原基准包含 1 日收益、7 日收益、30 日波动率 |
| work/run_dex_quadratic.py | 检验加入 DEX 异常值及平方项后是否降低误差 |
| work/run_tvl_signal.py | 检验原基准上加入 TVL 水平异常值后的表现 |
| work/run_reduced_baseline.py | 对比原基准与移除 7 日收益后的精简基准 |
| work/run_reduced_indicators.py | 在精简市场基准上逐项加入链上指标，并测试组合 |
| work/run_dex_baseline.py | 将 DEX 纳入精简基准，再逐项加入候选。--include-tvl-change 对应当前 24 组交接结果 |
| work/run_dex_lag_sweep.py | 比较 DEX 额外滞后 0–14 日，统一各版本训练起点 |

不同入口代表研究迭代版本。Agent 当前使用含 DEX 基准的四候选版本，应由实验编号及文件哈希定位。部分历史入口依赖其他实验已生成的结果，独立复现当前版本优先使用 B/code/。

### 3.3 RPC、交接与独立审计

| 脚本 | 干什么 |
|---|---|
| work/rpc.mjs | 导出 runRpc(key)，测试 Ethereum 主网标识、历史区块／状态、日志范围、短时吞吐和退避。受控 429 场景由调用方提供测试服务 |
| work/prepare_b_handoff.py | 从现有实验提取交接结果、长表预测及参数，依赖完整原项目。重新运行会重写部分交接文件，之后需重新审计和更新哈希 |
| B/code/research_core.py | signal_research.py 的交接副本，由复现入口配置路径、特征和基准 |
| B/code/training_and_evaluation.py | 校验数据哈希、保存参数、逐日预测、24 组 RMSE 与 72 个置信区间；可在新目录重新训练 |
| B/code/raw_to_daily.py | 从原始 API 缓存重建 ETH 日频 CSV，核对与交付输入逐字节一致 |
| B/code/collect_eth_sources.mjs | ETH 采集脚本副本 |

原项目含交接副本共 17 个脚本文件。当前尚无完整的 Agent CLI、用户问题解析模块或本仓库实现的 eth_agent.validate_handoff。question_bank_reference.json 为交接参考答案，需与 Agent 组员的真实题库合并。

## 4. 当前数据口径

| 数据集 | 日期范围，UTC | 行数 | 主要字段 |
|---|---|---:|---|
| ETH 日频特征 | 2022-01-01 至 2026-11-13 | 1,778 | 价格、收益、交易数、活跃地址、TVL、DEX 成交额 |
| BTC 日频特征 | 2022-01-01 至 2026-12-01 | 1,796 | 价格、收益、交易数、活跃地址、BTC 手续费、估计算力、主链区块数 |

Coin Metrics 提供价格、交易数及活跃地址等指标，DefiLlama 提供 ETH 的 TVL 和 DEX 日成交额。Alchemy RPC 用于独立链上验证。原始表均没有缺失值。派生 30 日窗口在历史不足时保留空值。

价格采用 Coin Metrics 的 UTC 日末美元参考价，日收益为 P(t)/P(t−1)−1。地址数按供应商的去重地址定义统计。TVL 与 DEX 覆盖及链别归属遵循 DefiLlama 规则。具体请求、字段及原始缓存见来源说明。

## 5. 当前模型如何读

含 DEX 的基准采用过去 1 日 ETH 收益、过去 30 日波动率和 DEX 成交额 30 日异常值。每次单独加入以下一个候选：

1. 交易数异常值。
2. 活跃地址异常值。
3. TVL 水平异常值。
4. TVL 日变化率异常值。

前三项和 DEX 均对原值取自然对数，再用此前 30 日的均值与总体标准差计算 z 分数。第四项先计算 TVL 对数日变化，再用此前 30 日变化标准化。

预测目标为未来 1 日或 7 日简单收益。以日期 t 日末为起点，市场变量来自 t−1，DEX 和新增指标在额外滞后 0、1、2 时分别来自 t−1、t−2、t−3。

评估共 24 组，每个期限与滞后下使用相同日期和基准预测。RMSE 差值统一为：

```text
扩展模型 RMSE − 含 DEX 基准 RMSE
负数 = 误差下降
正数 = 误差上升
```

误差单位为 bp，100 bp 等于 1 个百分点。逐日收益及预测使用小数，0.02 代表 2%。置信区间表示预测误差差异的不确定性。

当前 TVL 水平在六组比较中均降低误差点估计，但六组 95% 区间均包含零。活跃地址在三种滞后下都增加 7 日误差，14 日分块区间均高于零。具体数值以 B/evaluations.csv 为准。

## 6. 运行当前交接版本

先将 member_B_agent_handoff.zip 解压到仓库根目录，得到 B/。从根目录执行：

```sh
python -m venv .venv
```

Windows PowerShell 激活环境：

```powershell
.venv\Scripts\Activate.ps1
```

macOS／Linux 激活环境：

```sh
source .venv/bin/activate
```

安装交接包记录的审计依赖，运行审计：

```sh
python -m pip install -r B/requirements.txt
python -X utf8 B/code/training_and_evaluation.py
```

成功时检查 B/validation_report.json。已核对 24 组 RMSE、7,512 行预测、72 个 bootstrap 区间，以及保存参数重放和文件哈希。

从原始缓存重建日频输入：

```sh
python -X utf8 B/code/raw_to_daily.py --output reproduced/eth_daily_features.csv
```

独立重训练并与保存参数比较：

```sh
python -X utf8 B/code/training_and_evaluation.py --retrain-output reproduced/models
```

重训练输出应使用交接包之外的新目录。当前已验证 48 条参数记录在数值容差内一致。

## 7. 数据下载与 RPC

Node.js 22 环境下，从项目根目录下载或复核数据：

```sh
node outputs/collect_eth_sources.mjs
node outputs/collect_bitcoin.mjs
```

ETH 默认下载至 work/raw_recheck，BTC 默认输出至 outputs/bitcoin。新下载数据可能被供应商修订，模型复现应使用 B/data 中的版本。

构建原 ETH CSV／Parquet需要安装 PyArrow，并准备原目录 work/raw：

```sh
python -m pip install pyarrow
python -m zipfile -e outputs/eth_raw_api_cache.zip work/raw
python work/build.py
```

RPC 通过运行环境提供 ALCHEMY_API_KEY，随后执行：

```sh
node --input-type=module -e "import { runRpc } from './work/rpc.mjs'; const key = process.env.ALCHEMY_API_KEY; if (!key) throw new Error('Set ALCHEMY_API_KEY'); console.table((await runRpc(key)).checks);"
```

该命令会发起主网请求和短时吞吐测试。密钥放在本地运行环境，.env.example 仅保留空的 ALCHEMY_API_KEY=。

## 8. Agent 对接约定

连接同学读取 B/evaluations.csv、B/oos_predictions.csv 和参考答案。baseline_prediction 对应当前含 DEX 的基准。metric 与评估表 model 字段一致。

Agent 回答应给出指标、预测期限、额外滞后、样本范围、基准、误差差值、置信区间与来源。日期超范围或数据不足时应返回明确状态。

原始参数没有可靠的历史冻结时间。当前交接状态为 Exploratory，sample_previously_inspected=true，frozen_at=null。2026 年样本已经多次查看，当前没有提供 experiment_manifest.json。experiment_metadata.exploratory.json 记录配置与文件绑定，后续如需适配 Agent manifest，应保留这些真实状态。

## 9. 文档与提交约定

| 文件 | 用途 |
|---|---|
| outputs/eth_daily_features_sources.md | ETH 每列 API、统计口径、下载与复核方法 |
| outputs/eth_ab_data_conventions.md | 活动表与早期评估表的字段解释 |
| outputs/eth_dex_baseline_four_indicators_report.md | 当前四候选结果说明 |
| outputs/rpc_feasibility_summary.md | RPC 可行性汇总 |
| outputs/script_inventory.md | 脚本详细清单 |
| B/README.md | 交接包结构、公式、运行和审计说明 |

原始缓存和大文件可通过项目 Release 或团队约定的数据位置分发，README 应记录确切获取方式和哈希。提交 .gitignore 时排除 .env、.venv/、__pycache__/ 及团队选定的本地缓存目录，按文件选择源码和轻量结果。模型结果版本发生变化时，应同步更新逐日预测、参数、哈希、参考答案和说明。

## 10. 下一步

- 完成真实 Agent 查询与对话接入。
- 按优先题库核验数字、来源和条件，并邀请研究人员或投资者试用。
- 固定候选规则，在新的留出数据上验证稳定性。
- 为 BTC 增加查询接口，再独立设计 BTC 基准与指标评估。

成员贡献以真实提交、负责文件和验证记录为依据，在个人报告中具体列出。

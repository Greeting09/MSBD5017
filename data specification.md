# Member B → Agent 量化交接包

这是当前 24 行评估表对应的真实实验交接，状态为 **Exploratory**。2026 年样本已经查看过。包内原评估结果按原始字节复制，逐日预测从同一实验的已保存记录提取。

## 文件与接入

| 文件 | 用途 |
|---|---|
| evaluations.csv | 原 24 行表，字段及字节保持一致。四指标 × 1／7 日期限 × 0／1／2 日额外滞后 |
| oos_predictions.csv | 7,512 行长表。每行唯一对应一个 metric、期限、滞后和 origin_utc |
| saved_parameters.json | 原实验保存的 48 条参数记录，含基准、market-only、候选及额外对照。含参数选择网格、截距、系数、中心及尺度 |
| experiment_metadata.exploratory.json | 探索性元数据、内容标识、训练／验证截止日和实际文件 SHA-256 |
| validation_report.json | 本包独立审计结果，覆盖 24 组误差、72 个区间、来源收益、参数重放和共同评分日期 |
| question_bank_reference.json | 量化问题参考答案，供与 Agent 的真实题库对照 |
| uncertainty_method.txt | 重抽样算法、随机种子和区间含义 |
| code/ | 原研究核心代码，以及独立可运行的原始数据重建、参数重放审计与可选重训练入口 |
| data/ | 原日频输入、原始缓存与来源说明 |

### manifest 的真实状态

本包**不提供 experiment_manifest.json**。保存的模型参数没有可靠的历史冻结时间，文件名或修改时间也不能证明事前冻结。exploratory 元数据的 frozen_at 为 null，sample_previously_inspected 为 true。packaged_at_utc 仅记录交接打包时间。模型版本和实验编号是本次为现有文件分配的内容标识。

未收到 Agent 仓库中的 data/experiment_manifest.example.json、question_bank.json 和 eth_agent.validate_handoff 实现。因此参考答案是单独文件，本包自己的审计脚本已经实际运行。连接同学接入时应继续显示 Exploratory，将 evaluations.csv 和 oos_predictions.csv 放入 B/ 即可使用既有校验入口。不要将 exploratory 元数据改名为冻结 manifest。

## 字段、公式与时间口径

逐日预测 metric 与评估表 model 一致。baseline_prediction 为含 DEX 的基准预测。origin_utc、exit_utc 和 feature_observation_utc 均为 YYYY-MM-DD 的 UTC 日期标签。actual_return、baseline_prediction 和 model_prediction 均为小数收益率。

目标为 P(exit)/P(origin)−1，exit−origin 等于 horizon_days。以日期 t 的日末参考价为预测起点，市场变量来自 t−1 日，DEX 与新增链上变量来自 t−1−extra_lag_days 日。feature_observation_utc 记录链上输入观测日，不能作为已验证的实际发布时间。

基准特征顺序由参数记录的 columns 定义，内容为过去 1 日收益、过去 30 日收益波动率、DEX 成交额异常值。30 日波动率用 ddof=0。交易数、活跃地址、DEX 与 TVL 水平都对原值取自然对数，使用前 30 个完整日的对数均值和总体标准差计算 z 分数。TVL 日变化率候选先计算 log(TVL_s)−log(TVL_(s−1))，再用此前 30 个日变化计算 z 分数。

所有模型／滞后统一从原数据第 34 个索引（2022-02-04）开始，确保 TVL 日变化率有足够窗口。核心构造器先清除基础特征／目标缺失，再对新增 TVL 特征断言有限值。已有数据中没有剩余缺失。原始字段缺失会使输入校验失败，无法生成的窗口被起点截断排除，数据未进行插值或向后填充。

探索拟合用起点位于 2022 年以来且 exit 不晚于 2024-12-31 的样本。验证用起点不早于 2025-01-01 且 exit 不晚于 2025-12-31 的样本。各自剔除跨界标签。选定参数后重拟合使用所有 exit 不晚于 2025-12-31 的可用样本，包括探索／验证边界上的已到期标签。评估起点从 2026-01-01 开始，最后 exit 为 2026-11-13。历史数据发布和修订记录不完整。

lambda 网格为 [0,0.01,0.1,1]，按验证 MSE 最低选择，完全相同时取较大 lambda。拟合先用该训练集的均值和总体标准差标准化特征，截距为目标均值，系数计算为 (Z'Z+n×lambda×I)⁻¹Z'(y−mean(y))。lambda=0 使用最小二乘。重拟合重新计算标准化参数，评估期间固定使用保存参数。

## 复现与审计

在交接包的父目录执行。Python 3.12 是对方的示例环境。本包记录的是当前实际通过审计的 Python 及 NumPy／Pandas 版本，详见 exploratory 元数据，历史运行环境未单独记录。参数选择和模型拟合均为确定性计算，随机性只来自 bootstrap。

```sh
python -m pip install -r B/requirements.txt
python -X utf8 B/code/training_and_evaluation.py
```

默认运行执行哈希核对、用原参数重放预测、复算 24 组 RMSE、72 个置信区间、评分日期及目标收益，并写入 validation_report.json。对比容差为收益 1e-14、预测 1e-12、RMSE／区间 1e-9 bp。

从原始 API 缓存重建数据，输出到独立目录，核对与交付输入逐字节一致。

```sh
python -X utf8 B/code/raw_to_daily.py --output reproduced/eth_daily_features.csv
```

需要独立重新训练时运行以下命令。它在新目录生成参数和结果，并与原 48 条参数记录比较。函数名 freeze 继承原研究代码，只表示保存参数文件，不证明历史上存在可核实的事前冻结。

```sh
python -X utf8 B/code/training_and_evaluation.py --retrain-output reproduced/models
```

## 参考结论

- TVL 水平主设定下 7 日误差下降约 2.840 bp，但 14 日区间包含零，改善证据不足。六组点估计均改善，六组区间均含零。
- 活跃地址 7 日误差在三种滞后均增加，三个 14 日区间均完全高于零。多重比较未调整。
- 额外滞后 0、1、2 日对应 t−1、t−2、t−3 日链上数据，预测期限保持一致。
- 区间没有提供盈利概率，当前实验没有验证可执行交易策略。

## 文件版本

文件哈希针对包内实际字节计算。若 Agent 重写 CSV 编码、日期或换行，应对新文件重新计算哈希并记录转换。SHA256SUMS.txt 提供所有交付文件的清单。该清单和元数据都不能独立证明历史事前冻结。

# ETH 日频特征表｜来源、统计口径与复核

适用文件为 [eth_daily_features.csv](eth_daily_features.csv)。原始快照采集于 **2026-11-14 约 02:13 UTC**，特征表覆盖 **2022-01-01 至 2026-11-13（UTC，含首尾）**，连续 1,778 天，七列均无缺失。项目使用两个公开数据源。Alchemy RPC 用于独立抽查。

## 逐列来源与统计口径

| CSV 列 | 来源及原始字段 | 统计口径 |
|---|---|---|
| `date` | 项目生成连续日期索引。Coin Metrics 用 `data[].time`，DefiLlama 用 TVL 的 `date` 或 DEX 图表的 Unix 秒 | 统一按 UTC 日历日对齐。Coin Metrics 取 UTC 日期标签，DefiLlama 将 Unix 秒转 UTC 日期。 |
| `eth_price_usd` | Coin Metrics Community，`data[].PriceUSD` | 每枚 ETH 的 **UTC 日末美元参考价**。Coin Metrics 用该日区间起点 00:00 UTC 标记这笔日末值，价格由其参考汇率方法计算。 |
| `eth_return_1d` | 由 Coin Metrics 两个连续 UTC 日的 `PriceUSD` 计算 | 简单收益率 `P(t) / P(t−1) − 1`。0.02 表示 2%。首日使用 2021-12-31 的价格作为分母。 |
| `transaction_count` | Coin Metrics Community，`data[].TxCnt` | Ethereum 当日记录在链上的用户发起交易数，按 Coin Metrics 的交易计数规则。链上已有记录的交易可能计入，即使没有发生原生币转移。 |
| `active_addresses` | Coin Metrics Community，`data[].AdrActCnt` | 当日参与账本变化的去重地址数，发起方和接收方都纳入，同一地址一天内只计一次。口径覆盖供应商纳入的账本事件，包含其规则下的挖矿或质押奖励等活动。单位是地址。 |
| `ethereum_tvl_usd` | DefiLlama，`/v2/historicalChainTvl/Ethereum` 响应的 `[].tvl` | DefiLlama 默认口径下计入 Ethereum 链的协议锁仓美元总价值，按快照的 UTC 日期标签对齐。该值同时受代币价格和余额变化影响。 |
| `ethereum_dex_volume_usd` | DefiLlama，`/overview/dexs/Ethereum` 响应的 `totalDataChart[][1]`，`dataType=dailyVolume` | Ethereum 链上已覆盖的 DEX 当日现货兑换美元成交额。每笔兑换按一侧计量，包含交易费用，采用供应商去重口径。 |

日频表使用来源提供的日期标签。该标签本身没有记录数据何时发布、何时最终确定或经历了哪些回填。做历史预测时应保留发布时滞假设。 [Coin Metrics 价格](https://docs.coinmetrics.io/network-data/network-data-overview/market/price) · [时间戳惯例](https://docs.coinmetrics.io/service-and-support/faqs) · [交易数](https://docs.coinmetrics.io/network-data/network-data-overview/transactions/transactions) · [活跃地址](https://docs.coinmetrics.io/network-data/network-data-overview/addresses/active-addresses) · [DefiLlama 指标定义](https://docs.llama.fi/analysts/data-definitions)

## DefiLlama 协议覆盖

- **TVL** 按 DefiLlama 的链级默认规则汇总各协议在 Ethereum 上计入的资产。原生 ETH 质押排除，流动性质押默认不计入链 TVL，桥接 TVL 单独统计。借出资产、协议自身治理代币质押和供应商标记的重复计算项按其默认口径处理。历史链 API 每日只提供日期和总额，原快照无法列出每个 UTC 日实际贡献的完整协议名单。公开的 `/protocols` 可查看抓取时的协议目录，个别协议可再用 `/protocol/{slug}` 查明细。目录反映请求时的覆盖情况。
- **DEX 成交额** 包含 DefiLlama 跟踪并归属到 Ethereum 的现货兑换项目。原始 `defillama_dex.json` 的 `protocols` 有 **182 条协议元数据**，可查到 Uniswap V1–V4、Curve DEX、SushiSwap、Balancer V2 等示例。这个元数据列表反映快照里有哪些项目记录。某项目是否在某日实际贡献、以及贡献多少，需要按日的协议拆分。原请求设置了 `excludeTotalDataChartBreakdown=true`。如需获取拆分，重新请求时可尝试设为 `false` 并检查 `totalDataChartBreakdown`。聚合器路由量和永续合约成交额采用独立口径。Arbitrum、Base 等其他链的独立成交额未合并至本列。 [DefiLlama API 文档](https://api-docs.defillama.com/) · [TVL 与成交额规则](https://docs.llama.fi/analysts/data-definitions)

## 下载与复核

以下端点均为公开 GET 请求，采集无需 API key。

| 数据 | 请求 |
|---|---|
| Coin Metrics | `https://community-api.coinmetrics.io/v4/timeseries/asset-metrics?assets=eth&metrics=PriceUSD%2CTxCnt%2CAdrActCnt&frequency=1d&start_time=2021-12-31&end_time=2026-11-13&page_size=10000` |
| Ethereum TVL | `https://api.llama.fi/v2/historicalChainTvl/Ethereum` |
| Ethereum DEX 成交额 | `https://api.llama.fi/overview/dexs/Ethereum?excludeTotalDataChart=false&excludeTotalDataChartBreakdown=true&dataType=dailyVolume` |

使用 Node.js 22，从项目根目录运行。脚本保存原始 JSON、请求 URL、HTTP 状态、服务器日期、抓取时间、记录数及 SHA-256。Coin Metrics 如有下一页会继续下载。默认写入 `work/raw_recheck/`，原始快照留在单独目录。 [采集与复核脚本](collect_eth_sources.mjs)

```sh
node outputs/collect_eth_sources.mjs
```

用冻结快照复核报告所用 CSV。压缩包内附原始请求清单及 `SHA256SUMS.txt`。

```sh
python -m zipfile -e outputs/eth_raw_api_cache.zip work/raw_frozen
node outputs/collect_eth_sources.mjs --offline --raw-dir work/raw_frozen --verify-csv outputs/eth_daily_features.csv
```

也可将新下载的响应与已交付 CSV 比较。若出现差异，脚本报告具体日期与字段，并返回非零退出状态。

```sh
node outputs/collect_eth_sources.mjs --verify-csv outputs/eth_daily_features.csv
```

用冻结快照实际复核了 **1,778 个日期和 10,668 个数值，差异为 0**。重新下载时三个接口均返回 HTTP 200，本次复查只发现以下两处差异，交付 CSV 保留原始版本。复核表明交付值可由缓存重算。哈希可检查缓存内容是否改变。

| UTC 日期 | 字段 | 原快照（USD） | 本次重新下载（USD） |
|---|---|---:|---:|
| 2026-11-13 | Ethereum TVL | 40,155,278,971 | 40,357,903,139 |
| 2026-11-13 | Ethereum DEX 成交额 | 2,243,361,867.37 | 2,312,267,189.38 |

[原始 API 缓存与校验清单](eth_raw_api_cache.zip)

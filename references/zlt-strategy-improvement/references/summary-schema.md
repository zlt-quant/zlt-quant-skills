# 摘要 JSON 与脚本加工字段契约

## 必须由 `backtest_summary.py` 输出的指标

| 指标 | 输出位置 | 数据来源 | 口径 |
|---|---|---|---|
| 月度收益 | `derived_metrics.monthly_returns` / `detail_extras.monthly_returns` | detail.日期、策略收益、基准收益 | 在累计收益率列上逐月接链：本月末行 / 上月末行 - 1，首期以 0 为基 |
| 月度超额 | `derived_metrics.monthly_returns` / `detail_extras.monthly_excess_returns` | detail.日期、策略收益、基准收益 | 月度策略收益 - 月度基准收益，算术差 |
| 分年度收益 | `detail_extras.annual_returns` | detail.日期、策略收益 | 与月度同列同口径接链：本年末行 / 上年末行 - 1，首年以 0 为基 |
| 最大回撤区间与恢复日 | `derived_metrics.drawdown_detail` / `detail_extras.drawdown_detail` | detail.日期、总资产 | 基于资产曲线扫描峰值、谷值、恢复日 |
| 平均持仓数量 | `derived_metrics.position_analytics` / `detail_extras.avg_position_count` | position.日期、证券代码、数量 | 每日数量>0 的证券数取均值 |
| 持仓集中度 | `derived_metrics.position_analytics` / `detail_extras.position_concentration` | position.仓位占比 | 期末 Top1/Top5/Top10 仓位占比与 HHI |
| Top 持仓 | `derived_metrics.position_analytics` / `detail_extras.top_positions` | position.市值/价值、仓位占比 | 期末按仓位占比降序排序 |
| Top 浮盈/浮亏持仓 | `derived_metrics.position_analytics` | position.盈亏/逐笔浮盈 | 期末按持仓浮盈亏排序；不是全周期收益归因 |
| Top 盈利/亏损交易 | `derived_metrics.trade_analytics` / `detail_extras.top_profit_trades` / `detail_extras.top_loss_trades` | entrust.平仓盈亏 | 按卖出委托的平仓盈亏排序；不做复杂买卖配对 |
| Top 手续费/成交金额标的 | `derived_metrics.trade_analytics` | entrust.手续费、成交金额 | 按证券代码聚合排序 |
| 滑点敏感性 | `derived_metrics.slippage_sensitivity` / `detail_extras.breakeven_slippage_bps` | entrust.成交金额、期末资产、初始资金 | 额外 1/3/5/10/20bps 滑点对净利润的拖累模拟 |
| 交易异常前置审查 | `trading_anomaly_audit` / `derived_metrics.trading_anomaly_audit` / `detail_extras.trading_anomaly_audit` | entrust、detail、position、脚本加工指标 | 判断是否存在阻断回测表现解读的交易行为异常 |

月度与年度同列同口径，因此**年内逐月连乘等于该年的年度收益，逐年连乘等于期末累计收益率**，这条恒等式无条件成立。旧口径按「当月首行到当月末行」切段，每跨一个月丢一次月间涨跌；见到逐月连乘对不上年度行，是接链实现出了问题，不要改回按月切段。

## JSON 顶层键

- `ok`、`schema_version`、`backtest_id`、`inputs`、`effective_config`、`backtest_period`、`metrics`、`orders`、`execution_summary`、`artifacts`、`final_positions`、`end_asset`、`raw_fields`、`derived_metrics`、`trading_anomaly_audit`、`data_quality`、`detail_extras`、`report_markdown`、`notes`
- 当传入 `--output-json` 时，还应包含 `outputs.summary_json`；`outputs.report_markdown` 为可选调试字段，不作为依赖契约。

`--compact` 是回测完成后的快速验收契约，stdout 顶层只保留 `ok`、`schema_version`、`backtest_id`、`effective_config`、`backtest_period`、`metrics`、`final_positions`、`execution_summary`、`analysis_gate`、`artifacts`、`warnings`、`advisories`，传入 `--output-json` 时另含 `outputs`。`--output-json` 落盘内容仍遵循上面的完整摘要契约，供 HTML 和下游分析复用。其中：

- 收益明细存在 `回测ID` / `backtest_id` / `runId` 列时，必须与 `--backtest-id` 一致且整表唯一；不一致直接失败，不得用调用参数覆盖产物身份。
- `execution_summary.filled_buys / filled_sells` 只统计真实成交，不用全部委托数代替。
- `execution_summary.holding_period_trading_days` 只对已成交买卖按证券 FIFO 配对，并按收益明细中的交易日序列计算直方图。
- `execution_summary.open_positions.count` 以末日持仓 CSV 的正数量证券数为准；`unclosed_buy_lots` 是委托配对辅助证据，两者不一致时保留 warning。
- `execution_summary.log_failures` 区分正常拒单、结构性失败、策略跟随提示和未分类失败；`analysis_gate` 不是模型推断结果。

## `effective_config` 成本配置快照

传入 `--tradesetting` 时，按绑定本次运行的费率模板落一份配置快照。字段名保留兼容；策略初始化可能覆盖费用和滑点，这不是引擎实际生效值的证据。**必须在摘要生成时捕获**：`tradesetting.json` 会被之后的回测覆盖，等到出报告时再读，读到的可能是另一次回测的配置。

| 字段 | 类型 | 单位 | 说明 |
|---|---|---|---|
| `source` | string \| null | — | 取值来源，当前只有 `tradesetting.json`；未捕获时为 `null` |
| `config_backtest_id` | string \| null | — | 配置文件自称的回测 ID，原样取出，不做修正 |
| `matches_run` | bool \| null | — | `config_backtest_id` 是否等于本次 `backtest_id`；为 `false` 时配置可能属于另一次回测 |
| `asset_class` | string \| null | — | `fund` / `stock` / `bond` / `future`，由成交证券代码判定；混合或无法判定时为 `null` |
| `open_commission_bps` | float \| null | 万分之 N | 买入佣金费率，按 `asset_class` 取对应费率行 |
| `close_commission_bps` | float \| null | 万分之 N | 卖出佣金费率 |
| `min_commission_yuan` | float \| null | 元 | 每笔最低佣金 |
| `close_tax_per_mille` | float \| null | 千分之 N | 卖出印花税；基金与债券无此项，取 `0.0` |
| `slippage_pct` | float \| null | % | 滑点，由配置中的小数乘 100 得到 |
| `reason` | string \| null | — | 捕获失败或无法判定时的中文说明；成功时为 `null` |

约定：

- 未传 `--tradesetting` 或文件不可读时，本键仍然存在，数值字段为 `null` 并在 `reason` 写明原因。不得省略该键，也不得凭空填数。
- `matches_run` 为 `false` 时照常输出数值，由下游决定如何打折，脚本不代为隐藏。
- 数值单位由本表固定，写进代码或报告前必须换算；换算规则见 `strategy-spec-contract.md` 的费率单位换算一节。
- `asset_class` 为 `null` 时不要拿其他资产类别的费率行顶替。ETF 套用股票行会把万分之 0.1 的基金费率报成万分之三，并凭空加出卖出千一的印花税。

## `data_quality` 的两级告知

两个字符串数组，分级是**按字段**，下游不要靠文案匹配去猜。

| 字段 | 含义 | 渲染端行为 |
|---|---|---|
| `warnings` | 这份数据不能这么用：CSV 缺行、买卖方向字段未识别、产物与请求不是同一次回测 | 阻断，暂停研究结论与评级 |
| `advisories` | 这段值得看一眼，但成因未定 | 只提示，不影响结论 |

当前 `advisories` 只有一类：收益明细的日期连续性检查。相邻两个交易日相隔超过 12 个自然日时逐条列出，给出起止日期与自然日数；最多列 5 处，其余只报总数。

阈值取 12，是因为 A 股最长法定休市在相邻交易日之间约 9-10 天，实测上限是 2020 年延长后的春节 11 天。

**这一类必须留在 `advisories`。** 本脚本不持有交易日历，无法区分行情数据缺口与超长休市，文案里写明了成因未确定 —— 一条自己都判不出成因的检查，不该有权把整份报告的结论判为不可用。而且 12 天只比实测上限多一天余量（五年里出现过三次 11 天：2020 春节、2023 国庆、2024 春节），当阻断项用，一次稍长的休市就会误伤。上一个这么做的门禁逼得调用方挪动回测起始日去换绿灯，展示层的检查最后选择了研究样本。

`--compact` 的 stdout 里，`warnings` 与 `advisories` 同样分两个键，不合并。

## `detail_extras` 关键字段

| 字段 | 类型 | 说明 |
|---|---|---|
| `annual_returns` | `{年份: 收益率}` | 分年度收益率，百分比数值；接链口径，逐年连乘等于期末累计收益率 |
| `monthly_excess_returns` | `[{month, excess}]` | 月度超额收益序列 |
| `drawdown_detail` | `{start, end, recovery_date, duration_days}` | 最大回撤时序细节；recovery_date 若未恢复为 null |
| `max_consecutive_loss_days` | int | 最大连续亏损交易日数 |
| `skewness` | float | 日收益率偏度 |
| `kurtosis` | float | 日收益率超额峰度（减 3） |
| `calmar_ratio` | float | 年化收益率 / 最大回撤绝对值 |
| `annual_turnover_rate` | float | 年化双边换手率（%） |
| `breakeven_slippage_bps` | float | 盈亏平衡滑点（基点） |
| `avg_holding_days` | float | 旧版完整摘要按委托日期差估算的平均日历天数；需要交易日持有期时使用 compact 的 `holding_period_trading_days` |
| `avg_position_count` | float | 回测期间平均持仓股票数 |
| `monthly_returns` | `[{month, strategy_return, benchmark_return, excess_return}]` | 月度收益、基准收益和超额收益；接链口径，年内逐月连乘等于该年的年度收益 |
| `position_concentration` | `{top1_ratio, top5_ratio, top10_ratio, hhi}` | 期末持仓集中度 |
| `top_positions` | `[{security, name, quantity, market_value, position_ratio, unrealized_pnl}]` | 期末 Top 持仓 |
| `top_profit_trades` | `[{security, name, date, pnl, fee, amount}]` | Top 盈利卖出委托，基于平仓盈亏 |
| `top_loss_trades` | `[{security, name, date, pnl, fee, amount}]` | Top 亏损卖出委托，基于平仓盈亏 |
| `market_condition_breakdown` | object | 牛熊市分层数据 |
| `trading_anomaly_audit` | object | 交易行为异常前置审查，若存在 critical/high 异常则阻断完整收益分析 |

`market_condition_breakdown` 结构：

```json
{
  "up_months_strategy_avg": 2.1,
  "up_months_benchmark_avg": 3.5,
  "down_months_strategy_avg": -0.8,
  "down_months_benchmark_avg": -2.3,
  "upside_capture": 0.60,
  "downside_capture": 0.35
}
```

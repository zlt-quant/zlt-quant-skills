# 深度回测分析、归因与多版本比较细则

本参考保存 `zlt-backtest-result-analysis` 的完整 7 步分析流程、交易归因、多版本同口径比较及数据准备计量细则；仅在用户明确要求单次深度分析、交易归因、多版本比较或核对数据体量时按需读取。

## 数据准备范围与体量计量口径

- 解释数据准备范围或体量时，以 `finalization.json` 的 `delivery.data_preparation_text` 为权威计量说明；需要请求日期或任务详情时再读 `outputs.data_preparation_json`。
- 简要交付保留日期边界、缓存／新增区别、单位和未计量项。`covered=true` 只证明本地可用，不代表新增下载为零；任务完成总量含缓存，只有匹配且一致的缓存／终态计数才能确定新增压缩数据。
- 未知保留未知，不把日志未列任务当零，不把任务相加冒充去重总量，不从相同计数推断同一批文件；磁盘大小、压缩数据与网络字节分别按证据解释。

## 完整单次深度分析步骤（步骤 1–7）

### 步骤 1 — 验证 CSV 三件套存在且非空
优先按本次回测目录（`--backtest-dir` 下的 `log/zlt_backtest_profit_detail.csv`、`zlt_entrust.csv`、`zlt_daily_position_profit.csv`），或旧式导出目录 `<zlt_root>/Users/projects/<strategy_id>/csv-data/` 下 `BT-<id>_detail_<ts>.csv`、`BT-<id>_entrust_<ts>.csv`、`BT-<id>_position_<ts>.csv` 核对文件均存在且收益明细至少一行数据。

### 步骤 2 — 提取权威摘要（必须调用 `scripts/backtest_summary.py`）
命令模板与契约见 `references/backtest-summary-contract.md`。核验 `ok == true`、关键字段非空、含 `raw_fields` / `derived_metrics` / `data_quality` 且优先落盘到 `<strategy_workspace>\analysis\summaries\<backtest_id>_summary.json`。若 `ok == false`，按 `reason` 如实报告“证据不足”，**不要**自己用 pandas / SQL 补算核心指标表。

### 步骤 3 — 日志交叉验证（可选）
核对 `strategy.log`、`strategy_py.log` 中的 `backtest_id` 与结果库一致且无异常中断。

### 步骤 3.5 — 交易记录最低可用性门禁
读取 `trading_anomaly_audit`：
- `should_continue_performance_analysis == false` 或 `passed == false`：停止收益分析，读取并使用 `references/unavailable-trading-report-template.md`。
- `status == warning`：可继续分析，但在报告“⚠️ 稳健性说明”与“持仓与交易行为解释”中点名提示。
- 阻断级异常仅限 `NO_ENTRUST_ROWS`、`NO_FILLED_TRADES`；`NO_BUY_ORDERS` 与 `NO_SELL_ORDERS` 为非阻断 `warning`（`review_required`），可继续分析并须结合回测前持仓/窗口/期末持仓解释。同日多笔买入、高换手、网格、T+0、ETF 再平衡等形态仅作观察，不作门禁拦截。

### 步骤 4 — 核心指标分析
仅引用摘要 JSON、CSV、日志与配置真实存在的数据（字段口径见 `references/summary-schema.md`，评级见 `references/metric-rating.md`），覆盖：
- **收益**：累计/年化收益、基准收益、累计超额、Alpha、Beta、信息比率、日均超额。
- **风险**：最大回撤、策略/基准波动率、夏普、索提诺、Calmar、最大连亏天数、偏度与峰度。
- **成本与执行**：总委托/成交/买卖数、成交额、手续费及占比、年化换手率、盈亏平衡滑点。
- **持仓与行为**：期末资产/持仓数/仓位、平均持仓与持有周期、胜率、盈亏比、持仓集中度、Top 持仓与 Top 盈亏交易。
- 缺失字段写“数据不足”，说明影响哪个判断。

### 步骤 4.5 — 深度交易归因模式（按需）
用户问证券贡献、手续费拖累或单笔盈亏时，运行：

```text
"<zlt_python>" "<skill_dir>\scripts\attribute_trade_records.py" --db <result.db> --pretty
```

必须检查 `pnl_method`：
- `native_closed_pnl`：以原生平仓盈亏为准；手续费/印花税/过户费单独列示，不二次扣减冒充净利润。
- `fifo_fallback`：标明“降级口径”并引用 `validation.degraded_reason`。
- `unavailable`：只报费用、成交额和数据缺口，不输出证券盈亏排名。

聚焦回答最大贡献/拖累证券、Top 盈亏卖出记录及口径、手续费拖累与高换手低盈利结构、未匹配卖出/未平仓/数量型公司行动调整（不推断现金分红与配股）。

### 步骤 4.6 — 多版本同口径比较模式（按需）
只消费标准摘要 `analysis\summaries\<backtest_id>_summary.json`，先逐版本核对 `main.py` 与 `.vscode\tradesetting.json` 的区间、资金、标的、频率、`set_benchmark`、成本与时序口径：
- 口径一致：按原值并排比较收益、夏普、信息比率、最大回撤、胜率、手续费、成交数与年化换手率；先看风险调整收益再看绝对收益，收益更高但回撤/成本/换手明显放大时只能写“更激进”。
- 口径不一致：`comparison_valid = false`，列出不可直接比较的指标与同口径重跑边界，不得选出赢家。
- 输出参与版本与摘要路径、口径一致性表、核心指标并排表、结构化证据卡（`comparison_valid`、`better_version`、`risk_adjusted_improved`、`drawdown_changed`、`cost_changed`、`turnover_changed`）及解释。生成 Walk-Forward 窗口与过拟合评级转交 `zlt-overfit-risk-evaluator`。

### 步骤 5 — 市场环境适应性分析
优先使用 `derived_metrics.market_condition_breakdown` / `detail_extras.market_condition_breakdown`，覆盖月度收益/超额稳定性、涨跌月份表现差异、上/下行捕获率与极端行情特征；缺失时明确“市场分层数据不足”，不自行估算捕获率。

### 步骤 6 — 资金曲线行为解释
基于步骤 4/5 真实指标解释收益来源（趋势/选股/集中度/Beta）、最大回撤区间与恢复、成本与滑点侵蚀、超额持续性，确保结论与数字不矛盾。

### 步骤 7 — 输出 Markdown 分析报告（仅明确要求深度分析时）
读取 `references/full-analysis-report-template.md`，保留固定章节、小节、表头和“⚠️ 稳健性说明”；所有指标必须有明确来源，缺失项写“数据不足”。

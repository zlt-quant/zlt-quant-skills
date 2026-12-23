本指南位于 `guide.md`；`guide.md 所在的能力目录` 是路径锚点。`scripts/`、`assets/`、`references/` 均从该目录解析；涉及 SDK 的 `../../docs/` 引用按根入口的运行时文档定位规则处理。跨工作流请读取对应 `../<能力名>/guide.md`，不调用子 Skill 工具。


# ZLT Backtest Result Analysis

从智量通结果库、CSV 与日志中提取真实回测证据，采用**“权威数字底座 + 开放研究智能”双轨架构**：核心绩效指标、门禁与标准报告由确定性脚本生成（绝不篡改）；用户提出开放式研究追问时，允许基于权威原始产物编写可复现 Python 代码深挖。

## 先选模式

- **回测后 HTML 交付（新回测时默认）**：新回测时默认复用统一收尾（`scripts/finalize_backtest.py`）生成的 `finalization.json`、标准摘要和内置 HTML（见 `references/html-report.md`）；默认不写完整 Markdown 分析、不生成 narrative、不做交易归因。打开已有报告并简要说明时，遵循根入口及宿主适配的“已有回测与报告定位”，直接交付 `delivery.brief_text`（或带数据简报）与原 HTML，旧记录缺简报时运行 `finalize_backtest.py --brief-record`。
- **单次深度分析 / 交易归因 / 多版本同口径比较**：用户明确要深入分析、归因或问“对比这两个版本”“V2 是不是真的更好”时，按 `references/analysis-steps-and-modes.md` 执行对应模式（单次 7 步、步骤 4.5 归因、步骤 4.6 多版本同口径比较）。单独分析已有结果时，只有用户明确要求文件、图表或可视化产物才生成 HTML。
- **开放式研究深挖（基于权威原始产物）**：当用户追问超出固定摘要模板的定制问题（如特定回撤区间踩中了哪些行业、把回测成交与本地 SDK 行情或 FinORM 财务指标做联合归因、自定义分位数/持有期拆解）时，**先守住标准摘要中的权威核心指标与交易门禁**，再使用当前 CLI 的 `research exec --mode offline`（或需行情时 `--mode sdk` / 所选 `<zlt_python>`）基于权威原始产物（`summary.json`、CSV 三件套、`results.db`）编写只读 Python 脚本完成分析；定位策略或近期收尾记录时优先用 `state --sections runtime,strategies --strategy-path <dir>`。用户希望反复使用时，将脚本保存为工作区独立 `.py` 文件，后续用 `research exec --script <path>` 复跑。

## 核心红线与配置核对

1. **执行终态权威**：新回测结果以 MCP 的 `Data.backtestOutcome` 和 `Data.isTerminal` 为准；仅 `completed` 进入正常绩效分析，`cancelled`/`terminated`/`failed` 只交付诊断结果。
2. **数据分层**：标准绩效指标、跨行统计与逐笔 FIFO 归因一律由内置权威脚本（`scripts/backtest_summary.py`、`scripts/attribute_trade_records.py`）计算并输出到 `raw_fields` / `derived_metrics` / `detail_extras`。核心指标表禁止手工重算（历史上按列位置读 CSV 多次出现 `excess_profit` 与 `benchmark_profit` 互换 bug）；开放式二次研究只在核心指标之上做扩展统计，并注明计算口径与脚本路径。
3. **配置核对**：解读前先读 `main.py` 与 `.vscode\tradesetting.json` 的 `set_benchmark(...)`、`set_order_cost(...)`、`set_slippage(...)`、`freq`、`base_tpl_obj.benchmark`、`base_tpl_obj.avoid_future`。**`base_tpl_obj.benchmark` 与 `avoid_future` 均为申明字段，不被 `proxy.run_main()` 消费**——基准以策略 `set_benchmark()` 为准，`avoid_future: true` 不证明无未来函数（判定走 `../zlt-future-function-check/guide.md`）。
4. **交易记录最低可用性门禁**：`trading_anomaly_audit.should_continue_performance_analysis == false` 或 `passed == false` 时停止绩效评价，改用 `references/unavailable-trading-report-template.md`。交易检查通过不等于研究门禁通过，研究阻断必须保留。
5. **标准归档契约**：单次回测摘要归档于 `<strategy_workspace>\analysis\summaries\<backtest_id>_summary.json`（只用 `<backtest_id>` 作主键，不拼策略名或中文标签），来自 `backtest_summary.py` stdout JSON，是多版本比较、策略改进与过拟合评估的统一输入。

## 路径、环境与按需参考

定位材料、策略或运行目录时，先执行根入口的宿主路径定位规则；不能唯一定位时列出候选并询问用户。
- 定位策略目录或 CSV：用户给了路径就用它，否则在当前任务关联目录查找，仍不唯一则请用户选择或经平台查询；不假定固定盘符或扫描无关目录。
- 本文件写工具裸名（如 `backtest_results`）；各 MCP 客户端以该裸名结尾为准。

执行脚本统一用所选安装记录的 `<zlt_python>`（不退回系统 Python）；纯已有报告交付不先查 SDK 解释器。

| 需要时读取 | 路径 |
|---|---|
| 完整 7 步分析、步骤 4.5 归因、步骤 4.6 多版本比较、数据准备计量 | `references/analysis-steps-and-modes.md` |
| 摘要脚本调用契约 / 字段 Schema / A 股指标评级 | `references/backtest-summary-contract.md` / `references/summary-schema.md` / `references/metric-rating.md` |
| HTML 产物模式与视觉契约 | `references/html-report.md` / `references/report-contract.md` |
| 报告模板（交易不可用 / 完整分析） | `references/unavailable-trading-report-template.md` / `references/full-analysis-report-template.md` |

## 完成判定

- **新回测默认交付 / 已有报告简报**：复用 `finalization.json` 交付权威简报与原 HTML（见 `../zlt-run-backtest-from-workspace/guide.md` 与宿主适配）。
- **单次深度分析**：CSV 三件套核实、摘要 `ok == true` 并优先归档、`trading_anomaly_audit` 门禁已执行、7 步分析与“⚠️ 稳健性说明”齐备。
- **交易归因 / 多版本比较 / HTML 产物**：分别核验 `pnl_method` 与限制、同口径一致性与结构化证据卡、`report_html.py` 返回文件存在及桌面/375px/打印检查；叠加开放式 `research exec` 深挖时，另附脚本路径、退出码 0、计算口径及数据来源。旧响应缺少 MCP 业务状态时不自行补判原生错误码，改查原 run ID 后收尾。

本指南位于 `guide.md`；`guide.md 所在的能力目录` 是路径锚点。`scripts/`、`assets/`、`references/` 均从该目录解析；涉及 SDK 的 `../../docs/` 引用按根入口的运行时文档定位规则处理。跨工作流请读取对应 `../<能力名>/guide.md`，不调用子 Skill 工具。


# ZLT 工作区回测执行

目标：从已有策略配置运行一次完整的 ZLT 回测，验证真实结果，并默认生成和展示内置离线 HTML 报告。本 skill 自带 `../zlt-future-function-check/guide.md` 的轻量检查脚本，但不负责深度绩效归因、深度未来函数审计、过拟合评估或上线准备度评估。

本文命令中的 `<guide_dir>` 是**本指南文件所在目录**，不是顶层 Skill 入口目录。单入口包里的收尾脚本位于 `<顶层Skill目录>\references\zlt-run-backtest-from-workspace\scripts\finalize_backtest.py`；直接使用该路径，不从顶层 `scripts/` 猜测或枚举目录。数据准备体量计量、运行中取消与收尾选项细则按需读 `references/execution-and-data-details.md`。

## 硬性规则

- 不假设 cwd 就是目标策略目录；不凭异步“已启动”宣布完成，必须等到终态。
- 普通回测交付只消费 `finalization.json` 的状态、`delivery.text` 与报告路径；用户要求具体指标或分析时从权威摘要引用，不再先调用 `backtest_results`（`view="profit"`），不自行解析 CSV 或重算核心指标。
- 原样平台模板跳过源码审查；新写、迁移或改码使用自带 `scripts/check_future_function.py` 和 `scripts/strategy_semantic_check.py`。任一终态后运行 `scripts/finalize_backtest.py` 统一收尾（内部调用 `backtest_summary.py --compact` 和 `report_html.py`），禁止临时写脚本替代权威收尾。
- 不编造指标；仅用户明确要求或确认后才停止/取消回测，并确认终态后收尾。
- 按根入口及宿主适配选择入口，鉴权与 runtime 由业务工具内部检查；不以本地数据库或扫描客户端工程代替平台调用。
- 本文件写工具裸名（如 `strategy_manage`）；各 MCP 客户端以该裸名结尾为准。
- **参数、单位、状态枚举与轮询节奏以工具自身说明为准，本文件不复述。** 已知工具名缺 schema 时只定点发现。
- 新建策略先路由到 `../zlt-strategy-builder/guide.md`；`treeId` 是分类 ID，不是 `strategyId`。

## 工作流程

### 1. 定位策略目录

定位材料、策略或运行目录时，先执行根入口的宿主路径定位规则；不能唯一定位时列出候选并询问用户。
优先用户给定路径或任务已核实路径；支持 `state` 时可用单次快照核对策略列表；不从仓库根递归扫描，`backtest/<运行目录>/` 不计为候选策略。候选不唯一时请用户选择或给出绝对路径。

### 2. 读取配置、判定改码与参数核对

读取策略根 `.vscode/tradesetting.json`、入口文件（通常 `main.py`）和 `strategy-spec.json`（存在时）。根目录配置是工作区/调试基线，不冒充最近正式回测；运行身份以 `runId` 为准。

- **原样平台模板**（未改策略代码，仅改日期/资金/费用不算改码）：跳过语法编译、逐项 API/语义审计、未来函数扫描和短窗口冒烟；不要求源码哈希、SDK 指纹或模板验收凭证，源码检查标记“不适用：原样平台模板”。
- **新写、迁移或修改代码**：完成语法与 API 检查并执行：

```powershell
& "<zlt_python>" -B "<guide_dir>\scripts\check_future_function.py" --path "<strategy_workspace>" --pretty
& "<zlt_python>" -B "<guide_dir>\scripts\strategy_semantic_check.py" --strategy-dir "<strategy_workspace>" --pretty
```

未来函数结合 `references/zlt-api-timing.md` 复核；高风险命中与语义 `blocked` 阻断启动，`inconclusive` 人工说明证据。

所有运行都做参数检查（日期、资金、按实际标的收窄 `marketIds`、费用总费率对账、无明确阻塞直接提交由引擎补数；数据计量细节见 `references/execution-and-data-details.md`）。默认只跑一次用户指定或默认区间，不强制先跑短窗；不直接编辑 `.vscode/tradesetting.json` 绕过同步链。

### 3. 运行回测

- 首次运行、源码改动后或版本管理要求新记录：用 `backtest_run`（`mode="create"`）；仅运行时允许复用且不换代码副本时才用 `backtest_run`（`mode="rerun"`，不带新源码改动）。
- 改码分支核对新运行副本包含本次改动；有部分覆盖时传策略/运行目录与覆盖由管线合并，无覆盖且支持库继承时省略 `runParams`，旧工具才显式传完整字段，不得只传 `strategyId` 丢掉已有配置。运行中取消等细节见 `references/execution-and-data-details.md`。

### 4. 等待终态

读取结果文件前部 execution 与 decision：若响应已明确 `isTerminal=true` 直接进入第 6 步；否则按 `task_wait`（`kind="backtest"`，`mode="wait"`）阻塞等待（不支持阻塞时改用 `task_wait` `mode="peek"` 按工具节奏复查）。
执行方已托管等待时保持调用存活；按实际工具返回确认终态，不凭运行 ID、客户端弹窗、空回执或宿主 exit 0 宣布完成。

### 5. 从终态直接进入收尾

以 MCP 的 `Data.backtestOutcome` 和 `Data.isTerminal` 为准；`running`/`unknown` 继续核对原运行，不重新提交；任一终态先执行第 6 步的统一收尾，再按真实缺口决定是否诊断。若引擎在拉起 Python 前失败（运行目录为空无 `results.db`/`result.json`/`log/`，或报执行守护未就绪/工具链不可用），跳过 `finalize_backtest.py` 直接按环境阻塞原样上报，且同一守护故障不得重复盲提交。
CLI 跨进程调用须携带本次 `runId` 与 `codePath`，每次尝试使用新的结果目标，已有任务或状态未知时不重发可能已生效的请求。
仅当用户明确要求收益接口或摘要与接口矛盾时才调 `backtest_results`（`view="profit"`）。出现明显异常时在交付标准产物后补日志证据；仅任务已授权改码与回测时，最多一次有证据支持的代码修正和一次短窗口诊断重跑，改码后重做未来函数与语义检查。

### 6. 终态后置门禁：统一收尾

任一终态后立即用同一 `<zlt_python>` 运行统一收尾（脚本内均显式 `-B`）：

```powershell
& "<zlt_python>" -B "<guide_dir>\scripts\finalize_backtest.py" --backtest-dir "<run_dir>" --backtest-id "<run_id>" --output-dir "<strategy_workspace>\analysis" --terminal-result "<本次终态响应.json>" --report-options "<本次报告选项.json>"
```

配置快照缺失且本次创建/重跑响应有参数证据时补传 `--run-result "<本次创建或重跑响应.json>"`；失败/取消时省略 `--report-options`。报告选项只填已有证据支持的事实（固定证券池无带日期的 PIT/快照证据时不追加历史指数成分身份，详见 `references/execution-and-data-details.md` 与 `references/html-report.md`）。

直接 Read 本次 `finalization.json` 开头 80 行确认 `execution`、`trading`、`research`、`delivery` 与 `outputs`：不得把交易记录完整性通过概括成“研究门禁全部通过”。使用 `finalization.json` 返回的实际报告路径，必须直接展示该 HTML（无法预览时说明限制并给绝对路径），交付 `delivery.brief_text`（问数据时用 `delivery.brief_with_data_text`），不重复指标表或流程清单。失败/取消无法生成 HTML 时必须报告准确失败阶段和证据路径，不得发送最终回复并省略失败阶段。

## 完成标准

1. 已确认策略目录并读取配置与入口（`strategy-spec.json` 存在时已完成语义对账）。
2. 原样模板源码检查记不适用；新写/改码已完成未来函数与语义检查。
3. 业务调用无未处理的鉴权或 runtime 错误。
4. 回测已到终态，终态后置门禁中的 `finalize_backtest.py` 已执行，已展示实际 HTML 或报告准确失败记录，交付 `delivery.text` 与关键限制。

## 相关工具

| 工具 | 什么时候用 |
|------|------|
| 宿主路径工具（存在时） | 按根入口及宿主适配规则定位策略与材料 |
| `strategy_manage` | 从零建工程 / 按平台模板建工程（`action="create"`） |
| `strategy_list` | 查询策略列表或找回路径（`kind="strategies"` / `"templates"`） |
| `backtest_run` | 新建回测（`mode="create"`）/ 允许复用副本时重跑（`mode="rerun"`） |
| `task_wait` | 阻塞等待终态（`mode="wait"`）/ 兜底单次复查状态（`mode="peek"`） |
| `backtest_results` | 仅用户明确要求或对账矛盾时调用（`view="profit"` / `"summary"`） |
| `backtest_results`（`view="entrust"`） | 查委托与拒单（按需）（仅在当前工具实际存在时） |
| `task_control` | 用户明确要求或确认后停止回测（`kind="backtest"`） |

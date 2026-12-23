本指南位于 `guide.md`；`guide.md 所在的能力目录` 是路径锚点。`scripts/`、`assets/`、`references/` 均从该目录解析；涉及 SDK 的 `../../docs/` 引用按根入口的运行时文档定位规则处理。跨工作流请读取对应 `../<能力名>/guide.md`，不调用子 Skill 工具。


# 智量通/ZLT 策略过拟合检测

本 Skill 用于判断 ZLT 策略或优化版本是否只是样本内表现更好，而不是具有可迁移、可交易、可解释的稳健 Alpha。所有结论必须建立在 ZLT 可真实取得的证据上（策略工程与 `main.py`、`.vscode/tradesetting.json`、`.vscode/.zltcfg.json`、真实回测 `backtest_id`、profit/entrust/position CSV、日志，以及副本工程中的样本外/滚动/参数/成本压力回测），不得只看收益/夏普/平滑曲线或未落地的理论统计名词下结论。

配套资源：

- `scripts/calc_overfit_metrics.py`：读取 profit / entrust / position CSV，输出统一 JSON 指标与 `evidence_gaps`。
- `scripts/generate_validation_windows.py`：根据回测区间或 `.vscode/tradesetting.json` 生成样本外切分与 walk-forward 窗口（调用 MCP 映射到 `runParams.start` / `runParams.end`）。
- `references/evaluation-modules.md`：模块 A–H 详细检测步骤、脚本命令、阈值、风险信号与综合评分权重表（执行检测前按需读取）。
- `references/report-template.md`：固定报告模板与推荐/禁止措辞（撰写报告时按需读取）。

运行脚本前先将当前 `guide.md` 所在目录解析为 `<skill_dir>`；`<zlt_root>` 与 `<zlt_python>` 取所选安装已确认记录，缺失时按根入口及宿主适配取得，不搜索父目录、不猜固定布局、不退回系统 Python。

---

## 一、职责边界与任务类型

- **本 Skill 负责**：检验优化版是否仅全样本更好；样本外、滚动窗口与分段是否同步改善；参数邻域是否稳健（非针尖最优）；收益是否集中在少数日期/股票/交易/行情阶段；是否依赖高换手/高成本/激进撮合；规则与参数复杂度增量是否带来样本外改善；original 与 optimized 是否同口径可比。
- **本 Skill 不负责（转交 `../zlt-future-function-check/guide.md`）**：`shift(-1)`、未来收益标签、外部/自建数据时序泄露、`rpt_period` 当可见日、未完成 bar 当已知数据、全样本训练数据透视。
- **ZLT 内置 PIT 洁净性说明**：ZLT 内置财务/估值/TTM 指标接口采用点时间口径；使用 `context.previous_date` 或等价上一交易日查询时，不得写“依赖平台是否 PIT”等不确定表述。仅外部因子、自建财务、`date=None`、盘中当前 bar 查询或按 `rpt_period` 对齐才转交未来函数检测。
- **输入洁净性前置门禁**：发现明显未来函数/数据透视疑点时，不给过拟合等级，输出 `Blocked by Data Leakage Risk`：`当前证据存在未来函数/数据透视疑点，过拟合检测结论无效；请先执行未来函数检测。`

三种任务类型：
1. **单版本过拟合风险体检**：仅一个策略/回测时，输出风险信号、缺失验证与是否建议重测；无对照组不得说“优化版过拟合”，无样本外/扰动重测不得给 `Low`。
2. **双版本优化过拟合评估**：同口径比较 original vs optimized 的全样本、样本外、滚动窗口、参数邻域、成本换手与复杂度变化。
3. **参数调优风险评估**：在副本工程中执行参数邻域扰动、判断稳定高原 vs 断崖恶化，绝不静默覆盖原策略。

---

## 二、输入定位、必读内容与可比性检查

如果用户没有给路径，优先自动定位，不要先反问；若已选 CLI 支持 `state`（或直连 MCP 暴露 `zlt_state`），优先用 `<selected_cli> state --sections runtime,strategies --strategy-path <dir>` 一次读取策略工程、`main.py` 哈希、`.vscode/tradesetting.json` 与近期回测收尾记录：

定位材料、策略或运行目录时，先执行根入口的宿主路径定位规则；不能唯一定位时列出候选并询问用户。

执行结论前必读：`.vscode/tradesetting.json`、`.vscode/.zltcfg.json`（若存在）、`main.py` 及其本地 import、已有 profit/entrust/position CSV 及异常日志。记录起止日期（映射 `runParams.start`/`runParams.end`）、`freq`、`trade_type`、`marketIds`、`initial_capital`、`benchmark`、`matching_mode`、`avoid_future`、`slippage`、费率模板、`st_parmas` 与回测 ID。

- **轻量洁净性核对**：`avoid_future` 仅为历史兼容声明字段，当前 SDK 不消费，其真假或缺失既不证明防前视也不单独触发暂停；命中明显 `shift(-1)`/`pct_change(-1)`/`future_return`/`next_return`、`get_price(..., include_now=True)` 未说明理由、全样本训练/标准化/排序直接回测、或固定 `eDate` 一次性取全样本时，暂停过拟合检测并转未来函数检测。
- **双版本可比性检查**：核对起止日期、频率、市场范围、股票池、基准、初始资金、撮合、滑点、手续费、复权、调仓时间与交易约束；若区间更短/避开亏损期、成本更低/撮合更宽、基准不同或未说明改股票池/提频，不得直接横比全样本收益，须写明可比/不可比指标及需重跑的统一口径回测。

---

## 三、检测模块与真实重跑约束

按证据充分程度从轻到重执行模块 A–H，详细步骤、脚本命令、阈值与权重见 `references/evaluation-modules.md`：

- **无需重跑（快速评估）**：模块 A（全样本改善质量，`calc_overfit_metrics.py`）→ 模块 B（时间分段稳定性）→ 模块 C（持仓与标的贡献集中度）→ 模块 D（交易成本与执行压力分析）→ 模块 H（复杂度增量）。
- **开放深度统计验证（Track B，`research exec --mode offline` / MCP `research_exec`）**：在 `calc_overfit_metrics.py` 标准基线之外，对复杂策略可直接用 `research exec --mode offline --args-json ...` 对真实 profit/entrust/position CSV 做自定义稳健性检验（如 Deflated Sharpe、Block Bootstrap、市况分层、收益尾部去极值敏感性等），把所有真实产出写入报告的深挖扩展段（严禁编造未执行的统计检验）。
- **需副本真实重跑（标准/强评估）**：模块 D（2x/3x 手续费/滑点压力）→ 模块 E（样本外切分，`generate_validation_windows.py --mode holdout`）→ 模块 F（滚动窗口，`--mode walk_forward`）→ 模块 G（参数敏感性邻域扰动）。

真实重跑遵守 `../zlt-run-backtest-from-workspace/guide.md` 的 MCP 链路：工具选择服从源码与运行时版本管理规则；代码改过或版本管理要求新记录时用 `backtest_run`（`mode="create"`），仅允许复用所选 `runId` 且不换代码副本时才用 `backtest_run`（`mode="rerun"`），服务端拒绝后不自动重试或切 DEBUG；再通过 `task_wait`（`kind="backtest"`）等到终态（提前返回时按 `task_wait` `mode="peek"` 与工具节奏复查）。所有重跑、参数扰动和成本压力均在副本工程或临时配置中执行，绝不覆盖用户原策略。


---

## 四、执行流程与风险评分

- **快速评估**（先看一眼或不允许重跑）：定位 → 读配置/代码/CSV → 洁净性核对 → 口径检查 → 模块 A/B/C/D/H → 输出风险等级或证据缺口。
- **标准评估**（正式判断是否过拟合）：完成快速评估 → 统一口径（必要时重跑全样本）→ 样本外 → 滚动窗口 → 关键参数扰动 → 成本压力 → 汇总评分与建议。
- **强评估**（正式投研评审前）：标准评估 + 更细参数网格 + 多组样本外切分 + 更严格撮合/延迟测试 + 收益来源与逻辑一致性核查。

风险等级（`Low` / `Medium` / `High` / `Evidence Insufficient` / `Blocked by Data Leakage Risk`）：
- **`Low`**：样本外、滚动窗口、参数邻域、成本压力均有真实证据支持，且无显著集中度或复杂度风险。
- **`Medium`**：全样本改善但样本外/滚动/参数证据不完整，或有 1–2 个中风险信号。
- **`High`**：样本外恶化、参数单点最优、收益高度集中、成本压力失效、复杂度显著增加中多个信号并存。
- **`Evidence Insufficient`**：缺真实回测、缺 CSV、仅口头描述或仅单条全样本曲线。
- **保守硬规则**：缺少样本外证据 / 只有单版本结果 / 两版本口径不一致时，**最高仅能给 `Medium`，不得给 `Low`**；发现数据泄露疑点时输出 `Blocked by Data Leakage Risk` 并转未来函数检测。

---

## 五、输出纪律

按 `references/report-template.md` 的核心必答清单与措辞规范输出（无数据的检验不强填占位空表，而是明确记入“证据缺口”并按需追加 `research exec --mode offline` 深度检验结果）：不编造指标、不用未读字段下结论、不展开长篇未来函数分析、不因收益提升判优化成功、不因缺证据判安全、不覆盖用户原策略；所有重跑/扰动/压力测试均须附 `backtest_id` 或 CSV 证据。

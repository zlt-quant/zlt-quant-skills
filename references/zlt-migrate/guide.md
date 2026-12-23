本指南位于 `guide.md`；`guide.md 所在的能力目录` 是路径锚点。`scripts/`、`assets/`、`references/` 均从该目录解析；涉及 SDK 的 `../../docs/` 引用按根入口的运行时文档定位规则处理。跨工作流请读取对应 `../<能力名>/guide.md`，不调用子 Skill 工具。


# ZLT Migrate

判断其他量化平台的可运行代码能否迁移到 `ZLTClient`，并在用户明确要求迁移时完成忠实转换；只在“语义映射清楚 + 本地证据完整”时认定迁移完成。

## 角色定位

两个互斥模式：

- **`preflight-only`**：用户只问“能不能迁”“迁移难度如何”或要求批量盘点时使用。只读源代码，输出 verdict、blocker 和推荐路线；不得创建或修改 ZLT 策略工程。
- **`migrate`**：用户明确要求翻译、转换或迁移代码时使用。先执行同一套只读预检，再决定能否写入策略工程。默认目标是 faithful migration（先交忠实迁移版 `original`，仅在用户明确要求时再做 `optimized`），保留原平台调度时序、下单口径、参数默认值、费用与风控，明确区分“代码已迁移”和“真实运行已验证”。

## 按需读取的参考文件

- 源平台识别、资产/调度扫描、blocker 分类、复杂度评分、verdict 与 triage JSON 契约：`references/source-triage.md`（所有模式必读）
- 官方 API 边界、11 条迁移规则（代码格式/指数与 benchmark 验证/`get_price`/PIT/持仓/历史窗口）与标准改写示例（含 `pd.Panel → get_fundamentals / get_*_indicators_seq`）：`references/migration-rules-and-examples.md`（进入 `migrate` 写代码前必读）
- 策略规格契约：`references/strategy-spec-contract.md`（进入 `migrate` 改写前必读，相对guide.md 所在的能力目录）
- 迁移报告辅助说明：`references/migration-summary.md`（进入 `migrate` 写报告时读取）

## 强约束

1. 只在最终策略代码中使用官方 ZLT API 文档里的公开函数。
2. 不把 SDK 底层函数名、截图内部名或反编译辅助函数写入 `main.py`。
3. 不为了适配 ZLT 偷偷改变原策略的调仓时点、持仓逻辑、成交假设或参数意义。
4. 输入若是文章/研报/截图思路而非 runnable code，改走 `../zlt-strategy-builder/guide.md`。
5. 迁移报告必须写清哪些语义被保留，哪些只能近似映射。
6. **不要无中生有数据**：严禁硬编码“兜底”股票列表、默认因子值或占位数据；取数失败应让异常向上传播或 `log.warning(...)` 后该 bar 跳过下单（`return`），绝不 `try/except: return <自挑列表>`。
7. **不要新增源策略没有的配置**：源代码中未显式写的 `set_slippage` / `set_option` / `set_order_cost` 字段不得私自添加；若认为应加，写入报告“近似映射”段供用户决定。
8. **代码量异常压缩 = 语义有损疑似**：交付前去除空行、注释与 docstring 对比有效行数；**迁移版有效行数 < 源 50%** 默认视为简化（高发于把 `pd.Panel` / 多季度 `get_fundamentals(statDate=...)` 单期化），必须补全逻辑或在报告写明原因；隐瞒单期化按“重做”作废。
9. **回测失败 / 成分股为空时不得替换标的或策略凑成交**：真实回测失败（`status:2`、universe 为空、0 成交）时，严禁缩成单只 ETF/股票或换策略制造成交；必须**阻塞并如实上报**，状态记为“运行验证被阻塞”。

## 目标运行时、工具与 API 取证

- `preflight-only` 无需安装或启动运行时。进入 `migrate` 后优先用 `<selected_cli> state --sections runtime,health,data`（或 MCP `zlt_state`）一次核实选定安装 `<zlt_root>`、文档路径 `docsPath`、本地行情覆盖与数据目录一致性（`dataRootSplit`），解释器 `<zlt_python>` 取安装记录 `pythonPath`（不退回系统 Python）；不猜测未确认路径，不自动安装或改默认工作区。目标环境不可用但用户授权迁移时，可将不依赖运行时的产物放入 `<workspace>/migration-staging/<slug>-original/` 并在报告说明交接步骤。
- 解析 `<skill_dir>` 为当前 `guide.md` 所在目录；不引用私有绝对路径。辅助脚本缺失时用等价命令/代码完成并注明“未使用辅助脚本”。

定位材料、策略或运行目录时，先执行根入口的宿主路径定位规则；不能唯一定位时列出候选并询问用户。
- **API 取证**：优先读所选安装的 `docsPath` 或经 `pythonPath -I -B` + `importlib.util.find_spec("zltquant")` 定位的包内 `ZLTQuantSkills/docs`（不导入 SDK，不查其他 Python）。文档缺失时参考 [官方 API 网页](https://docs.zltquant.com/api/zltquant/api/README.html)（列表见 `references/migration-rules-and-examples.md`）并标记待核实。仅文档存在独立说明的函数默认可交付；冲突时以目标 wheel 公开契约与实测为准。

## Pre-flight、预检与工作流

1. **批量预读**：一次并发读取源策略代码、`migrate` 下已存在的目标工程文件（`main.py`、`.vscode/tradesetting.json`、`params.json`）及源策略实际用到接口的 wheel 文档章节；`preflight-only` 不读取目标目录推断源语义。
2. **源码迁移预检（必做）**：读 `references/source-triage.md`，对每份源文件独立生成 `migratable` / `partial` / `blocked` verdict（批量输入逐文件生成 JSON，不得推断）。
   - `preflight-only`：预检报告落盘 `<workspace>/triage/<date>-<slug>-triage.md` 后停止，不建/改任何策略工程。
   - `migrate` + `blocked`：停止写策略文件，说明平台或数据硬缺口。
   - `migrate` + `partial`：停止写策略文件，列出每个 workaround、语义损失和所需外部文件，待用户明确接受后继续。
   - `migrate` + `migratable`：进入迁移。
3. **规格与改写**：读 `references/strategy-spec-contract.md` 与 `references/migration-rules-and-examples.md`，从源代码提取 `strategy-spec.json`（源码语义优先于默认值，无法一比一确认的标 `null` 或 `approximation`），建立“源 API → ZLT API”映射并创建工程：
   - **目标工程目录**：有可用运行时时，先经 `strategy_manage`（`action="create"`）创建标准平台策略并在返回的 `localPath` 内写入 `main.py`、`params.json`、`strategy-spec.json`（保留自动生成的 `.vscode/tradesetting.json` 与 `strategyId`，确保 Windows/macOS/Linux 三端路径合法）；仅当目标运行时不可用且用户授权暂存时，落盘 `<workspace>/migration-staging/<slug>-original/`。若因新建失败被迫复用既有策略目录，必须重写 `strategy-spec.json` 清除旧频率/旧假设，避免上下文污染。
   - `tradesetting.json` 重点核对：`install_path`、`strategy_id`、`strategy_name`、`backtest_id`、`userid`、`start`、`end`、`freq`、`marketIds`、`kcount`（**必须 ≥ 策略最长历史窗口**）、`base_tpl_obj.benchmark`、`base_tpl_obj.slippage`（未在代码显式设滑点时，如实记录模板默认滑点是否带入；`avoid_future` 仅作历史兼容字段保留）。
   - `params.json` 保留：`source_platform`、`source_title`、`public_reference`、`benchmark`、`trade_time`、`account`、`trade_symbols`。
4. **静态语义门禁与语法检查**：真实回测前运行（均使用 `-B` 避免在策略目录写入 `__pycache__`）：
   - `<zlt_python> -B -c "import ast, pathlib; ast.parse(pathlib.Path('main.py').read_text(encoding='utf-8-sig'), filename='main.py')"`
   - `<zlt_python> -B scripts/strategy_semantic_check.py --strategy-dir <strategy_workspace> --pretty`（`blocked` 必须修正；`inconclusive` 须在迁移报告逐项补人工证据，不能当通过）。
5. **真实回测与结果核对**：按 `../zlt-run-backtest-from-workspace/guide.md` 复用所选安装与工作区运行回测与统一收尾，核对终态（终态不明查原运行不重提交）、同次运行结果库 `<backtest_dir>/results/results.db` 核心表（`zlt_backtest_profit_detail`、`zlt_entrust`、`zlt_daily_position_profit`）及 `strategy.log`/`strategy_user.log`。
6. **输出报告**：落盘 `<reports_dir>/<date>-<slug>-platform-migration.md`（或暂存目录），引用预检 verdict/blocker；与聚宽公开结果核验时仅比重叠窗口，不足则标“不具备严格同窗横比条件”。

## 完成判定

### `preflight-only`
- [ ] 每份源文件独立识别平台、资产类、频率与数据依赖，输出 `migratable` / `partial` / `blocked`、复杂度、blocker 与 workaround
- [ ] 所有能力判断来自官方 API 边界或实读文档，不确定项标 `unknown`
- [ ] triage JSON 与中文结论已写 `<workspace>/triage/<date>-<slug>-triage.md`，且未创建/修改策略工程

### `migrate`
仅当以下全部满足才写“迁移完成且已验证”：
- [ ] 强约束 #6/#7/#8 自检通过（无硬编码兜底、无私自新增配置、有效行数 ≥ 源 50% 或已书面说明）
- [ ] 预检允许继续，所有 blocker/workaround 与用户确认已记入报告
- [ ] 目标 `pythonPath` 通过无缓存 AST 语法检查，`scripts/strategy_semantic_check.py` 无 `blocked`
- [ ] `params.json`、`strategy-spec.json`、`.vscode/tradesetting.json` 与迁移报告齐全
- [ ] 真实回测确认成功终态，同次运行结果库已生成且 `zlt_backtest_profit_detail`、`zlt_entrust` 非空

### 部分交付的状态分级
- **完成且已验证**：上述清单全部通过。
- **代码已迁移，运行验证被环境阻塞**：代码、配置与报告已交，但缺可用目标环境/数据/服务，报告逐项说明已完成/未完成项及交接步骤。
- **部分交付（不可直接交付用户）**：只有 `main.py` 缺少 `params.json`/`tradesetting.json`/迁移报告，须显式标出缺项；下游 skill 应拒绝消费。
- **重做**：违反强约束 #3/#6/#7/#8/#9 任一条，整份迁移作废重做。

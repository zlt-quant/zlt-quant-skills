本指南位于 `guide.md`；`guide.md 所在的能力目录` 是路径锚点。`scripts/`、`assets/`、`references/` 均从该目录解析；涉及 SDK 的 `../../docs/` 引用按根入口的运行时文档定位规则处理。跨工作流请读取对应 `../<能力名>/guide.md`，不调用子 Skill 工具。


# ZLT 未来函数与数据透视检查

本 skill 用于在智量通 ZLT 环境内检查策略是否存在未来函数、数据透视、PIT 对齐错误、样本泄露或异常回测指纹。


配套资源（按需读取，不重复内联）：

- `scripts/check_future_function.py`：本地静态扫描脚本，扫描 Python 策略文件中的显性未来函数和高风险 API 用法。
- `references/audit_modes.md`：快速检查模式与深度审计模式的触发条件、执行步骤与边界。
- `references/zlt_api_timing.md`：ZLT API（`data[security]`、`history`、`get_price`、财务/PIT/估值接口）时序语义复核细则。
- `references/perturbation_backtest.md`：延迟扰动回测（1 日延迟、排除当前 bar、财务延迟、样本外切分）执行说明。
- `references/report_template.md`：回测结果异常指纹检查项、指标对比表与固定输出模板。

快速静态扫描命令（Windows PowerShell 示例；macOS/Linux 改用 `"<zlt_python>" "<skill_dir>/scripts/check_future_function.py" --path <strategy_dir_or_file> --pretty`）：

```powershell
& "<zlt_python>" "<skill_dir>\scripts\check_future_function.py" --path <strategy_dir_or_file> --pretty
```

核心原则：不要只搜 `shift(-1)`，而是验证**策略在任意回测时点，只使用当时真实可见的数据；训练、选股、调参、下单都没有引用未来信息**。缺少底层数据访问日志或 PIT 数据源元信息时，不得宣称“已形式化证明不存在未来函数”。

---

## 一、审计模式选择

根据用户意图与策略风险选择“快速检查模式”或“深度审计模式”，细则见 `references/audit_modes.md`：

- **快速检查模式**：仅要求扫代码、无异常收益背景、无复杂外部因子/财务/ML 训练。完成定位 → 读配置与入口 → 静态扫描 → API 时序复核 → 外部文件检查 → 输出风险评级与残余风险。
- **深度审计模式**：用户要求强审计/系统审计/延迟扰动/样本外验证，或收益异常好、使用外部因子/财务/ML/全样本调参，或快速检查发现中高风险点。在快速检查基础上叠加真实回测、CSV 异常指纹检查、副本延迟扰动与样本外切分。
- 快速检查发现高风险时主动建议升级深度审计；未经授权不得擅自修改原策略或启动大量扰动回测。

---

## 二、必要输入与定位策略

支持输入：当前打开的策略工程、策略目录、单个 `main.py`、已完成回测的 `backtest_id`，以及 `.vscode/tradesetting.json`、`.vscode/.zltcfg.json`、回测导出的 profit / entrust / position CSV、策略日志。

定位材料、策略或运行目录时，先执行根入口的宿主路径定位规则；不能唯一定位时列出候选并询问用户。

支持 `state` / `zlt_state` 时，可通过 `<selected_cli> state --sections runtime,strategies [--strategy-path <dir>|--strategy-id <id>]` 一次核对策略清单、指定目录的 `main.py` 哈希与 `.vscode/tradesetting.json`。

策略目录必须至少包含 `.vscode/tradesetting.json` 与 `main.py`（或配置指定的入口文件）。

---

## 三、读取范围与静态扫描

两种模式均需读取 `.vscode/tradesetting.json`、`.vscode/.zltcfg.json`（若存在）与入口 `main.py`，并记录起止日期（`start`/`end`）、`marketIds`、`freq`、`trade_type`、`benchmark`、`initial_capital`、`matching_mode`、`avoid_future`、`slippage` 与费率模板。

- `avoid_future` 仅记录为声明字段；当前 SDK 不消费该兼容开关，其真假或缺失既不能证明防前视能力，也不单独构成风险。实际依据以当前 SDK 可见性契约与策略数据流为准。
- `scripts/check_future_function.py` 默认从 `main.py`/`main.ipynb` 递归扫描静态本地 import 并排除历史 `backtest/`、报告和结果目录；快速检查人工核对命中项、无法解析项及数据时点依赖，深度审计核对完整本地依赖图。动态导入或无法静态解析的依赖须人工核对，不得把未覆盖范围宣称为已通过。

扫描分级复核要点：

- **高风险模式**（除非人工复核明确排除）：负向 `shift` / `pct_change` / `diff`、居中 `rolling` 窗口、未来日期偏移（`current_dt + ...` / `previous_date + ...`）、未来收益标签（`future_return`/`next_return`/`label`/`target`）、全样本 CSV 全局排序/rank、回测前一次性全样本算因子或全样本训练/标准化/PCA/选参。
- **中风险模式**（结合上下文复核）：`iloc[-1]` / `df[-1]` / `tail(1)`、全样本 `max/min/rank/quantile`、`fit_transform`/`StandardScaler.fit`/`PCA.fit`/`model.fit` 未按训练截止日切分、行情查询显式传入当日 `context.current_dt` 或放宽当日可见性参数、开盘调仓使用历史窗口未说明 bar 对齐、财务/估值查询省略截止日期（默认为当前时点）。
- **提示级模式**（非风险结论，但须说明复核结果）：使用 `context.current_dt`/`previous_date`、平台行情接口、财务/估值/成分/状态/涨跌停接口或外部文件。

---

## 四、ZLT API 时序语义与外部数据复核

只做静态扫描、不做 API 语义复核时，不能输出“未发现明显未来函数迹象”。逐条复核前先读取 `references/zlt_api_timing.md`，并**必须按当前运行时 `docsPath` 直接查证已安装 wheel 文档**（严禁仅凭记忆或历史版本经验下结论）：

- **行情与回测截断**：查 `../../docs/api/zltquant/api/functions/market-data.md` 与 `../../docs/api/zltquant/backtest-and-migration.md`，核对当前频率、回测写入模式与触发时点下的默认可见上限，以及是否存在放宽当日收盘可见性的可选参数。
- **运行时对象与配置开关**：查 `../../docs/api/zltquant/api/functions/runtime-objects.md` 与 `../../docs/api/zltquant/api/functions/setup-functions.md`。
- **财务 / 估值 / PIT 指标**：查 `../../docs/api/zltquant/api/financial-data/_index.md` 及对应子文档；原生点时间（PIT）接口在显式传入 `context.previous_date`（或等价上一交易日）时，可确定性判定“符合 PIT 可见日口径”，不再将其写成残余不确定性；同时顺带核对字段名与当前文档是否一致。
- **其他平台符号定位**：先查 `../../docs/api/zltquant/api/api-index.json` 或 `../../docs/api/zltquant/api/functions/_index.md` 定位目标文档（`docsPath` 可由 `state --sections runtime` 获取；相对路径以技能根目录起算）。
- **外部文件**（`.csv`/`.pkl`/`.parquet`/`.xlsx`/`.json`/本地因子缓存）必须核查：是否含未来日期、是否开跑前读入全样本、是否按 `context.current_dt` 截断、生成逻辑是否可见。只给结果不给生成逻辑时输出：`外部因子存在不可审计残余风险，需要提供因子生成代码或生成日志。`

---

## 五、深度审计：异常指纹与延迟扰动回测

进入深度审计时，先读取 `references/perturbation_backtest.md`（执行原则、1 日延迟、排除当前 bar、财务延迟、样本外切分）和 `references/report_template.md`（收益/交易/持仓异常指纹与指标对比表）。需要检查 CSV/DB 买卖时点对齐、极端胜率分布或外部因子时间戳切分时，可用 `<selected_cli> research exec --mode offline --args-json ...`（或 MCP `research_exec`）直接运行离线 Python 校验脚本。

真实回测或扰动回测必须遵守 `../zlt-run-backtest-from-workspace/guide.md` 的链路：

1. 在独立副本目录修改代码或参数，绝不覆盖原始 `main.py`；若工具无法安全复制策略，停止并说明需用户授权。
2. 若当前环境暴露数据覆盖检查 / 下载工具，按需核查覆盖并在用户授权下补数；不可用时记录证据缺口，不作为深度审计阻断项。
3. 按 `../zlt-run-backtest-from-workspace/guide.md` 和当前 MCP 契约选择新建或重跑：**代码扰动必须生成新代码快照，不得复用旧记录**（否则扰动表现为“无变化”，把有未来函数的策略误判为干净）。服务端拒绝复用时保留原因，不绕过版本管理或自动补交。
4. 等待并确认 MCP 业务终态再统一收尾；终态不明时核对原运行、不重新提交。仅 MCP 确认成功的运行才作为扰动比较证据。
5. 先复用收尾产物，按需导出并读取 profit / entrust / position CSV 后再输出结论；不得只启动回测就宣布完成。

### MCP 不可用时

若当前环境缺少 `backtest_run`、`task_wait`、`backtest_results` 或 CSV 导出工具：只执行静态扫描、配置读取与 API 时序复核，不声称已完成深度审计/扰动/样本外验证，请用户提供已导出 CSV 或明确给出静态审计结论与残余风险。

---

## 六、风险分级与报告输出

最终只能给以下四档结论之一，并严格按 `references/report_template.md` 的固定结构输出：

- **高风险**：明确使用未来价格/收益/负向 shift；财务按报告期提前使用；开盘前用当天完整日线；延迟 1 日后收益/夏普大幅坍塌且无合理解释；外部因子不可审计且收益异常完美；全样本训练/标准化/选参后直接回测。
- **中风险**：`history/get_price/PIT` 时序语义不清；外部因子生成过程部分不可见；结果异常优异但尚无直接泄露证据；扰动后绩效显著下降但未确诊泄露；样本外明显弱于样本内。
- **提示级**：存在易误用 API 或 `iloc[-1]`/`tail(1)`，但上下文显示在历史窗口内、查询日期谨慎。
- **未发现明显未来函数迹象**：须同时满足静态扫描无高风险、API 时序复核无问题、外部源可解释、无异常完美指纹（或已说明未做深度审计缺口）、扰动未一延迟即失效、已写明残余风险。这不是“已证明不存在未来函数”。

---

## 七、禁止事项与完成标准

禁止事项：
- 禁止只靠静态扫描就说“没有未来函数”，或把“未发现明显迹象”写成“已证明不存在未来函数”。
- 禁止没读 CSV 就引用收益指标、没跑回测就编造扰动结果、或直接覆盖用户原策略。
- 禁止把 `report_period <= current_date` 当成 PIT 安全、把 `avoid_future=true` 当成绝对安全证明、忽略外部因子文件、或把异常高收益直接归因为策略优秀。

完成标准：
- **快速检查**：已完成定位、配置与入口读取、静态扫描、API 时序复核、外部数据源检查，并输出风险评级、证据、残余风险与建议动作。
- **深度审计**：在快速检查基础上完成真实回测与 CSV 异常指纹检查，按需完成至少一种扰动回测与样本外切分（或说明不能执行的原因），并输出完整审计报告；缺少任何关键证据必须显式写出缺口。

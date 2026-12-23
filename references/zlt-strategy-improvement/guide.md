本指南位于 `guide.md`；`guide.md 所在的能力目录` 是路径锚点。`scripts/`、`assets/`、`references/` 均从该目录解析；涉及 SDK 的 `../../docs/` 引用按根入口的运行时文档定位规则处理。跨工作流请读取对应 `../<能力名>/guide.md`，不调用子 Skill 工具。


# ZLT Strategy Improvement

对已有 ZLT 策略做“诊断 -> 一次可证伪改动 -> 同口径重跑 -> 保留或拒绝候选”的闭环。回测完成不等于应该优化；错误数据、前视风险、不可比口径和不可交易假设必须先阻断。

本 Skill 在自己的目录内携带摘要、静态扫描和基础稳健性脚本。其他 Skill 的现成报告可以作为额外证据，但不是启动或完成本流程的依赖。

## 模式

先根据用户意图选择且只选择一个模式：

- `assess-only`：用户只问表现、下一步或能否进入仿真。允许读取文件、运行只读脚本和整理证据；禁止创建候选、修改代码、改配置或发起新回测。
- `improve`：用户明确要求“改进 / 优化 / 降低某项风险 / 提高某项目标”。允许创建候选副本、修改候选并运行验证；禁止覆盖基线。

“这个策略能上仿真吗”只授权 `assess-only`，不是改策略或进入实盘的授权。用户只说“优化一下”但没有目标时，先完成诊断并提出一个带验收阈值的改进假设，等用户确认后再写候选。

每次调用默认只验证一个候选假设。没有用户明确要求继续时，不自动进入第二轮参数搜索或开放式优化。

## 完成结果

改进判断只能是：

- `retain_baseline`：基线没有需要改动的证据，或候选没有可靠改善。
- `accept_candidate`：候选在预先声明的目标上改善，保护指标未越界，且必要验证通过。
- `candidate_needs_validation`：全样本结果有改善，但样本外、扰动或执行证据不足。
- `reject_candidate`：候选失败、不可比、引入新风险或只用更高成本换取表面收益。
- `evidence_insufficient`：没有可追溯的真实回测、代码 / 配置不完整或摘要门禁阻断。

仿真判断是上述流程的最后一节，只能是 `candidate_for_controlled_simulation / needs_more_validation / do_not_simulate / evidence_insufficient`。它不代表可以实盘。

## 按需读取

- 准备改进假设、复制候选、重跑和比较时，读取 [references/improvement-loop.md](references/improvement-loop.md)。
- 只做评估或形成最终仿真判断时，读取 [references/simulation-gate.md](references/simulation-gate.md)。
- 读取摘要字段时，读取 [references/summary-schema.md](references/summary-schema.md)。
- 调用摘要脚本时，读取 [references/backtest-summary-contract.md](references/backtest-summary-contract.md)。
- 复核 ZLT API 时序时，读取 [references/zlt-api-timing.md](references/zlt-api-timing.md)。
- 创建或核对候选工程时，读取 [references/strategy-spec-contract.md](references/strategy-spec-contract.md)。

## 本地资源

所有脚本从当前 `<skill_dir>\scripts` 调用，不跨到兄弟 Skill：

- `backtest_summary.py`：生成基线和候选的标准摘要。
- `strategy_semantic_check.py`：在候选回测前对账规格、配置和可静态证明的交易语义；`blocked` 或未人工解决的 `inconclusive` 都不得进入回测。
- `check_future_function.py`：对候选代码做轻量未来函数静态扫描。
- `calc_overfit_metrics.py`：补充分段、集中度与成本压力基础指标。
- `generate_validation_windows.py`：生成 holdout / walk-forward 日期窗口；它只生成窗口，不等于已经完成验证。
- `experiment_ledger.py`：读写策略工作区 `analysis/experiments.jsonl` 追加式实验账本（`list` / `check-duplicate` / `append`），防止跨会话重复验证已证伪假设。

这些文件是发布时物化的受控副本；不要修改本 Skill 内的副本来改变口径。

## 环境与定位

- 先解析 `<skill_dir>` 为当前 `guide.md` 所在目录。
- `<zlt_root>` 与 `<zlt_python>` 来自用户已确认的安装、业务返回和该安装回执；缺失时按根入口及宿主适配定位，不从当前目录或父目录猜测安装。
- 脚本只使用所选安装记录的 `<zlt_python>`；按根入口及宿主适配取得安装根和解释器，不猜固定布局、不退回系统 Python。
- 本文使用 MCP 工具裸名。宿主加什么前缀，以工具列表里裸名后缀匹配为准；参数和返回字段以工具自身说明为准。

- 若已选 CLI 支持 `state`（或直连 MCP 暴露 `zlt_state`），优先单次运行 `<selected_cli> state --sections runtime,strategies --strategy-path <dir>` 一次拿到基线路径、`main.py` SHA-256、`.vscode/tradesetting.json`、`strategy-spec.json`、`analysis/experiments.jsonl` 与近期回测收尾记录。

定位材料、策略或运行目录时，先执行根入口的宿主路径定位规则；不能唯一定位时列出候选并询问用户。

## 必要证据

最低输入：

- 基线策略入口文件、`.vscode/tradesetting.json`，以及存在时的 `strategy-spec.json`。
- 至少一次已完成真实回测的 ID 和 CSV 三件套或回测运行目录。
- 用户目标；没有明确目标时，`improve` 模式在写入前必须先确认一个具体目标和保护指标。

开始前必须锁定：策略 ID、回测 ID、区间、频率、标的范围、benchmark、初始资金、费用、滑点和 `avoid_future`。找不到或互相冲突时输出 `evidence_insufficient`，不得靠猜测继续。

## 基线诊断

1. 运行本地 `backtest_summary.py` 生成标准摘要。`ok != true`、`analysis_gate.status == blocked` 或交易最低可用性门禁失败时，停止收益优化，先报告正确性问题。
2. 运行本地 `check_future_function.py --path <strategy_dir> --pretty`。静态命中不是最终定罪；结合 `references/zlt-api-timing.md` 复核。无法解释的高风险项阻断候选和仿真判断。
3. 检查收益、回撤、风险调整收益、成本、换手、持仓集中度、交易样本数、分段表现和数据缺口；需要深挖回撤主因、行业/风格暴露、持仓换手或择时归因时，优先用 `<selected_cli> research exec --mode offline --args-json ...`（或 MCP `research_exec`）直接分析真实 CSV/回测 DB，以实测归因支撑改进假设。
4. 输出以下诊断之一：`fix_correctness / retain_baseline / gather_evidence / ready_to_improve / stop_strategy`。

诊断为 `fix_correctness` 时，只修会使回测失真的正确性问题；不得把修 bug 包装成收益优化。诊断为 `retain_baseline` 时，不为了产出候选而强行调参。

## Improve 模式硬约束

- 基线目录只读；候选必须是新的完整策略工程。目标目录存在时不得覆盖，改用新的版本名。
- 立项前先查 `state --strategy-path` 返回的 `experiments`（或运行 `experiment_ledger.py list` / `check-duplicate`），确认同一假设未被证伪过；每次 `improve` 决策完成后向 `<baseline_dir>/analysis/experiments.jsonl` 追加一条实验账本记录。
- 写入前保存基线入口、配置和规格文件的路径与哈希，记录候选来源。
- 一次候选只实现一个已确认假设。不得同时更换股票池、信号、仓位、成本和退出规则后再声称知道改善来自哪里。
- 候选必须保持同口径回测，除非待验证的假设本身就是改变该口径；这种情况不得直接与基线排名。
- 源码修改后必须用 `backtest_run`（`mode="create"`）生成新代码快照，不得复用旧回测冒充候选结果。
- 不改用户的基线策略，不自动替换默认策略，不进入仿真，不部署，不发布。

## 候选验证

候选至少经过：

1. 代码 / 配置 / 规格对账。
2. 静态未来函数复扫。
3. 与基线同口径的真实回测和标准摘要。
4. 预先声明的主目标与保护指标比较。
5. 分段、集中度、成本和复杂度检查。
6. 当候选涉及调参、规则增多、股票池收缩或收益显著跃升时，执行 holdout、walk-forward、参数扰动或成本压力中的适用项；没执行就只能给 `candidate_needs_validation`。

不得因累计收益更高就接受候选。收益提高但回撤、成本、换手、集中度或样本外表现越过事先声明的保护线时，拒绝候选或回到用户确认。

## 输出

最终报告必须包含：模式、基线身份、证据完整性、诊断、改进假设与验收线、候选路径和改动摘要、基线 / 候选回测 ID、同口径比较、稳健性证据、改进判断、仿真判断和停止原因。

`assess-only` 不得出现候选路径或“已修改”措辞。`improve` 如果没有完成新回测，不得输出 `accept_candidate`。

## 完成条件

- `assess-only`：真实基线证据已标准化，正确性 / 时序 / 执行缺口已说明，并给出一个不修改代码的下一步判断。
- `improve`：基线未被改动；一个候选和一个假设可追溯；新回测与比较完成；候选被接受、拒绝或明确标为待验证；没有未经用户确认的第二轮迭代。

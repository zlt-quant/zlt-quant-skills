# 策略改进闭环

只在 `improve` 模式读取。本流程改候选，不改基线；一次只验证一个假设。

## 1. 建立基线快照

优先用 `<selected_cli> state --strategy-path <baseline_strategy_dir>`（或 MCP `zlt_state`）一次读取 `mainPy.sha256`、`tradesetting`、`strategySpec` 与近期 `recentRuns`；手动收集时记录：

```text
baseline_strategy_dir: ...
baseline_strategy_id: ...
baseline_backtest_id: ...
baseline_entry_hash: ...
baseline_tradesetting_hash: ...
baseline_spec_hash: ... / absent
baseline_summary: ...
```

使用当前 Skill 的摘要脚本：

```text
"<zlt_python>" "<skill_dir>\scripts\backtest_summary.py" \
  --backtest-dir <baseline_run_dir> \
  --backtest-id <baseline_backtest_id> \
  --output-json <baseline_workspace>\analysis\summaries\<baseline_backtest_id>_summary.json
```

若输入是 CSV 三件套，改用 `references/backtest-summary-contract.md` 中的 CSV 模式。摘要失败、分析门禁阻断、真实交易证据不可用或关键配置冲突时停止，不建立优化候选。

## 2. 选择动作而不是默认优化

先把诊断归到一个动作：

| 动作 | 条件 | 后续 |
|---|---|---|
| `fix_correctness` | 数据、时序、配置、日志或交易记录使结果不可信 | 只修正确性，重建基线；不称为优化 |
| `retain_baseline` | 没有可验证短板，或风险 / 收益已满足用户目标 | 停止，不创建候选 |
| `gather_evidence` | 缺少样本外、成本、成交或持仓证据 | 先补证据，不改策略 |
| `ready_to_improve` | 有明确短板和可证伪改法 | 进入候选流程 |
| `stop_strategy` | 核心假设无效、不可交易或风险无法修复 | 停止，不以调参挽救 |

## 3. 改进假设卡

写入前必须形成并让用户确认：

```text
objective: 要改善的一个指标或行为
diagnosed_cause: 当前证据支持的原因
change: 只实施的一项改动
expected_mechanism: 为什么这项改动应影响目标
primary_metric: 主验收指标
acceptance_threshold: 达到什么程度才算改善
guardrails: 不允许恶化的回撤 / 成本 / 换手 / 集中度 / 交易样本等指标
falsifier: 什么结果会证明假设不成立
```

用户没有给阈值时，可以基于基线提出阈值，但必须先确认；不能在看到候选结果后倒推一套刚好通过的验收线。立项前先用 `experiment_ledger.py check-duplicate --ledger <baseline_dir>/analysis/experiments.jsonl --hypothesis-key <key>` 确认未重复验证已证伪假设。

## 4. 创建候选

- 把完整基线工程复制到同一策略根下的新目录，建议后缀 `-optimized`；已存在则使用递增版本，禁止覆盖。
- 保留 `.vscode/tradesetting.json`、`params.json`、`strategy-spec.json` 和策略依赖文件。
- 在候选规格或报告中记录 `derived_from`、基线回测 ID、假设卡和创建时间。
- 只改假设卡声明的代码 / 配置。若必须扩大范围，停下重新确认假设。

候选写完后列出相对基线的源码和配置差异。意外差异必须在回测前消除。

## 5. 静态复核

```text
"<zlt_python>" "<skill_dir>\scripts\check_future_function.py" --path <candidate_dir> --pretty
```

结合 `references/zlt-api-timing.md` 复核命中。候选新增无法解释的高风险时序问题时直接 `reject_candidate`；不要用漂亮回测覆盖它。

## 6. 同口径真实回测

源码变更后调用 `backtest_run`（`mode="create"`），等待终态，再读取真实收益和导出证据。工具参数、状态和字段以当前 MCP 说明为准。

候选与基线默认必须一致：

- 回测起止、初始资金、频率、标的范围和复权口径。
- benchmark、费用、滑点、撮合和交易约束。
- 数据版本、`avoid_future` 和调仓时点。

假设主动改变其中一项时，报告必须标为“干预变量”，其他项仍保持不变。无法形成可比实验时输出 `reject_candidate` 或 `evidence_insufficient`，不排名。

## 7. 摘要与基础稳健性

候选回测完成后，用本 Skill 的 `backtest_summary.py` 生成标准摘要。需要补充分段、集中度和成本基础指标时运行：

```text
"<zlt_python>" "<skill_dir>\scripts\calc_overfit_metrics.py" \
  --profit <profit_csv> \
  --entrust <entrust_csv> \
  --position <position_csv> \
  --pretty
```

脚本输出是基础证据，不单独证明没有过拟合。字段缺失和降级口径必须保留。

## 8. 样本外与滚动窗口

候选涉及调参、增加规则、股票池收缩、数据源增加或收益跃升时，先生成窗口：

```text
"<zlt_python>" "<skill_dir>\scripts\generate_validation_windows.py" \
  --tradesetting <candidate_dir>\.vscode\tradesetting.json \
  --mode both \
  --pretty
```

窗口 JSON 只是运行计划。必须逐个发起真实回测、记录 backtest ID 并生成摘要，才能声称完成 holdout / walk-forward。没有执行时，候选最多是 `candidate_needs_validation`。

## 9. 接受与拒绝

接受候选必须同时满足：

1. 主指标达到预先确认的验收线。
2. 保护指标未越界。
3. 没有新增正确性、时序或执行硬风险。
4. 结果不是由口径放宽、成本降低或样本缩短制造。
5. 需要样本外 / 扰动验证的候选已经通过，或被明确降为待验证。

以下任一项触发 `reject_candidate`：

- 只提高累计收益但风险调整收益未改善，且回撤 / 成本明显恶化。
- 收益集中到更少日期、证券或交易。
- 参数邻域呈单点最优，或样本外优势消失。
- 交易样本显著减少，无法支持原结论。
- 候选无法在相同口径下复现。

接受候选只表示“推荐保留该候选工程继续验证”，不授权覆盖基线、删除其他版本、进入仿真或实盘。决策完成后，运行 `experiment_ledger.py append --ledger <baseline_dir>/analysis/experiments.jsonl --hypothesis <假设> --decision <决策> --baseline-id <基线ID> --candidate-id <候选ID>` 将本次实验结果沉淀入账本，供后续会话经 `state` 自动读取。

## 10. 输出必答清单与按需扩展

交付报告必须覆盖以下核心字段（允许根据实际诊断与 `research exec --mode offline` 归因结果自由组织深度段落，不强填无内容的占位空表）：

- **模式与结论**：`mode`（`assess-only` / `improve`）、`improvement_decision`、`simulation_decision`。
- **基线身份与证据完整性**：基线目录/策略 ID/回测 ID/源码哈希、口径核对、缺失证据说明。
- **诊断与改进假设**：诊断分类、归因依据、单一假设与预设主指标验收线/保护线/证伪条件。
- **候选与同口径比较**（仅 `improve`）：候选路径、源码/配置 diff、基线 vs 候选核心指标对比、稳健性与执行检查结果。
- **候选取舍与仿真检查点**：可核对证据驱动的取舍理由、受控仿真观察线与暂停条件（不等于实盘授权）。

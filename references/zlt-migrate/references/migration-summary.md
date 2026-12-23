# ZLT 策略迁移报告模板与核对清单

本文件用于 `zlt-migrate` 的 `migrate` 模式最终报告撰写与交付核对；**所有 API 映射以 `migration-rules-and-examples.md`、`strategy-spec-contract.md` 及目标安装 wheel 的官方 `ZLTQuantSkills/docs` 为唯一准绳**。

> 严禁在迁移策略中引入 SDK 内部路径（如 `zltquant.util.*` 或未公开的底层 Provider/DataCube/pybind 名称）或非公开资产/持仓查询（如 `get_daily_asset_pb()`、`context.position`）；财务查询优先使用公开高层 `financial-data/` 接口（`get_fundamentals`/`get_fundamentals_pit`/`get_*_indicators*`/`get_dividend`），避免在未确认本地 `dcsdb` 覆盖时直接依赖底层 `database/` session（`co_session`/`pr_session`/`run_query`）；如需使用 `zltlib` 公开用户 API（`DataEngine`/`ZVector`/`Panel`/`Section`/`Formula`），须严格对照 `../../docs/api/zltlib/README.md`。禁止擅自删除原策略的 `set_benchmark`/`set_slippage`/`set_order_cost`/`run_daily` 或把 `log.info` 改为 `print`。

## 一、迁移报告必备结构

最终落盘报告 `<reports_dir>/<date>-<slug>-platform-migration.md`（无运行时回退时写暂存目录）须包含以下 7 个部分：

1. **基本信息与状态分级**
   - 源平台、源文件名与有效代码行数（去空行/注释/docstring）、迁移版有效行数及占比（`< 50%` 必须逐条解释原因）。
   - 预检结论（`migratable` / `partial`）、目标工程目录（`strategy_manage` 创建返回的 `localPath` 或 `migration-staging/`）与交付状态（`完成且已验证` / `代码已迁移，运行验证被环境阻塞` / `部分交付`）。
2. **源 API → ZLT 公开 API 映射表**
   - 逐项列出证券代码格式（如 `000300.XSHG` → `sz399300`）、调度（`run_interval`/`run_daily`/`run_weekly`/`run_monthly`）、行情（`get_price`/`history`/`get_current_data`）、财务 PIT 与多期（`get_fundamentals_pit`/`get_fundamentals`/`get_*_indicators_seq`/`get_dividend`）、持仓与资金（`context.portfolio.positions` / `total_value` / `available_cash`）、下单与日志（`order_target_value`/`order`/`log.info`）的忠实映射。
3. **近似映射与语义差异（无则显式写“无”）**
   - 列出无法 1:1 映射的字段、替代口径及用户确认记录；不得私自追加源策略未声明的滑点/费率/风控规则。
4. **配置核对（`.vscode/tradesetting.json` 与 `params.json`）**
   - 核对 `start`、`end`、`freq`、`marketIds`、`kcount`（确认 `kcount >=` 策略最长历史窗口）、`base_tpl_obj.benchmark`、`base_tpl_obj.slippage`、`strategy_id`、`backtest_id` 与 `params.json` 元数据。
5. **静态门禁与语法检查证据**
   - `<zlt_python> -B -c "import ast, pathlib; ast.parse(pathlib.Path('main.py').read_text(encoding='utf-8-sig'), filename='main.py')"` 退出码与输出（不向策略目录写 `__pycache__`）。
   - `<zlt_python> -B scripts/strategy_semantic_check.py --strategy-dir <dir> --pretty` 退出码、`status`（必须无 `blocked`；若有 `inconclusive`，逐条写明人工核验依据）。
6. **真实回测与结果核对（若环境可用）**
   - MCP 回测终态、回测 ID、`finalization.json` 路径、`<backtest_dir>/results/results.db` 核心表（`zlt_backtest_profit_detail`、`zlt_entrust`、`zlt_daily_position_profit`）行数与日志检查结论。
   - 若环境阻塞，逐项说明未完成原因与交接步骤，不虚构指标或替换标的凑成交。
7. **与原平台公开结果横比边界（若适用）**
   - 仅在严格重叠窗口内对比；数据区间不足时明确标为“不具备严格同窗横比条件”。

## 二、交付前快速自检清单

- [ ] 仅使用官方公开 ZLT API（无 `zltquant.util.*` 等内部路径；`zltlib` 若使用须符合 `../../docs/api/zltlib/README.md` 公开用户 API；财务优先高层 `financial-data/` 接口而非裸 `database/` session）
- [ ] `context.portfolio.positions` / `total_value` / `available_cash` 与 `log.info` 忠实保留
- [ ] `set_benchmark`、`set_slippage`、`set_order_cost`、`run_daily` 仅按源策略原样迁移，未擅自删减或新增
- [ ] 无硬编码兜底股票列表、无占位数据、无隐蔽单期化（有效行数 ≥ 源 50% 或已书面说明）
- [ ] 目标目录由 `strategy_manage`（`action="create"`）创建（或无运行时明确落盘 `migration-staging/`），含 `main.py`、`params.json`、`strategy-spec.json`、`.vscode/tradesetting.json`
- [ ] 已通过目标 `<zlt_python>` 无缓存 AST 语法检查与 `strategy_semantic_check.py`（无 `blocked`）

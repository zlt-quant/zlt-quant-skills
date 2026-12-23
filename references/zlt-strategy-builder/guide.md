本指南位于 `guide.md`；`guide.md 所在的能力目录` 是路径锚点。`scripts/`、`assets/`、`references/` 均从该目录解析；涉及 SDK 的 `../../docs/` 引用按根入口的运行时文档定位规则处理。跨工作流请读取对应 `../<能力名>/guide.md`，不调用子 Skill 工具。


# ZLT 策略构建

将外部研究材料、用户口述或结构化规则转成智量通策略工程：先验证逻辑与数据可行性，再落地 `original` 第一版并真实回测；仅复现/比较任务计算匹配度，仅用户确认后才进入多轮复现 loop。API 目录形态、可行性详表与报告清单见 `references/build-details.md`。

## 轻量推荐任务

用户要求“推荐策略并回测”且未给自定义规则时：
1. 调用 `strategy_list`（`kind="templates"`），从实际返回的策略模板中选择一个适用的日频模板（优先平台推荐标记，其次列表里已有的均线/MACD 模板；用户指定模板优先，不猜测模板 ID）。
2. 用 `strategy_manage`（`action="create"` 并传 `templateItemVal`）创建工程，直接使用返回的 `localPath` 和 `strategyId`（Skill 不保存第二套默认策略）。读取 `main.py`、`.vscode/tradesetting.json` 与 `strategy-spec.json`（缺失不阻塞）。
3. 原样平台模板不做源码编译、API/语义审计、未来函数扫描或短窗口冒烟；直接交给 `../zlt-run-backtest-from-workspace/guide.md` 执行一次回测并交付摘要与 HTML。改信号/买卖/仓位时走下文自定义构建流程并标明偏离原模板。

## 强约束（自定义构建与改码）

- 只产出忠实复现源逻辑的 `original` 版本，不擅自加过滤器、止损止盈、择时或仓位收缩。
- 写代码前必须先抽取核心思想、需求数据并完成 ZLT 数据/API 可行性门禁；关键能力不支持时暂停一比一转换，说明缺口并询问是否转为显式标注的“近似可支持版本”。
- 只使用本次从 ZLT 文档确认过的公开 API、对象与字段；未确认名称（如 `order_target_percent`、`get_latest_price`、`trade_order`、`get_zbar`、`init_trade_setting`、`get_position`/`get_positions`/`query_position`）一律禁止进入 `main.py`。
- 建工程规则：自定义规则走 `strategy_manage`（`action="create"`；`treeId` 是分类 ID 不是 `strategyId`，省略时后续 `strategy_list` 传 `treeId=0`）；平台模板走 `strategy_manage`（`action="create"` 并传 `templateItemVal`）；重命名已有策略或调整分类/描述/标签/备注走 `strategy_manage`（`action="update"`，仅改元信息，改代码直接编辑 `localPath` 下 `main.py`）。
- 保持 ZLT 标准模板入口（`from zltquant import *`、`initialize(context)`、调度回调、`run_main()`）；日频信号默认用 `context.previous_date`；批量取数 + `numpy` 计算；下单前检查停牌、涨跌停、空池与价格缺失，禁止 `except Exception: pass` 后继续交易。
定位材料、策略或运行目录时，先执行根入口的宿主路径定位规则；不能唯一定位时列出候选并询问用户。

## 按需读取的参考文件

| 场景 | 参考文件 |
|---|---|
| API 文档路径形态、能力文档路由、可行性细则与报告清单 | `references/build-details.md` |
| 策略语义规格（写/改语义前先落地 `strategy-spec.json`） | `references/strategy-spec-contract.md` |
| 基准、指数代码与指数成分策略 | `references/benchmark-policy.md` |
| 行业动量 / 行业指数缺失代理策略 | `references/industry-momentum-proxy-policy.md` |
| 研报第一版匹配度 / 完整复现 loop / 验证阶梯 | `references/report-comparison-rubric.md` / `references/reproduction-loop.md` / `references/backtest-validation-ladder.md` |

## 执行流程

1. **定深度与预读**：区分轻量推荐 vs 源材料/自定义构建；按 `references/build-details.md` 定位并读取本次依赖的 `<api_docs>/zltquant/api/` 文档（经索引定位后按函数名搜索目标正文）。
2. **规格与可行性门禁**：抽取核心思想与需求数据，按 `references/strategy-spec-contract.md` 归一化规格草案并做数据可行性门禁；有不可支持项时先停并征求“近似可支持版本”确认。
3. **创建与落盘**：用 `strategy_manage`（`action="create"`，按需传 `templateItemVal`）建工程，读取 `.vscode/tradesetting.json` 基线，先落 `strategy-spec.json` 再写 `main.py`，并核对最长历史窗口与 `kcount`。依赖未就绪因子时暂停并报告阻塞边界。
4. **源码门禁与真实回测**：自定义构建或改码后，使用无缓存 AST 语法检查（`"<zlt_python>" -B -c "import ast, pathlib; ast.parse(pathlib.Path('main.py').read_text(encoding='utf-8-sig'), filename='main.py')"`，避免向策略目录写入 `__pycache__`）、`"<zlt_python>" -B scripts/strategy_semantic_check.py --strategy-dir <strategy_workspace> --pretty`（纯本地草稿尚无 `.vscode/tradesetting.json` 时加 `--draft` 仅做源码 AST/API 检查；`blocked` 禁跑，`inconclusive` 人工核对）与未来函数检查，再做全量 API 审计。启动前必须先读取 `../zlt-run-backtest-from-workspace/guide.md`，由它执行一次用户指定或默认区间回测，不先跑短窗。
5. **交付与复现判定**：由 runner 完成统一收尾与 HTML 展示；推荐任务到此停止；复现/比较任务按 `references/report-comparison-rubric.md` 说明匹配度并询问是否进入已授权 loop。异常诊断遵守 runner 上限：最多一次有证据支持的代码修正和一次短窗口诊断重跑，改码后重做源码检查。

## 完成判定

- **原样平台模板**：工程已建、参数与权限已核、正式回测与 HTML/摘要交付完成即结案，不补源码审计或短窗。
- **自定义构建/改码**：核心思想与可行性门禁完成、`strategy-spec.json` 与 `main.py` 落地且语义一致、源码门禁通过、真实本地回测有非空结果库与完整证据路径，才可称“已验证”（未跑回测只能称“策略代码已落地，尚未真实回测”）。

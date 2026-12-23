# 策略构建细节：API 文档形态、数据可行性与报告清单

本参考保存 `zlt-strategy-builder` 的 API 文档查找细则、数据可行性门禁要求、详细执行步骤与报告清单；日常按主指南推进，涉及自定义构建、研报复现或 API 定位异常时按需读取。

## API 文档目录形态与查找规则

- 下文 `<api_docs>` 指「docs 根 + `/api`」，即 `../../docs/api/` 命中时的那一级；不写死盘符或旧平铺路径 `skills/docs/api/`。
- 正文在 `<api_docs>/zltquant/api/` 下：函数文档在 `functions/`，财务/数据库在 `financial-data/`、`database/`，目录索引在 `api-catalog.md`。不存在 `<api_docs>/<name>.md` 扁平同级文件；命中不到时用 `glob` 在 `<api_docs>/zltquant/api/` 下定位。
- **`api-catalog.md` / `api-index.json` 随 wheel 分发，可用于「函数名 -> 文档路径」快速定位**；读取正文与撰写说明时仍优先按函数名在目标文件内搜索，不跨版本硬编码行号。
- 分类索引存在时先读索引再读详情：`financial-data/_index.md`、`database/_index.md`、`functions/_index.md`。

| 能力 | 必读文档（相对 `<api_docs>/zltquant/api/`） |
|---|---|
| 模板、调度、回调 | 优先 `functions/getting-started.md`、`functions/scheduling-functions.md` |
| 设置、基准、费用、滑点 | 优先 `functions/setup-functions.md` |
| 行情、当前数据、tick | 优先 `functions/market-data.md` |
| 涨跌停规则 / 状态过滤 / 交易规则 | 优先 `functions/rule-data.md`、`functions/status-data.md`、`trading-rules.md` |
| 基础信息、指数、行业、ETF | 优先 `functions/basic-data.md`、`functions/index-data.md`、`functions/industry-data.md`、`functions/fund-data.md` |
| 期货主力与合约 / 债券与可转债 | 优先 `functions/future-data.md`、`functions/bond-data.md` |
| 财务、估值、成长、分红 | `financial-data/_index.md` 指向的具体文件 |
| 下单、撤单、运行时对象、枚举与策略状态 | 优先 `functions/trading-functions.md`、`functions/runtime-objects.md`、`functions/enum-types.md`、`functions/strategy-state.md` |
| 向量化回测 | `functions/vector-backtest.md` |
| 自定义因子读取（`get_factor`） | `functions/factor.md`（先 `grep -n '^## '` 定位小节），并按 `zlt-factor-research` 核对分类名、复权口径与新股窗口保护 |

## 数据可行性与资产选择规则

- 写代码前建立“核心思想 -> 需求数据 -> 平台能力 -> 必查文档 -> 已确认 API -> 代码位置 -> 是否近似”映射；可行性逐项标为 `支持`、`近似支持`、`不支持` 或 `待用户提供`。
- 「股票池/指数成分」按共享契约《指数成分股取数》处理，不因策略用历史成分而额外取数，不用当前成分代替历史空池。
- 涉及 ETF、债券、可转债、指数等资产/代理选择时，通过 ZLT 公开 API（如 `get_all_securities`、`get_all_index`）实时获取列表筛选，不翻历史策略或旧回测代码猜代码。
- 涉及财务数据与公告可得性时，使用 PIT 口径与 `context.previous_date` 避免未来数据。
- 缺省声明规则：未说明多标的资金分配时默认当期入选标的等权分配可用资金、目标仓位 100%；“连续上涨/下跌 N 天”默认按日收盘价严格单调解释；仅当缺失项无默认且实质改变交易含义时追问。

## 完整报告清单与完成判定细则

报告按源材料复杂度写入（轻量推荐只交付模板摘要、真实结果、HTML 与证据缺口）：
- 源材料链接/口述逻辑或模板摘要、`strategy-spec.json` 路径及显式默认值/近似口径；
- 核心思想、关键参数、策略目录、回测区间、核心指标与证据路径（无真实回测写“尚未真实回测”）；
- 自定义构建/改码给源码检查结论，原样模板标“源码检查不适用”；
- 复现/比较任务附与研报目标的匹配度及是否进入完整复现 loop；
- “核心思想 -> API 映射”仅在研报/多因子/外部数据场景展开；“数据可行性逐项表”仅在存在非 `支持` 项时逐项列出，全支持写一句即可。

就地裁剪版（未跑回测）只能声明“策略代码已落地，尚未真实回测”；完整复现仅在用户确认并完成全套验证阶梯后才可称“复现完成”。未登录、缺数据、缺因子、引擎未就绪或无公开等价 API 时标为环境/能力阻塞。

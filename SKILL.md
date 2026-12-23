---
name: zlt-quant
description: 智量通量化研究：云端存算一体问数只读 SQL（100+ 专题表，含全沪深短窗选股、板块/ETF 成分、日/分钟线与自定义周期指标重算、突破形态与金叉/底背离扫描、PE/PB 分位通道与多因子选股）、行情面板、FinORM 财务数据与金融数据库表/字段查询、云端因子库与个人云端因子只读查询、互动看板与微信分享海报、C++ 引擎（Python SDK/JIT）策略构建迁移、分组管理、未来函数检查、回测 HTML 报告归因及本地因子研究。云端查数与云端因子查询免装引擎，除公网因子库外需先登录智量通账号；纯概念问答不调用平台。
metadata:
  audience: user
  slug: zlt-quant
  version: 1.0.39
  displayName: 智量通量化研究
---

# 智量通量化研究

把智量通存算一体云端问数、实时行情、FinORM 金融数据库、云端因子库、互动看板分享、C++ 驱动的 Python 策略回测引擎与因子研究接入 AI 助手。问数选股、看盘、查财报、云端因子查询与制作分享看板**免装本地引擎**；策略回测支持 Windows、macOS（Apple Silicon）与 Linux，本地因子计算与检测支持 Windows 与 macOS。

| 能力 | 示例问法 | 说明 |
|---|---|---|
| **云端问数与选股** | 「申万银行筛 PB<0.7 且股息率>4%」「扫半导体突破/底背离」 | 免装引擎；100+ 专题表直算，支持全沪深短窗选股、自定义指标、形态扫描与 PE/PB 分位 |
| **实时看盘与复盘** | 「看今天大盘强弱、连板龙头」「查茅台盘口」 | 免装引擎；实时盘口摘要与离线面板，支持历史分钟对比 |
| **财报与金融库** | 「查宁德时代近 5 年营收和毛利率」「有哪些估值表」 | 免装引擎；FinORM 原始结构化数据，保留报告期与单位口径 |
| **互动看板与分享** | 「把选股/复盘做成互动网页，生成微信二维码海报」 | 免装引擎；默认本地离线 HTML，需要外发时按需发布云端页与二维码海报 |
| **策略与 C++ 回测** | 「把聚宽策略迁到智量通，查未来函数跑近三年回测」 | 本地引擎；Python SDK/JIT、模板、静检与 HTML 归因 |
| **因子研究全链路** | 「查云端近 1 年 IC 最高的因子」「写 20 日动量因子」 | 云端查库免装引擎；本地自建检测走本地引擎 |

---

## Agent 执行规则

**使用前请先登录智量通账号。** 除公网云端因子库免登录只读查询外，其余平台能力均需有效登录；纯概念问答或仅解读用户材料直接答复，不调用平台。已有授权直跑；缺授权时说明未执行步骤，仅在用户同意且可授权时登录，无人可授权即停（见[常见问题与异常处理](#常见问题与异常处理)）。只读查询回答当前问题后停止，不自动下载、建策略或回测；任务须属智量通，框架不明且影响执行先确认。

## 解释已有结果与因子研究记录

复用已有结果和文件，不把解释变成重新取数：

| 请求 | 先读取与何时结束 |
|---|---|
| 查看结果、打开报告、说明简报限制 | 用 `cliFactor`/`cliFinorm`/`cliWenshu`/`cliReport` 简报，按[交付规则](references/host-adapters/guide.md#已有回测与报告定位)结束 |
| 修改因子含义、比较口径或修订笔记 | 先读[因子研究的“解释已有结果与修订笔记”](references/zlt-factor-research/guide.md#解释已有结果与修订笔记)，再读原笔记与证据 |
| 解释财报样本、字段含义或结果疑点 | 核对“原值与字段定义分开”（无定义标“未提供/尚未确认”），再读样本；缺定义经授权才补查 |

证据缺失时答“尚未确认”并停止推导，不用常识填补，不把 CLI 封装判断称作原生返回。查已有因子检测用 `factor_results`（`view="detect_detail"`），`result.cliFactor.state=ready` 直接交付 `text`（无 `cliFactor` 时消费精简 `Data` 守同口径）；改笔记先确认工具是否支持按 `noteId` 更新，不支持仅交付修订草稿，不另存替代、不直连库。历史快照以契约为准，`immutableSnapshotVerified=false` 或缺契约标“尚未验证”。

## 智量通平台业务入口

仅在明确属智量通/ZLT/ZLTAF 任务时接管。纯云端行情、FinORM 与问数支持远程 Streamable HTTP MCP；WorkBuddy 本地任务经本任务已选 CLI 调用，不直连 AF、拼 IPC/HTTP 或读内部库；其他宿主沿用原生 MCP。

**先选数据路径再判是否需本地引擎。** 行情、FinORM、问数（`wenshu_*`）与云端因子只读查询（`cloud_discover` 或 CLI `cloud factors`）走远端，不查本地安装/SDK；选股按[选股指南](references/zlt-stock-screener/guide.md)判云端或本地；本地回测与本地因子按[本地引擎按任务复用](references/host-adapters/guide.md#本地引擎按任务复用)定位；状态快照与受控研究按[单次只读状态快照与受控研究执行](references/host-adapters/guide.md#单次只读状态快照与受控研究执行)用 `state`/`research exec`。优先发业务调用，不先运行 `zlt_state`、doctor、登录或安装作为前置步骤。

本地文件仅读写已定位对象，缺路径先查平台不猜盘符；按路由按需逐份读取。安装鉴权由宿主处理，通用 setup 须工具存在且用户授权；core 无因子时说明缺口。

## 执行边界

只读查询完成即停；已有报告交付路径或 CLI 报告；新回测才产收尾产物。默认直接回答当前问题，不在普通对话里输出内部英文状态、JSON 字段名或技术 ID，缺失值写「未计量」「尚未确认」或「未提供」，不改成零；完成后直接回复，不追加记忆/日记/审计摘要。已核实 CLI、安装根与 Python 直接复用，不重复 help/探针；取消回测先确认原生后台能力。

## 宿主与路径契约

工具名以当前列表的裸名后缀匹配，参数与成功条件以实际 schema 和业务返回为准。宿主能力不是固定全集，因子工具仅在当前列表实际可见时使用；core 没有因子工具时说明缺口。

平台对象按根入口的“智量通平台业务入口”取得身份和路径；编辑器上下文只用于用户指定的源码任务。用户明确路径或 activeStrategy 提示优先，并验证本层 `.vscode/tradesetting.json`。存在 IDE 工具时，再按 active file、selection、多根 workspace 的顺序定位；只在任务相关范围查找，区分历史 backtest 运行副本和策略根。无 IDE 时只检查用户明确路径或已核实的相关目录；cwd 不自动等于策略，不从父目录、盘符或备份猜安装。多个或零个可靠候选时请用户选择或提供路径。具体工具及宿主流程见 [host-adapters](references/host-adapters/guide.md)。

插件的安装和鉴权由宿主处理。通用 setup 仅在当前工具实际存在且已有对应授权时执行；查询授权不包含安装或登录。

## CLI 最短路径

WorkBuddy 优先保留用户明确选择的 CLI，其次复用已核实入口；均无时按[宿主 CLI 入口](references/host-adapters/guide.md#宿主-cli-入口)选默认入口并由 `cliProvenance` 锁定。`PATH` 裸命令、`mcp.json`/`mcpServers`、其他宿主配置、本地 bundle、npm 缓存或凭据文件均非入口来源；缺工具/schema/能力即停止并说明实际版本与缺口，不换网页或他源。

保留真实退出码和 stderr；单文件模式用 Read 阅读原文件（已知结果路径直接 Read），不转写重定向。网络/超时/未知错误停止并留原结果，不读取凭据或扫描配置，不自动 doctor/setup/重试；认证或 runtime 错误走[常见问题与异常处理](#常见问题与异常处理)。

任意兼容 Agent 以当前宿主工具为准：调用用 `call <工具裸名>`，缺 schema 用 `list --tool <工具裸名> --json`，未知工具名才查目录（勿传裸 `--json` 给 `call`）；细则见[CLI 调用与文件输出](references/host-adapters/guide.md#cli-调用与文件输出)。策略与回测清单用 `strategy_list`、`backtest_results`（`view="list"`），只陈述返回字段直接支持的事实。

## 行情面板

远端查询（需登录，免本地 runtime）。个股/大盘/龙头与历史盘面用 `show_stock_panel`、`show_market_panel`、`show_leader_panel`（限当日涨停题材，全量概念走问数）、`show_market_observation`；K 线叠指标/标注/副图用 `render_market_panel`。按[行情面板文件与预览](references/host-adapters/guide.md#行情面板文件与预览)交付原 HTML，留时间、单位、涨跌号与免责；概览复用简报，不外推。

## 财务数据查询

复用智量通登录，不要求安装 ClientLite 或本地引擎，不读 FinORM 密钥、不直连 REST。两工具裸名：`finorm_schema`、`finorm_query`。

最短路径：只查分类、表或字段到对应步即停（分类总数见[财务分类计数](references/host-adapters/guide.md#财务分类计数)）；取数先用 `finorm_schema`（传 `table` 一次返回字段元信息与查询 DSL 规范），含 `inst_id` 与 `inst_nm` 优先按 `inst_id` 过滤，按 schema 和查询 DSL 构造最小请求后用 `finorm_query`（默认先验证再查询，仅校验可传 `validateOnly=true`）。`result.cliFinorm.state=ready` 已覆盖即交付 `text`（否则原结果），拿够即停。保留原单位、时间口径、未知值、截断提示与 `data_version`；缺定义标未提供，不猜单位、不把空值改成零、不以测试数据冒充；按报告期最新在前，列行数、空值数、样例与 `data_version`。

## 云端问数（ZDB 只读查算与选股）

板块/ETF 成分、盘中/分钟线与自定义指标、突破与金叉/底背离、PE/PB 分位、基本面、资金流、涨跌停及多表选股走远端问数（需登录，免本地 runtime）。三工具裸名：`wenshu_schema`、`wenshu_search_security`、`wenshu_execute_sql`。先查代码与表结构、`timeFormat`、`serverTime`、`queryHints`，再跑单条只读 `SELECT`/`WITH`（禁注释、`EXPLAIN` 与多语句；内联 `security` 与双侧时间窗，全市场先聚合再查 `stock_info`）；交付前核验数量级、样本完整度与跨源口径差异，异常不直下定论；`result.cliWenshu.state=ready` 已覆盖即交原值简报并留截断说明。多表选股见[选股指南](references/zlt-stock-screener/guide.md)。

## 已有回测与报告交付

给回测 ID（`RN-`）要求打开或简述报告时，按[已有回测与报告定位](references/host-adapters/guide.md#已有回测与报告定位)用 `report <RN-id>` 定位，不遍历安装目录或加载 runner。确认预览打开原 HTML 后原样交付 `result.cliReport.text`（开头写“报告已打开。”，不改写扩写）；仅明确要求深入分析/归因/对比时再按 `zlt-backtest-result-analysis` 展开。

## 按需工作流

模板到报告：`strategy_list`（`kind="templates"`）→ `strategy_manage`（`action="create"` 并传 `templateItemVal`）→ 读源码与配置 → 仅核对所需数据 → `backtest_run`（`mode="create"`）→ 统一收尾（`finalize_backtest.py` 管理 `backtest_summary.py --compact` 和 `report_html.py`）→ 展示 HTML。等待中断复用原 `runId`，不重发。

以下指向普通文档，直接读取 `guide.md`（不调用子 Skill）。SDK/API 问题先读取 [zlt-api-reference](references/zlt-api-reference/guide.md) 定位当前 wheel 文档。

| 任务 | 读取文档 |
|---|---|
| 工具接入、登录或故障恢复 | [zlt-mcp-setup](references/zlt-mcp-setup/guide.md) |
| runtime 安装、更新或诊断 | [zlt-runtime-setup](references/zlt-runtime-setup/guide.md) / [组件更新](references/host-adapters/guide.md#原生回测诊断clientlite-管理与渠道) |
| 客户端 UI / SDK API | [zlt-client-guide](references/zlt-client-guide/guide.md) / [zlt-api-reference](references/zlt-api-reference/guide.md) |
| 因子研究 / 条件选股 | [zlt-factor-research](references/zlt-factor-research/guide.md) / [zlt-stock-screener](references/zlt-stock-screener/guide.md)（本地优先 `research exec`） |
| 策略构建 / 可运行代码迁移 | [zlt-strategy-builder](references/zlt-strategy-builder/guide.md) / [zlt-migrate](references/zlt-migrate/guide.md) |
| 智能交易模板 / JIT / 未来函数检查 | [zlt-trading-template](references/zlt-trading-template/guide.md) / [zlt-jit-strategy](references/zlt-jit-strategy/guide.md) / [zlt-future-function-check](references/zlt-future-function-check/guide.md) |
| 正式回测（含终态后置门禁） | [zlt-run-backtest-from-workspace](references/zlt-run-backtest-from-workspace/guide.md) |
| 深入分析已有结果 / 策略改进 / 过拟合评估 | [zlt-backtest-result-analysis](references/zlt-backtest-result-analysis/guide.md) / [zlt-strategy-improvement](references/zlt-strategy-improvement/guide.md) / [zlt-overfit-risk-evaluator](references/zlt-overfit-risk-evaluator/guide.md) |
| 互动网页、A股复盘/选股看板、分享或海报 | [zlt-share-widget](references/zlt-share-widget/guide.md) |
| 云策略/因子发布/实盘申请（已加载工具时） | [zlt-cloud-research](references/zlt-cloud-research/guide.md) |

## 常见问题与异常处理

- **未登录或登录失效**：业务工具提示缺登录或认证失效时（打开桌面客户端不会刷新 CLI 本地凭据），经用户同意后按[设备登录](references/host-adapters/mcp-setup.md#用户请求的设备登录)完成授权，成功后仅重试原只读查询一次；权限不足或网络超时如实说明，不自动重登或盲目重试。
- **缺少本地引擎**：仅本地策略、回测与本地因子计算/检测任务按[环境与故障恢复](references/host-adapters/runtime-setup.md#新增环境与故障恢复)处理，安装与下载须先征得用户同意；云端行情、财报、问数与云端因子查询报错不触发本地安装。
- **结果边界**：查询与回测结论均以官方工具返回为准，遇到平台或宿主限制直接向用户说明未执行步骤。

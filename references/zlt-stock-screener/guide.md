本指南位于 `guide.md`；`guide.md 所在的能力目录` 是路径锚点。`scripts/`、`assets/`、`references/` 均从该目录解析；涉及 SDK 的 `../../docs/` 引用按根入口的运行时文档定位规则处理。跨工作流请读取对应 `../<能力名>/guide.md`，不调用子 Skill 工具。


# ZLT 条件选股

按用户要求的时点选择实际可用的智量通数据路径，交付可核验的命中数和股票名单。本地研究优先使用 CLI 的 `research exec` 受控研究原语（旧版无此命令时再回退手工 ZLT Python 初始化，详见 `references/local-research-details.md`）。

## 先选择数据路径

- **盘中 / 「今天／现在涨停」**：先按当前日期与交易时段判断要盘中快照还是完整收盘结果。盘中优先用当前可用的实时路径（如 DataHost 盘面/龙头哨兵，或云端问数 `wenshu_*` 实时表），核对返回的实际交易日、更新时间、股票池及覆盖是否完整；榜单有截断时只报已展示部分。缺少实时数据时说明具体缺口并询问是否改查最近完整交易日，未经用户选择不擅自改期。
- **云端优先与两段式联动**：先看云端能力（云端问数 `wenshu_*` 存算一体只读 SQL：申万/证监会板块与 ETF 成分池、**全沪深 A 股单日与短窗口横截面选股**、日线/分钟线与自定义周期技术指标实时重算、突破形态与金叉/底背离扫描、PE/PB 估值分位通道、五维基本面/分红/资金流及多表滚动宽表；FinORM 原始历史财报 `finorm_*`）能否覆盖所需股票池、交易日、预热窗口、字段和复权；能覆盖就直接完成并交付线上证据，不查本地环境。仅在涉及长周期全市场回溯、多日复杂自定义形态/Python 算法、已有本地自定义因子（`get_factor`）、北交所行情或用户明确要求本地研究/沉淀本地数据模型时，复用已安装研究环境（也可先用 `wenshu_*` 或 `finorm_*` 出初筛股票池，再经 `--args-json` 传入 `research exec` 精筛）。探测与正式筛选只取最短必需窗口与字段。
- **本地路径停止条件**：只能用本次可核实的安装和已有数据（支持 `state` 时优先一次快照确认绑定与覆盖）。绑定、覆盖或 SDK 未证实时，不写研究脚本、不自动安装或下载，也不把未执行写成零命中。

## 强约束与核心领域真理

- 只做选股筛选，不默认下单、不构造交易策略、不为纯选股启动回测，不覆盖策略 `main.py`。
- 不虚构命中数、名单、指标、覆盖范围或 CSV 路径；所有数字必须来自本轮真实输出。0 条命中须用漏斗证明取数成功和每级过滤，不能把接口空返回或执行失败伪装成零命中。
- **目标日与可见边界**：研究模式直接按目标日 T 查询日线，不套用回测的 `context.previous_date` 限制；CSV 的 `date` 列取实际取到的最后一根 K 线日期，收尾须核验与目标日一致（停牌日 `fill_suspend=False` 出现 NaN 时不能把停牌前旧日期混进目标日横截面）。
- **已有因子复用与口径对齐**：点名用已有因子时按 `../zlt-factor-research/guide.md` 在研究环境用 `get_factor` 取值，不要重算公式；把因子值与价格比较前，先按当前 SDK 文档、因子 `dependencies` 及实际价格序列核实复权与单位后再设 `fq`（不凭字段名硬猜，证据不足时标明未知）。
- **新股窗口保护**：`get_factor` 对可用历史不足 `max_window` 的新股仍会出值，必须按上市日期或窗口内有效 K 线根数显式过滤。
- **API 文档与接口边界**：ZLT API 文档一律按根入口的运行时 wheel 文档定位规则读取：`../../docs/api/zltquant/api/`；先按根入口的运行时 wheel 文档定位规则找到 docs 根，再读具体文档；不从包内 `../../docs/` 搜索。财务筛选优先走远端 FinORM 或公开高层 `financial-data/` 接口，不直接生成底层 `database/` SQLAlchemy session 查询（本地 `dcsdb` 覆盖与分片因安装而异，无法跨端假定）；禁止凭记忆猜 API 签名或字段名。
- 涉及云端问数选股与股票池构建时，先读 `references/wenshu-screening.md`；涉及财报条件时，先读 `references/financial-screening.md`；涉及板块/涨跌停兼容、停牌横截面细则、MA 交叉示例或 `# @zlt-research` / `zlt_emit` 结构化契约时，按需读 `references/local-research-details.md`。

## 输入口径

缺失且会改变结果时只问一个最小问题，其余按默认执行：

| 口径 | 默认处理 |
|---|---|
| 股票池 | “全A”用 `get_all_securities(type=[13,14,18,19])`（不含北交所/B股，兼容整数与字符串枚举）；指数/行业成分用 `get_index_stocks` / `get_industry_stocks` |
| 日期 | 换算并归一到真实交易日；历史区间逐日计算时终点不得越过各目标日 |
| 复权与停牌 | 技术指标默认 `fq='pre'`、`fill_suspend=False`；联合已有因子时按因子 `dependencies` 对齐复权 |
| ST / 新股 | ST 默认不额外排除；新股有效 K 线不足窗口时显式剔除 |
| 输出 | 默认 CSV（至少含 `date, security, display_name` 及关键指标列） |

## 常用 SDK 文档定位

| 能力 | 必读文档（`../../docs/api/zltquant/api/` 下） |
|---|---|
| 全市场 / 指数 / 行业 | `functions/basic-data.md` / `functions/index-data.md` / `functions/industry-data.md` |
| 历史行情 / 涨跌停 / 交易日 / 状态 | `functions/market-data.md` / `functions/rule-data.md` / `functions/time-functions.md` / `functions/status-data.md` |
| 财务报表 | 先读 `references/financial-screening.md`，再读对应 `financial-data/` 文档 |

## 本地研究执行流程

1. **确认口径与前置状态**：优先用当前 CLI 的 `state --sections auth,runtime,health,data`（或 MCP `zlt_state` + `data_inspect`）核实绑定工作区与目标市场/频率的数据覆盖；覆盖不足时默认阻塞并说明缺口，不启动取数试探（若用户明确授权补数，Windows/macOS 走 `data_download`，Linux x64 走 `runtime prepare-data`）。
2. **按需预读文档**：只读本次条件实际用到的 SDK 小节，不整本通读手册。
3. **优先走 `research exec` 受控执行**（当前 CLI 支持时）：
   - 编写独立只读选股脚本（或轻量 `--code`），**无需手工拼装 `init_research` 或过滤 C++ 初始化日志**——CLI 已自动初始化研究环境、强制关闭静默自动下载、剥离凭据并隔离 `stdout`。`--mode sdk` 每次启动都会支付本地引擎冷启动开销，应将标的清单确认、批量取数与指标计算合在单脚本内一次跑完，避免为看字段或试探 1–2 只标的反复启动多次轻量 `sdk` 探针；读取本地已落盘 CSV/Parquet/DB（含 `wenshu_execute_sql` 自动落盘的 `data_csv_path`）优先用 `--mode offline`（跳过行情初始化）；云端多批次问数取数用 `--mode wenshu` 并可在脚本内控制适度并发（2–3 路）缩短串行等待。
   - 脚本直接从 `ZLT_RESEARCH_CONTEXT` 读取 `startDate`、`endDate`、`outDir` 与参数，将结果 CSV 写入 `ZLT_RESEARCH_CONTEXT["outDir"]`，并按结构化字段调用 `zlt_emit({...})` 输出漏斗、列定义、股票池明细与汇总（`asOfDate`、`universeLabel`、`conditions`、`funnel`、`columns`、`rows`、`summary`），使 `research exec` 自动沉淀 `.runs/<slug>/<runId>.json` 运行快照及与上次运行的差集（完整字段规范与示例见 `references/local-research-details.md`）。
   - 使用 `<selected_cli> research exec --script <脚本> --markets <市场> --start-date <起点> --end-date <目标日> --out-dir <新输出目录> [--agent-output <新文件>]` 一次跑完（`--mode sdk` 要求本地引擎且 `--end-date` 早于北京时间当日；若要沉淀可复用的云端问数 Python 数据模型，可选 `--mode wenshu` 免装本地引擎，CLI 会在脚本命名空间注入 `zlt_wenshu_sql` 经凭据隔离环回桥执行 `wenshu_execute_sql` 只读 SQL，表结构与代码检索仍先用 `wenshu_*` 工具完成；Windows/macOS 非默认工作区可加 `--workspace-id`/`--installation-id`，具体选项与签名以工具帮助为准），按返回的 `status`、`stdout`、`data` 与 `artifacts` 核验。
   - **固定收盘涨停或旧版 CLI 回退**：明确历史日沪深收盘涨停可复用 `scripts/screen_limit_up.py`（同时支持经 `research exec --script` 在 Windows/macOS/Linux 三端执行，以及旧版 CLI 下由已选 `<zlt_python>` 直接执行）；无 `research exec` 时按 `references/local-research-details.md` 的手工 `<zlt_python>` 流程执行。
4. **复用与沉淀（高频逻辑飞轮）**：当用户明确希望保留或反复运行某套自定义选股条件时，按目标目录保存独立选股脚本：若已设置 `ZLT_RESEARCH_DIR`，或当前工作目录本身就是专用的 `models/`（或 `research/`）目录，直接保存为 `<target_dir>/<slug>.py`（避免在 `models/` 或 `research/` 下再嵌套 `research/` 子目录）；否则保存到工作区 `research/<slug>.py`。在文件前 40 行标注结构化 `# @zlt-research` 元信息头（`name`、`description`、可选 `category`、`mode`、`markets`、`frequency`、`args`，语法与示例见 `references/local-research-details.md`），供 ZLTQuant 工作台「模型（数据模型 / 股票池）」面板、`state --research-dir` 及 CLI `research list` / `research history` / `research pool` 发现与回溯（子命令参数以工具自身说明为准）；改阈值时直接通过 `research exec --script <path> --args-json '<JSON>'` 参数化复跑与迭代。保存或克隆模型脚本后，在最终回复里写明实际保存路径（如 `models/<slug>.py`、`research/<slug>.py` 或完整路径），便于宿主工作台展示产物卡片并直达该模型。

## 报告与完成判定

最终回复使用简体中文，保持短而可核验：给出 `口径`、`结果`（命中数与前 10~50 只样例或用户要求名单 + CSV 路径）、`证据`（云端问数给表名、SQL 摘要、返回行数与截断/覆盖说明；FinORM 给表名、报告期/数据版本、返回行数与截断说明；本地研究给脚本路径、退出码 0、数据覆盖）、`漏斗`（股票池 → 各级过滤剩余数 → 最终命中数）及 `注意`（ST、剔除原因、窗口不足数、复权口径）。

同时满足以下条件才算完成：① 筛选逻辑只读且不含下单/回测调用；② 走云端问数或 FinORM 线上筛选时已核对真实表结构、查询成功及截断/覆盖说明，走本地研究时数据覆盖目标市场、频率和日期并通过 `research exec` 或已选 ZLT Python 正常退出（退出码 0）；③ 交付的名单、指标、漏斗与落盘 CSV（如有）均来自本轮真实输出。

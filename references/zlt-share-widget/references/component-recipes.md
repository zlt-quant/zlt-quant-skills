# 互动网页模板配方与海报数据契约

本文件提供 4 套官方案例组件配方、1 套本地开放自定义骨架，以及 `assets/share-poster-shell.html` 的 JSON 填充契约。所有配方均遵守 [主指南](../guide.md) 的统一按需分享边界、反脏降级、日期对齐、零海外 CDN 与合规免责约束。

---

## 官方案例 1：`a-share-recap`（A股收盘 / 盘中复盘 · 支持固定二维码原地日更）

- **定位**：高频日更与微信群传播主力；以智量通单一口径替代多源网页抓取，消除同页口径打架，并支持通过智量通统一分享页（`/s/<id>`）原地更新以复用原海报二维码。
- **官网链接**：`https://www.zltkj.site`
- **数据源组合（均免本地 ClientLite）**：
  1. **核心实时/收盘盘面（必选）**：
     - `show_market_panel`：六大指数（含分时走势点列）、两市总成交额、涨跌幅分布、涨跌家数与涨停/跌停数、细分行业表现与个股榜单；若盘后短暂返回上游准备中/暂不可用，**严禁退化网抓**，立即改用同源 `show_market_observation`（按工具 schema 传北京时间整分钟 ISO8601 时点，如 `2026-12-10T15:00:00+08:00`；不确定参数先查单工具 schema）取得同日收盘指数、广度、成交额与行业中位表现；**直接消费 `--agent-output` JSON 内的结构化 `structuredContent` 与 `panel` 字段，禁止再去正则解析 `.html` 面板源码**；
     - `show_leader_panel`：市场温度计（综合分、广度、封板率、涨跌停平衡）、连板接力溢价、空间龙、连板高度、题材热度、封单额与首封时间（若样本不完整或某维度未就绪，按实披露缺口、不推测填补）。
  2. **FinORM 盘后增强层（涨停归因与龙虎榜，直查常用表 + 严格校验日期对齐）**：
     - 优先直接对 **`cneqa_drv_lu_ld_anly`**（每日涨跌停分析）与 **`cneqa_drv_drgn_tgr_brok_rel_stk`**（龙虎榜单营业部关联表，按需补充 `cneqa_drv_drgn_tgr_lst_stk`、`cneqa_mkt_sh_sz_mkt_anom_pub`、`cneqa_drv_drgn_tgr_lst_brch`）执行 `finorm_schema`（传 `table` 一次返回字段元信息与查询 DSL 规范）并用 `finorm_query` 查询最新 5 条核对最新业务日期，无需反复用多组关键词盲扫表目录。
     - **日期对齐与无时区时间硬红线**：先用 `finorm_schema` 核查日期字段的时区元数据与最新记录，**保留原值与 `data_version`，严禁擅自对无时区时间戳（如 `T16:00`）做 `+8h` 换算**；仅当业务日期明确无歧义对齐本轮复盘交易日时，才并入当日复盘主卡片；若日期落后或时区语义尚无法无歧义判定同日，**严禁将旧交易日记录混入当日榜单**，在「盘后增强」栏位中诚实标注原始截至日期与 `data_version`，并保留当日 DataHost 实时口径。
- **推荐快速构建（复用预制壳子 `assets/a-share-recap-shell.html`）**：
  - 将本轮核验后的真实数据整理为 `<交付目录>/widget-data.json`（字段：`title`、`badge`、`timestamp`、`coverage`、`summary`、`kpis`[每项 `{label,value,sub,tone}` 6 格]、`indices`[每项 `{name,code,price,changePct,baselinePrice,spark}`]、`indicesFootnote`、`breadth`[`{up,flat,down,scopeLabel,footnote}`，可选 `distribution`]、`industries`[`{footnote,leaders,laggards}`，每项 `{name,changePct,meta,amountText}`]、`leaders`[`{temperature,notice,items}`]、`rankings`[`{groups:[{id,label,rows:[{name,code,metric,sub,tone}]}]}`]、`afterHours`[`{status,headline,items:[{title,detail}]}`，滞后时 `status` 用 `"lagging"`]、`disclaimer`、`clone`[`{agentUrl,prompt}`]），本地预览运行 `python3 scripts/render_share_widget.py build-html --template a-share-recap --data <交付目录>/widget-data.json --out <交付目录>/preview/index.html` 即可一键出页。
- **推荐快速构建（复用预制壳子 `assets/finorm-compare-shell.html`）**：
  - 将本轮 FinORM 核验结果整理为 `<交付目录>/widget-data.json`（字段：`title`、`subtitle`、`badge`、`timestamp`、`source`、`dataVersion`、`kpiFootnote`、`cards`[每只标的 `{code,name,metrics:[{label,value,delta,tone}]}`]、`chart`[`{title,footnote,periods,series:[{code,name,color}],tabs:[{id,label,unitLabel,values:{code:[...]}}]}`，空值用 `null` 切勿填 `0`]、`table`[`{title,defaultPageSize,truncated,summaryNote,periodTypes,columns:[{key,label,align,sortable,mono,format}],rows:[{code,name,period,periodType,anncDate,...,anomaly,raw:{...}}]}`，原地加列如 EPS 只需在 `columns` 增一项并在 `rows` 填原值]、`disclosures`[每项 `{title,items:[...]}`]、`disclaimer`、`clone`[`{agentUrl,prompt}`]），本地预览运行 `python3 scripts/render_share_widget.py build-html --template finorm-compare --data <交付目录>/widget-data.json --out <交付目录>/preview/index.html` 即可一键出页。
- **推荐快速构建（条件选股与信号榜单，复用预制壳子 `assets/stock-screener-shell.html`）**：
  - 面向 10–500 只标的的横截面多条件选股、行业/主题股票池与资金/估值信号榜单；将本轮核验结果整理为 `<交付目录>/widget-data.json`（字段：`title`、`subtitle`、`badge`、`timestamp`、`universeLabel`、`conditions`[可读条件列表]、`funnel`[可选顺序留存漏斗 `[{label,count}]`，`count` 须单调非增，严禁用全市场单条件计数冒充顺序漏斗]、`truncation`[`{isTruncated,returnedCount,limit,note}`]、`summaryKpis`[最多 4 项 `{label,value,sub,tone}`]、`defaultSort`[`{key,dir}`]、`defaultPageSize`、`columns`[列驱动定义 `{key,label,role:"primary"|"secondary"|"detail",format:"num2"|"int"|"pct2"|"cny_compact"|"text",suffix,signed,toneRule:"sign"|"none",sortable,align}`，`toneRule:"sign"` 仅用于涨跌幅与资金净流向]、`rows`[最多 500 项 `{code,name,sector,tags,note,raw,...}`，空值填 `null` 切勿填 `0`]、`disclosures`、`disclaimer`、`clone`），本地预览运行 `python3 scripts/render_share_widget.py build-html --template stock-screener --data <交付目录>/widget-data.json --out <交付目录>/preview/index.html` 即可一键出页（移动端 375px 自动呈主次分层紧凑行卡与一键复制代码池，宽屏 `>= 640px` 自动切为可排序宽表，点击任意行弹窗展示完整字段与原值）。
- **移动端页面结构（375px 优先）**：
  1. **顶部口径头**：主标题（含交易日期与盘中/收盘标签）+ 统一对外数据源徽章 **「智量通量化数据」**（不暴露内部系统代号）+ 截至时点。
  2. **情绪与核心 KPI 网格（2×3）**：上证指数、深证成指、创业板指、两市成交额、涨跌家数与涨停/跌停数、市场温度计（附封板率与接力溢价）。
  3. **可视化概览区**：纯内联 SVG（或同目录 `./echarts.common.min.js`）绘制指数涨跌对比条与上涨/平盘/下跌市场广度条。
  4. **分段交互 Tab**：`板块资金`（细分行业主力净流入/流出分层与领涨股）｜`龙头梯队`（空间龙、连板梯队、题材热度，日期对齐时附涨停原因与开板次数）｜`龙虎榜 / 客观观察`（日期对齐时呈现机构与游资席位，始终保留次日需留意的成交额与量能变量，**严禁买卖建议或目标点位**）。
  5. **底部合规与复刻抽屉**：免责声明 + 官网链接 + 一键复制复刻提示词（含原地日更说明）。
- **固定二维码原地日更**：
  - 首次通过 `share publish`（或远端 MCP `share_publish`）发布时在工作区写入 `<交付目录>/share-receipt.json`（记录 `id`、`url`、`template`、`mode`）；次日收盘只需执行 `share update --id <id>`（或 `share_update`）原地覆写同一 `id`，公开链接与已印发的微信二维码保持完全一致。
- **服务端受控自动刷新（可选，交易时段自动更新）**：
  - 若用户明确希望盘中按定频自动刷新并固定链接传播：通过 `share publish`（或远端 MCP `share_publish`）开启 `a-share-recap` 服务端自动刷新模式（具体选项与刷新间隔以对应工具 schema 或 `--help` 为准），由智量通服务端同进程直连内网数据源并按交易时段 + 单飞锁自动刷新（休市/午间/节假日零上游请求、零外部 Node 站点与密钥暴露；若实时盘面日期推进超出种子中的盘后增强日期，自动标记盘后口径差异防止跨日混拼）。创作者可随时通过撤销命令或工具立即下架。
- **复刻提示词参考**：
  ```text
  请使用智量通（zlt-quant）最新交易日真实数据，调用大盘盘面、龙头哨兵（含市场温度计与封板率）及按需核对 FinORM 同日涨停归因与龙虎榜（若 FinORM 日期落后则只用当日实时口径并如实标注，严禁跨日混拼与退化网抓），为我制作适配微信手机端的今日 A 股复盘互动网页（单一口径、无海外 CDN、含合规免责与复刻抽屉）。如我需要分享，请按需发布到智量通统一分享页（支持原地更新保原二维码）并生成微信二维码分享海报。
  ```

---

## 官方案例 2：`finorm-financial-compare`（FinORM 财报对比与基本面筛选看板 · 纯云端权威口径）

- **定位**：免本地引擎、强二次创作钩子；直连智量通 FinORM 权威 T+1 金融数据库，以**原始报告期、公告日、物理字段定义、币种/单位与 `data_version`**制作多期龙头财报横向对比或基本面真漏斗筛选看板，告别自然语言财报摘要的口径混拼与单位失真。
- **官网链接**：`https://www.zltkj.site`
- **数据源组合（免本地 ClientLite）**：
  - **高频财务指标首选衍生汇总表**：多股多期营收、净利润、归母净利润 TTM、ROE、EPS、总资产/总负债等核心对比，优先查 **`cneqa_drv_stk_fin`**（先经 `finorm_schema` 传 `table` 核实字段、参数名与查询 DSL，再用 `finorm_query` 验证并一次性按目标股票代码查询），通常无需耗时排查原始利润表复杂合并口径字典；仅当目标科目不在衍生汇总表时再按需查原始报表（并通过表内文本字段确认合并口径，严禁猜代码含义）。
  - 衔接 FinORM 标准查询流程（`finorm_schema` 发现分类/表/字段/查询规范 → `finorm_query` 校验并执行；各工具精确参数名以工具 schema 为准）；表同时含 `inst_id` 与 `inst_nm` 时优先定位并按 `inst_id` 过滤，防止近期 `inst_nm` 为空漏期。
  - **真口径与筛选防雷**：
    1. 若做基本面条件筛选，漏斗每层计数必须来自顺序叠加条件的真实过滤结果（如：基础池 → 剔除缺失值 → 条件 1 → 条件 2 → 排序截断），**禁止用全市场单条件独立计数冒充顺序漏斗**；
    2. 严禁把 FinORM 返回的空值改写成 `0`，严禁在元数据未给单位/报告类型时自行猜补；逐期保留原始单位、报告期（`rpt_pd`）、公告日（`annc_dt`）与 `data_version`；
    3. 若查询触及返回行数上限，必须在漏斗和表格顶部显著标注「展示前 N 条（已截断）」，禁止写成全量结果。
- **推荐快速构建（复用预制壳子 `assets/finorm-compare-shell.html`）**：
  - 将本轮核验后的财务数据整理为 `<交付目录>/widget-data.json`（对外 `badge` / `source` / `footerText` 统一填 **`智量通量化数据`**，不在卡片和海报暴露 `FinORM` 或 `cneqa_*`；营收/净利润等大额数值建议在卡片/图表/明细中按「亿/万」可读缩略，壳子也会自动将大额原值缩略为 `1,688.38亿` 等格式并在点击明细行弹窗保留完整原值；`table.columns` 支持动态增列如原地加 EPS；技术性表口径与 `data_version` 仅放底部折叠 `disclosures`），本地预览运行 `python3 scripts/render_share_widget.py build-html --template finorm-compare --data <交付目录>/widget-data.json --out <交付目录>/preview/index.html` 即可一键出页。
  - 若需定时自动核对更新，通过 `share publish`（或远端 MCP `share_publish`）为 `finorm-compare` 开启服务端自动刷新并传入合法的云端财报查询配方（精确选项以工具 schema 或 `--help` 为准），由服务端按单飞缓存定时核对并同步最新记录。
- **移动端页面结构（375px 优先）**：
  1. **口径头与数据说明**：对比标的/报告期区间与统一「智量通量化数据」标识；技术查询口径、字段说明与 `data_version` 收纳在底部折叠「数据口径与核对」抽屉（脱敏无凭据）。
  2. **多期趋势对比 / 真筛选漏斗图（内联 SVG 或本地 ECharts）**：多股多期营收/归母净利润/ROE 分组柱状或折线图；若为基本面筛选场景，展示逐级真实留存漏斗条。
  3. **核心指标横向 KPI 卡**：单标的或多标的最新报告期关键指标与同比变动（数字 `tabular-nums`，正负双编码，缺失标为「未提供」）。
  4. **前端交互明细表**：纯前端 JS 支持按标的/报告期搜索、按关键财务列点击排序、按年度/单季切换；手机端支持横向平滑滚动或卡片视图切换。
  5. **底部合规与复刻抽屉**：显著注明「客观历史财报展示，非荐股或投资建议」+ 官网链接 + 带当前对比标的/筛选条件的一键复制复刻提示词。
- **复刻提示词参考**：
  ```text
  请使用智量通（zlt-quant）FinORM 权威财务数据库，对比以下标的近 5 年的营收、归母净利润与核心盈利指标（可替换为你的标的或基本面筛选条件，例如：贵州茅台、五粮液、泸州老窖），先核对表结构、字段单位与 data_version（严禁把空值改成 0 或猜测缺失报告类型），生成适配微信手机端的 FinORM 财报对比互动网页（含多期对比图表、可搜索排序明细表、折叠查询口径摘要、合规免责与复刻抽屉）。如我需要分享，请发布到智量通统一分享页并生成微信二维码分享海报。
  ```

---

## 官方案例 3：`backtest-verified-screener`（回测认证策略看板 · 智量通独有闭环）

- **定位**：区别于全市场仅能输出“单日静态名单”的纯数据连接器，将**「智量通本地量化引擎真实历史回测绩效 + 未来函数/过拟合审计状态」**与**「同口径最新选股/信号池」**整合为同一张互动网页，让观众既看“当前符合规则的标的”，也看“这套规则在历史区间里的真实回测表现与风控证据”。
- **发布边界（重要）**：包含完整自定义策略净值/回撤曲线的自由 HTML 页面仅作**工作区本地离线预览**（智量通域名不接受任意 HTML 上传）；用户明确要求生成公网分享链接与微信二维码海报时，须将核心回测绩效与审计状态填入 `summaryKpis`/`disclosures`、最新命中股池填入 `rows`，以官方白名单模板 `template="stock-screener"`（`mode="snapshot"`）发布到智量通统一分享页（`/s/<id>`）。
- **官网链接**：`https://www.zltkj.site`
- **数据源组合（本地量化回测引擎 + FinORM / 本地研究选股）**：
  1. **真实历史回测证据**：衔接 `zlt-run-backtest-from-workspace` 或已有回测权威报告产物，读取权威收尾产物（`finalization.json` 或回测摘要记录）中的真实回测区间、基准、年化收益、累计收益、超额收益、最大回撤、夏普比率、交易笔数与净值序列；
  2. **可选审计徽章**：若已真实运行 `zlt-future-function-check` 或 `zlt-overfit-risk-evaluator`，读取其真实检查结论展示；**未运行过的检查必须标为「尚未执行」，严禁伪造通过徽章或自行推算指标**；
  3. **同口径最新选股/信号池**：通过受控本地研究脚本（`research exec`）或 FinORM 财务/盘后数据按明确规则筛出最新可用交易日候选标的与逐级漏斗（严禁跨越本地覆盖范围编造数据）。
- **移动端页面结构（375px 优先）**：
  1. **双核口径顶栏**：选股/信号数据截止交易日 + 历史回测区间（如 `YYYY-MM-DD ~ YYYY-MM-DD`）+ 基准指数 + 手续费/滑点口径。
  2. **4 格回测绩效 KPI + 审计状态徽章栏**：年化收益、相对基准超额、最大回撤、夏普/胜率（数字 `tabular-nums`，正负双编码）；下方并排展示「未来函数审计」「过拟合风险评估」真实状态标签（已通过 / 有告警 / 尚未执行）。
  3. **净值 vs 基准对比曲线（仅本地离线预览页）**：内联 SVG 或同目录 `./echarts.common.min.js` 渲染策略净值与基准曲线，支持切换查看回撤曲线（所有序列源自真实回测记录，无数据时诚实省略曲线；对外公网分享统一收敛至 `stock-screener` 白名单模板展示核心绩效 KPI、审计状态与最新命中股池）。
  4. **分段交互 Tab**：`最新命中股池`（可搜索、可排序的当前命中标的列表）｜`规则与筛选漏斗`（可读中文条件、逐级真漏斗与关键参数）｜`回测与风控明细`（回测运行编号、交易统计、限制与风险边界说明）。
  5. **底部合规与复刻抽屉**：强制声明「历史回测表现不预示未来收益，客观条件筛选不构成任何投资建议或买卖依据」+ 官网链接 + 一键复制复刻提示词（提示复刻云端盘面/财报免本地引擎，重跑本地选股与历史回测需按需启用本地引擎）。
- **复刻提示词参考**：
  ```text
  请使用智量通（zlt-quant）结合真实回测记录与同口径最新选股结果，制作一份「回测认证策略看板」微信手机端互动网页：前半部分展示已有回测（回测编号：<填入 RN-id，或先按规则创建并运行一次完整回测>）的真实历史净值曲线、年化/最大回撤/超额指标及未来函数与过拟合审计真实状态（未跑则标尚未执行）；后半部分展示按同口径通过本地研究脚本（research exec）或 FinORM 筛出的最新交易日命中股池与逐级筛选漏斗（可搜索排序、无海外 CDN、带历史回测不预示未来收益免责与复刻抽屉）。如我需要公网分享链接与微信二维码海报，请以官方 stock-screener 模板（snapshot 模式）承载核心回测绩效、审计状态与命中股池发布到智量通统一分享页。
  ```

---

## 官方案例 4：`panel-or-report-share`（已有盘面快照 / 回测报告直发）

- **定位**：最低制作成本，将用户刚生成的权威盘面 HTML 或策略回测报告直接包装为可传播分享版本。
- **官网链接**：`https://www.zltkj.site`
- **数据源与封装原则**：
  - **行情面板直发**：基于 `show_market_panel`、`show_stock_panel`、`show_leader_panel` 或 `show_market_observation` 产出的已有独立盘面 HTML 快照。
  - **回测报告直发**：基于 `zlt-backtest-result-analysis`（`report_html.py`）或已有回测报告入口产出的权威回测 HTML。
  - **保真与脱敏约束**：
    1. 不得篡改原 HTML 中的任何绩效指标、交易记录、图表数据或原始免责声明；
    2. 扫描并剔除页面展示文本中的本机绝对路径（例如工作区磁盘路径、本地文件名路径），避免隐私外泄；
    3. 仅在 `</body>` 前追加轻量、无样式冲突的「智量通来源与一键复刻尾栏」（含折叠复刻提示词与官网按钮），保留原页面所有交互功能。
    4. 若原回测报告引用外部相对脚本（如 `echarts.common.min.js`），本地预览目录须同步带上对应文件确保离线/国内网络可用；需对外公网分享结构化榜单/复盘/财报对比时走智量通官方白名单模板（`/s/<id>`）。

---

## 开放自定义组件骨架：`custom`（仅限本地静态预览）

用户可基于智量通任意数据创作其他主题网页（如 ETF/宽基轮动追踪、行业估值分位卡、个股多维体检卡、因子研究简报等），遵循以下 4 步最小骨架：

1. **定数据柱**：明确数据来自 DataHost 行情、FinORM `finorm_*` 还是本地研究脚本，先取真实结构化结果并核对单位、日期与空值。
2. **定交互形态**：手机端首屏先给 1 句核心事实 + 3~4 个核心 KPI，再用分段 Tab / 搜索筛选 / SVG 或本地 ECharts 承载明细，避免桌面宽表直接硬塞进手机屏。
3. **套合规与复刻壳**：顶部标明数据时点与数据源；底部放固定免责声明 + 可折叠「一键复制复刻提示词」+ 官网链接 `https://www.zltkj.site`。
4. **本地离线交付边界**：自由定制 HTML 仅交付工作区本地自包含离线 HTML（不上传智量通域名）；如需对外公网分享链接与微信二维码海报，应映射到官方白名单模板（`stock-panel`、`market-panel`、`leader-panel`、`a-share-recap`、`finorm-compare`、`stock-screener`）经智量通统一分享页（`/s/<id>`）发布后再套用 `assets/share-poster-shell.html` 输出二维码海报。

---

## 海报模板数据契约（`assets/share-poster-shell.html`）

生成微信二维码海报时，**不要直接手工复制或读取 `assets/share-poster-shell.html`**（源码壳含构建期品牌图占位符）——将海报 JSON 保存为 `<交付目录>/poster-data.json`，通过 `scripts/render_share_widget.py render-poster` 自动内联官方品牌图并对字符串中的 `<`、`>`、`&` 做 HTML-safe 转义（`\u003c`、`\u003e`、`\u0026` 防止 `</script>` 逃逸）写入 `<script id="poster-data" type="application/json">`，字段约束如下：

```json
{
  "eyebrow": "A股收盘复盘",
  "timestamp": "2026-12-09 收盘",
  "title": "A股收盘复盘看板",
  "subtitle": "三大指数震荡分化，两市成交额与龙头梯队一览",
  "url": "https://mcp.zltquant.com/s/AbCdEfGhIjKlMnOpQrStUvWxYz012345",
  "scanLabel": "微信长按识别二维码 · 打开交互网页",
  "scanHint": "免登录直看 · 手机端适配 · 内置一键复刻",
  "kpis": [
    { "label": "上证指数", "value": "3,412.58", "delta": "+0.86%", "tone": "up" },
    { "label": "两市成交", "value": "1.64万亿", "delta": "+1,240亿", "tone": "neutral" },
    { "label": "涨跌比", "value": "3,628 / 1,512", "delta": "▲ 偏强", "tone": "up" }
  ],
  "highlights": [
    { "title": "权威单一口径", "desc": "智量通量化数据直出" },
    { "title": "手机交互筛选", "desc": "板块强弱与龙头梯队随点随看" },
    { "title": "一键复刻同款", "desc": "内置配方，用自己条件随时重刷" }
  ],
  "dataSource": "数据源：智量通量化数据",
  "agentUrl": "https://www.zltkj.site",
  "disclaimer": "本页面由创作者基于智量通量化数据自主生成，仅供客观数据展示，不构成投资建议。"
}
```

- `url` **必须是真实公网 `https://` 智量通分享链接原文**（如 `https://mcp.zltquant.com/s/<32位ID>` 或配置独立分享域后的对应链接，严禁截断为裸域名，也严禁 `file://`、`localhost` 或占位链接）。该完整链接仅编入二维码供微信扫码直达，不在海报画面中冗余印出。
- **推荐一键构建与高清 PNG 导出**：将上述 JSON 保存为 `<交付目录>/poster-data.json`，直接运行 `python3 scripts/render_share_widget.py render-poster --data <交付目录>/poster-data.json --out-html <交付目录>/share-poster.html --out-png <交付目录>/share-poster.png`，脚本会自动以 `share-poster.html?posterOnly=1`（`750px` 宽 2x DPR）按 `#poster-canvas` 实测高度零白边截取高清 PNG 并校对二维码内容，无需修改模板、注入 CSS 或安装 Pillow。
- 海报页头与页脚已内置官方智量通字标与图形；**`eyebrow`、`dataSource` 与 `highlights` 统一面向普通读者表述为「智量通量化数据」，禁止暴露 `FinORM` / `DataHost` / 底层表名**；大额指标统一按「亿 / 万」保留两位小数展示（如 `1,688.38亿`）；`agentUrl` 在海报画面上会自动去掉协议头与查询参数，仅展示简洁官网路径以保持画面清爽。按场景推荐的海报文案区分：
  - `a-share-recap`：`eyebrow` 推荐 `A股收盘复盘 · 原地日更`，`scanHint` 推荐 `固定二维码 · 每日收盘自动更新`；
  - `finorm-financial-compare`：`eyebrow` 推荐 `多期财报对比`，`scanHint` 推荐 `权威财报口径可核验 · 一键复刻`；
  - `stock-screener`：`eyebrow` 推荐 `条件选股与信号榜`，`scanHint` 推荐 `顺序漏斗可核验 · 支持一键复制代码池`；
  - `backtest-verified-screener`：`eyebrow` 推荐 `回测认证策略看板`（仅当真实执行过未来函数审计且通过时可写 `回测认证策略 · 无未来函数`），`scanHint` 推荐 `真实历史回测验证 + 最新筛选信号`，且 `disclaimer` 须写明「历史回测数据不代表未来收益表现」。
- `kpis` 固定 3 项，`tone` 取 `"up"`（红涨）、`"down"`（绿跌）或 `"neutral"`（中性）；`delta` 必须带 `+`/`-` 或 `▲`/`▼` 符号双编码，且全部数字为本轮真实输出（样例数字仅作结构演示，禁止照抄）。
- `highlights` 固定 3 项，每项 `title` 不超过 8 字、`desc` 不超过 18 字，避免竖版海报换行溢出。

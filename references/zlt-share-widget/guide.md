本指南位于 `guide.md`；`guide.md 所在的能力目录` 是路径锚点。`scripts/`、`assets/`、`references/` 均从该目录解析；涉及 SDK 的 `../../docs/` 引用按根入口的运行时文档定位规则处理。跨工作流请读取对应 `../<能力名>/guide.md`，不调用子 Skill 工具。


# ZLT 互动网页预览与统一公网分享

采用**唯一统一的两段式模型**，适用所有 Agent 宿主（本地桌面端、云主机及终端）：

1. **平时只看不分享（默认，0 服务器写入）**：简单问答直接给文字结论；需要看交互图表时遵循三层优先顺序，在本地生成单文件离线 HTML 预览，不自动上传或生成公网链接：
   - **标准行情与叠加 K 线**：优先直接用行情面板工具（MCP 复用返回的 `panel_html_path`；叠加均线/布林带/参考线/事件标注/副图走 `render_market_panel`；CLI 用 `--panel-output` / `--overlays-file`），在支持内嵌渲染的宿主直接 `html_render`（免 `html_preview` 截图）；
   - **专题看板与回测报告**：复盘/财报/选股看板走 `scripts/render_share_widget.py build-html` 3 套预制壳，回测报告走 `report_html.py`；
   - **高度非标探索图**：仅当前两层无法承载时再手写自包含离线 HTML（复用本地内置 ECharts 或原生 SVG，零海外 CDN），并经 `html_preview` 校验后渲染。
2. **用户明确说「分享 / 生成链接 / 发微信 / 做海报」（按需触发，全宿主通用）**：统一发布到智量通托管分享页（`/s/<id>`）并可选生成 2x 高清微信二维码海报；不依赖第三方宿主托管，也不再部署外部 Node `live-server`。

## 核心硬约束

1. **只用智量通真实数据，严禁脏降级与跨日混拼**：
   - 所有数字、榜单、涨跌幅、资金流、涨停归因、财报指标与回测结果必须来自本轮智量通工具真实返回（工具参数与 schema 以工具自身说明为准）。
   - 未登录或上游异常时如实停机提示，**严禁退化为抓取外部财经网页拼凑数据**。
   - **严格日期对齐与无时区时间守则**：组合实时盘面与 FinORM 衍生表时，先经 `finorm_schema`（传 `table`）核对日期字段与时区元数据，保留原值与 `data_version`，严禁对无时区时间戳做 `+8h` 换算；日期落后于当日时严禁跨日混拼。
2. **统一发布通道与安全零泄露红线**：
   - **官方白名单模板（服务端安全渲染，不接收任意自由 HTML/JS 上传）**：`stock-panel`、`market-panel`、`leader-panel`、`a-share-recap`、`finorm-compare`、`stock-screener`（覆盖行情、收盘复盘、财报对比、问数/本地选股与回测认证策略看板）。极少数需要自由手写定制 HTML 的场景仅交付本地静态文件，不上传智量通域名。
   - **静态快照与服务端受控刷新统一在同一 `/s/<id>` 下**（精确参数名、模式取值、有效期与刷新间隔边界以工具 schema 或 `<当前 CLI 入口> share publish --help` 为准）：
     - 默认静态快照模式生成冻结页面，适合盘后复盘、财报定格、本地选股与回测报告分享。
     - 创作者明确要求「盘中自动更新 / 定时核对」且数据源为云端支持类型（行情面板、复盘、带云端财报查询配方的财报对比、带只读云端选股 SQL 配方的选股榜单）时，可开启服务端自动刷新模式：由智量通服务端同进程直连内网数据源并按**交易时段 + 惰性缓存 + 单飞锁**统一刷新（休市/午间/节假日零上游请求、零外部密钥暴露）。
     - **原地更新与随时撤销**：已发海报后更新数据用原地更新命令/工具覆写同一分享标识（URL 与二维码保持完全一致）；不再分享时用撤销命令/工具立刻下架（公开链接即刻失效并停止刷新）。
   - 交付的 JSON、网页、海报与复刻提示词中，**严禁出现** `apiKey`、`Bearer` Token、任何 `sk-*` 密钥、`credentials.json`、本机绝对路径（`/Users/...`、`/home/...`、`C:\Users\...`）或海外 CDN。
3. **微信移动端优先、终端视觉统一与零海外 CDN**：
   - 默认按 `375px` 微信内置浏览器首屏可读排版，视觉严格对齐智量通终端设计系统（浅色 `#F7F8FA`/`#FFFFFF`/`#E3E6EA`，暗色 `#0C0D10`/`#16181D`/`#383D45`，终端蓝 `#1683E8`，A 股红涨 `#D62C26` 绿跌 `#059669` + 正负双编码，`tabular-nums`，大额数值按万亿/亿/万缩略并保留完整原值于明细弹窗）。
   - 官方字标统一从 `assets/widget-brand.json` 自动内联为单一 `ZLT_WORDMARK_DATA_URI`（**严禁在其左侧或旁边再并排重复放置 `ZLT_GLYPH_DATA_URI`**，也禁止手绘 `[ZLT]` 方块）。
   - 严禁引用 `cdn.jsdelivr.net`、`unpkg.com`、`fonts.googleapis.com`、`api.qrserver.com` 等海外/外部 CDN。
4. **合规声明与一键复刻尾栏**：
   - 页头标注数据时点与统一数据源标签「智量通量化数据」（主卡片与海报不暴露内部代号或底层表名；溯源口径收入底部折叠抽屉）。
   - 页尾保留固定免责声明（「本页面由创作者基于智量通量化数据自主生成，仅供客观数据与可视化展示，不构成任何投资建议、收益承诺或买卖依据。」；含回测时补充「历史回测表现不预示未来收益」）、一键复制复刻提示词及官网入口 `https://www.zltkj.site`。

## 标准执行步骤

1. **判断意图：仅本地预览 vs 对外公网分享**：
   - 用户只看图、未提分享/发链接/做海报 → 只走步骤 2+3（本地 HTML 预览，0 服务器写入）。
   - 用户明确要公网链接、发微信或二维码海报 → 走步骤 2+4+5（按需发布到智量通统一分享页并按需出海报）。
2. **按需取数并核验口径**：
   - 优先使用免本地引擎的云端数据（行情面板、FinORM、云端问数）；涉及本地研究或回测认证看板时衔接真实本地研究脚本或权威回测收尾产物。
   - 核对交易日、时点、单位、覆盖范围与截断说明；选股漏斗必须逐级真实计算且单调不增，缺失维度标为「未提供」。
3. **本地工作区 HTML 预览（默认，0 服务器写入）**：
   - 行情三视图直接带 `--panel-output <新路径.html>`，完成后用宿主预览工具打开。
   - `a-share-recap`、`finorm-compare`、`stock-screener` 专题看板：将脱敏数据写入 `<交付目录>/widget-data.json`（不读原始壳模板正文），执行：
     - `python3 scripts/render_share_widget.py build-html --template <a-share-recap|finorm-compare|stock-screener> --data <交付目录>/widget-data.json --out <交付目录>/preview/index.html`
     - `python3 scripts/render_share_widget.py verify-html --html <交付目录>/preview/index.html --out-png <交付目录>/preview-375px.png`（1 次校验无泄露、无海外 CDN 且 `overflowPx == 0` 即可，严禁多屏切图循环）。
4. **按需发布到智量通统一分享页（全宿主通用）**：
   - **远端 MCP 宿主**：直接调用 `share_publish`（更新用 `share_update`，下架用 `share_revoke`，查看列表用 `share_list`；参数以工具 schema 为准）。
   - **CLI / 连接器宿主**：调用 `<当前 CLI 入口> share publish` 发布，原地日更用 `<当前 CLI 入口> share update`，停更下架用 `<当前 CLI 入口> share revoke`，查询列表用 `<当前 CLI 入口> share list`（具体选项与参数约束以对应子命令 `--help` 为准）。
   - 拿到真实公开 HTTPS 链接（`/s/<id>`）后，将 `{ id, url, template, mode, updated_at }` 记录到 `<交付目录>/share-receipt.json` 便于后续原地更新或撤销。
5. **生成微信二维码分享海报（可选，全宿主通用）**：
   - 将真实公开分享链接写入 `<交付目录>/poster-data.json`（字段契约见 `references/component-recipes.md`），基于 `assets/share-poster-shell.html` 运行：
     - `python3 scripts/render_share_widget.py render-poster --data <交付目录>/poster-data.json --out-html <交付目录>/share-poster.html --out-png <交付目录>/share-poster.png`（自动以 `?posterOnly=1` 按 `#poster-canvas` 实测高度导出 2x 无白边 PNG 并校验二维码）。
   - 若本机无可用 Chrome/Chromium，省略 `--out-png` 仅交付 `share-poster.html` 并提示用户打开导出高清 PNG。**禁止把 `file://`、`localhost` 或内网地址编入二维码**。

## 完成判定

简体中文直接交付最终结果（不写多余工作区日记）：
- **仅本地预览**：给出本地 HTML 路径、数据时点与口径限制；
- **公网分享**：原样保留工具返回的 Markdown 链接（不改成裸地址）、分享 `id`（方便后续原地更新或撤销）、模式（静态快照 / 服务端自动刷新）与到期时间，以及生成的微信二维码海报路径（如有）。

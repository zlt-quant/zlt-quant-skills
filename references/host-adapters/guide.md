# 宿主适配

本适配说明对同一份业务指南生效，不生成按宿主分裂的业务树。CLI 核心边界见根入口；下方调用、输出与恢复细则按需读取。

## 宿主 CLI 入口

首次入口遵循根入口（不读取凭据或扫描本地配置），按实际运行环境和宿主执行工具选择语法。若通过 WorkBuddy 连接器安装，统一使用该连接器入口文档指定的启动脚本，不执行 `npx`/`npx.cmd`。否则优先使用用户明确指定的入口，其次复用本任务已核实的入口；WorkBuddy 两者都没有时才按下表选默认入口：

| 环境 | 默认入口 |
|---|---|
| Windows | 原生 PowerShell 运行 `npx.cmd --registry=https://registry.npmjs.org -y @zltquant/zlt-mcp@latest`（不切 WSL/Bash） |
| macOS | 当前 shell 运行 `npx --registry=https://registry.npmjs.org -y @zltquant/zlt-mcp@latest` |
| Linux | 当前 shell 运行 `npx --registry=https://registry.npmjs.org -y @zltquant/zlt-mcp@latest` |

只读查询经 `npx` 启动时可复用 npm 缓存，不全局安装 CLI/ClientLite 或授权下载行情；禁止联网/npm 时仅用符合限制的入口。默认入口不可用时只能改用已核实的同源原生入口，不凭 `PATH` 裸 `zlt-mcp` 猜测或修改全局配置。

## CLI 调用与文件输出

同一任务保持同一提供方与实际 CLI 版本（按 `cliProvenance` 记录，不自动升级或猜参数；`registry` 放包名前）。语法为 `call <工具裸名>`；`--tool` 仅用于定点 `list --tool <工具裸名>`。首次输出能力未知时只查一次对应帮助（将示例中的 `npx.cmd -y @zltquant/zlt-mcp` 换成本任务已选入口）：

```powershell
npx.cmd -y @zltquant/zlt-mcp call --help
npx.cmd -y @zltquant/zlt-mcp list --help
```

| 选择 | 用法 |
|---|---|
| 发现 | 已知工具名缺 schema 时 `list --tool <name> --json`；未知工具名才 `list --json`。不把裸 `--json` 传给 `call`，复用同版本 `inputSchema`/`cliUsage` |
| `--agent-output`（条件，call/list） | 当前命令支持时，WorkBuddy 用独占新绝对文件；直接 Read 原文件中的 execution、decision、result、diagnostics |
| `--evidence-dir`（条件，call/list） | 旧版无单文件模式时用独占新目录，先读 `execution.json`，再按 `result.readable.txt` header 读取 |
| `--output-json`（可选，仅 call） | 需要原始机器结果时使用；不用于 list，不与其他文件模式并用 |
| `--args-file`（可选，仅 call） | Windows WorkBuddy 的 PowerShell 属于 shell 敏感宿主，有参数时优先新的 UTF-8 JSON 文件（旧 CLI 避免 BOM）；不用编码探针 |
| `--args-json`（可选，仅 call） | 其他宿主的简单 JSON 按 cliUsage 传入；无参数时省略 |

Windows PowerShell 定点 schema 示例：

```powershell
npx.cmd -y @zltquant/zlt-mcp list --tool strategy_list --json --agent-output '<新的schema绝对文件路径>'
```

- 每次调用换新文件/目录，已知结果路径直接 Read（不先 `ls`/Glob）。单文件先读 `offset=1, limit=80` 确认 `execution` 与 `decision`，业务正文优先读 `result.structuredContent`（缺失才读 `result.content[].text.parsedJson` 一份，不拼接累计）；遇到预览截断时缩小 `limit` 分段重读原文件。
- PowerShell 传递退出码仅在 CLI 后接 `exit $LASTEXITCODE`（其他 shell 让 CLI 为末条命令），不重定向合并 stdout/stderr。文件存在或 `exit 0` 不代表业务终态，须按业务状态与 `nextAction` 决定等待、恢复或交付；`saved=false`/中断/未知时保留证据查原任务，不自动重发。
- 策略清单用 `strategy_list`，回测历史用 `backtest_results`（`view="list"`），不把回测记录当代码历史；云端/本地覆盖/缓存差异/磁盘空间统一用 `data_inspect`（按需传 `views` 组合 `cloud`/`range`/`diff`/`disk`）；列表回答只陈述真实字段与对应备注，不臆测源码一致或建议清理。

## 财务分类计数

用 `--agent-output` 调 `finorm_schema`（不传参数列分类）成功后，仅统计同一回执中的 `result.structuredContent.categories` 全部条目（缺失才读 `result.content[].text.parsedJson.categories` 一份），按 `category_code` 去重计数并保留全部子分类，不得按 `parent_code`（如 `product:financial`）过滤。禁止用 Grep 统计全文出现次数；预览截断时用宿主 JSON 解析器读原文件数组；只问总数时直接交付。

## 行情面板文件与预览

纯 Skill+CLI 或原生 MCP 均可展示行情面板，不要求安装本地 runtime。实时个股/大盘/龙头分别调 `show_stock_panel`、`show_market_panel`、`show_leader_panel`，历史盘面时点快照调 `show_market_observation`（CLI 与原生 MCP 均开放；按工具 schema 传北京时间整分钟时点及可选交易时段或起始基准，返回 `missing_observation` 时如实说明，不用实时面板或其他时点替代）。每次只调所需一项。

- 支持 `cliUsage.output.panelOutput` 时同时传新 `--agent-output` 与 `--panel-output` HTML 路径（四个面板工具均支持；个股叠加指标/标注/副图可附加 `--overlays-file <json>`）。Read 确认 `execution.exitCode=0` 且 `result.cliPanel.state=completed` 后，用宿主预览工具（ZLTQuant 桌面端直接 `html_render`，WorkBuddy 用 `present_files`）打开 `result.cliPanel.path`，不另写 HTML/图表；失败时报错不重试。
- 原生 MCP 宿主（如 ZLTQuant 桌面端）调用 4 个行情面板工具成功后，返回中直接附带本地离线快照 `panel_html_path` 与 `panel_snapshot_id`（0 服务器写入）：展示盘口或 K 线图时直接把 `panel_html_path` 交给 `html_render`（官方预置模板免先跑 `html_preview` 截图，看 K 线可传 `focus="period"`），严禁改查问数表后手搓整页 K 线 HTML。用户追问在 K 线上叠加自定义均线/布林带、支撑压力水平线、区间高亮带、买卖点/公告事件标注或 MACD/RSI/KDJ/自定义副图时，直接调 `render_market_panel`（复用 `panel_snapshot_id` + `overlays` JSON）生成增强版官方 HTML 再 `html_render`；仅在预置面板、专题看板与回测报告均无法承载的非标探索图时，再现场生成离线 HTML（优先复用本地内置 ECharts 或原生 SVG、零海外 CDN）并经 `html_preview` 校验后 `html_render`。
- 概览优先复用 `result.content[].text` 简报，不扫完整点列；只用精确键补读缺失/矛盾字段。原样保留各工具免责声明（去重不删限定）、涨跌号、单位、截至时点成交额与统计范围。独立 HTML 为本次本地快照，不承诺实时刷新；纯查行情不查本地 runtime。

## 互动网页预览与智量通统一分享

使用 `zlt-share-widget` 制作互动网页与微信二维码海报时，**全部宿主遵循同一套逻辑（不依赖特定宿主私有网页托管，不再起外部 Node `live-server`）**：

- **默认只看不分享（0 服务器写入）**：用户未明确要求公网链接/分享/海报时，行情面板用 `--panel-output` 落本地 HTML，专题看板用 `render_share_widget.py build-html` 落工作区本地 HTML 预览（ZLTQuant 桌面端用 `html_preview` + `html_render` 内嵌渲染，WorkBuddy 本地/云主机、Claude Code、Codex、Cursor、VS Code 均支持直接查看）。
- **按需发布到智量通统一分享页（全宿主通用）**：仅在用户明确要求分享、生成公网链接、发微信或制作二维码海报时，通过 `<当前 CLI 入口> share publish`（或远端 MCP `share_publish`）提交官方白名单模板与结构化数据/云端配方（默认 `mode=snapshot`，云端数据可选 `mode=live` 由智量通服务端同进程单飞自动刷新），拿到公开 HTTPS 链接 `/s/<id>` 并在工作区记录 `share-receipt.json`。原地日更调用 `share update --id <id>`（URL 与二维码不变），下架调用 `share revoke --id <id>`。
- **二维码海报（全宿主通用）**：拿到公开 HTTPS 链接后，调用 `render_share_widget.py render-poster`（基于 `references/zlt-share-widget/assets/share-poster-shell.html`）生成 `share-poster.html` 与 2x 高清 `share-poster.png`；严禁将 `file://` 或本机地址编入二维码。

## IDE 与路径

平台对象统一经已选 CLI/MCP 查询，不直连 AF 或扫私有数据库。

### 单次只读状态快照与受控研究执行

当已选 CLI 支持 `state` / `research exec`（或直连 MCP 暴露 `zlt_state` / `research_exec`）时优先使用：

- **单次状态快照（`state` / `zlt_state`）**：需同时核查鉴权、运行时绑定、健康/目录分裂（`health`）、在途任务（`jobs`）、本地覆盖、策略/因子清单或单策略深度快照（`--strategy-id` / `--strategy-path` 返回 `main.py` SHA-256、配置、规格与近期收尾记录）时，单次运行 `<selected_cli> state [--sections auth,runtime,health,jobs,data,strategies,factors] [--strategy-id ID|--strategy-path DIR] [--workspace-id ID] [--installation-id ID] [--agent-output <新文件>]`（`factors` 仅在因子工具开放时纳入），替代多次串行 `call`；旧版回退逐项查询。
- **受控只读研究执行（`research exec` / `research_exec`）**：选股、多因子统计、跨回测归因或自定义分析优先使用：
  - **行情研究模式（默认 `--mode sdk`）**：`<selected_cli> research exec --script <脚本>|--code <代码> [--markets sh,sz] [--frequency day] [--start-date YYYY-MM-DD] [--end-date YYYY-MM-DD] [--args-json <JSON>] [--cwd <目录>] [--out-dir <新目录>] [--agent-output <新文件>]`，自动初始化 `init_research`（禁用静默自动下载）并剥离凭据。
  - **云端问数研究模式（`--mode wenshu`）**：免装本地引擎，脚本命名空间注入 `zlt_wenshu_sql` 经凭据隔离环回桥执行 `wenshu_execute_sql` 只读 SQL 并同样落盘 `.runs/` 快照（表结构/代码检索仍先走 `wenshu_*`）。
  - **高速离线分析模式（`--mode offline`）**：跳过 `init_research` 与日期限制，毫秒级直接用托管 Python（pandas/pyarrow/sqlite3）分析本地回测 DB/Parquet/CSV。脚本通过独立回执文件返回 `zlt_emit(value)`（不受 stdout 缓冲限制）并读取 `ZLT_RESEARCH_CONTEXT["args"]` 与 `outDir`。旧版回退 `<zlt_python>` 手工流程。

### 本地引擎按任务复用

优先复用用户指定或宿主已确认的环境；缺身份时只做只读发现（`zlt_state` 传 `includeClients=true` 或 `runtime list` 仅列已登记项，安装记录/默认项/连接为不同证据）。单次独立 CLI 调用须显式携带任务级绑定（Windows/macOS/Linux 三端下 `state`/`report`/`research`/`runtime select`/`runtime prepare-data` 均支持 `--workspace-id`/`--installation-id`；Linux `research exec --mode sdk` 复用 CLI 登录态；`call` 沿用已选默认工作区，或按进程环境传 `ZLT_CLIENT_ROOT` / Windows `--client <id>`），不擅改持久默认或扫盘猜路径；Full 与 ClientLite 均可用时遵循自动模式 Full 优先。

定位指定源码时先用用户路径或 `activeStrategy` 并核验 `.vscode/tradesetting.json`；IDE 工具存在时依次查 `vscode_getActiveFile`、`vscode_getSelection`、`vscode_getWorkspaceFolders`，在关联目录有限查找并区分策略根与 `backtest/<运行目录>`，不全仓递归枚举。

### 已有回测与报告定位

仅打开已有报告或说明结果/限制时走此只读路径，不读 runner、不重新收尾或改源码；已有可靠报告或 `finalization.json` 路径直接读取并交付 `delivery.brief_text`/`brief_with_data_text`/`text`。交付简报时：`research.blocked` 写“研究结论暂受限”（缺证据写“研究证据尚不完整”）；`trading.passed` 仅表“交易记录检查通过”；`finalization` 称“回测结果记录”；保留日期边界、缓存／新增区别与单位，不把各任务载荷相加冒充去重总量；请求配置不等于历史生效值，当前源码不等于运行快照。

#### 已选 CLI 支持 report 时

仅有回测 ID 时优先运行（以实际帮助为准，不假设旧版支持，方括号不原样传入）：

```text
<selected_cli> report <RN-id> [--include-data] [--agent-output <new absolute file>] [--workspace-id ID] [--installation-id ID]
```

- 沿用已选输出方式与任务级绑定（已登记传 `--workspace-id`/`--installation-id`，未登记 Windows 客户端按进程环境传 `ZLT_CLIENT_ROOT`），不裸探目标。若当前 Linux x64 ClientLite 版本不支持 `backtest_results`（`view="list"`）或 `report <RN-id>`，请直接读取本次新回测或用户提供的结果文件。
- 确认 `exitCode=0` 后读取 `cliReport`：用 `path` 展示原 HTML，按根入口交付 `text` 全文（`source: existing-record`）；区分 `executionStatus`/`tradingStatus`/`researchStatus`，不扩写个人判断，业务报错不回退旧流程。

#### 已选 CLI 确实没有 report 时

仅在实际帮助确认无 `report` 命令时启用：1) 查 `strategy_list` → `backtest_results`（`view="list"`）精确匹配回测 ID 与策略 `localPath`；2) 在 `localPath/analysis` 下匹配回测子目录读取 `finalization.json` 交付原 HTML 与简报；3) 若旧记录缺简报字段，用已核实 `<zlt_python>` 执行只读简报脚本：

```powershell
& "<zlt_python>" -B "<skill_root>\references\zlt-backtest-result-analysis\scripts\finalize_backtest.py" --brief-record "<finalization_json>" --backtest-id "<backtest_id>" --include-data
exit $LASTEXITCODE
```

macOS/Linux 使用对应 shell 语法并保留退出码；未问数据省略 `--include-data`，打开成功后只加“报告已打开”并交付生成文本。

## 执行与恢复

插件沿用宿主原生 MCP/鉴权；WorkBuddy 走[宿主 CLI 入口](#宿主-cli-入口)，原生 MCP 缺失不阻塞 CLI。长任务先核对宿主超时/后台能力，不通过 `Start-Process`/嵌套 shell 包装；取消任务时从当前宿主 schema 确认后台参数（如 Windows WorkBuddy 的 `run_in_background` 与 `TaskOutput`），从 `--agent-output` 的 `recovery` 获取 `runId`/`codePath`/`attemptFence` 后停止并核终态。

通用 [工具接入](mcp-setup.md) 和 [runtime 恢复](runtime-setup.md) 仅在确需且已授权时执行；正常业务不先运行 doctor、auth status 或 setup，`nextAction` 仅作线索不代替授权。权限拒绝或未区分认证/权限时如实说明，不自动登录或换 Key；无人可完成授权即停。不读写或回显凭据，禁从数据库、内部缓存或客户端工程伪造查询，宿主拒绝即停止、不绕过。

### 原生回测诊断、ClientLite 管理与渠道

- **原生诊断、启停与卸载**：数据默认交由引擎准备（Linux ClientLite 需显式运行 `runtime prepare-data` 准备本地数据）；仅用户要求或日志指明缺口时做只读观察。连接异常先调 `zlt_state`（`sections=["runtime","health"]`，CLI 亦支持 `runtime status`/`doctor`）；停止或重启托管/ClientLite 引擎前先运行 `runtime stop [--all] --check` / `runtime restart --check`（三端支持；MCP 可用 `runtime_control` `action="restart"` 预检并重启）核对归属与阻塞，不强杀进程或外部桌面客户端。卸载 Windows/macOS/Linux 独立 ClientLite 须经 `runtime_setup`（`action="uninstall"`）/ `runtime uninstall` 两阶段预览→确认执行。
- **新增独立 ClientLite 环境**：获明确授权后按序串行执行：① 补齐 `runtime_setup` / `zlt_state` / `runtime_control` schema（macOS ARM64 与 Linux x64 默认且仅支持 `installType=clientlite`；不支持 Intel Mac）→ ② 安装并保留旧环境（CLI 优先用 `runtime install --confirm --wait` 前台等待终态，避免宿主清理后台进程）→ ③ 完成后必须经 `runtime list` / `zlt_state`（`includeClients=true`）→ `runtime select` / `runtime_control`（`action="select"`）选中并按 `reconnectRequired` 生效 → ④ 再进入业务。
- **ClientLite 同目录更新**：仅用户要求检查/更新时按已选 CLI 的 `runtime update --help` 执行只读预览（`runtime update [--root <root>]`）与确认更新（`runtime update --confirm --expect-release <releaseIdentity> [--wait]`），Windows/macOS/Linux 三端均保留数据目录与既有 workspace 身份；中断时用 `runtime update --recover --root <绝对路径> --confirm [--wait]` 恢复，不手工改回执或 pip 升级。
- **CLI 更新归属**：用户要求检查或更新本地智量通 CLI 时先区分入口：通过 WorkBuddy 连接器（`zlt-quant-connector`）使用时，CLI 版本与哈希由连接器发布包强锁定，**不得手工修改连接器脚本、版本锁文件或托管目录**，直接引导用户在 WorkBuddy 中更新连接器；独立 Skill 入口则沿用[宿主 CLI 入口](#宿主-cli-入口)的默认稳定入口获取最新正式版（若仍命中旧缓存，可按用户指定显式切到目标版本号）。
- **解释器与渠道边界**：优先使用 `state` / `zlt_state`（`includeClients=true`）或安装回执（`InstallInfo.xml` / `clientlite-npm-receipt.json`）给出的 `pythonPath`（Windows 兼容 `<root>/python/python.exe` 与 ClientLite `<root>/python/Scripts/python.exe`；macOS ARM64 为 `<root>/python/bin/python3`；Linux x64 须使用 `<root>/python/bin/zlt-sdk-python` 而非裸 `python3`；`PythonDir` 非可执行文件），严禁猜系统 Python 或向宿主共享 Python 执行 pip。保持用户指定渠道/registry，不把未发布版本写成稳定入口；无默认 workspace 时列出候选由用户选择。

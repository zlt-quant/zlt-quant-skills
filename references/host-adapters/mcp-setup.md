本指南位于 `guide.md`；`guide.md 所在的能力目录` 是路径锚点。`scripts/`、`assets/`、`references/` 均从该目录解析；涉及 SDK 的 `../../docs/` 引用按根入口的运行时文档定位规则处理。跨工作流请读取对应 `../<能力名>/guide.md`，不调用子 Skill 工具。


# 智量通工具接入与故障恢复

本技能用于用户明确要求接入、登录，或业务调用已报告相关故障时。正常策略与数据查询直接使用业务工具，不先加载接入流程。

纯云端行情面板与 FinORM 财报支持直接接入远程 Streamable HTTP MCP（`https://mcp.zltquant.com/mcp`，OAuth 2.1，含 WorkBuddy 远程 MCP 连接器，零本地安装）。本地策略、回测与因子任务在 WorkBuddy 上通过 skills + npm CLI 执行，不配置本地 stdio MCP 替代 CLI；原生 MCP 缺失或 `disabled` 不阻塞 CLI。其他宿主尊重用户明确选择；未指定时优先已有原生 MCP，否则使用可用的 CLI，只有 CLI 不可用且宿主支持 stdio MCP 时才配置本地连接器。

## 硬性规则

- **先确认宿主和用户指定的提供方。** 纯云端行情与 FinORM 任务在列表已有远程 MCP 工具（`show_*_panel` / `finorm_*`）时直接复用，不要求先验本地 CLI；WorkBuddy 本地策略/回测/因子任务或用户明确指定 CLI 时，先验证 CLI，本地原生工具的存在不改变选择。其他宿主未指定 CLI，且列表里已经有 `zlt-quant` 的工具（后缀匹配 `strategy_*` / `backtest_*` / `zlt_state` 等 V2 工具名）时，不要重装，直接进入当前查询或对应能力。
- **本地 runtime 按平台与当前 CLI 的实际能力选择。** Windows x64 保留 Assistant full/mini 与 ClientLite 路径；macOS ARM64 使用独立 ClientLite 路径；Linux x64 在所选 CLI/连接器提供对应发布时使用独立 ClientLite 路径；先确认所选 CLI 实际提供所需能力，不支持 macOS Intel。只有任务需要本地 runtime、安装或回测时才检查平台；其他环境可继续使用当前宿主已经支持的远端或非 runtime 能力，不能把整套 Skill 判为不可用。
- **不要接触用户的 API Key。** 用户要求登录时，可用当前 CLI 明确支持的设备登录流程，由 CLI 自己保存凭据；不要通过通用读写工具操作凭据文件，不让用户把 Key 粘进对话，也不把 Key 放进 CLI 参数、参数文件或连接器配置。旧版本不支持时让用户在本机自行配置。
- **不要把某个助手的配置字段当成通用 MCP 标准。** 先确认当前助手及其配置格式，再生成可粘贴的配置；没有证据时不要猜配置路径、外层结构或可选字段。
- **不要预装 npm 包，也不要动用户的全局 npm 配置。** WorkBuddy 连接器安装统一使用该连接器入口文档指定的启动脚本，不执行 `npx`/`npx.cmd`。独立 CLI 场景下，Windows WorkBuddy 在 Windows PowerShell 中调用 `npx.cmd`；macOS/Linux WorkBuddy 复用当前宿主实际提供的 shell 与本任务已选 CLI 入口，不安装 PowerShell，不要求 `npx.cmd`，不切换版本、提供方或全局配置。其他宿主按已确认的原生 MCP 或 CLI 配置执行。
- 启动失败时按错误原文报告并停下，不要换参数盲试。

## 工作流程

1. **确认前提**：按上面的宿主与用户选择规则确认提供方；任务需要本地 runtime、安装或回测时再确认平台、产品类型及所选 CLI 的实际支持，本地任务不以原生工具是否存在替代 WorkBuddy CLI 验证（纯云端行情与 FinORM 已启用远程 MCP 时直接复用）。

2. **凭据边界**：工具发现和业务调用不要求先读取凭据或让用户重新配置。结果明确要求登录或确认当前凭据失效时，按下方设备登录流程处理。`nextAction` 只是提示，权限不足或原因未明确的拒绝不作为重新登录依据。需要本机手动配置时才引导用户从 <https://api.zltquant.com/login> 获取 Key，并按当前 CLI 说明在本机自行设置或修正 `apiKey`（官方默认 Windows `%USERPROFILE%\.zlt.std.official\credentials.json`、macOS/Linux `~/.zlt.std.official/credentials.json`；过渡期旧版与只读回退兼容 `~/.zltquant/credentials.json`）。凭据由 CLI/MCP 管理，不需要额外传 Key；不读取或回显文件内容。

非认证错误不引导登录。FinORM 只读查询复用同一智量通登录，由当前 CLI/MCP 与服务端代理处理；不另配 FinORM sharedKey、FINORM_KEY 或 `.env`，不读取或复制服务端密钥。按上述凭据边界恢复，不为 FinORM 查询安装或启动本地量化 runtime。

3. **选择执行提供方**：按下面的顺序只选一条，并在后续业务任务中保持使用同一条：

   - WorkBuddy 或用户明确指定 CLI（本地量化任务）：只选择 CLI（纯云端行情与 FinORM 已启用远程 MCP 时可直接复用）；当前平台的宿主执行工具或已选 CLI 入口不可用时报告具体阻塞并停下，不进入本地 stdio 连接器步骤。
   - 其他宿主未指定 CLI，且原生 MCP 工具已经存在：复用它，进入当前查询或对应能力。
   - 当前宿主能执行 shell 且已有可用的 CLI 入口：选择 CLI；保持已选入口，不因已有绝对 Node/CLI 路径而要求另装 `npx`。
   - CLI 不可用，但宿主支持 stdio MCP：进入第 5 步生成连接器配置。
   - 两者都不可用：报告缺少的宿主能力并停下；本技能不负责安装 Node。

4. **验证并使用 CLI**：尊重用户指定的版本、渠道和 registry；未指定时复用现有 CLI，首次调用才使用默认稳定渠道。同一任务记录并保持实际包版本，旧版不自动升级或猜传新参数；当前实际版本缺少所需能力时说明具体缺口。registry 是 npx 选项，放在包名前，不修改全局配置；`cliProvenance` 证明包版本，不证明下载源。

   CLI 调用语法（按同版本 `cliUsage` 选用 `call` / `list --tool`、`--agent-output` / `--evidence-dir`、`--args-file` / `--args-json`、PowerShell `exit $LASTEXITCODE` 与 POSIX 退出码、防重试规则）及三端 `pythonPath` / `InstallInfo.xml` 规则统一遵循宿主适配（`host-adapters`），此处不重复展开。需要本地 SDK 或回测时，安装身份与 `pythonPath` 以实际 runtime 发现结果或安装回执为准；只有用户明确授权开发/测试渠道且所选版本实际提供所需能力时才选用，不把本地未发布版本写入 Skill。

5. **识别当前助手的 MCP 配置格式**：只有第 3 步已经选中 MCP 连接器时，才从当前运行环境、助手的 MCP 设置界面、配置 schema 或已有 MCP 条目确认以下信息：

   - 配置是否使用顶层 `mcpServers`；
   - `command`、`args`、`env` 的字段形态；
   - 是否支持 `disabled` 等启停字段；
   - 用户应在哪个手动配置入口粘贴。

   只读取确定与 MCP 配置有关的结构，不输出已有条目中的 Key、token 等秘密。当前环境无法查看这些信息，且用户也没有说明助手名称时，只问用户正在使用哪个助手；不要罗列猜测出来的配置路径。

6. **按 schema 生成配置**：所有宿主共享的服务核心是：

   ```json
   {
     "command": "npx",
     "args": ["-y", "@zltquant/zlt-mcp"]
   }
   ```

   这是字段模板，不是要求所有助手原样接受的完整配置。按第 5 步确认的 schema 添加服务名、顶层包装或宿主明确支持的其他字段；未确认支持的字段一律省略。不要先执行 `npm install`，也不要把命令改成指向本地 bundle 的绝对路径。

   用户指定版本或渠道时把所选包规格写进配置；未指定时使用默认稳定渠道。认证由 CLI/MCP 的本机凭据机制管理，不在连接器配置中重复保存 Key。

7. **告诉用户粘到哪里**：只说明第 5 步已经确认的当前助手入口和生效动作。只有明确选择本地 stdio MCP 连接器时才走这一步；WorkBuddy 本地任务不进入本步骤（纯云端远程 MCP 通过平台连接器设置或 `zlt-market-data` 指南接入）。其他助手按实际界面和提示操作，不照搬别的宿主入口或重启步骤。

8. **业务与诊断交接**：连接器路径按当前助手要求生效后，确认所需工具已出现；一个工具都没出现时核对第 5 至 7 步。已有本次目标工具就直接调用，鉴权与 runtime 由业务工具内部检查。用户明确请求安装/诊断，或业务调用返回相关错误时，才使用只读 `zlt_state`（`sections=["runtime","health"]`）辅助定位；不要用其状态独立放行业务。runtime 错误由 `runtime-setup.md` 接管恢复；只读查询不授权安装。

   MCP 服务进程可能长驻；升级后工具列表未刷新时，按当前助手的生效说明重启服务或助手，再判断工具对不对。

9. **报告**：接入任务说明所选提供方和实际发现的工具面；只将成功归属于实际执行的业务或诊断。只有走 MCP 时才报告连接器配置与生效状态；没验证到的事不许写成完成。

## 用户请求的设备登录

仅在用户要求登录或同意修复认证时使用，数据查询和只读诊断不自动发起登录。无人可完成授权时说明前提并停止，不启动设备登录。WorkBuddy 选择 CLI 且所选版本实际支持时，每一步都复用完整的 `<selected_cli> auth ...`：若走 npm，沿用本任务已确认的启动器、registry 选项和精确包版本；若走已选本地入口则沿用其原命令。macOS 沿用当前 shell，不要求 PowerShell 或 `npx.cmd`。每步使用新的任务独占 evidence 目录；具体选项以该入口的 auth 子命令帮助为准，缺能力时报告缺口：

1. 对纯登录请求执行一次 `auth status --evidence-dir <新目录>`，直接读本次的 `execution.json` 和脱敏的 `result.readable.txt`。状态查询不产生设备会话，不调用 `auth wait`。`configured=true` 时说明已配置并结束登录任务，这不证明业务访问成功；已获准的业务可继续，不额外调用无关策略查询验证。`configured=false` 是成功的状态查询；用户已要求登录且能完成授权时才进入第 2 步。
2. 已有用户同意，且尚未配置或业务明确提示缺凭据、需要重新登录（如 401；打开桌面客户端不会刷新 CLI 本地凭据）时，执行 `auth login --widget --evidence-dir <新目录>`（默认发起微信扫码登录；若无法扫码，可传 `--device` 切回浏览器设备码登录）。若业务已明确返回认证失败（如 401）但 `auth login` 报 `already configured`：WorkBuddy 连接器安装引导用户通过连接器卡片重新登录；独立 CLI 可先运行一次 `auth logout --json`（仅清理 CLI 自建凭据）后再重跑 `auth login --widget`；若返回 `removed=false`，按返回的归属提示（`credentialOwner` / `recommendedAction`）引导用户通过对应宿主或连接器重登，或由用户自行更新本地凭据文件。已有明确的业务错误时不再用 `configured=true` 掩盖真实认证失败。命令结束后先 Read `execution.json` 和公开的 `result.readable.txt`，不要读取 CLI 保存的私有会话文件。
3. WorkBuddy 有 `show_widget` 时，按宿主实际 schema 传入公开结果提供的 widget 参数；没有卡片工具或渲染失败时，展示同一公开描述中的扫码/登录链接（走 `--device` 时一并展示设备码）。CLI 返回 widget JSON 不等于卡片已渲染。
4. 用户在微信扫码确认授权（走 `--device` 时在浏览器核对设备码并授权）；Agent 不代点批准。展示后等待用户明确确认完成，再用公开结果中的 opaque session 执行一次 `auth wait --session <opaque-session> --evidence-dir <新目录>`。保持同一 session，不重新发起 login，不运行 detached 守护进程。
5. Read 脱敏回执，确认授权成功后回到原先获准的任务；原只读查询仅重试一次，可能已生效的任务先查原状态。拒绝、过期、网络失败、未知或保存失败时保留状态并停止自动重试；不打印原始服务端响应。退出登录只按当前 CLI 的所有权检查流程执行，不通过删除文件或撤销共享 Key 代替。

默认 credential 存储与优先级由 CLI 管理；不得要求用户把 API key 发到对话、参数文件、脚本或连接器配置。全隔离环境变量 `ZLT_ISOLATED_ROOT`（过渡别名 `ZLTQUANT_HOME`）只用于验收，不是生产登录步骤。其他宿主保留其已有原生 MCP 或 CLI 登录流程，不强制套用 WorkBuddy 卡片适配。

## 失败处理

- `npx.cmd`（WorkBuddy Windows）或当前宿主已选的 CLI 入口不存在、启动报错：如实转述错误原文。WorkBuddy 本地任务或用户明确指定 CLI 时报告 CLI 阻塞并停下，不回退到本地 stdio 连接器（纯云端行情/财报可提示改用远程 MCP 入口 `zlt-market-data`）；其他宿主未指定 CLI 且支持 stdio MCP 时可以转连接器路径。本技能不负责装 Node。
- CLI `list --json` 失败：按退出码、stderr 和错误原文报告；不要在同一次任务里静默改走另一条提供方或盲目换参数。
- MCP 工具列表始终没有 `zlt-quant`：核对当前助手的 schema、配置入口和启用状态；逐项和用户核对，不要预装包。
- 明确的认证拒绝：引导用户在本机核对或修正凭据，不读取、打印或要求用户发送 Key。仅“已配置待验证”不等于坏 Key。
- 网络、超时、权限或服务错误：保留退出码、stderr 与业务错误，说明本次查询或鉴权尚未验证；没有认证拒绝证据时不要求更换 Key，也不把失败当成没有数据。

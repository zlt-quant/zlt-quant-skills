本指南位于 `guide.md`；`guide.md 所在的能力目录` 是路径锚点。`scripts/`、`assets/`、`references/` 均从该目录解析；涉及 SDK 的 `../../docs/` 引用按根入口的运行时文档定位规则处理。跨工作流请读取对应 `../<能力名>/guide.md`，不调用子 Skill 工具。


# ZLT API 参考

API 正文随安装的 zltquant wheel 一起分发，按下文解析 `../../docs/` 引用，保持文档与 SDK 版本一致。

实际盘点数据覆盖、云端目录或缓存缺口需要工具返回，不能从 API 文档推断。按当前提供方的 schema 使用 `data_inspect`（按需传 `views` 组合查询本地范围 `range`、云端目录 `cloud`、缓存差异 `diff` 与磁盘空间 `disk`）；此类查询不需要先读 SDK 目录，也不授权下载或回测。

按根入口选择的提供方及实际工具 schema 执行业务；鉴权与 runtime 由业务调用检查，按真实错误和 nextAction 恢复。不用数据库、内部缓存或 SDK 旁路伪造平台查询。

## 定位当前 SDK 文档

已在本技能处理专项文档时，按下述顺序定位当前 wheel 文档，不先枚举环境变量、用户目录或安装盘，也不要求加载兄弟技能。

1. 优先复用当前任务已经确认的 runtime 安装根或有效 docs 联接（`../../docs/` 以技能根目录为锚点；独立安装或 `references/<skill-name>/` 嵌套技能不可机械拼接）。
2. 仍缺安装根时，只读取 `ZLT_CLIENT_ROOT`；仍缺失时才按当前宿主做一次只读诊断：

优先使用支持 `state` 的已选 CLI 运行 `state --sections runtime` 获取 `installRoot`/`docsPath`；旧版或未设置时，仅在当前提供方实际有只读 runtime doctor 时按其 schema 获取安装根；这是文档定位所需诊断，不是业务前置放行。不直接调用 reg.exe；缺少能力时报告文档定位缺口。

3. 优先直接使用 `state`/runtime 回执给出的 `docsPath`；缺该字段时，Windows 在安装根后拼接 `python/Lib/site-packages/zltquant/ZLTQuantSkills/docs`，macOS/Linux 在 `<root>/python/lib/python*/site-packages/zltquant/ZLTQuantSkills/docs` 下定位，再接 `../../docs/` 后的相对路径验证并读取（纯查文档不要求远程鉴权）。
4. 目标缺失或文档树不可用时仅在该 wheel 文档目录内查找或如实报告缺口，不猜盘符、不扫描其他 Python、不联网替代，也不将临时路径写入工作区记忆；参数与日期约束逐字段保留，宿主安全拒绝即停止。

## 渐进式加载

1. 用户询问 zltlib、DataEngine、ZVector、Panel、Section 或 Formula 时，先查 `../../docs/api/zltlib/README.md` 浏览完整 `../../docs/api/zltlib/` 目录，再按需选定一个目标文件（如 `data-engine.md`、`zvector.md`、`panel-section.md`、`formula.md`）并定位目标符号。
2. 其余 ZLT API 先读 `../../docs/api/zltquant/api/functions/_index.md`（或检索 `../../docs/api/zltquant/api/api-catalog.md` / `../../docs/api/zltquant/api/api-index.json`），按场景选定**一个**目标文件并按函数名定位正文；`_index.md` 未列出时直接列 `../../docs/api/zltquant/api/functions/` 目录。
3. 交易规则、数据查询总览与策略示例按需读 `../../docs/api/zltquant/api/trading-rules.md`、`../../docs/api/zltquant/api/data-query-overview.md`、`../../docs/api/zltquant/api/strategy-examples.md`；内置指标与公式读 `../../docs/api/zltquant/indicators/moving-average.md`、`../../docs/api/zltquant/indicators/zlt-formula.md`、`../../docs/api/zltquant/indicators/zlt-formula-examples.md`；运行时服务与回测迁移读 `../../docs/api/zltquant/runtime-service.md`、`../../docs/api/zltquant/backtest-and-migration.md`。
4. 同级扩展模块按需直达：FinORM 表查询读 `../../docs/api/finorm/index.md` 与 `../../docs/api/finorm/query.md`；libmr 读 `../../docs/api/libmr/README.md`；MCP 文档读 `../../docs/api/zltmcp/zlt-mcp.md`。
5. 财务、数据库、大字段表和表结构只在用户明确询问对应函数、字段、表列或 schema 时读取（`../../docs/api/zltquant/api/financial-data/_index.md`、`../../docs/api/zltquant/api/database/_index.md`）。
6. 创建、计算、检测因子或实现复杂窗口 / 截面因子时，切换到 `../zlt-factor-research/guide.md`。

## 索引与符号定位

`../../docs/api/zltquant/api/api-catalog.md` 与 `../../docs/api/zltquant/api/api-index.json` 随当前 wheel 文档一起分发，可用于快速定位目标文档路径；读取正文与撰写回答时优先按函数名在目标文件内搜索确认最新内容，避免在回答中跨版本硬编码行号。

## 不要在 skill 里维护 API 副本

本 skill 不保存 API 正文、符号索引或搜索脚本。任何这类副本都会与 wheel 里的文档分属两个版本，且不一致时没有任何提示。

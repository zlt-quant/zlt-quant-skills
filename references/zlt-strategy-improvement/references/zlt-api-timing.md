# ZLT API 时序语义复核要点

本文件提供与 SDK 版本解耦的时序审计方法，**不抄录具体版本号的接口截断细则**；下判断前必须按当前运行时 `docsPath` 直接查阅已安装 `zltquant` wheel 文档（下列 `../../docs/` 路径均以技能根目录为锚点；独立/嵌套安装时请先解析 `docsPath` 再拼接 `api/zltquant/...`）。

## 必查 Wheel 文档路由

| 复核对象 | Wheel 文档路径 |
|---|---|
| 全量符号与文档位置索引 | `../../docs/api/zltquant/api/api-index.json`、`../../docs/api/zltquant/api/functions/_index.md` |
| 行情历史窗口与当日可见上限 | `../../docs/api/zltquant/api/functions/market-data.md` |
| 回测撮合与可见性总则 | `../../docs/api/zltquant/backtest-and-migration.md` |
| 运行时对象 / 切片字段可见性 | `../../docs/api/zltquant/api/functions/runtime-objects.md` |
| 回测选项与历史配置开关 | `../../docs/api/zltquant/api/functions/setup-functions.md` |
| 财务 / 估值 / 衍生指标 PIT 口径 | `../../docs/api/zltquant/api/financial-data/_index.md` |

## 1. 当前切片对象（`data[security]` 与实时快照）

在日频回测中，如果回调在开盘附近触发，当前 bar 字段不能想当然当作“今日已知收盘价”：

- 检查是否把当日 `high` / `low` / `close` 或当日涨跌幅用于盘前/盘中下单。
- 只使用上一根已完成 bar 风险较低；开盘前消费当天完整日线属高风险。
- 结合 `runtime-objects.md` 核对当前频率下各字段的初始化与更新时点。

## 2. 历史窗口与行情查询接口

不能把函数名、`context.current_dt` 或历史窗口末值 `iloc[-1]` 本身当成前视证据；**必须先读 `market-data.md` 与 `backtest-and-migration.md`**，逐项核实：

1. **默认可见上限**：该接口在日线简单回测、增量回测运行当天、分钟、Tick、研究、仿真、实盘下各自截断到哪一时点（例如是否先排除不可见数据再取最近 N 根，收盘后是否纳入当日）。
2. **放宽开关**：策略是否显式传入了放宽当日可见上限的可选参数（例如在盘前/盘中请求当日尚未结束的完整日线）；若文档确认该参数会暴露当日未收盘数据，直接判为高风险。
3. **固定未来截止日**：是否用写死的回测结束日一次性拉取全样本再切片。
4. **验证降重**：当 wheel 文档明确确认某日线历史窗口接口严格截断在 `context.previous_date` 及以前、且无放宽开关时，该调用及其窗口末值可直接通过信息截止检查，无需仅为验证该平台契约重复跑延迟扰动回测（仍须检查是否混入其他未来来源或全样本统计）。
5. **跨频边界**：不要把日线简单回测的默认截断保护错误推广到分钟、Tick、研究、仿真或实盘环境。

## 3. 财务 / PIT / 估值衍生数据

先读 `financial-data/_index.md` 及策略实际调用接口的子文档，确认其是否原生采用点时间（PIT / 公告日可见）口径，并顺带核对请求字段名是否与文档一致：

- **确定性安全情形**：调用文档确认的原生 PIT 接口，且显式传入 `context.previous_date`（或等价上一交易日）作为查询日期时，可确定性表述为：
  > 财务 / 估值 / 衍生指标使用 ZLT 点时间接口，并按上一交易日查询，符合 PIT 可见日口径，未发现财务数据提前使用迹象。
- **保留风险提示情形**：
  - 使用非 PIT 接口或外部财务数据源；
  - 省略查询日期（`date=None`），在盘中默认按当日查询（存在同日盘中/盘后晚些披露的公告前视风险，通常判为中风险）；
  - 直接以 `context.current_dt` 在盘中查询日维度披露接口；
  - 自行用报告期字段（如 `report_period` / `rpt_period`）直接对齐交易日，把年报/季报当作报告期结束日立即可用（通常判为高风险）；
  - 外部因子文件无法确认生成时是否按公告日/可见日截断。

## 4. 历史兼容配置开关

对照 `setup-functions.md` 与 `backtest-and-migration.md` 核实配置字段是否真实被当前引擎消费。未被引擎消费的历史兼容声明字段（如 `avoid_future`）无论真假或缺失，既不能证明防前视能力，也不单独构成前视漏洞；结论始终以当前 SDK 文档可见性契约与策略实际数据流为准。

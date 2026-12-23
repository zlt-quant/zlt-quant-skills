# 财报条件选股

只在选股条件涉及营收、净利润、净利率、报告期、公告日等财报字段时读本文件。纯技术面筛选不需要。

本文件里的 `financial-data/…` 和 `database/` 都相对 API 文档根 `../../docs/api/zltquant/api/`（按根入口的运行时 wheel 文档定位规则解析），该根的解析方式见 guide.md 的「API 文档与接口边界」与「常用 SDK 文档定位」。

## 两条财务选股路径

1. **远端 FinORM 路径（三端通用，优先用于无本地财务库或纯财务筛选）**：通过 `finorm_schema`（查分类/检索表/获取表字段与查询 DSL 规范）→ `finorm_query`（校验并执行只读查询）直接筛选财报候选（无需 ClientLite 或本地财务库）。需要叠加量价技术面时，采用**两段式联动**：先用远端 FinORM 得到符合财报条件的候选股票池，再将候选列表经 `--args-json` 传入 `research exec` 做本地行情筛选。
2. **本地 SDK 路径（仅已核实本地财务数据覆盖时）**：在本地研究脚本中按下方规则调用 `get_fundamentals_pit` / `get_fundamentals`。

## 接口边界（本地 SDK）

涉及财报条件时，优先使用远端 FinORM 或公开高层 `financial-data/` 接口（先读 `../../docs/api/zltquant/api/financial-data/_index.md` 定位对应基础财务、点时间 PIT、衍生指标或分红文档）。本地 `dcsdb` 覆盖与分片并不在所有安装中保证齐全，因此选股脚本仍不直接生成 `database/` 里的底层 session 查询（仅在核对原始报表字段名时查阅 `database/` 数据字典）。

## 字段名相近不代表格式相同

`report_period` / `report_date` / `rpt_period` 都表示报告期相关信息，但可能分别是 `YYYYqN`、日期、`YYYYMM`，只能按当前实际调用接口的文档处理，不得从相似接口或底层表迁移格式。

## 取数纪律

- 写财报筛选前，先读 `financial-data/01-get_fundamentals.md`、`financial-data/02-get_fundamentals_pit.md`（或对应 `financial-data/` 衍生指标文档）确认 `get_fundamentals_pit` / `get_fundamentals` 的签名、返回字段和 `report_type` 口径；避免生成 `co_session.query(...)` / `pr_session.query(...)` / `run_query(...)` 底层 session 代码（跨端优先远端 FinORM 或高层财务接口）。
- 如果 `get_fundamentals_pit` / `get_fundamentals` 不可导入、返回空或字段缺失，必须阻塞并说明“财务接口不可用 / 数据未覆盖 / 版本不支持”，不得自动退到底层 session、因子库或硬编码替代。
- 财务字段口径必须按当前实际调用的 API 文档处理：先确认证券代码、公告日/发布日期、报告期/报告日期、营业收入、净利润等字段名、格式、单位和时点含义；不要把相似接口或底层表的字段格式迁移到当前接口。
- 公告日/发布日期用于避免未来函数，报告期/报告日期用于限定季度/年度；具体字段名和格式必须按当前接口文档转换，例如可能是日期字符串、日期对象、`YYYYMMDD` 整数或季度字符串。
- 已知坑：`get_fundamentals_pit` 文档写 `report_date` 为 `datetime.date`，示例形如 `2020-09-30`，但本地 ZLTClient 实际可能返回 `YYYYMM` 字符串/整数，例如一季报为 `202603`。财报筛选不得只按 `YYYY-MM-DD` 过滤；必须先在日志记录 `report_date` 样例，并兼容 `YYYYMM`、`YYYY-MM-DD`、`YYYYqN` 等常见格式。若 `report_date` 样例与文档不一致，优先按真实返回值处理，并在最终报告说明口径。
- 若财务接口返回字段与文档不一致，必须在研究脚本输出/日志中记录返回列名和前 1 行样例，并阻塞诊断；不得用相似字段的猜测格式继续过滤。
- 示例筛选：营业收入 `> 2000000000` 且 `净利润 / 营业收入 > 0.30`。净利率没有用户特殊说明时按净利润除营业收入计算。

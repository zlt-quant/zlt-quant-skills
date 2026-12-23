# 本地研究细节、手工回退与兼容口径

本参考保存 `zlt-stock-screener` 的结构化研究脚本契约（`# @zlt-research` 元信息头与 `zlt_emit` 输出规范）、低频兼容细则及旧版 CLI 手工执行回退模板；当当前已选 CLI 支持 `research exec` 时优先按主指南执行，按需查阅对应小节。

## 研究脚本元信息头（`# @zlt-research`）与 `zlt_emit` 输出契约

将需要复用或沉淀的选股脚本按目标目录保存：若已设置 `ZLT_RESEARCH_DIR`，或当前工作目录本身就是专用的 `models/`（或 `research/`）目录，直接保存为 `<target_dir>/<slug>.py`（避免在 `models/` 或 `research/` 下再嵌套 `research/` 子目录）；否则保存到工作区 `research/<slug>.py`。在文件前 40 行内写入 `# @zlt-research` 元信息头、执行结束时按约定调用 `zlt_emit({...})`；保存或克隆后在最终回复里写明实际路径（如 `models/<slug>.py`、`research/<slug>.py` 或完整路径），便于宿主工作台渲染产物卡片并直达模型。ZLTQuant 工作台「模型（数据模型 / 股票池）」面板以及 CLI `zlt-mcp research list` / `research history` / `research pool` 会直接读取这些元信息与运行快照（具体命令选项以工具自身帮助为准）。

### 1. `# @zlt-research` 元信息头（前 40 行）

每行以 `# @zlt-research <key>: <value>`（兼容 `=` 分隔）声明，支持以下字段：

| 字段 | 必填 | 说明与取值 |
|---|---|---|
| `name` | 是 | 模型／选股脚本展示名称 |
| `description` | 是 | 一句话说明选股逻辑与适用场景 |
| `category` | 否 | 分类标签（如 `均线趋势`、`估值成长`、`资金动量`） |
| `mode` | 是 | `sdk`（调用本地 ZLT SDK 与行情数据）、`wenshu`（免装本地引擎，脚本内注入 `zlt_wenshu_sql` 经凭据隔离环回桥执行 `wenshu_execute_sql` 只读 SQL；表结构检索仍先走 `wenshu_*`）或 `offline`（仅离线读取本地 CSV/DB） |
| `markets` | 推荐 | 逗号分隔目标市场代码，如 `sh,sz` |
| `frequency` | 推荐 | 行情频率：`day`、`min` 或 `tick` |
| `args` | 否 | 参数声明（支持下方规范 JSON 数组与简写两种格式） |

- **规范 `args` 格式（推荐）**：单行 JSON 数组，每项描述一个可调参数：
  - 支持字段：`key`、`label`、`type`、`default`，可选 `min`、`max`、`step`、`unit`，以及 `enum` 专属的 `options`。
  - `type` 取值：`int`、`number`、`string`、`boolean`、`enum`、`date`。
  - 示例：`[{"key":"maFast","label":"短期均线","type":"int","default":5,"min":2,"max":60,"step":1,"unit":"日"}]`
- **简写格式（适合快速手写脚本）**：`key:type=default[min..max]|label`（需要 `step`、`unit` 或 `enum` 的 `options` 时改用单行 JSON 数组）。

### 2. 推荐的 `zlt_emit({...})` 快照字段

当 `<target_dir>/<slug>.py`（如 `models/<slug>.py` 或 `research/<slug>.py`）经 `research exec` 执行并调用 `zlt_emit({...})` 时，CLI 会自动写入 `.runs/<slug>/<runId>.json` 快照（保存漏斗、命中股票池及相对上次运行的新增／剔除差集），供 `research list` / `research history` / `research pool` 和工作台模型面板展示：

| 字段 | 类型与约束 |
|---|---|
| `asOfDate` | 字符串 `YYYY-MM-DD`，本次筛选对应的真实目标交易日 |
| `universeLabel` | 字符串，初始股票池口径描述（如 `"全A（沪深主板/创业/科创）"`） |
| `conditions` | `string[]`，本次生效的筛选条件列表 |
| `funnel` | `[{"label":"...","count":N}]`，按过滤顺序排列，计数须单调非增（前一步 `>=` 后一步） |
| `columns` | `[{"key":"...","label":"...","format":"num2|int|pct2|cny_compact|text","toneRule":"sign|none"}]`，股票池表格列定义 |
| `rows` | `[{"code":"...","name":"...","sector":"...",...}]`，命中股票明细，扩展字段键名与 `columns[].key` 对应 |
| `summary` | `{"matchedCount":N,...}`，汇总统计对象（至少包含 `matchedCount`） |

### 3. `<slug>.py` 最小完整示例

```python
# @zlt-research name: 短期均线金叉选股
# @zlt-research description: 筛选目标日收盘价短期均线上穿中期均线的沪深股票
# @zlt-research category: 均线趋势
# @zlt-research mode: sdk
# @zlt-research markets: sh,sz
# @zlt-research frequency: day
# @zlt-research args: [{"key":"maFast","label":"短期均线","type":"int","default":5,"min":2,"max":60,"step":1,"unit":"日"},{"key":"maSlow","label":"中期均线","type":"int","default":20,"min":5,"max":250,"step":1,"unit":"日"},{"key":"fq","label":"复权口径","type":"enum","default":"pre","options":["pre","post","none"]}]

from pathlib import Path

ctx = ZLT_RESEARCH_CONTEXT  # research exec 注入的上下文
params = ctx.get("args") or {}
ma_fast = int(params.get("maFast", 5))
ma_slow = int(params.get("maSlow", 20))
as_of_date = ctx.get("endDate") or ""

# ... 按已读 SDK 文档执行只读筛选，并把结果 CSV 写入 Path(ctx["outDir"]) / "screen_result.csv" ...

zlt_emit({
    "asOfDate": as_of_date,
    "universeLabel": "全A（沪深主板/创业/科创）",
    "conditions": [
        f"MA{ma_fast} 上穿 MA{ma_slow}",
        "目标日有成交且窗口内有效 K 线充足",
    ],
    "funnel": [
        {"label": "初始全A股票池", "count": 5120},
        {"label": "目标日有成交且窗口充足", "count": 4980},
        {"label": f"MA{ma_fast} 上穿 MA{ma_slow}", "count": 42},
    ],
    "columns": [
        {"key": "close", "label": "收盘价", "format": "num2", "toneRule": "none"},
        {"key": "pctChg", "label": "涨跌幅", "format": "pct2", "toneRule": "sign"},
        {"key": "amount", "label": "成交额", "format": "cny_compact", "toneRule": "none"},
    ],
    "rows": [
        {"code": "sh600004", "name": "白云机场", "sector": "交通运输", "close": 10.28, "pctChg": 2.39, "amount": 185000000.0},
    ],
    "summary": {
        "matchedCount": 42,
        "maFast": ma_fast,
        "maSlow": ma_slow,
    },
})
```

## 证券类型与涨跌停兼容口径

- `get_all_securities(...).type` 在不同本地 ZLTClient 环境中不一定返回文档里的整数 `13/14/18/19`，也可能返回字符串枚举，例如 `shzb`、`szzb`、`kcb`、`cyb`。
- 代码里不要直接 `int(securities.loc[code, "type"])`，否则可能因 `invalid literal for int() with base 10: 'shzb'` 失败。应保留原值并同时兼容整数、数字字符串和本地字符串枚举。
- 判断科创板 / 创业板涨跌幅或板块口径时，优先兼容 `type in [18, 19, "18", "19", "kcb", "cyb"]`；同时用代码前缀兜底：`sh688`、`sz300`、`sz301` 等创业板/科创板前缀按 20% 处理。
- 涨跌停判定优先读取目标日权威涨跌停价（见 `../../docs/api/zltquant/api/functions/rule-data.md`），与同一日期、同一复权口径的价格比较；无涨跌幅限制、停牌、缺失和非有限值需区分。证券简称可能是最新名称，不能用名称含 ST 推定历史日的涨跌幅限制。接口缺失时先明确能力缺口，不直接用固定 5%／10%／20% 凑出名单。
- 「收盘价站上 MA20」这类**横截面条件必须要求目标日当天有成交**。`fill_suspend=False` 时停牌日是 NaN，`dropna()` 之后取到的最后一根可能是停牌前若干天的收盘——逐票判断时先核对「最后一根 K 线的日期 == 目标日」，不等就剔除，并在报告里写明剔了多少只。「默认不排除停牌」只适用于成分／属性类过滤，不适用于依赖目标日价格的条件。

## 固定收盘涨停脚本与旧版手工执行回退

- 本地筛选明确历史日的沪深主板／创业板／科创板收盘涨停名单时，通过运行前检查后，可复用本技能的 `scripts/screen_limit_up.py`（优先通过 `research exec --script` 在 Windows/macOS/Linux 三端执行，传入 `--end-date <目标日>` 与 `--out-dir <新目录>`；亦可直接用已选 `<zlt_python>` 运行 `--help` 核对参数，传 `--date`、`--output-dir` 及可选 `--install-root`）。它默认包含 ST，关闭自动下载，保存原始价格、涨停价、股票池和 receipt，并将当日无涨跌幅限制的新股单独计入 `noPriceLimit`。特殊股票池或附加筛选不适用时改用 `research exec` 或按已读文档写研究脚本；不替代盘中请求。
- 三端 `<zlt_python>` 路径以 `state` / `zlt_state`（`includeClients=true`）或安装回执为准（Windows 兼容 `<root>/python/python.exe` 与 ClientLite `<root>/python/Scripts/python.exe`，并带 `-X utf8` 或 `PYTHONUTF8=1`；macOS ARM64 为 `<root>/python/bin/python3`；Linux x64 须使用 `<root>/python/bin/zlt-sdk-python`）。
- 旧版 CLI 未提供 `research exec` 时，回退手工 ZLT Python 流程：
  1. 从 `zltquant.zlt_research` 导入 `init_research`（不在 `zltquant` 顶层），按已安装版本的契约初始化并显式关闭行情、因子与扩展数据的自动下载，保留返回的研究上下文；未初始化就调用可能卡住或崩溃（`0xC0000005`）。
  2. 在 `if __name__ == "__main__":` 下直接调用筛选入口，不依赖事件调度或 `run_main()`。
  3. 先用同一个 ZLT Python 做无缓存 AST 语法检查（`-B -c "import ast, pathlib; ast.parse(pathlib.Path(r'<研究脚本>').read_text(encoding='utf-8-sig'), filename=r'<研究脚本>')"`，避免在只读或沙箱目录写 `__pycache__`），再一次执行筛选，保存完整 stdout/stderr 与退出码。
  4. 收尾打印两行可定位日志：`RESULT_PATH=<CSV 绝对路径>` 和 `RESULT_ROWS=<命中数>`。读取优先级为日志 `RESULT_PATH=` → 显式指定的输出路径。

## MA3 上穿 MA5 示例口径

- 目标日 MA3：最近 3 根目标日及之前日线收盘均值；目标日 MA5：最近 5 根日线收盘均值。
- 前一交易日 MA3/MA5：目标日前一根 K 线对应的 MA；上穿条件：`ma3_prev <= ma5_prev and ma3_now > ma5_now`。
- 至少取 6 根收盘价，才能计算当前和前一日的 MA5；`get_price([security], count=6, end_date=f"{目标日} 23:59:59", frequency='daily', df=True)` 返回的最后一根必须核验为目标日（`zltquant 0.1.11` 中单标字符串 `security` 搭配纯 `date`/`'YYYY-MM-DD'` 会漏掉 `end_date` 当天，传列表或补 `' 15:00:00'`/`' 23:59:59'` 可兼容）。

## 口径变更差集核对与报告示例

- **换了口径或实现（自算 → 读因子、改复权、改过滤）后重跑，必须与上一版名单做差集并逐个解释差异。** 差集单向（只增不减或只减不增）几乎总是准入条件变了，不是数值噪声。
- 报告示例：

```text
已完成全 A 选股：2026-07-14 MA3 上穿 MA5 共命中 803 只。
- CSV：...
- 执行：研究模式（research exec / ZLT Python），脚本 ...，退出码 0；已核对沪深日线覆盖目标日及指标所需历史窗口
- 口径：全 A=沪深主板/科创/创业，前复权收盘价（自算，未用因子）
- 注意：未额外排除 ST；目标日无记录剔除 12 只（未核实停牌原因）；窗口不足剔除 3 只
- 样例：sh600004 白云机场、...
```

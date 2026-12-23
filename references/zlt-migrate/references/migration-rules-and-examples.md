# ZLT 迁移规则、官方 API 边界与标准改写示例

进入 `migrate` 模式准备改写策略代码时按需读取本文件。

---

## 一、官方 API 边界

### 迁移常用的公开函数（以目标版本为准）

- **调度与回调**：`initialize`、`handle_data`、`handle_tick`、`before_trading_start`、`after_trading_end`、`run_interval`、`run_daily`、`run_weekly`、`run_monthly`、`on_strategy_end`、`on_order`、`run_main`
- **设置函数**：`set_benchmark`、`set_option`、`set_order_cost`、`OrderCost`、`set_slippage`、`set_universe`、`FixedSlippage`、`FixedPercent`、`MarketOrderStyle`、`LimitOrderStyle`
- **行情与基础数据**：`get_price`、`history`、`get_current_data`、`get_current_tick`、`get_ticks`、`get_call_auction`、`get_price_limit`、`get_all_securities`、`get_security_info`、`get_index_stocks`、`get_dominant_future`、`get_future_contracts`、`get_cbond_conversion`、`get_cbond_analysis`、`get_factor`
- **财务与状态**：`get_fundamentals`、`get_fundamentals_pit`、`get_valuation_indicators`、`get_efficiency_indicators`、`get_cash_flow_indicators`、`get_asset_indicators`、`get_growth_indicators`、`get_*_indicators_seq`、`get_dividend`、`is_status`
- **交易**：`order`、`order_target`、`order_value`、`order_target_value`、`get_open_orders`、`get_orders`、`get_trades`、`cancel_order`

### 没有目标版本公开契约时不默认交付的接口

- `order_target_percent`：百分比仓位改写为 `order_target_value(security, context.portfolio.total_value * target_pct)`。
- `get_latest_price`：日频下不得用 `get_current_data()[security].last_price` / `.day_open`（两者为 NaN）；需要可见价格时用 `history()` 取 `context.previous_date` 或更早收盘序列；分钟/Tick 按目标文档核对字段可得性。
- `subscribe(..., count=...)`：tick 订阅按目标 SDK 公开签名核对，仅支持 `subscribe(security, frequency='tick')` 时不传 `count`。

### 禁止直接保留到底层内部名字

- `get_zbar`、`trade_order`、`init_trade_setting` 及任意未出现在官方 API 文档中的内部函数名——仅可用于排查，不得写入最终交付代码。

### 备用的网页版 API 页面

目标 wheel 文档缺失时可按需参考（并标记待在目标版本核实）：

- `https://docs.zltquant.com/api/zltquant/api/functions/getting-started.html`
- `https://docs.zltquant.com/api/zltquant/api/functions/runtime-objects.html`
- `https://docs.zltquant.com/api/zltquant/api/functions/setup-functions.html`
- `https://docs.zltquant.com/api/zltquant/api/functions/scheduling-functions.html`
- `https://docs.zltquant.com/api/zltquant/api/functions/tick-scheduling.html`
- `https://docs.zltquant.com/api/zltquant/api/functions/trading-functions.html`
- `https://docs.zltquant.com/api/zltquant/api/functions/event-notifications.html`
- `https://docs.zltquant.com/api/zltquant/api/functions/market-data.html`
- `https://docs.zltquant.com/api/zltquant/api/functions/basic-data.html`
- `https://docs.zltquant.com/api/zltquant/api/functions/rule-data.html`
- `https://docs.zltquant.com/api/zltquant/api/financial-data/_index.html`
- `https://docs.zltquant.com/api/zltquant/api/functions/status-data.html`
- `https://docs.zltquant.com/api/zltquant/api/functions/index-data.html`

---

## 二、核心迁移规则（11 条）

### 1. 先保留时序，再改写函数签名

- 日频策略优先 `run_daily(..., time='09:xx')` 或 `handle_data`；避免照搬原平台收盘集合竞价时点（`14:57–15:00`）下市价单（ZLT 引擎会报 `当前时间不允许申报市价单` 并静默拒单），迁移时改用 `handle_data` / `open` / `14:55` 并在报告标注近似映射；周频/月频优先命名参数，避免照搬旧平台位置参数顺序。
- 原策略为盘前计算 + 开盘下单时拆成两个调度函数，不揉进一个 `handle_data`。
- 用 `strategy-spec.json` 对账信息截止、回调顺序、买入日是否计入持有期、活跃持仓判定（默认 `position.total_amount > 0`；源平台有不同明示语义时保留并记录映射）及清仓后再入场。

### 2. 全局状态优先显式挂在 `context`（`g` 须显式导入）

- ZLT SDK 通过 `from zltquant import *` / `from zltquant import g` 兼容提供策略作用域对象 `g`；但新迁移策略仍建议将 `g.security = '000001.XSHE'`、`g.window = 20` 统一改为 `context.security = 'sz000001'`、`context.window = 20`，避免未导入 `zltquant.g` 时在运行时触发 `NameError`。

### 3. 证券代码转换与指数/Benchmark 专项规则

| 源代码 | ZLT 代码 |
| --- | --- |
| `000001.XSHE` | `sz000001` |
| `600000.XSHG` | `sh600000` |
| `510300.XSHG` | `sh510300` |
| `159915.XSHE` | `sz159915` |
| `000300.XSHG` | 必须查 `../../docs/api/zltquant/api/functions/index-data.md` 的 `get_all_index` / `get_index_stocks` 口径，常见沪深300基准映射为 `sz399300` |

- 仅对个股、ETF、基金做 `XSHE -> sz` / `XSHG -> sh` 机械前缀转换。
- 疑似指数代码（出现在 `set_benchmark` / `get_index_stocks` / `get_index_weights` / 宽基或行业指数语义）必须查 `../../docs/api/zltquant/api/functions/index-data.md` 与 `get_all_index(date=None)`；无法确认唯一映射时标“指数代码待确认”并暂停使用。
- **Benchmark 行情门槛**：默认优先白名单（通用 `sz399300`、蓝筹 `sh000016`、上证 `sh000001`、深市 `sz399001`、创业板 `sz399006`、小盘/微盘 `sz399303` / `sz399311`）；已知 `sh000300`/`sh000905`/`sh000852` 存在基准横线风险不作默认。白名单外指数须验证：

```python
df = get_price(
    [index_code],
    start_date=backtest_start,
    end_date=f"{backtest_end} 23:59:59",
    frequency='daily',
    fields=['close'],
    df=True,
    fq='none',
)
valid = (
    df is not None
    and len(df) >= 20
    and 'close' in df.columns
    and df['close'].dropna().nunique() > 1
)
```

> 兼容提示：`zltquant 0.1.11` 中单标字符串 `security` 搭配纯 `date` / `'YYYY-MM-DD'` 形式的 `end_date` 会漏掉 `end_date` 当天；传入列表 `[index_code]` 或为纯日期补上 `' 15:00:00'` / `' 23:59:59'` 可同时兼容 `0.1.11` 与更新版本（若 `backtest_end` 已含时分秒则勿重复拼接）。

`valid=True` 才写入 `set_benchmark(index_code)`，否则回退 `sz399300` 并在报告记录验证证据。行业/主题/中证500/中证1000仍可用于 `get_index_stocks` / `get_index_weights`。

普通证券代码初筛参考函数（命中指数语义时不得直接套用）：

```python
def convert_code_to_zlt(code):
    if "." not in code:
        return code
    symbol, exchange = code.split(".")
    if exchange == "XSHE":
        return f"sz{symbol}"
    if exchange == "XSHG":
        if symbol == "000300":
            return "sz399300"
        return f"sh{symbol}"
    return code
```

### 4. 行情接口改成 ZLT 官方写法

- `attribute_history(security, count=N, unit='1d', fields=['close'])` → `get_price([security], count=N, frequency='daily', fields=['close'], end_date=f"{context.previous_date} 23:59:59", df=True)`（或优先 `history(N, frequency='1d', field='close', security=[security], df=True)`）。
- `get_price(..., df=True)` 先确认返回结构再取列；传入列表（含单元素 `[security]`）时结果带 `security` 列，勿把 index 当股票列表。
- **日频“用昨日收盘”必须显式截止到 `context.previous_date` 且规避 `0.1.11` 单标纯日期截断**：`zltquant 0.1.11` 对单标 `str` + 纯 `date`/`'YYYY-MM-DD'` 会丢掉 `end_date` 当天，统一传 `[security]` 列表或写 `end_date=f"{context.previous_date} 15:00:00"` / `f"{context.previous_date} 23:59:59"`（同时兼容 `0.1.11` 与新版 SDK）。
- **日线与分钟/Tick 均默认 `include_now=False`**：分钟/Tick 传 `include_now=True` 会纳入未闭合 bar；日线简单回测显式传 `include_now=True` 也会在 15:00 前将 `visible_date` 放宽至 `current_dt.date() 23:59:59`（主动窥视当日收盘日线）。确需使用时须在 `params.json` 写明原因并提交 `zlt-future-function-check` 人工复审。
- 涨跌停价改用 `get_price_limit()`；`0.1.11` 支持 `fq` 参数（`'pre'`/`'none'`/`'post'`，默认 `'pre'`，`None` 等价 `'none'`），须与被比较价格保持同一复权口径。

### 5. 财务和估值不要照搬 ORM 语法

- 常见映射：估值 `get_valuation_indicators`、财务 PIT `get_fundamentals_pit`、增长 `get_growth_indicators`、状态过滤 `is_status`。
- 尽量批量传证券列表避免逐只 RPC；留意市值单位（源平台常“亿元”，ZLT 常“元”）；日频选股优先 `get_fundamentals_pit(..., date=context.previous_date)`。

### 6. 下单返回值不是订单对象

`order` / `order_target` / `order_value` / `order_target_value` 返回 `order_id` 字符串，不能读 `.filled`/`.amount`。复核用 `get_orders(order_id)`、`get_trades()` 或结果库 `zlt_entrust`。`order_target*` 会先撤同标的未成交挂单，委托数异常放大时优先排查是否一 bar 内多次重发。

### 7. 不把旧版 `account` 兼容写法当成标准接口

仅当目标 SDK 公开签名支持且原策略确需账户选择时才显式传 `account`；否则沿用默认并在报告记录差异。

### 8. 账户和持仓统一从 `context.portfolio` 读取

```python
position = context.portfolio.positions.get(security)
cash = context.portfolio.available_cash
total_value = context.portfolio.total_value
```

- 清仓标的可能移出 `positions`，优先用 `.get(security)` 判空而非 `positions[security]` 下标访问；双腿/多腿再平衡优先先卖后买，避免满仓时先买腿触发可用资金不足。

### 9. 日期导入尽量显式

优先 `from datetime import datetime, timedelta`，避免层层点取。

### 10. 基准、成本和频率要双重对齐

`main.py` 中的 `set_benchmark`/`set_order_cost`/`set_slippage` 必须与 `.vscode/tradesetting.json` 中的 `freq`、`base_tpl_obj.benchmark`、`kcount`（≥ 策略所需最长历史窗口）同步核对。

### 11. ZLT 历史数据窗口可能比源平台窄

回测起点早（如 2006）时，先用 `get_price([s], start_date='<源起点>', end_date='<源起点+6 个月> 23:59:59', df=True)` 单点探测；若被截断，报告写明“最早可用数据：<日期>”，多版本/源平台横比仅按重叠窗口比较，窗口不足则标注“不具备严格同窗横比条件”。

---

## 三、迁移示例 1：单标的双均线（Happy Path）

### 源平台

```python
from jqdata import *


def initialize(context):
    set_benchmark('000300.XSHG')
    g.security = '000001.XSHE'
    g.short_window = 5
    g.long_window = 20


def handle_data(context, data):
    hist = attribute_history(g.security, g.long_window + 10, '1d', ['close'])
    short_ma = hist['close'][-g.short_window:].mean()
    long_ma = hist['close'][-g.long_window:].mean()
    position = context.portfolio.positions.get(g.security)
    if short_ma > long_ma and not position:
        order_value(g.security, context.portfolio.available_cash * 0.9)
    elif short_ma < long_ma and position:
        order_target(g.security, 0)
```

### ZLT 迁移后

```python
from zltquant import *


def initialize(context):
    set_benchmark('sz399300')
    context.security = 'sz000001'
    context.short_window = 5
    context.long_window = 20


def handle_data(context, data):
    hist = get_price(
        [context.security],
        count=context.long_window + 10,
        frequency='daily',
        fields=['close'],
        end_date=f"{context.previous_date} 23:59:59",
        df=True,
    )
    if hist is None or len(hist) < context.long_window:
        return

    close_prices = hist['close'].values
    short_ma = close_prices[-context.short_window:].mean()
    long_ma = close_prices[-context.long_window:].mean()
    position = context.portfolio.positions.get(context.security)
    current_amount = position.total_amount if position else 0

    if short_ma > long_ma and current_amount == 0:
        order_value(context.security, context.portfolio.available_cash * 0.9)
    elif short_ma < long_ma and current_amount > 0:
        order_target(context.security, 0)


if __name__ == "__main__":
    run_main()
```

---

## 四、迁移示例 2：多期财务过滤（`pd.Panel` → `get_*_indicators_seq` / `get_fundamentals`）

预检命中 `pd.Panel` 或多季度 `get_fundamentals(statDate=...)` 时**必须**遵循此范式，**禁止单期化**。按指标类型选用 `zltquant 0.1.11` 真实公开多期接口：

- **衍生指标多日序列（PIT 可见口径）**：`get_valuation_indicators_seq`、`get_efficiency_indicators_seq`、`get_cash_flow_indicators_seq`、`get_asset_indicators_seq`、`get_growth_indicators_seq`，原型均为 `get_*_indicators_seq(security=None, fields=None, start_date=None, end_date=None)`，返回列为 `['security', 'date'] + fields`。
- **多报告期原始财务报表字段**：`get_fundamentals(security, fields, start_quarter, end_quarter, report_type=0, data_type=2)`（季度格式 `'yyyyqN'`，如 `'2023q1'`），返回列为 `['security', 'report_date'] + fields`；注意它按报告期查询，回测中须将 `end_quarter` 截断到决策日已披露报告期，或按多个历史决策日调用 `get_fundamentals_pit(security, fields, date=d, report_type=...)` 避免未来函数。

### 源平台（聚宽）

```python
panel = get_data(pool, 4)

l3 = None
for i in range(4):
    roe_mean = panel.loc['roe', i, :].mean()
    df_i = panel.iloc[:, i, :]
    df_pass = df_i[df_i['roe'] > roe_mean]
    l3 = set(df_pass.index) if l3 is None else (l3 & set(df_pass.index))
```

### ZLT 迁移后（示例 A：经营衍生指标多期截面交集）

```python
from datetime import timedelta

# 选取含上一交易日在内的最近 4 个约季度间隔观察日（均 <= context.previous_date）
end_day = context.previous_date
start_day = end_day - timedelta(days=365)
hist = get_efficiency_indicators_seq(
    security=pool,
    fields=['return_on_equity_ttm'],
    start_date=start_day,
    end_date=end_day,
)
if hist is None or hist.empty:
    return

# 按自然季末最近可得日期采样最近 4 期，避免把相邻交易日当成不同季度
hist = hist.copy()
hist['date'] = pd.to_datetime(hist['date'])
hist['quarter'] = hist['date'].dt.to_period('Q')
sample_dates = (
    hist.groupby('quarter')['date'].max().sort_values().tail(4).tolist()
)
if len(sample_dates) < 4:
    return

keep = None
for dt in sample_dates:
    group = hist[hist['date'] == dt]
    roe_mean = group['return_on_equity_ttm'].mean()
    quarter_pass = set(
        group.loc[group['return_on_equity_ttm'] > roe_mean, 'security']
    )
    keep = quarter_pass if keep is None else (keep & quarter_pass)

selected = [s for s in pool if keep and s in keep]
```

### ZLT 迁移后（示例 B：多年度/多季度原始财报字段 `get_fundamentals`）

```python
# 例如：检查已披露的连续 5 个年报（report_type=12）自由现金流近似值为正
# 须确保 end_year 为 context.previous_date 之前已完成年报披露的年度（如 4 月 30 日后取 year-1，之前取 year-2）
end_year = (
    context.previous_date.year - 1
    if (context.previous_date.month, context.previous_date.day) >= (5, 1)
    else context.previous_date.year - 2
)
df_cf = get_fundamentals(
    security=pool,
    fields=['cf_op_net_cash', 'cf_invest_net_cash'],
    start_quarter=f'{end_year - 4}q4',
    end_quarter=f'{end_year}q4',
    report_type=12,
)
keep = None
for report_date, group in df_cf.groupby('report_date'):
    fcf = group['cf_op_net_cash'] + group['cf_invest_net_cash']
    year_pass = set(group.loc[fcf > 0, 'security'])
    keep = year_pass if keep is None else (keep & year_pass)
```

- **口径核对提示**：示例 B 中 `cf_invest_net_cash`（投资活动产生的现金流量净额）在资本开支流出时通常为负数，自由现金流加减号与具体字段名请按当前 wheel `database/` 字典与源策略定义核实；需要严格按公告日过滤个股早披露差异时，改在各历史截点调用 `get_fundamentals_pit(...)`。
- **反例（禁止）**：用单期 `get_efficiency_indicators(pool, fields=['return_on_equity_ttm'], date=context.previous_date)` 替代 4 季 AND 过滤——丢失“持续性”核心语义，违反强约束 #3，命中则整份迁移作废重做。

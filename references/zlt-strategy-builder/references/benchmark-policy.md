# 基准与指数规则

当源材料或用户逻辑涉及基准、指数成分、指数权重、宽基股票池或指数代码转换时，读取本文件。

## 指数代码处理

- 普通证券、ETF、基金可以使用常规交易所前缀转换，例如 `XSHE -> sz`、`XSHG -> sh`。
- 不要把普通证券前缀规则机械套用到指数代码。
- 涉及基准指数、指数成分、指数权重或宽基股票池时，读取 `../../docs/api/zltquant/api/functions/index-data.md`；若该文件不在 `functions/` 下，用 `glob` 在 `../../docs/api/zltquant/api/` 范围内按 `index-data.md` 定位后读取真实路径。不存在把 `index-data.md` 直接摊在 `docs/api/` 下面的扁平形态。
- 使用 `get_all_index(date=None)` 确认候选 ZLT 指数代码。
- 只有当前文档确认指数代码后，才使用 `get_index_stocks(index_code, date=None)` 和 `get_index_weights(index_code, date=None)`。
- 如果源指数无法唯一映射，在报告中标为“指数代码待确认”。不要生成看似合理的 `sh/sz + 6 位数字` 代码。

## 基准选择

- 不能只因为指数代码存在，就修改 `set_benchmark(...)` 和 `tradesetting.json` / `base_tpl_obj.benchmark`。
- 默认基准选择：
  - 普通 A 股：`sz399300`
  - 大盘蓝筹：`sh000016`
  - 上证市场：`sh000001`
  - 深市：`sz399001`
  - 创业板：`sz399006`
  - 小盘/微盘替代：`sz399303` 或 `sz399311`
- 已知风险默认项：`sh000300`、`sh000905`、`sh000852` 可能产生基准价格横线，不作为默认基准。沪深 300 默认使用 `sz399300`。
- 行业、主题、中证 500、中证 1000 等指数可以用于成分或权重查询，但不能因为能查成分就自动作为基准。

## 价格可用性检查

当用户指定基准，或源材料出现默认列表之外的指数时：

1. 用 `index-data.md` / `get_all_index` 确认候选代码。
2. 在当前回测区间验证基准价格可用性：

```python
get_price(
    [index_code],
    start_date=backtest_start_date,
    end_date=f"{backtest_end_date} 23:59:59",
    frequency='daily',
    fields=['close'],
    df=True,
    fq='none',
)
```

> 兼容提示：`zltquant 0.1.11` 中单标字符串 `security` 搭配纯 `date` / `'YYYY-MM-DD'` 形式的 `end_date` 会漏掉 `end_date` 当天；传列表 `[index_code]` 或为纯日期补 `' 15:00:00'` / `' 23:59:59'` 可同时兼容 `0.1.11` 与更新版本（若 `backtest_end_date` 已含时分秒则勿重复拼接）。

3. 只有返回非空、`close` 有足够有效观测值，并且 `close.dropna().nunique() > 1` 时，才接受候选代码。
4. 如果验证失败，记录源指数、候选代码与验证结果；用户已指定或复现要求固定基准时，说明缺口并取得替换授权，不静默回退。未指定基准时按适用的默认基准继续，并披露选择依据。成分池的覆盖与替代许可另按共享规格契约处理，不由基准选择推定。

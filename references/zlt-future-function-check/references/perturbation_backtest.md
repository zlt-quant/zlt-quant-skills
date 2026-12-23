# 延迟扰动回测说明

延迟扰动回测用于实证判断策略是否依赖当时不可见的信息。它不能单独证明未来函数，但能显著暴露数据透视和同步泄露风险。

## 执行原则

- 不直接覆盖原始 `main.py`
- 创建策略审计副本
- 保留原始配置
- 只修改副本代码或参数
- 对副本运行真实回测
- 导出 profit / entrust / position
- 与原始回测做指标对比

如果当前工具无法安全复制策略，停止并说明需要用户授权复制策略副本。

## 信号延迟 1 个交易日

目标：验证策略是否依赖当日不可见信息。

适合策略：

- 有明确 `buy_list`
- 有明确 `target_list`
- 有明确 `signal`
- 有明确 `weights`
- 信号生成与下单执行可以拆分

示意逻辑：

```python
today_signal = compute_signal(context, data)

if hasattr(context, "pending_signal"):
    execute_signal(context.pending_signal)

context.pending_signal = today_signal
```

如果策略信号与下单逻辑强耦合，不强行自动改写，应建议先重构出 `compute_signal` / `execute_signal`。

## 排除当前 bar

目标：检查是否使用当前未完成 bar。

可落地改法：

- 将可疑 `history(..., count=N)` 改为取 `N+1` 后去掉最后一根
- 将可疑 `get_price(..., end_date=context.current_dt)` 改为 `context.previous_date`
- 将 `include_now=True` 改为 `include_now=False`

只对明确命中的代码改写，不做盲目全局替换。

**日线简单回测策略是否跳过本组扰动，必须先核对 `include_now`、触发时点与增量模式：**

- **命中 `get_price(..., include_now=True)` 时不得跳过**：在 `zltquant 0.1.11` 简单回测日线频率（`daily`、`day`、`Xd`）下，显式 `include_now=True` 会将 `visible_date` 放宽至 `current_dt.date() 23:59:59`（即使在 15:00 前也能读到当天完整日线）。将 `include_now=True` 改为 `include_now=False`（或把 `>= 15:00` / `write_type=1` 增量运行当天的 `end_date` 改回 `context.previous_date`）能直接暴露同日前视，必须执行扰动验证。
- **仅当确认 15:00 前、默认 `include_now=False` 且非增量运行当天（`write_type=1` 当天）** 时，简单回测日线返回的最后一根本来就是 `context.previous_date` 那根完整日 K，此时才跳过无判别力的改法：
  - 将已默认 `include_now=False` 且 `< 15:00` 的 `get_price(..., end_date=context.current_dt)` 换成 `previous_date`：取到的数据完全一样，结果必然「无变化」，只是真阴性而非「通过了检验」。
  - `history(..., count=N)` 改成取 `N+1` 去掉最后一根：日线 `history()` 始终截止 `context.previous_date`（增量运行当天也不放开），这会把窗口整体往前挪一根，结果**会变**——但变的原因是少用了一根合法 K 线，**在日频下把这个变化读成「存在未来函数」是误报。**

分钟频、Tick 以及研究、仿真、实盘没有上述日线钳制，本组扰动全部有效。

## 财务数据延迟

目标：检查财务数据是否按公告可见时间使用。

可落地改法：

- 将财务查询日期从 `context.current_dt` 或 `date=None` 改为 `context.previous_date`
- 如果已有 `context.previous_date`，再做额外 5 / 20 交易日延迟版本
- 若平台没有交易日偏移 API，可使用历史交易日序列或配置中的交易日历推导

## 样本内 / 样本外切分

目标：检查参数或模型是否过拟合 / 全样本泄露。

执行：

1. 读取 `tradesetting.json` 的 `start` 和 `end`
2. 按时间切分：前 70% 为样本内，后 30% 为样本外
3. 分别跑全区间、样本内、样本外回测
4. 对比收益、回撤、夏普、胜率、交易次数

如果策略参数是在全样本人工挑选出来的，应说明：样本外测试只能降低疑虑，不能完全排除参数选择泄露。

"""Quantitative analytics, metrics derivation, and data-quality checks for backtest_summary."""
from __future__ import annotations

import math
from typing import Any

from _backtest_summary_io import (
    DETAIL_COL_ALIASES,
    classify_asset_class,
    epoch_ms_to_iso,
    load_json_object,
    parse_float,
    resolve_columns,
)


def build_effective_config(
    tradesetting_path: str | None,
    backtest_id: str,
    securities: list[str],
) -> dict[str, Any]:
    """Freeze the cost configuration at summary time, with a staleness check.

    `tradesetting.json` is mutable: the next run overwrites it, so anyone who
    opens the file after the fact can read a *different* run's fees. Capturing
    it here is the only moment it is still the run's own config. The staleness
    check therefore travels with the numbers — `config_backtest_id` is whatever
    the file claims, `matches_run` says whether that is this run. A stale block
    is still emitted: suppressing it would hide the very mismatch it detects.

    Units follow the key names, matching strategy-spec-contract.md《费率单位换算》:
    `_bps` is the template's 万分之 N as read, `_per_mille` is 千分之 N as read,
    `min_commission_yuan` is yuan, `slippage_pct` is the decimal fraction × 100.
    """
    block: dict[str, Any] = {
        "source": None,
        "config_backtest_id": None,
        "matches_run": None,
        "asset_class": None,
        "open_commission_bps": None,
        "close_commission_bps": None,
        "min_commission_yuan": None,
        "close_tax_per_mille": None,
        "slippage_pct": None,
        "reason": None,
    }
    if not tradesetting_path:
        block["reason"] = "未提供 --tradesetting，无法捕获本次运行的费用与滑点配置快照"
        return block
    data = load_json_object(tradesetting_path)
    if data is None:
        block["reason"] = "tradesetting.json 无法读取或不是 JSON 对象，不臆造费率与滑点"
        return block

    block["source"] = "tradesetting.json"
    config_backtest_id = data.get("backtest_id")
    if isinstance(config_backtest_id, str) and config_backtest_id.strip():
        block["config_backtest_id"] = config_backtest_id.strip()
        block["matches_run"] = block["config_backtest_id"] == backtest_id

    # 滑点在 base_tpl_obj 里，与资产类别无关；即使费率行选不出来它依然成立。
    base_tpl = data.get("base_tpl_obj")
    slippage = parse_float(base_tpl.get("slippage")) if isinstance(base_tpl, dict) else None
    if slippage is None:
        slippage = parse_float(data.get("slippage"))
    if slippage is not None:
        block["slippage_pct"] = round(slippage * 100.0, 6)

    asset_class, reason = classify_asset_class(securities)
    block["asset_class"] = asset_class
    if asset_class is None:
        block["reason"] = reason
        return block

    ratio_tpl = data.get("ratio_tpl_obj")
    row = ratio_tpl.get(asset_class) if isinstance(ratio_tpl, dict) else None
    if not isinstance(row, dict):
        block["reason"] = "tradesetting.json 的 ratio_tpl_obj 缺少 %s 费率行" % asset_class
        return block
    block["open_commission_bps"] = parse_float(row.get("open_commission"))
    block["close_commission_bps"] = parse_float(row.get("close_commission"))
    block["min_commission_yuan"] = parse_float(row.get("min_commission"))
    close_tax = parse_float(row.get("close_tax"))
    if close_tax is None and asset_class in ("fund", "bond"):
        # 印花税只对卖出股票征收；基金/债券费率行不带 close_tax 是模板的结构性事实，
        # 不是缺数据。股票/期货行缺这个键则保持 null，不替它假设免征。
        close_tax = 0.0
    block["close_tax_per_mille"] = close_tax
    return block


def build_end_asset(
    detail_extras: dict[str, Any],
    metrics: dict[str, Any],
    initial_capital: float | None,
) -> dict[str, Any]:
    # Prefer the CSV's own 总资产 column (authoritative — matches the
    # ZLTClient UI directly). Fall back to derivation only when missing.
    total_asset = detail_extras.get("total_asset")
    if total_asset is not None:
        return {
            "期末资产": round(total_asset, 2),
            "initial_capital": initial_capital,
            "source": "明细 CSV 末行的「总资产」列",
        }
    cum_pct = metrics.get("累计收益率")
    if initial_capital is None or cum_pct is None:
        return {
            "期末资产": None,
            "initial_capital": initial_capital,
            "source": "CSV 缺「总资产」列，且未提供 initial_capital；不杜撰数值",
        }
    end_asset = initial_capital * (1.0 + cum_pct / 100.0)
    return {
        "期末资产": round(end_asset, 2),
        "initial_capital": initial_capital,
        "source": "initial_capital × (1 + 累计收益率/100)",
    }


def build_raw_fields(
    metrics: dict[str, Any],
    orders: dict[str, Any],
    final_positions: dict[str, Any],
    detail_extras: dict[str, Any],
    end_asset_block: dict[str, Any],
) -> dict[str, Any]:
    """Expose CSV-native facts separately from derived metrics.

    The LLM should treat this block as evidence read from CSV columns or direct
    row counts/sums, not as narrative interpretation.
    """
    return {
        "detail": {
            "累计收益率": {"value": metrics.get("累计收益率"), "unit": "%", "source_column": "策略收益"},
            "年化收益率": {"value": metrics.get("年化收益率"), "unit": "%", "source_column": "策略年化收益"},
            "累计超额收益率": {"value": metrics.get("累计超额收益率"), "unit": "%", "source_column": "超额收益"},
            "基准收益率": {"value": metrics.get("基准收益率"), "unit": "%", "source_column": "基准收益"},
            "最大回撤": {"value": metrics.get("最大回撤"), "unit": "%", "source_column": "最大回撤"},
            "夏普比率": {"value": metrics.get("夏普比率"), "unit": "ratio", "source_column": "夏普比率"},
            "信息比率": {"value": metrics.get("信息比率"), "unit": "ratio", "source_column": "信息比率"},
            "期末资产": {"value": end_asset_block.get("期末资产"), "unit": "money", "source_column": end_asset_block.get("source")},
            "期末仓位": {"value": detail_extras.get("position_rate"), "unit": "%", "source_column": "仓位"},
            "期末换手率": {"value": detail_extras.get("turnover_rate"), "unit": "%", "source_column": "换手率"},
            "可用资金": {"value": detail_extras.get("available_cash"), "unit": "money", "source_column": "可用金额"},
        },
        "entrust": {
            "总委托数": {"value": orders.get("总委托数"), "unit": "count", "source_column": "委托行数"},
            "已成交委托数": {"value": orders.get("已成交委托数"), "unit": "count", "source_column": "委托状态/成交数量"},
            "买入委托数": {"value": orders.get("买入委托数"), "unit": "count", "source_column": "买卖标记/买卖方向"},
            "卖出委托数": {"value": orders.get("卖出委托数"), "unit": "count", "source_column": "买卖标记/买卖方向"},
            "手续费合计": {"value": orders.get("手续费合计"), "unit": "money", "source_column": "手续费"},
            "成交金额合计": {"value": orders.get("成交金额合计"), "unit": "money", "source_column": "成交金额"},
        },
        "position": {
            "期末持仓数": {"value": final_positions.get("期末持仓数"), "unit": "count", "source_column": "末日 数量>0 的证券数"},
            "期末仓位": {"value": final_positions.get("期末仓位"), "unit": "%", "source_column": "末日 仓位占比求和"},
        },
    }


def build_derived_metrics(
    metrics: dict[str, Any],
    orders: dict[str, Any],
    final_positions: dict[str, Any],
    detail_extras: dict[str, Any],
    end_asset_block: dict[str, Any],
) -> dict[str, Any]:
    initial_capital = end_asset_block.get("initial_capital")
    end_asset = end_asset_block.get("期末资产")
    fee = orders.get("手续费合计")
    trade_amount = orders.get("成交金额合计")
    annual_return = metrics.get("年化收益率")
    max_dd = metrics.get("最大回撤")

    profit_amount = None
    if initial_capital is not None and end_asset is not None:
        profit_amount = end_asset - initial_capital
    cost_to_profit = None
    if fee is not None and profit_amount not in (None, 0):
        cost_to_profit = fee / profit_amount * 100.0
    fee_to_trade_amount = None
    if fee is not None and trade_amount not in (None, 0):
        fee_to_trade_amount = fee / trade_amount * 100.0
    calmar = None
    if annual_return is not None and max_dd not in (None, 0):
        calmar = annual_return / abs(max_dd)

    return {
        "calmar_ratio": {
            "label": "Calmar 比率",
            "value": calmar,
            "method": "年化收益率 / 最大回撤绝对值",
            "inputs": ["detail.策略年化收益", "detail.最大回撤"],
        },
        "profit_amount": {
            "label": "净利润金额",
            "value": profit_amount,
            "method": "期末资产 - 初始资金",
            "inputs": ["detail.总资产", "detail.初始资金 或 tradesetting.initial_capital"],
        },
        "cost_to_profit_ratio": {
            "label": "手续费占净利润比",
            "value": cost_to_profit,
            "unit": "%",
            "method": "手续费合计 / (期末资产 - 初始资金)",
            "inputs": ["entrust.手续费", "detail.总资产", "detail.初始资金"],
        },
        "fee_to_trade_amount_ratio": {
            "label": "手续费占成交金额比",
            "value": fee_to_trade_amount,
            "unit": "%",
            "method": "手续费合计 / 成交金额合计",
            "inputs": ["entrust.手续费", "entrust.成交金额"],
        },
        "avg_turnover_rate": {
            "label": "平均换手率",
            "value": detail_extras.get("avg_turnover_rate"),
            "unit": "%",
            "method": "detail.换手率 按日均值",
            "inputs": ["detail.换手率"],
        },
        "final_position_count": {
            "label": "期末持仓数",
            "value": final_positions.get("期末持仓数"),
            "method": "position 末日数量>0的证券数量",
            "inputs": ["position.日期", "position.证券代码", "position.数量"],
        },
    }


# 阈值取 12 个自然日，理由是可查的休市上限而不是手感：A 股最长的两次法定休市
# ——春节与国庆——相邻两个交易日的自然日跨度约 9-10 天（2024 春节 02-09→02-19 = 10，
# 2017 国庆 09-29→10-09 = 10），有记录以来的上限是 2020 年因疫情延长的春节
# 01-23→02-03 = 11 天。12 比该上限多留一天余量，同时远低于真实行情缺口的量级
# （实测 2022-07-13 至 07-31 无云端数据，相邻交易日跨度 20 天）。
#
# 本脚本不持有交易日历，所以只能报「跨度异常」，不能判定成因；文案必须把这一点说清楚，
# 否则读者会把一次超长休市读成数据事故。
#
# **落在 data_quality.advisories，不是 warnings —— 提示级，不阻断结论。** 12 天只比实测
# 上限多一天余量（五年里出现过三次 11 天：2020 春节、2023 国庆、2024 春节），任何一次更长的
# 休市都会误报。而一条自己写着「成因未确定」的检查，不该有权把整份报告的结论判为不可用：
# 上一个这么做的门禁（首日记账 0.5% 阈值）逼得调用方挪动回测起始日去换绿灯，
# 收益率从 -9.81% 变成 -8.28%，展示层的检查最后选择了研究样本。别再来一次。
MAX_EXPECTED_TRADING_GAP_DAYS = 12
MAX_REPORTED_DATE_GAPS = 5


def detect_trading_date_gaps(
    headers: list[str], rows: list[list[str]]
) -> list[dict[str, Any]]:
    """Adjacent 日期 values further apart than any statutory market break."""
    import datetime as dt

    idx = resolve_columns(headers, {"日期": ("日期", "date")}).get("日期")
    if idx is None:
        return []
    days: set[str] = set()
    for row in rows:
        if idx >= len(row):
            continue
        day = epoch_ms_to_iso(row[idx])
        if day is not None:
            days.add(day)
    ordered = sorted(days)
    gaps: list[dict[str, Any]] = []
    for previous, current in zip(ordered, ordered[1:]):
        try:
            span = (dt.date.fromisoformat(current) - dt.date.fromisoformat(previous)).days
        except ValueError:
            continue
        if span > MAX_EXPECTED_TRADING_GAP_DAYS:
            gaps.append({"from": previous, "to": current, "calendar_days": span})
    return gaps


def build_data_quality(
    d_headers: list[str],
    e_headers: list[str],
    p_headers: list[str],
    d_rows: list[list[str]],
    e_rows: list[list[str]],
    p_rows: list[list[str]],
    inputs: dict[str, str],
) -> dict[str, Any]:
    direction_field = None
    for name in ("买卖标记", "买卖(方向)", "买卖方向", "方向", "direction", "操作(多空)"):
        if name in e_headers:
            direction_field = name
            break
    warnings = []
    if not e_rows:
        warnings.append("委托 CSV 没有数据行，交易行为分析不可用")
    if not p_rows:
        warnings.append("持仓 CSV 没有数据行，持仓行为分析不可用")
    if e_rows and direction_field is None:
        warnings.append("委托 CSV 未识别到买卖方向字段，买入/卖出拆分不可用")
    # 提示级另起一个列表。`warnings` 里的每一条都是「这份数据不能这么用」，渲染端据此
    # 暂停结论；日期跨度只是「这段值得看一眼」，成因还没判定，不能混进去。
    advisories: list[str] = []
    date_gaps = detect_trading_date_gaps(d_headers, d_rows)
    for gap in date_gaps[:MAX_REPORTED_DATE_GAPS]:
        advisories.append(
            "收益明细日期不连续：%s 与 %s 之间相隔 %d 个自然日，超过 A 股最长法定休市"
            "（春节/国庆约 9-10 天）。本脚本不持有交易日历，成因未确定 —— 可能是行情数据缺口，"
            "也可能是超长休市；该区间没有逐日行情支撑，须人工核对后再解读这段收益。"
            % (gap["from"], gap["to"], gap["calendar_days"])
        )
    if len(date_gaps) > MAX_REPORTED_DATE_GAPS:
        advisories.append(
            "另有 %d 处同类日期间隔未逐条列出；请直接核对收益明细的日期列。"
            % (len(date_gaps) - MAX_REPORTED_DATE_GAPS)
        )
    return {
        "has_detail": bool(d_rows),
        "has_entrust": bool(e_rows),
        "has_position": bool(p_rows),
        "detail_rows": len(d_rows),
        "entrust_rows": len(e_rows),
        "position_rows": len(p_rows),
        "detail_columns": d_headers,
        "entrust_columns": e_headers,
        "position_columns": p_headers,
        "direction_field_used": direction_field,
        "detected_encoding": inputs.get("detected_encoding"),
        "warnings": warnings,
        "advisories": advisories,
    }


def _row_dicts(headers: list[str], rows: list[list[str]]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for row in rows:
        item: dict[str, str] = {}
        for i, h in enumerate(headers):
            item[h] = row[i] if i < len(row) else ""
        out.append(item)
    return out


def _month_key(ms: Any) -> str | None:
    iso = epoch_ms_to_iso(ms)
    if not iso:
        return None
    return iso[:7]


def build_monthly_returns(headers: list[str], rows: list[list[str]]) -> dict[str, Any]:
    """逐月收益，口径「本月末累计 / 上月末累计 - 1，**首期以 0 为基**」。

    与 _annual_returns 和 report_html.annual_benchmark() 完全同一口径，两条腿都读
    引擎自己的累计列（策略腿「策略收益」，基准腿「基准收益」）。因此
    **年内逐月连乘恒等于该年的年度收益，逐年连乘恒等于期末累计收益率** —— 无条件成立，
    不依赖明细首行的累计收益率是否为 0。

    这一条「无条件」是本函数改读累计列的全部理由。上一版策略腿读「总资产」、首月以
    自己的首行为基，于是首年的逐月连乘会漏掉首行自带的那段累计（首日记账痕迹，实测
    +0.53%）。而那类运行刚刚从「阻断」降级为「提示」，现在照常出报告；报告与
    report-contract.md 又把「年内逐月连乘等于该年年度收益」写成了无条件承诺。
    带例外的口径配上无条件的承诺，就是在恰好被放行的那批运行上失效。

    旧的月度口径「当月首行 → 当月末行」还有更大的洞：每跨一个月丢一次月间涨跌
    （实测 2020 年逐月连乘 4.29%、年度行 13.1%，差 8.81pp；2024 年差 4.05pp）。

    `excess_return` 仍是两条**同口径**月收益率的算术差，不是几何差 —— 这个区分是有意的。
    """
    cols = resolve_columns(headers, DETAIL_COL_ALIASES)
    date_idx = cols.get("日期")
    strategy_idx = cols.get("累计收益率")
    benchmark_idx = cols.get("基准收益率")
    if date_idx is None or strategy_idx is None or benchmark_idx is None:
        # **不回落到「总资产 / 基准价格」。** 那两列是价格/市值序列，没有「累计为 0」
        # 的起点，回落只能按首行起算；策略腿以 0 为基、基准腿以首行为基，
        # excess_return 就又成了两套口径相减 —— 正是分年度表刚修掉的那个缺陷
        # （实测 2020：13.07 − 27.21 = −14.15pp）。口径随「碰巧存在哪几列」漂移，
        # 比直接拒绝更坏：读者无从知道手里这张表是哪一种。
        # 「策略收益」「基准收益」在 main() 里都是必备列，缺列会更早失败；
        # 这条分支只对绕开 main() 的直接调用生效。
        return {
            "monthly_returns": None,
            "monthly_excess_returns": None,
            "reason": "缺少 日期/策略收益/基准收益 列；不用总资产或基准价格代替，那会改变口径",
        }

    # 每月取**日期最大**的那一行（同日多行取靠后一行，与渲染端「同一天多行只取最后
    # 一行」一致）。不假设明细按日期排好 —— _annual_returns 也是这么取的。
    month_end: dict[str, tuple[float, float, float]] = {}
    for row in rows:
        if date_idx >= len(row) or strategy_idx >= len(row) or benchmark_idx >= len(row):
            continue
        month = _month_key(row[date_idx])
        date_value = parse_float(row[date_idx])
        strategy_cum = parse_float(row[strategy_idx])
        benchmark_cum = parse_float(row[benchmark_idx])
        if (
            month is None
            or date_value is None
            or strategy_cum is None
            or benchmark_cum is None
        ):
            continue
        seen = month_end.get(month)
        if seen is None or date_value >= seen[0]:
            month_end[month] = (date_value, strategy_cum, benchmark_cum)

    monthly = []
    previous_strategy = 0.0
    previous_benchmark = 0.0
    for month in sorted(month_end):
        strategy_cum, benchmark_cum = month_end[month][1], month_end[month][2]
        strategy_base = 1.0 + previous_strategy / 100.0
        benchmark_base = 1.0 + previous_benchmark / 100.0
        # 先推进链条，再决定是否跳过：被跳过的月份仍然把自己的月末累计交给下一个月，
        # 否则一次跳过就会把该月的涨跌永久吞掉 —— 那正是旧口径的失效方式。
        previous_strategy, previous_benchmark = strategy_cum, benchmark_cum
        if strategy_base == 0 or benchmark_base == 0:
            continue
        strategy_ret = ((1.0 + strategy_cum / 100.0) / strategy_base - 1.0) * 100.0
        benchmark_ret = ((1.0 + benchmark_cum / 100.0) / benchmark_base - 1.0) * 100.0
        monthly.append({
            "month": month,
            "strategy_return": round(strategy_ret, 6),
            "benchmark_return": round(benchmark_ret, 6),
            "excess_return": round(strategy_ret - benchmark_ret, 6),
        })
    return {
        "monthly_returns": monthly,
        "monthly_excess_returns": [{"month": x["month"], "excess": x["excess_return"]} for x in monthly],
    }


def build_return_distribution(headers: list[str], rows: list[list[str]]) -> dict[str, Any]:
    cols = resolve_columns(headers, DETAIL_COL_ALIASES)
    date_idx = cols.get("日期")
    asset_idx = cols.get("总资产")
    if date_idx is None or asset_idx is None:
        return {
            "max_consecutive_loss_days": None,
            "skewness": None,
            "kurtosis": None,
            "reason": "缺少 日期/总资产 列",
        }
    series: list[tuple[float, float]] = []
    for row in rows:
        if date_idx >= len(row) or asset_idx >= len(row):
            continue
        d = parse_float(row[date_idx])
        asset = parse_float(row[asset_idx])
        if d is not None and asset is not None and asset > 0:
            series.append((d, asset))
    series.sort(key=lambda x: x[0])
    if len(series) < 3:
        return {"max_consecutive_loss_days": None, "skewness": None, "kurtosis": None, "reason": "有效资产序列不足"}

    returns = []
    max_loss = 0
    cur_loss = 0
    for i in range(1, len(series)):
        prev_asset = series[i - 1][1]
        cur_asset = series[i][1]
        if prev_asset <= 0:
            continue
        r = cur_asset / prev_asset - 1.0
        returns.append(r)
        if r < 0:
            cur_loss += 1
            max_loss = max(max_loss, cur_loss)
        else:
            cur_loss = 0
    n = len(returns)
    if n < 3:
        return {"max_consecutive_loss_days": max_loss, "skewness": None, "kurtosis": None, "reason": "有效收益率序列不足"}
    mean = sum(returns) / n
    var = sum((x - mean) ** 2 for x in returns) / n
    if var <= 0:
        skewness = None
        kurtosis = None
    else:
        std = math.sqrt(var)
        skewness = sum(((x - mean) / std) ** 3 for x in returns) / n
        kurtosis = sum(((x - mean) / std) ** 4 for x in returns) / n - 3.0
    return {
        "max_consecutive_loss_days": max_loss,
        "skewness": round(skewness, 6) if skewness is not None else None,
        "kurtosis": round(kurtosis, 6) if kurtosis is not None else None,
    }


def build_market_condition_breakdown(monthly_block: dict[str, Any]) -> dict[str, Any]:
    monthly = monthly_block.get("monthly_returns") or []
    up = [x for x in monthly if x.get("benchmark_return") is not None and x["benchmark_return"] > 0]
    down = [x for x in monthly if x.get("benchmark_return") is not None and x["benchmark_return"] < 0]

    def avg(items: list[dict[str, Any]], key: str) -> float | None:
        vals = [x.get(key) for x in items if x.get(key) is not None]
        return round(sum(vals) / len(vals), 6) if vals else None

    up_strategy = avg(up, "strategy_return")
    up_benchmark = avg(up, "benchmark_return")
    down_strategy = avg(down, "strategy_return")
    down_benchmark = avg(down, "benchmark_return")
    upside_capture = None
    downside_capture = None
    if up_strategy is not None and up_benchmark not in (None, 0):
        upside_capture = round(up_strategy / up_benchmark, 6)
    if down_strategy is not None and down_benchmark not in (None, 0):
        downside_capture = round(down_strategy / down_benchmark, 6)
    return {
        "up_month_count": len(up),
        "down_month_count": len(down),
        "up_months_strategy_avg": up_strategy,
        "up_months_benchmark_avg": up_benchmark,
        "down_months_strategy_avg": down_strategy,
        "down_months_benchmark_avg": down_benchmark,
        "upside_capture": upside_capture,
        "downside_capture": downside_capture,
        "method_note": "按月度基准收益正负划分上行/月度下行环境，捕获率=策略月均收益/基准月均收益",
    }


def build_drawdown_detail(headers: list[str], rows: list[list[str]]) -> dict[str, Any]:
    cols = resolve_columns(headers, DETAIL_COL_ALIASES)
    date_idx = cols.get("日期")
    asset_idx = cols.get("总资产")
    if date_idx is None or asset_idx is None:
        return {"start": None, "end": None, "recovery_date": None, "duration_days": None, "reason": "缺少 日期/总资产 列"}
    series = []
    for row in rows:
        if date_idx >= len(row) or asset_idx >= len(row):
            continue
        date_v = parse_float(row[date_idx])
        asset = parse_float(row[asset_idx])
        if date_v is not None and asset is not None:
            series.append((date_v, asset))
    series.sort(key=lambda x: x[0])
    if not series:
        return {"start": None, "end": None, "recovery_date": None, "duration_days": None}
    peak_date, peak_asset = series[0]
    max_dd = 0.0
    dd_start = series[0][0]
    dd_end = series[0][0]
    dd_peak_asset = series[0][1]
    for d, asset in series:
        if asset > peak_asset:
            peak_date, peak_asset = d, asset
        if peak_asset:
            dd = asset / peak_asset - 1.0
            if dd < max_dd:
                max_dd = dd
                dd_start = peak_date
                dd_end = d
                dd_peak_asset = peak_asset
    recovery = None
    for d, asset in series:
        if d > dd_end and asset >= dd_peak_asset:
            recovery = d
            break
    start_iso = epoch_ms_to_iso(dd_start)
    end_iso = epoch_ms_to_iso(dd_end)
    recovery_iso = epoch_ms_to_iso(recovery) if recovery is not None else None
    duration_days = None
    if dd_start is not None and dd_end is not None:
        duration_days = int((dd_end - dd_start) / 86400000)
    return {
        "start": start_iso,
        "end": end_iso,
        "recovery_date": recovery_iso,
        "duration_days": duration_days,
        "max_drawdown_pct_by_asset_curve": round(abs(max_dd) * 100.0, 6),
        "unrecovered_at_end": recovery_iso is None and dd_end != series[-1][0],
    }


def build_position_analytics(headers: list[str], rows: list[list[str]], top_n: int = 10) -> dict[str, Any]:
    aliases = {
        "date": ("日期", "date"),
        "instrument_id": ("证券代码", "instrument_id"),
        "instrument_name": ("证券名称", "instrument_name"),
        "quantity": ("数量", "持仓数量", "quantity"),
        "market_value": ("市值/价值", "market_value"),
        "position_ratio": ("仓位占比", "仓位比例", "position_ratio"),
        "pnl": ("盈亏/逐笔浮盈", "profit"),
        "daily_pnl": ("当日盈亏(浮盈)", "daily_profit"),
    }
    cols = resolve_columns(headers, aliases)
    date_idx = cols.get("date")
    qty_idx = cols.get("quantity")
    if date_idx is None or qty_idx is None or not rows:
        return {"avg_position_count": None, "top_positions": [], "position_concentration": None}
    by_date: dict[float, list[list[str]]] = {}
    for row in rows:
        if date_idx >= len(row):
            continue
        d = parse_float(row[date_idx])
        if d is None:
            continue
        by_date.setdefault(d, []).append(row)
    daily_counts = []
    for d, day_rows in by_date.items():
        count = 0
        for row in day_rows:
            qty = parse_float(row[qty_idx]) if qty_idx < len(row) else None
            if qty is not None and qty > 0:
                count += 1
        daily_counts.append(count)
    last_date = max(by_date) if by_date else None
    last_rows = by_date.get(last_date, []) if last_date is not None else []
    items = []
    for row in last_rows:
        qty = parse_float(row[qty_idx]) if qty_idx < len(row) else None
        if qty is None or qty <= 0:
            continue
        def get(label: str) -> str | None:
            idx = cols.get(label)
            return row[idx] if idx is not None and idx < len(row) else None
        items.append({
            "security": get("instrument_id"),
            "name": get("instrument_name"),
            "quantity": qty,
            "market_value": parse_float(get("market_value")),
            "position_ratio": parse_float(get("position_ratio")),
            "unrealized_pnl": parse_float(get("pnl")),
            "daily_pnl": parse_float(get("daily_pnl")),
        })
    items.sort(key=lambda x: x.get("position_ratio") or 0, reverse=True)
    ratios = [x.get("position_ratio") or 0 for x in items]
    return {
        "avg_position_count": round(sum(daily_counts) / len(daily_counts), 4) if daily_counts else None,
        "final_date": epoch_ms_to_iso(last_date),
        "top_positions": items[:top_n],
        "position_concentration": {
            "top1_ratio": round(sum(ratios[:1]), 6) if ratios else None,
            "top5_ratio": round(sum(ratios[:5]), 6) if ratios else None,
            "top10_ratio": round(sum(ratios[:10]), 6) if ratios else None,
            "hhi": round(sum((r / 100.0) ** 2 for r in ratios), 8) if ratios else None,
        },
        "top_unrealized_pnl_positions": sorted(items, key=lambda x: x.get("unrealized_pnl") or 0, reverse=True)[:top_n],
        "top_unrealized_loss_positions": sorted(items, key=lambda x: x.get("unrealized_pnl") or 0)[:top_n],
    }


def build_trade_analytics(headers: list[str], rows: list[list[str]], top_n: int = 10) -> dict[str, Any]:
    rows_d = _row_dicts(headers, rows)
    header_to_idx = {h: i for i, h in enumerate(headers)}
    dir_field = next((x for x in ("买卖标记", "买卖(方向)", "买卖方向", "方向", "direction", "操作(多空)") if x in header_to_idx), None)
    def is_sell(row: dict[str, str]) -> bool:
        if not dir_field:
            return False
        v = row.get(dir_field, "")
        if dir_field == "买卖标记":
            return v in {"1", "卖出", "sell", "SELL"}
        return v in {"2", "卖出", "sell", "SELL"}
    trades = []
    by_security: dict[str, dict[str, Any]] = {}
    for row in rows_d:
        sec = row.get("证券代码") or row.get("instrument_id") or ""
        name = row.get("证券名称") or row.get("instrument_name") or ""
        pnl = parse_float(row.get("平仓盈亏") or row.get("pnl")) or 0.0
        fee = parse_float(row.get("手续费") or row.get("commission")) or 0.0
        amount = parse_float(row.get("成交金额") or row.get("trade_amount")) or 0.0
        item = {
            "security": sec,
            "name": name,
            "date": epoch_ms_to_iso(row.get("委托日期") or row.get("date")),
            "pnl": pnl,
            "fee": fee,
            "amount": amount,
            "is_sell": is_sell(row),
        }
        trades.append(item)
        bucket = by_security.setdefault(sec, {"security": sec, "name": name, "pnl": 0.0, "fee": 0.0, "amount": 0.0, "count": 0})
        bucket["pnl"] += pnl
        bucket["fee"] += fee
        bucket["amount"] += amount
        bucket["count"] += 1
    sell_trades = [x for x in trades if x["is_sell"]]

    open_dates: dict[str, list[float]] = {}
    hold_periods: list[float] = []
    for row in rows_d:
        sec = row.get("证券代码") or row.get("instrument_id") or ""
        d = parse_float(row.get("委托日期") or row.get("date"))
        if not sec or d is None:
            continue
        if is_sell(row):
            if open_dates.get(sec):
                buy_date = open_dates[sec].pop(0)
                if d >= buy_date:
                    hold_periods.append((d - buy_date) / 86400000)
        else:
            open_dates.setdefault(sec, []).append(d)

    return {
        "top_profit_trades": sorted(sell_trades, key=lambda x: x["pnl"], reverse=True)[:top_n],
        "top_loss_trades": sorted(sell_trades, key=lambda x: x["pnl"])[:top_n],
        "top_fee_securities": sorted(by_security.values(), key=lambda x: x["fee"], reverse=True)[:top_n],
        "top_amount_securities": sorted(by_security.values(), key=lambda x: x["amount"], reverse=True)[:top_n],
        "avg_holding_days": round(sum(hold_periods) / len(hold_periods), 4) if hold_periods else None,
        "avg_holding_days_method": "按证券代码 FIFO 匹配买入日期与卖出日期估算；仅用于平均持有周期，不等同于完整成本配对归因",
    }



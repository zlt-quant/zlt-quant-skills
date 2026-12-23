"""Trading anomaly audit, slippage sensitivity, log classification, and execution summary."""
from __future__ import annotations

import math
import os
from collections import Counter, deque
from typing import Any

from _backtest_summary_analytics import build_position_analytics
from _backtest_summary_io import (
    EXPECTED_FOLLOWUP_PATTERNS,
    NORMAL_REJECTION_PATTERNS,
    STRUCTURAL_FAILURE_PATTERNS,
    UNKNOWN_FAILURE_MARKERS,
    epoch_ms_to_iso,
    fetch_final_positions,
    parse_float,
    read_text_lines,
    resolve_columns,
)


def build_trading_anomaly_audit(
    headers: list[str],
    rows: list[list[str]],
    orders: dict[str, Any],
    detail_extras: dict[str, Any],
    position_block: dict[str, Any],
    trade_block: dict[str, Any],
    derived_metrics: dict[str, Any],
) -> dict[str, Any]:
    """Pre-analysis gate for obviously abnormal trading behavior.

    This block is deliberately conservative: it only uses stable, script-computed
    facts from entrust/detail/position CSVs. If severe behavior anomalies are
    detected, the consuming skill should stop performance interpretation and
    switch to strategy-logic debugging.
    """
    total_orders = orders.get("总委托数") or 0
    filled_orders = orders.get("已成交委托数") or 0
    buy_orders = orders.get("买入委托数") or 0
    sell_orders = orders.get("卖出委托数") or 0
    trading_days = None
    start_date = detail_extras.get("start_date")
    end_date = detail_extras.get("end_date")
    avg_holding_days = trade_block.get("avg_holding_days")
    avg_turnover_rate = detail_extras.get("avg_turnover_rate")
    max_position_rate = detail_extras.get("max_position_rate")
    avg_position_count = position_block.get("avg_position_count")
    cost_to_profit_ratio = None
    cost_block = derived_metrics.get("cost_to_profit_ratio") if isinstance(derived_metrics, dict) else None
    if isinstance(cost_block, dict):
        cost_to_profit_ratio = cost_block.get("value")

    filled_ratio = (filled_orders / total_orders) if total_orders else None
    unfilled_ratio = (1.0 - filled_ratio) if filled_ratio is not None else None

    header_to_idx = {h: i for i, h in enumerate(headers)}
    dir_field = next((x for x in ("买卖标记", "买卖(方向)", "买卖方向", "方向", "direction", "操作(多空)") if x in header_to_idx), None)
    date_field = next((x for x in ("委托日期", "date") if x in header_to_idx), None)
    sec_field = next((x for x in ("证券代码", "instrument_id") if x in header_to_idx), None)
    status_field = next((x for x in ("委托状态", "order_status") if x in header_to_idx), None)
    volume_field = next((x for x in ("成交数量", "volume_traded", "成交量") if x in header_to_idx), None)

    def cell(row: list[str], field: str | None) -> str:
        if field is None:
            return ""
        idx = header_to_idx.get(field)
        if idx is None or idx >= len(row):
            return ""
        return row[idx].strip()

    def side(row: list[str]) -> str | None:
        if not dir_field:
            return None
        v = cell(row, dir_field)
        if dir_field == "买卖标记":
            if v in {"0", "买入", "buy", "BUY"}:
                return "buy"
            if v in {"1", "卖出", "sell", "SELL"}:
                return "sell"
        else:
            if v in {"1", "买入", "buy", "BUY"}:
                return "buy"
            if v in {"2", "卖出", "sell", "SELL"}:
                return "sell"
        return None

    def is_filled(row: list[str]) -> bool:
        status = cell(row, status_field)
        qty = parse_float(cell(row, volume_field))
        return status == "9" or (qty is not None and qty > 0)

    filled_events: list[dict[str, Any]] = []
    direction_unknown_count = 0
    for row in rows:
        if not is_filled(row):
            continue
        s = side(row)
        if s is None:
            direction_unknown_count += 1
        d = parse_float(cell(row, date_field))
        sec = cell(row, sec_field)
        filled_events.append({"security": sec, "date": d, "day": epoch_ms_to_iso(d), "side": s})

    flags: list[dict[str, Any]] = []

    def add_flag(code: str, level: str, message: str, evidence: str, possible_causes: list[str]) -> None:
        flags.append({
            "code": code,
            "level": level,
            "message": message,
            "evidence": evidence,
            "possible_causes": possible_causes,
        })

    if total_orders == 0:
        add_flag("NO_ENTRUST_ROWS", "critical", "回测期内没有委托记录", "entrust 行数为 0", ["调度函数未执行", "选股池为空", "信号条件始终不满足", "下单函数未被调用"])
    elif filled_orders == 0:
        add_flag("NO_FILLED_TRADES", "critical", "有委托但没有任何成交", f"总委托数={total_orders}，已成交委托数=0", ["价格条件不合理", "停牌/涨跌停过滤缺失", "资金或持仓不足", "下单数量不符合最小交易单位"])
    if filled_orders > 0 and buy_orders == 0 and sell_orders > 0:
        add_flag("NO_BUY_ORDERS", "medium", "回测期内有卖出委托、无买入委托；仅凭方向计数不能判定策略缺陷", f"买入委托数={buy_orders}，卖出委托数={sell_orders}", ["可能卖出回测前已有持仓，需核对初始持仓", "有限回测窗口内可能未触发买入条件", "若按策略规则应有买入，再检查信号与买卖方向识别"])
    if filled_orders > 0 and sell_orders == 0 and buy_orders > 0:
        add_flag("NO_SELL_ORDERS", "medium", "回测期内有买入委托、无卖出委托；仅凭方向计数不能判定策略缺陷", f"买入委托数={buy_orders}，卖出委托数={sell_orders}", ["有限回测窗口内可能未触发卖出条件，期末继续持有可能符合策略规则", "需结合期末持仓、策略退出规则和信号日志核对", "若按策略规则应有卖出，再检查退出逻辑与持仓状态"])
    severity_order = {"critical": 3, "high": 2, "medium": 1, "low": 0}
    max_level = "none"
    for flag in flags:
        if severity_order.get(flag["level"], -1) > severity_order.get(max_level, -1):
            max_level = flag["level"]
    should_block_analysis = any(flag["level"] in {"critical", "high"} for flag in flags)
    status = "blocked" if should_block_analysis else ("warning" if flags else "passed")

    return {
        "passed": not should_block_analysis,
        "status": status,
        "severity": max_level,
        "should_continue_performance_analysis": not should_block_analysis,
        "decision_reason": "存在 critical/high 级交易行为异常，优先排查策略逻辑" if should_block_analysis else ("仅存在 medium/low 级提示，可继续做回测表现分析" if flags else "未发现阻断级交易行为异常"),
        "abnormal_flags": flags,
        "behavior_metrics": {
            "total_orders": total_orders,
            "filled_orders": filled_orders,
            "filled_ratio": round(filled_ratio, 6) if filled_ratio is not None else None,
            "unfilled_ratio": round(unfilled_ratio, 6) if unfilled_ratio is not None else None,
            "buy_orders": buy_orders,
            "sell_orders": sell_orders,
            "direction_unknown_count": direction_unknown_count,
            "avg_holding_days": avg_holding_days,
            "avg_turnover_rate": avg_turnover_rate,
            "max_position_rate": max_position_rate,
            "avg_position_count": avg_position_count,
            "cost_to_profit_ratio": cost_to_profit_ratio,
            "start_date": start_date,
            "end_date": end_date,
            "trading_days": trading_days,
        },
        "debug_focus": [
            "initialize 中的股票池、基准、费用、滑点和调度设置",
            "handle_data / 调仓函数是否按预期执行",
            "买入条件、卖出条件是否互相冲突或永远不触发",
            "下单前是否检查已有持仓、可用资金、可卖数量和最小交易单位",
            "目标仓位计算是否使用正确单位，是否重复对同一证券下单",
        ],
    }


def build_slippage_sensitivity(orders: dict[str, Any], end_asset_block: dict[str, Any]) -> dict[str, Any]:
    trade_amount = orders.get("成交金额合计")
    initial_capital = end_asset_block.get("initial_capital")
    end_asset = end_asset_block.get("期末资产")
    if trade_amount in (None, 0) or initial_capital in (None, 0) or end_asset is None:
        return {"breakeven_slippage_bps": None, "scenarios": [], "reason": "缺少成交金额/初始资金/期末资产"}
    profit = end_asset - initial_capital
    breakeven = profit / trade_amount * 10000.0
    scenarios = []
    for bps in (1, 3, 5, 10, 20):
        drag = trade_amount * bps / 10000.0
        adjusted_profit = profit - drag
        scenarios.append({
            "extra_slippage_bps": bps,
            "cost_drag": round(drag, 2),
            "adjusted_profit": round(adjusted_profit, 2),
            "adjusted_return_pct": round(adjusted_profit / initial_capital * 100.0, 6),
        })
    return {"breakeven_slippage_bps": round(breakeven, 6), "scenarios": scenarios}


def _failure_bucket(
    categories: dict[str, dict[str, Any]],
    examples: list[str],
    max_examples: int,
) -> dict[str, Any]:
    ordered = sorted(categories.values(), key=lambda item: item["code"])
    return {
        "total": sum(item["count"] for item in ordered),
        "categories": ordered,
        "examples": examples[:max_examples],
    }


def summarize_strategy_log(path: str | None, max_examples: int) -> dict[str, Any]:
    if not path:
        return {
            "available": False,
            "path": None,
            "encoding": None,
            "status": "unavailable",
            "normal_rejections": {"total": 0, "categories": [], "examples": []},
            "structural_failures": {"total": 0, "categories": [], "examples": []},
            "expected_followups": {"total": 0, "categories": [], "examples": []},
            "unknown_failures": {"total": 0, "categories": [], "examples": []},
        }
    absolute_path = os.path.abspath(path)
    if not os.path.isfile(absolute_path):
        result = summarize_strategy_log(None, max_examples)
        result["path"] = absolute_path
        return result

    lines, encoding = read_text_lines(absolute_path)
    buckets: dict[str, dict[str, dict[str, Any]]] = {
        "normal_rejections": {},
        "structural_failures": {},
        "expected_followups": {},
        "unknown_failures": {},
    }
    examples: dict[str, list[str]] = {name: [] for name in buckets}

    def add(bucket: str, code: str, message: str, line: str) -> None:
        item = buckets[bucket].setdefault(
            code,
            {"code": code, "message": message, "count": 0, "examples": []},
        )
        item["count"] += 1
        if len(item["examples"]) < max_examples:
            item["examples"].append(line)
        if len(examples[bucket]) < max_examples:
            examples[bucket].append(line)

    for line in lines:
        matched = False
        for bucket, patterns in (
            ("normal_rejections", NORMAL_REJECTION_PATTERNS),
            ("structural_failures", STRUCTURAL_FAILURE_PATTERNS),
            ("expected_followups", EXPECTED_FOLLOWUP_PATTERNS),
        ):
            for code, message in patterns:
                if message in line:
                    add(bucket, code, message, line)
                    matched = True
                    break
            if matched:
                break
        if matched:
            continue
        folded = line.casefold()
        if any(marker.casefold() in folded for marker in UNKNOWN_FAILURE_MARKERS):
            add("unknown_failures", "UNCLASSIFIED_LOG_FAILURE", "未分类失败/错误日志", line)

    result = {
        "available": True,
        "path": absolute_path,
        "encoding": encoding,
    }
    for name in buckets:
        result[name] = _failure_bucket(buckets[name], examples[name], max_examples)
    if result["structural_failures"]["total"]:
        result["status"] = "blocked"
    elif result["unknown_failures"]["total"]:
        result["status"] = "warning"
    else:
        result["status"] = "passed"
    return result


def build_execution_summary(
    entrust_headers: list[str],
    entrust_rows: list[list[str]],
    position_headers: list[str],
    position_rows: list[list[str]],
    detail_headers: list[str],
    detail_rows: list[list[str]],
    strategy_log: str | None,
    max_examples: int,
) -> dict[str, Any]:
    aliases = {
        "security": ("证券代码", "标的代码", "instrument_id"),
        "date": ("委托日期", "date"),
        "order_id": ("委托ID", "委托号", "order_id"),
        "status": ("委托状态", "order_status"),
        "volume": ("成交数量", "volume_traded", "成交量"),
    }
    columns = resolve_columns(entrust_headers, aliases)
    header_to_idx = {header: index for index, header in enumerate(entrust_headers)}
    direction_field = next(
        (
            name
            for name in ("买卖标记", "买卖(方向)", "买卖方向", "方向", "direction", "操作(多空)")
            if name in header_to_idx
        ),
        None,
    )

    def cell(row: list[str], label: str) -> str:
        index = columns.get(label)
        return row[index].strip() if index is not None and index < len(row) else ""

    def side(row: list[str]) -> str | None:
        if direction_field is None:
            return None
        value = row[header_to_idx[direction_field]].strip()
        if direction_field == "买卖标记":
            if value in {"0", "买入", "buy", "BUY"}:
                return "buy"
            if value in {"1", "卖出", "sell", "SELL"}:
                return "sell"
        else:
            if value in {"1", "买入", "buy", "BUY"}:
                return "buy"
            if value in {"2", "卖出", "sell", "SELL"}:
                return "sell"
        return None

    events: list[dict[str, Any]] = []
    for row_index, row in enumerate(entrust_rows):
        status = cell(row, "status")
        volume = parse_float(cell(row, "volume"))
        if status != "9" and not (volume is not None and volume > 0):
            continue
        date_value = parse_float(cell(row, "date"))
        events.append(
            {
                "row_index": row_index,
                "security": cell(row, "security"),
                "date_value": date_value,
                "day": epoch_ms_to_iso(date_value),
                "order_id": cell(row, "order_id"),
                "side": side(row),
            }
        )
    events.sort(
        key=lambda event: (
            event["date_value"] if event["date_value"] is not None else math.inf,
            event["order_id"],
            event["row_index"],
        )
    )

    detail_date_columns = resolve_columns(detail_headers, {"date": ("日期", "date")})
    detail_date_index = detail_date_columns.get("date")
    trading_days = sorted(
        {
            day
            for row in detail_rows
            if detail_date_index is not None
            and detail_date_index < len(row)
            and (day := epoch_ms_to_iso(row[detail_date_index])) is not None
        }
    )
    trading_day_index = {day: index for index, day in enumerate(trading_days)}

    open_buys: dict[str, deque[dict[str, Any]]] = {}
    holding_periods: Counter[int] = Counter()
    paired_exits = 0
    unmatched_sells: list[dict[str, Any]] = []
    for event in events:
        security = event["security"]
        if not security or event["side"] is None:
            continue
        if event["side"] == "buy":
            open_buys.setdefault(security, deque()).append(event)
            continue
        queue = open_buys.get(security)
        if not queue:
            if len(unmatched_sells) < max_examples:
                unmatched_sells.append(
                    {"security": security, "day": event["day"], "order_id": event["order_id"]}
                )
            continue
        buy = queue.popleft()
        paired_exits += 1
        buy_index = trading_day_index.get(buy["day"])
        sell_index = trading_day_index.get(event["day"])
        if buy_index is not None and sell_index is not None and sell_index >= buy_index:
            holding_periods[sell_index - buy_index] += 1

    unclosed_buy_lots = sum(len(queue) for queue in open_buys.values())
    end_date = trading_days[-1] if trading_days else None
    final_positions = fetch_final_positions(position_headers, position_rows, end_date)
    position_block = build_position_analytics(
        position_headers, position_rows, top_n=max_examples
    )
    log_failures = summarize_strategy_log(strategy_log, max_examples)
    warnings: list[str] = []
    unknown_direction_count = sum(event["side"] is None for event in events)
    if unknown_direction_count:
        warnings.append(f"{unknown_direction_count} 笔成交无法识别买卖方向")
    if paired_exits != sum(holding_periods.values()):
        warnings.append("部分已配对买卖日期不在收益明细交易日序列中，未计入持有期直方图")
    if unmatched_sells:
        warnings.append("存在无法与先前买入配对的卖出成交")
    if final_positions.get("期末持仓数") is not None and unclosed_buy_lots != final_positions.get("期末持仓数"):
        warnings.append("未配对买入批次数与期末持仓证券数不一致；以持仓 CSV 为期末持仓权威证据")
    if log_failures["structural_failures"]["total"]:
        warnings.append("策略日志存在结构性失败，必须停止收益解读并排查执行逻辑")
    elif log_failures["unknown_failures"]["total"]:
        warnings.append("策略日志存在未分类失败，需要人工复核后才能排除结构性问题")

    securities = sorted({event["security"] for event in events if event["security"]})
    return {
        "filled_orders": len(events),
        "filled_buys": sum(event["side"] == "buy" for event in events),
        "filled_sells": sum(event["side"] == "sell" for event in events),
        "direction_unknown": unknown_direction_count,
        "unique_securities": len(securities),
        "security_examples": securities[:max_examples],
        "paired_exits": paired_exits,
        "holding_period_trading_days": {
            str(days): count for days, count in sorted(holding_periods.items())
        },
        "unmatched_sells": {
            "count": sum(
                1
                for event in events
                if event["side"] == "sell"
            )
            - paired_exits,
            "examples": unmatched_sells,
        },
        "unclosed_buy_lots": unclosed_buy_lots,
        "open_positions": {
            "count": final_positions.get("期末持仓数"),
            "final_date": end_date if final_positions.get("期末持仓数") is not None else None,
            "examples": position_block.get("top_positions", [])[:max_examples]
                if final_positions.get("期末持仓数") is not None else [],
        },
        "log_failures": log_failures,
        "warnings": warnings,
    }

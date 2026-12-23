#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""ZLT 回测成交记录归因脚本。

读取结果库中的 zlt_entrust 表，自动探测字段，优先使用原生平仓盈亏，
仅在原生字段不完整时回退到 FIFO 重建，并输出稳定 JSON。
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sqlite3
from collections import defaultdict, deque
from typing import Any, Dict, Iterable, List, Optional, Tuple


ALIASES = {
    "instrument": ["证券代码", "代码", "symbol", "security", "security_code", "secu_code", "stock_code", "instrument", "instrument_id", "order_book_id"],
    "instrument_name": ["证券名称", "名称", "name", "security_name", "stock_name", "instrument_name"],
    "trade_time": ["成交时间", "交易时间", "委托时间", "datetime", "trade_time", "order_time", "created_at", "insert_time", "date", "insert_date"],
    "trade_date": ["成交日期", "交易日期", "委托日期", "trade_date", "order_date", "insert_date", "date"],
    "side": ["买卖", "买卖方向", "买卖(方向)", "买卖标记", "操作(多空)", "方向", "side", "bs", "direction", "entrust_bs", "business_name", "order_side"],
    "quantity": ["成交数量", "成交股数", "filled_quantity", "filled_qty", "volume_traded", "deal_amount", "deal_qty", "volume", "quantity", "amount"],
    "price": ["成交价格", "成交均价", "traded_price", "deal_price", "filled_price", "avg_price", "price", "order_price"],
    "turnover": ["成交金额", "成交额", "trade_amount", "turnover", "trade_value", "filled_value", "deal_value", "order_value"],
    "commission": ["佣金", "手续费", "commission", "fee", "order_commission"],
    "tax": ["印花税", "tax", "stamp_tax"],
    "transfer_fee": ["过户费", "transfer_fee", "other_fee", "misc_fee"],
    "status": ["状态", "委托状态", "成交状态", "status", "order_status", "entrust_status"],
    "order_id": ["订单编号", "委托编号", "order_id", "entrust_no", "entrust_id"],
    "closed_pnl": ["平仓盈亏", "closed_pnl", "realized_pnl", "close_pnl", "closing_pnl"],
}


def norm_name(name: str) -> str:
    return str(name).strip().lower().replace(" ", "").replace("_", "")


def map_fields(columns: Iterable[str]) -> Dict[str, str]:
    by_norm = {norm_name(c): c for c in columns}
    result: Dict[str, str] = {}
    for field, aliases in ALIASES.items():
        for alias in aliases:
            hit = by_norm.get(norm_name(alias))
            if hit:
                result[field] = hit
                break
    return result


def to_float(value: Any, default: float = 0.0) -> float:
    if value is None:
        return default
    if isinstance(value, (int, float)):
        if math.isnan(float(value)):
            return default
        return float(value)
    text = str(value).strip().replace(",", "").replace("元", "").replace("股", "")
    if text in ("", "--", "None", "null", "nan"):
        return default
    try:
        return float(text)
    except (ValueError, TypeError):
        return default


def to_optional_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        return None if math.isnan(number) else number
    text = str(value).strip().replace(",", "").replace("元", "").replace("股", "")
    if text in ("", "--", "None", "null", "nan"):
        return None
    try:
        number = float(text)
        return None if math.isnan(number) else number
    except (ValueError, TypeError):
        return None


def normalize_side(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = str(value).strip()
    lower = text.lower()
    if any(token in text for token in ["买", "申购"]):
        return "buy"
    if any(token in text for token in ["卖", "赎回"]):
        return "sell"
    if lower in {"buy", "b", "long", "open_buy"}:
        return "buy"
    if lower in {"sell", "s", "short", "close_sell"}:
        return "sell"
    try:
        number = float(text)
        if number == 1:
            return "buy"
        if number in (2, -1):
            return "sell"
    except (ValueError, TypeError):
        return None
    return None


def is_filled_status(value: Any) -> Optional[bool]:
    if value is None:
        return None
    text = str(value).strip().lower()
    if text == "":
        return None
    if text in {"3", "7", "8"} or any(token in text for token in ["撤", "废", "拒", "cancel", "reject", "未成"]):
        return False
    if text in {"9", "6"} or any(token in text for token in ["成交", "已成", "filled", "done", "success"]):
        return True
    return None


def row_get(row: sqlite3.Row, fmap: Dict[str, str], field: str, default: Any = None) -> Any:
    col = fmap.get(field)
    if not col:
        return default
    return row[col]


def sort_key(value: Any) -> Tuple[float, str]:
    """Return a stable sortable key for ZLT millisecond timestamps or text dates."""
    if value is None:
        return (0.0, "")
    text = str(value).strip()
    try:
        number = float(text.replace(",", ""))
        if not math.isnan(number):
            return (number, text)
    except (ValueError, TypeError):
        pass
    return (0.0, text)


def event_date_key(value: Any) -> float:
    return sort_key(value)[0]


def round_money(value: float) -> float:
    return round(float(value), 4)


def trade_record(row: sqlite3.Row, fmap: Dict[str, str]) -> Dict[str, Any]:
    qty = abs(to_float(row_get(row, fmap, "quantity")))
    price = to_float(row_get(row, fmap, "price"))
    turnover = abs(to_float(row_get(row, fmap, "turnover")))
    if turnover == 0 and qty and price:
        turnover = abs(qty * price)
    commission = abs(to_float(row_get(row, fmap, "commission")))
    tax = abs(to_float(row_get(row, fmap, "tax")))
    transfer_fee = abs(to_float(row_get(row, fmap, "transfer_fee")))
    side_raw = row_get(row, fmap, "side")
    trade_date = row_get(row, fmap, "trade_date", row_get(row, fmap, "trade_time", ""))
    return {
        "instrument": str(row_get(row, fmap, "instrument", "UNKNOWN") or "UNKNOWN"),
        "instrument_name": str(row_get(row, fmap, "instrument_name", "") or ""),
        "trade_time": str(row_get(row, fmap, "trade_time", "") or ""),
        "trade_date": trade_date,
        "sort_key": sort_key(row_get(row, fmap, "trade_time", trade_date)),
        "side": normalize_side(side_raw),
        "side_raw": side_raw,
        "quantity": qty,
        "price": price,
        "turnover": turnover,
        "commission": commission,
        "tax": tax,
        "transfer_fee": transfer_fee,
        "total_cost": commission + tax + transfer_fee,
        "status_raw": row_get(row, fmap, "status"),
        "order_id": str(row_get(row, fmap, "order_id", "") or ""),
        "native_closed_pnl": to_optional_float(row_get(row, fmap, "closed_pnl")),
    }


def detect_quantity_actions(conn: sqlite3.Connection, trades: List[Dict[str, Any]]) -> Tuple[Dict[str, List[Dict[str, Any]]], List[str]]:
    """Detect high-confidence split/bonus/consolidation events from daily positions.

    ZLT result DBs usually do not persist explicit dividend/split tables. This
    detector only handles quantity-style corporate actions where position quantity
    changes while market value remains roughly continuous. Cash dividends and
    rights issues are intentionally not inferred.
    """
    warnings: List[str] = []
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
    if "zlt_daily_position_profit" not in tables:
        return {}, ["结果库缺少 zlt_daily_position_profit，无法自动检测拆分/送转/合股。"]

    pcols = [r[1] for r in conn.execute("PRAGMA table_info(zlt_daily_position_profit)").fetchall()]
    required = {"instrument_id", "date", "quantity", "close_price", "market_value"}
    if not required.issubset(set(pcols)):
        return {}, ["zlt_daily_position_profit 字段不足，无法自动检测拆分/送转/合股。"]

    daily_trade_qty: Dict[Tuple[str, float], Dict[str, float]] = defaultdict(lambda: {"buy": 0.0, "sell": 0.0})
    for trade in trades:
        inst = trade.get("instrument")
        date_key = event_date_key(trade.get("trade_date"))
        if not inst or not date_key:
            continue
        side = trade.get("side")
        if side in ("buy", "sell"):
            daily_trade_qty[(inst, date_key)][side] += to_float(trade.get("quantity"))

    rows = conn.execute(
        "SELECT instrument_id, date, quantity, close_price, market_value "
        "FROM zlt_daily_position_profit ORDER BY instrument_id, date"
    ).fetchall()
    by_inst: Dict[str, List[sqlite3.Row]] = defaultdict(list)
    for row in rows:
        by_inst[str(row["instrument_id"] or "")].append(row)

    actions: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for inst, items in by_inst.items():
        prev: Optional[sqlite3.Row] = None
        for row in items:
            if prev is None:
                prev = row
                continue
            prev_qty = to_float(prev["quantity"])
            actual_qty = to_float(row["quantity"])
            if prev_qty <= 0 or actual_qty <= 0:
                prev = row
                continue
            date_key = event_date_key(row["date"])
            flow = daily_trade_qty.get((inst, date_key), {"buy": 0.0, "sell": 0.0})
            pre_trade_actual_qty = actual_qty - flow.get("buy", 0.0) + flow.get("sell", 0.0)
            if pre_trade_actual_qty <= 0:
                prev = row
                continue
            ratio = pre_trade_actual_qty / prev_qty
            if abs(ratio - 1.0) < 0.05:
                prev = row
                continue
            rounded_ratio = round(ratio)
            if rounded_ratio >= 2 and abs(ratio - rounded_ratio) <= 0.03 * rounded_ratio:
                ratio = float(rounded_ratio)
            elif ratio > 0 and ratio < 1:
                inverse = round(1.0 / ratio)
                if inverse >= 2 and abs((1.0 / ratio) - inverse) <= 0.03 * inverse:
                    ratio = 1.0 / inverse

            prev_price = to_float(prev["close_price"])
            curr_price = to_float(row["close_price"])
            prev_mv = to_float(prev["market_value"])
            curr_mv_pre_trade = pre_trade_actual_qty * curr_price if curr_price else 0.0
            price_ok = prev_price > 0 and curr_price > 0 and abs((prev_price / curr_price) - ratio) <= max(0.15, 0.08 * abs(ratio))
            value_ok = prev_mv > 0 and curr_mv_pre_trade > 0 and abs(curr_mv_pre_trade - prev_mv) / prev_mv <= 0.15
            if price_ok and value_ok:
                action_type = "quantity_split" if ratio > 1 else "quantity_consolidation"
                actions[inst].append({
                    "instrument": inst,
                    "date": row["date"],
                    "ratio": round_money(ratio),
                    "type": action_type,
                    "confidence": "high",
                    "prev_quantity": round_money(prev_qty),
                    "actual_quantity": round_money(actual_qty),
                    "pre_trade_actual_quantity": round_money(pre_trade_actual_qty),
                    "buy_quantity_on_date": round_money(flow.get("buy", 0.0)),
                    "sell_quantity_on_date": round_money(flow.get("sell", 0.0)),
                    "prev_close_price": round_money(prev_price),
                    "current_close_price": round_money(curr_price),
                    "prev_market_value": round_money(prev_mv),
                    "pre_trade_market_value": round_money(curr_mv_pre_trade),
                })
            else:
                warnings.append(
                    f"{inst} 在 {row['date']} 附近出现数量跳变 ratio={ratio:.4f}，但价格/市值验证不足；未自动调整 FIFO。"
                )
            prev = row
    return dict(actions), warnings


def fifo_attribute(trades: List[Dict[str, Any]], corporate_actions: Optional[Dict[str, List[Dict[str, Any]]]] = None) -> Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]], List[str]]:
    lots: Dict[str, deque] = defaultdict(deque)
    inst_stats: Dict[str, Dict[str, Any]] = {}
    closed_trades: List[Dict[str, Any]] = []
    warnings: List[str] = []
    actions_by_inst = corporate_actions or {}
    action_index: Dict[str, int] = defaultdict(int)

    def stat(inst: str, name: str) -> Dict[str, Any]:
        if inst not in inst_stats:
            inst_stats[inst] = {
                "instrument": inst,
                "instrument_name": name,
                "buy_turnover": 0.0,
                "sell_turnover": 0.0,
                "gross_turnover": 0.0,
                "total_cost": 0.0,
                "realized_pnl": 0.0,
                "buy_quantity": 0.0,
                "sell_quantity": 0.0,
                "open_quantity": 0.0,
                "trade_count": 0,
                "corporate_action_count": 0,
                "corporate_actions": [],
            }
        if name and not inst_stats[inst].get("instrument_name"):
            inst_stats[inst]["instrument_name"] = name
        return inst_stats[inst]

    def apply_due_actions(inst: str, current_date_key: float) -> None:
        actions = actions_by_inst.get(inst, [])
        idx = action_index[inst]
        while idx < len(actions) and event_date_key(actions[idx].get("date")) <= current_date_key:
            action = actions[idx]
            ratio = to_float(action.get("ratio"), 1.0)
            if ratio > 0 and abs(ratio - 1.0) > 1e-9:
                for lot in lots[inst]:
                    lot["qty"] *= ratio
                    lot["unit_cost"] /= ratio
                s = stat(inst, "")
                s["corporate_action_count"] += 1
                s["corporate_actions"].append(action)
            idx += 1
        action_index[inst] = idx

    for trade in trades:
        inst = trade["instrument"]
        apply_due_actions(inst, event_date_key(trade.get("trade_date")))
        side = trade["side"]
        qty = trade["quantity"]
        turnover = trade["turnover"]
        cost = trade["total_cost"]
        s = stat(inst, trade.get("instrument_name", ""))
        s["gross_turnover"] += turnover
        s["total_cost"] += cost
        s["trade_count"] += 1

        if side == "buy":
            s["buy_turnover"] += turnover
            s["buy_quantity"] += qty
            unit_cost = (turnover + cost) / qty if qty else 0.0
            lots[inst].append({"qty": qty, "unit_cost": unit_cost})
        elif side == "sell":
            s["sell_turnover"] += turnover
            s["sell_quantity"] += qty
            remaining = qty
            matched_cost = 0.0
            while remaining > 1e-9 and lots[inst]:
                lot = lots[inst][0]
                take = min(remaining, lot["qty"])
                matched_cost += take * lot["unit_cost"]
                lot["qty"] -= take
                remaining -= take
                if lot["qty"] <= 1e-9:
                    lots[inst].popleft()
            if remaining > 1e-9:
                warnings.append(f"{inst} 存在卖出数量超过可匹配 FIFO 持仓的记录，超出数量 {remaining:.4f}")
            matched_ratio = (qty - remaining) / qty if qty else 0.0
            realized = turnover * matched_ratio - cost - matched_cost
            s["realized_pnl"] += realized
            closed = dict(trade)
            closed["matched_quantity"] = qty - remaining
            closed["matched_cost"] = matched_cost
            closed["realized_pnl"] = realized
            closed["pnl_source"] = "fifo_fallback"
            closed_trades.append(closed)

    for inst, q in lots.items():
        open_qty = sum(lot["qty"] for lot in q)
        if inst in inst_stats:
            inst_stats[inst]["open_quantity"] = open_qty

    return closed_trades, inst_stats, warnings


def native_attribute(
    trades: List[Dict[str, Any]],
    corporate_actions: Optional[Dict[str, List[Dict[str, Any]]]] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]], List[str]]:
    """Use native closed PnL while retaining FIFO-based open-inventory evidence."""
    _, inst_stats, warnings = fifo_attribute(trades, corporate_actions)
    for item in inst_stats.values():
        item["realized_pnl"] = 0.0

    closed_trades: List[Dict[str, Any]] = []
    for trade in trades:
        if trade.get("side") != "sell":
            continue
        realized = trade.get("native_closed_pnl")
        if realized is None:
            raise ValueError("native_attribute requires complete closed PnL on sell rows")
        inst_stats[trade["instrument"]]["realized_pnl"] += realized
        closed = dict(trade)
        closed["matched_quantity"] = trade.get("quantity", 0.0)
        closed["matched_cost"] = None
        closed["realized_pnl"] = realized
        closed["pnl_source"] = "native_closed_pnl"
        closed_trades.append(closed)
    return closed_trades, inst_stats, warnings


def top(items: List[Dict[str, Any]], key: str, n: int, reverse: bool = True) -> List[Dict[str, Any]]:
    return sorted(items, key=lambda x: to_float(x.get(key)), reverse=reverse)[:n]


def compact_inst(item: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "instrument": item.get("instrument"),
        "instrument_name": item.get("instrument_name", ""),
        "buy_turnover": round_money(item.get("buy_turnover", 0)),
        "sell_turnover": round_money(item.get("sell_turnover", 0)),
        "gross_turnover": round_money(item.get("gross_turnover", 0)),
        "total_cost": round_money(item.get("total_cost", 0)),
        "net_pnl": round_money(item.get("realized_pnl", 0)),
        "realized_pnl": round_money(item.get("realized_pnl", 0)),
        "open_quantity": round_money(item.get("open_quantity", 0)),
        "trade_count": int(item.get("trade_count", 0)),
        "corporate_action_count": int(item.get("corporate_action_count", 0)),
    }


def compact_trade(item: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "trade_time": item.get("trade_time", ""),
        "instrument": item.get("instrument"),
        "instrument_name": item.get("instrument_name", ""),
        "side": item.get("side"),
        "quantity": round_money(item.get("quantity", 0)),
        "matched_quantity": round_money(item.get("matched_quantity", 0)),
        "price": round_money(item.get("price", 0)),
        "turnover": round_money(item.get("turnover", 0)),
        "total_cost": round_money(item.get("total_cost", 0)),
        "realized_pnl": round_money(item.get("realized_pnl", 0)),
        "pnl_source": item.get("pnl_source", ""),
        "order_id": item.get("order_id", ""),
    }


def compact_action(item: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "instrument": item.get("instrument"),
        "date": item.get("date"),
        "type": item.get("type"),
        "ratio": round_money(item.get("ratio", 0)),
        "confidence": item.get("confidence", ""),
        "prev_quantity": round_money(item.get("prev_quantity", 0)),
        "pre_trade_actual_quantity": round_money(item.get("pre_trade_actual_quantity", 0)),
        "buy_quantity_on_date": round_money(item.get("buy_quantity_on_date", 0)),
        "sell_quantity_on_date": round_money(item.get("sell_quantity_on_date", 0)),
        "prev_close_price": round_money(item.get("prev_close_price", 0)),
        "current_close_price": round_money(item.get("current_close_price", 0)),
        "prev_market_value": round_money(item.get("prev_market_value", 0)),
        "pre_trade_market_value": round_money(item.get("pre_trade_market_value", 0)),
    }


def analyze(db_path: str, top_n: int) -> Dict[str, Any]:
    if not os.path.exists(db_path):
        raise FileNotFoundError(db_path)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
        if "zlt_entrust" not in tables:
            raise RuntimeError("结果库中不存在 zlt_entrust 表")
        columns = [r[1] for r in conn.execute("PRAGMA table_info(zlt_entrust)").fetchall()]
        fmap = map_fields(columns)
        warnings: List[str] = []
        required = ["instrument", "side", "quantity"]
        missing = [f for f in required if f not in fmap]
        if "price" not in fmap and "turnover" not in fmap:
            missing.append("price_or_turnover")

        rows = conn.execute("SELECT * FROM zlt_entrust").fetchall()
        entrust_rows = len(rows)
        records = [trade_record(r, fmap) for r in rows]

        side_col = fmap.get("side")
        if side_col:
            side_values = {str(r[side_col]) for r in rows if r[side_col] is not None}
            if side_col.lower() == "order_side" and len(side_values) == 1 and "1" in side_values:
                warnings.append("仅检测到 order_side 且全表恒为 1，方向字段可能不可用；盈亏归因可能降级。")

        effective: List[Dict[str, Any]] = []
        cancel_or_unfilled = 0
        for rec in records:
            filled_status = is_filled_status(rec.get("status_raw"))
            if rec["quantity"] <= 0 or rec["turnover"] <= 0:
                cancel_or_unfilled += 1
                continue
            if filled_status is False:
                cancel_or_unfilled += 1
                continue
            effective.append(rec)

        sides = {r.get("side") for r in effective}
        if None in sides:
            warnings.append("部分成交记录无法识别买卖方向。")
        constant_order_side = bool(
            side_col
            and side_col.lower() == "order_side"
            and len({str(r[side_col]) for r in rows if r[side_col] is not None}) == 1
        )
        side_reliable = "side" in fmap and None not in sides and not constant_order_side
        sell_records = [r for r in effective if r.get("side") == "sell"]
        native_populated_sell_rows = sum(1 for r in sell_records if r.get("native_closed_pnl") is not None)
        native_complete = bool(sell_records) and side_reliable and native_populated_sell_rows == len(sell_records)
        can_compute_fifo = not missing and side_reliable and "buy" in sides and "sell" in sides

        if native_complete:
            pnl_method = "native_closed_pnl"
            degraded_reason = ""
        elif can_compute_fifo:
            pnl_method = "fifo_fallback"
            if "closed_pnl" not in fmap:
                degraded_reason = "结果库缺少原生平仓盈亏字段，已降级为 FIFO 重建"
            else:
                degraded_reason = (
                    f"原生平仓盈亏仅覆盖 {native_populated_sell_rows}/{len(sell_records)} 条有效卖出记录，"
                    "已降级为 FIFO 重建"
                )
        else:
            pnl_method = "unavailable"
            if missing:
                degraded_reason = "缺少关键字段：" + ", ".join(missing)
            else:
                degraded_reason = "方向字段或买卖记录不足，无法可靠计算已实现盈亏"

        closed_trades: List[Dict[str, Any]] = []
        inst_stats: Dict[str, Dict[str, Any]] = {}
        fifo_warnings: List[str] = []
        corporate_actions: Dict[str, List[Dict[str, Any]]] = {}
        corporate_action_warnings: List[str] = []
        can_compute_pnl = pnl_method in ("native_closed_pnl", "fifo_fallback")
        if can_compute_pnl:
            corporate_actions, corporate_action_warnings = detect_quantity_actions(conn, effective)
            warnings.extend(corporate_action_warnings)
            effective_sorted = sorted(effective, key=lambda x: x.get("sort_key") or (0.0, ""))
            if pnl_method == "native_closed_pnl":
                closed_trades, inst_stats, fifo_warnings = native_attribute(effective_sorted, corporate_actions)
            else:
                closed_trades, inst_stats, fifo_warnings = fifo_attribute(effective_sorted, corporate_actions)
            warnings.extend(fifo_warnings)
        else:
            for rec in effective:
                inst = rec["instrument"]
                item = inst_stats.setdefault(inst, {
                    "instrument": inst,
                    "instrument_name": rec.get("instrument_name", ""),
                    "buy_turnover": 0.0,
                    "sell_turnover": 0.0,
                    "gross_turnover": 0.0,
                    "total_cost": 0.0,
                    "realized_pnl": 0.0,
                    "open_quantity": 0.0,
                    "trade_count": 0,
                })
                item["gross_turnover"] += rec["turnover"]
                item["total_cost"] += rec["total_cost"]
                item["trade_count"] += 1
                if rec.get("side") == "buy":
                    item["buy_turnover"] += rec["turnover"]
                elif rec.get("side") == "sell":
                    item["sell_turnover"] += rec["turnover"]

        inst_list = [compact_inst(v) for v in inst_stats.values()]
        closed_list = [compact_trade(v) for v in closed_trades]
        summary = {
            "gross_turnover": round_money(sum(r["turnover"] for r in effective)),
            "buy_turnover": round_money(sum(r["turnover"] for r in effective if r.get("side") == "buy")),
            "sell_turnover": round_money(sum(r["turnover"] for r in effective if r.get("side") == "sell")),
            "total_cost": round_money(sum(r["total_cost"] for r in effective)),
            "realized_pnl": round_money(sum(i.get("realized_pnl", 0) for i in inst_stats.values()) if can_compute_pnl else 0),
            "pnl_method": pnl_method,
            "open_positions_count": sum(1 for i in inst_stats.values() if abs(i.get("open_quantity", 0)) > 1e-9),
            "corporate_actions_detected_count": sum(len(v) for v in corporate_actions.values()),
            "dividend_income_status": "not_recorded_in_backtest_db",
        }
        action_list = [compact_action(a) for items in corporate_actions.values() for a in items]
        return {
            "db_path": os.path.abspath(db_path),
            "script_used": True,
            "pnl_method": pnl_method,
            "schema": {
                "table": "zlt_entrust",
                "columns": columns,
                "field_map": fmap,
                "warnings": warnings,
            },
            "validation": {
                "entrust_rows": entrust_rows,
                "effective_trade_rows": len(effective),
                "cancel_or_unfilled_rows": cancel_or_unfilled,
                "can_compute_pnl": can_compute_pnl,
                "can_compute_fifo_pnl": can_compute_fifo,
                "degraded_reason": degraded_reason,
                "native_closed_pnl_field": fmap.get("closed_pnl"),
                "relevant_sell_rows": len(sell_records),
                "native_closed_pnl_populated_sell_rows": native_populated_sell_rows,
                "native_closed_pnl_fee_inclusion": "unknown",
                "fee_treatment": "手续费、印花税和过户费单独汇总；不推断原生平仓盈亏是否已包含费用。",
                "corporate_action_adjustment": "auto_detect_quantity_actions_from_positions" if corporate_actions else "none_detected",
                "dividend_income_status": "分红金额未在当前回测结果库中显式记录，未计入当前归因口径。",
            },
            "limitations": [
                "原生平仓盈亏是否包含手续费未知；各项费用始终单独列示，不做二次扣减。",
                "FIFO 仅在原生平仓盈亏缺失或不完整时使用，属于降级重建口径。",
                "数量型拆分、送转、合股只在持仓表证据充分时调整；现金分红和配股不做推断。",
            ],
            "summary": summary,
            "corporate_actions_detected": sorted(action_list, key=lambda x: (str(x.get("instrument")), event_date_key(x.get("date")))),
            "adjustment_warnings": corporate_action_warnings,
            "top_instruments_by_net_pnl": top(inst_list, "net_pnl", top_n, True),
            "top_instruments_by_loss": top(inst_list, "net_pnl", top_n, False),
            "top_instruments_by_commission": top(inst_list, "total_cost", top_n, True),
            "top_winning_trades": top(closed_list, "realized_pnl", top_n, True),
            "top_losing_trades": top(closed_list, "realized_pnl", top_n, False),
        }
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="ZLT zlt_entrust trade attribution")
    parser.add_argument("--db", required=True, help="ZLT 回测结果 SQLite 数据库路径")
    parser.add_argument("--top-n", type=int, default=10, help="Top N 条数，默认 10")
    parser.add_argument("--pretty", action="store_true", help="格式化 JSON 输出")
    parser.add_argument("--unicode-output", action="store_true", help="直接输出中文；默认使用 ASCII 转义以规避 Windows 控制台乱码")
    args = parser.parse_args()
    result = analyze(args.db, max(1, args.top_n))
    if args.unicode_output:
        try:
            import sys
            sys.stdout.reconfigure(encoding="utf-8")
        except (OSError, AttributeError):
            pass
    print(json.dumps(result, ensure_ascii=not args.unicode_output, indent=2 if args.pretty else None))


if __name__ == "__main__":
    main()

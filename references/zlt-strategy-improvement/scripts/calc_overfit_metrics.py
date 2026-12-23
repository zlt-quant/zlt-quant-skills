#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""计算 ZLT 回测 CSV 的过拟合检测基础指标。"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import statistics
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple


DATE_COLS = ["date", "trade_date", "trading_date", "datetime", "time", "日期", "交易日期", "时间"]
EQUITY_COLS = ["total_value", "portfolio_value", "asset", "assets", "net_asset", "nav", "total_asset", "equity", "capital", "累计净值", "总资产", "资产", "权益", "净值"]
RETURN_COLS = ["daily_return", "returns", "return", "profit_rate", "yield", "日收益率", "收益率"]
BENCH_COLS = ["benchmark", "benchmark_return", "bench_return", "benchmark_returns", "基准收益", "基准收益率"]
CUMULATIVE_BENCH_COLS = {"基准收益", "benchmark_profit", "cumulative_benchmark_return"}
FEE_COLS = ["commission", "fee", "cost", "trade_cost", "total_fee", "手续费", "费用", "成本"]
STATUS_COLS = ["委托状态", "成交状态", "状态", "status", "order_status", "entrust_status"]
FILLED_QTY_COLS = ["成交数量", "成交股数", "filled_quantity", "filled_qty", "volume_traded", "deal_amount", "deal_qty"]
SEC_COLS = ["security", "symbol", "code", "stock", "order_book_id", "证券代码", "标的", "代码"]
PNL_COLS = ["pnl", "profit", "position_profit", "realized_pnl", "收益", "盈亏", "持仓收益"]
BEIJING_TZ = timezone(timedelta(hours=8))
DATE_FORMATS: Tuple[Tuple[str, int], ...] = (
    ("%Y-%m-%d %H:%M:%S", 19),
    ("%Y/%m/%d %H:%M:%S", 19),
    ("%Y-%m-%d", 10),
    ("%Y/%m/%d", 10),
    ("%Y%m%d", 8),
)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")


def read_csv_rows(path: Optional[str]) -> Tuple[List[Dict[str, str]], List[str]]:
    if not path:
        return [], []
    for enc in ["utf-8-sig", "utf-8", "gb18030", "gbk"]:
        try:
            with open(path, "r", encoding=enc, newline="") as f:
                content = f.read()
            if "\ufffd" in content:
                continue
            reader = csv.DictReader(content.splitlines())
            rows = list(reader)
            return rows, list(reader.fieldnames or [])
        except (OSError, UnicodeError, csv.Error):
            continue
    raise RuntimeError(f"无法读取 CSV: {path}")


def norm(name: str) -> str:
    return str(name).strip().lower().replace(" ", "_")


def find_col(columns: Sequence[str], candidates: Sequence[str]) -> Optional[str]:
    by_norm = {norm(c): c for c in columns}
    for cand in candidates:
        if norm(cand) in by_norm:
            return by_norm[norm(cand)]
    for col in columns:
        n = norm(col)
        for cand in candidates:
            if norm(cand) in n:
                return col
    return None


def to_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    s = str(value).strip().replace(",", "")
    if not s or s.lower() in {"nan", "none", "null", "--"}:
        return None
    try:
        return float(s[:-1]) / 100.0 if s.endswith("%") else float(s)
    except ValueError:
        return None


def to_date(value: Any) -> Optional[datetime]:
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    try:
        numeric = float(s)
        if numeric >= 1e11:
            return datetime.fromtimestamp(numeric / 1000.0, BEIJING_TZ).replace(tzinfo=None)
    except (ValueError, OverflowError, OSError):
        pass
    for fmt, expected_len in DATE_FORMATS:
        try:
            return datetime.strptime(s[:expected_len], fmt)
        except ValueError:
            pass
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def max_drawdown(values: Sequence[float]) -> Optional[float]:
    if not values:
        return None
    peak = values[0]
    mdd = 0.0
    for v in values:
        peak = max(peak, v)
        if peak:
            mdd = min(mdd, v / peak - 1.0)
    return mdd


def returns_from_equity(equity: Sequence[float]) -> List[float]:
    return [cur / prev - 1.0 for prev, cur in zip(equity[:-1], equity[1:]) if prev and prev > 0]


def ann_return(total_return: Optional[float], days: int) -> Optional[float]:
    if total_return is None or days <= 0 or total_return <= -1:
        return None
    return (1.0 + total_return) ** (365.0 / days) - 1.0


def ann_vol(returns: Sequence[float]) -> Optional[float]:
    return statistics.stdev(returns) * math.sqrt(252.0) if len(returns) >= 2 else None


def sharpe(returns: Sequence[float]) -> Optional[float]:
    if len(returns) < 2:
        return None
    sd = statistics.stdev(returns)
    return statistics.mean(returns) / sd * math.sqrt(252.0) if sd else None


def safe_div(a: Optional[float], b: Optional[float]) -> Optional[float]:
    return None if a is None or b in (None, 0) else a / b


def monthly_concentration(dates: Sequence[datetime], returns: Sequence[float]) -> Optional[float]:
    if not dates or not returns:
        return None
    by_month: Dict[str, float] = defaultdict(float)
    for dt, ret in zip(dates[-len(returns):], returns):
        by_month[dt.strftime("%Y-%m")] += ret
    positives = sorted([v for v in by_month.values() if v > 0], reverse=True)
    total = sum(positives)
    if total <= 0:
        return None
    top_n = max(1, math.ceil(len(positives) * 0.2))
    return sum(positives[:top_n]) / total


def summarize_profit(rows: List[Dict[str, str]], columns: List[str]) -> Dict[str, Any]:
    gaps: List[str] = []
    date_col = find_col(columns, DATE_COLS)
    equity_col = find_col(columns, EQUITY_COLS)
    ret_col = find_col(columns, RETURN_COLS)
    bench_col = find_col(columns, BENCH_COLS)
    dates = [d for d in (to_date(r.get(date_col)) for r in rows) if d] if date_col else []
    equity = [v for v in (to_float(r.get(equity_col)) for r in rows) if v is not None] if equity_col else []
    if not equity_col:
        gaps.append("未识别资金曲线/净值字段，无法计算累计收益和最大回撤")
    returns = returns_from_equity(equity) if len(equity) >= 2 else ([v for v in (to_float(r.get(ret_col)) for r in rows) if v is not None] if ret_col else [])
    if not returns:
        gaps.append("未识别日收益字段，且资金曲线不足，无法计算夏普和波动率")
    bench_raw_cells = [str(r.get(bench_col)).strip() for r in rows if bench_col and r.get(bench_col) is not None and str(r.get(bench_col)).strip()] if bench_col else []
    bench_returns = [v for v in (to_float(cell) for cell in bench_raw_cells) if v is not None]
    total_return = equity[-1] / equity[0] - 1.0 if len(equity) >= 2 and equity[0] else None
    if total_return is None and returns:
        nav = 1.0
        for r in returns:
            nav *= 1 + r
        total_return = nav - 1.0
    days = max(1, (dates[-1] - dates[0]).days) if len(dates) >= 2 else max(1, int(len(returns) * 365 / 252)) if returns else 0
    bench_total = None
    if bench_returns:
        is_cumulative_pct = bench_col is not None and norm(bench_col) in CUMULATIVE_BENCH_COLS
        if is_cumulative_pct:
            last_cell = bench_raw_cells[-1]
            bench_total = bench_returns[-1] if last_cell.endswith("%") else bench_returns[-1] / 100.0
        else:
            nav = 1.0
            for r in bench_returns:
                nav *= 1 + r
            bench_total = nav - 1.0
    mdd = max_drawdown(equity)
    ar = ann_return(total_return, days)
    return {
        "row_count": len(rows),
        "columns_detected": {"date": date_col, "equity": equity_col, "return": ret_col, "benchmark_return": bench_col},
        "period": {"start": dates[0].strftime("%Y-%m-%d") if dates else None, "end": dates[-1].strftime("%Y-%m-%d") if dates else None, "calendar_days": days or None},
        "metrics": {
            "total_return": total_return,
            "annualized_return": ar,
            "benchmark_total_return": bench_total,
            "excess_total_return": total_return - bench_total if total_return is not None and bench_total is not None else None,
            "max_drawdown": mdd,
            "annualized_volatility": ann_vol(returns),
            "sharpe": sharpe(returns),
            "calmar": safe_div(ar, abs(mdd) if mdd is not None else None),
            "monthly_positive_return_concentration_top20pct": monthly_concentration(dates, returns),
        },
        "evidence_gaps": gaps,
    }


def _is_filled_entrust_row(row: Dict[str, str], status_col: Optional[str], filled_qty_col: Optional[str]) -> bool:
    if filled_qty_col is not None:
        qty = to_float(row.get(filled_qty_col))
        if qty is not None:
            return qty > 0
    if status_col is not None:
        raw = str(row.get(status_col) or "").strip().lower()
        if raw:
            if raw in {"9", "6"} or any(token in raw for token in ("成交", "已成", "filled", "done")):
                return True
            if raw in {"3", "7", "8"} or any(token in raw for token in ("撤", "废", "拒", "cancel", "reject", "未成")):
                return False
    return True


def summarize_entrust(rows: List[Dict[str, str]], columns: List[str]) -> Dict[str, Any]:
    fee_col = find_col(columns, FEE_COLS)
    sec_col = find_col(columns, SEC_COLS)
    status_col = find_col(columns, STATUS_COLS)
    filled_qty_col = find_col(columns, FILLED_QTY_COLS)
    effective_rows = [r for r in rows if _is_filled_entrust_row(r, status_col, filled_qty_col)] if (status_col or filled_qty_col) else rows
    fees = [v for v in (to_float(r.get(fee_col)) for r in effective_rows) if v is not None] if fee_col else []
    secs = {str(r.get(sec_col)).strip() for r in effective_rows if sec_col and str(r.get(sec_col)).strip()}
    gaps = []
    if not fee_col:
        gaps.append("未识别手续费/成本字段，无法计算交易成本")
    if not sec_col:
        gaps.append("未识别证券代码字段，无法统计交易标的数量")
    return {
        "row_count": len(rows),
        "filled_row_count": len(effective_rows),
        "columns_detected": {"fee": fee_col, "security": sec_col, "status": status_col, "filled_quantity": filled_qty_col},
        "metrics": {
            "entrust_or_trade_count": len(effective_rows),
            "unique_security_count": len(secs) if sec_col else None,
            "total_fee": sum(fees) if fees else None,
            "avg_fee_per_record": statistics.mean(fees) if fees else None,
        },
        "evidence_gaps": gaps,
    }


def summarize_position(rows: List[Dict[str, str]], columns: List[str]) -> Dict[str, Any]:
    sec_col = find_col(columns, SEC_COLS)
    pnl_col = find_col(columns, PNL_COLS)
    date_col = find_col(columns, DATE_COLS)
    pnl_by_sec: Dict[str, float] = defaultdict(float)
    if sec_col and pnl_col:
        if date_col:
            latest_by_sec: Dict[str, Tuple[Optional[datetime], int, float]] = {}
            for idx, row in enumerate(rows):
                sec = str(row.get(sec_col)).strip()
                pnl = to_float(row.get(pnl_col))
                if not sec or pnl is None:
                    continue
                dt = to_date(row.get(date_col))
                prev = latest_by_sec.get(sec)
                if prev is None or (dt is not None and (prev[0] is None or dt >= prev[0])) or (dt is None and prev[0] is None and idx >= prev[1]):
                    latest_by_sec[sec] = (dt, idx, pnl)
            for sec, (_, _, pnl) in latest_by_sec.items():
                pnl_by_sec[sec] = pnl
        else:
            for row in rows:
                sec = str(row.get(sec_col)).strip()
                pnl = to_float(row.get(pnl_col))
                if sec and pnl is not None:
                    pnl_by_sec[sec] += pnl
    positives = sorted([v for v in pnl_by_sec.values() if v > 0], reverse=True)
    total = sum(positives)
    gaps = []
    if not sec_col:
        gaps.append("未识别持仓证券代码字段，无法计算标的收益集中度")
    if not pnl_col:
        gaps.append("未识别持仓盈亏字段，无法计算标的收益贡献")
    return {"row_count": len(rows), "columns_detected": {"security": sec_col, "pnl": pnl_col}, "metrics": {"unique_position_security_count": len(pnl_by_sec) if pnl_by_sec else None, "top1_positive_pnl_concentration": positives[0] / total if total > 0 and positives else None, "top5_positive_pnl_concentration": sum(positives[:5]) / total if total > 0 and positives else None}, "evidence_gaps": gaps}


def main() -> None:
    parser = argparse.ArgumentParser(description="计算 ZLT 回测 CSV 的过拟合检测基础指标")
    parser.add_argument("--profit", help="profit/detail CSV 路径")
    parser.add_argument("--entrust", help="entrust CSV 路径")
    parser.add_argument("--position", help="position CSV 路径")
    parser.add_argument("--output", help="输出 JSON 路径；不传则打印到 stdout")
    parser.add_argument("--pretty", action="store_true", help="格式化 JSON 输出")
    args = parser.parse_args()
    if not args.profit and not args.entrust and not args.position:
        parser.error("至少需要提供 --profit / --entrust / --position 之一")
    profit_rows, profit_cols = read_csv_rows(args.profit) if args.profit else ([], [])
    entrust_rows, entrust_cols = read_csv_rows(args.entrust) if args.entrust else ([], [])
    position_rows, position_cols = read_csv_rows(args.position) if args.position else ([], [])
    report = {
        "schema_version": "1.0",
        "inputs": {"profit": os.path.abspath(args.profit) if args.profit else None, "entrust": os.path.abspath(args.entrust) if args.entrust else None, "position": os.path.abspath(args.position) if args.position else None},
        "profit": summarize_profit(profit_rows, profit_cols) if profit_rows else {"evidence_gaps": ["未提供 profit CSV"]},
        "entrust": summarize_entrust(entrust_rows, entrust_cols) if entrust_rows else {"evidence_gaps": ["未提供 entrust CSV"]},
        "position": summarize_position(position_rows, position_cols) if position_rows else {"evidence_gaps": ["未提供 position CSV"]},
    }
    report["evidence_gaps"] = report["profit"].get("evidence_gaps", []) + report["entrust"].get("evidence_gaps", []) + report["position"].get("evidence_gaps", [])
    text = json.dumps(report, ensure_ascii=False, indent=2 if args.pretty else None)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(text)
    else:
        print(text)


if __name__ == "__main__":
    main()

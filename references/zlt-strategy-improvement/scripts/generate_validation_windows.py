#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成 ZLT 过拟合检测用的样本外切分与滚动窗口日期配置。"""

from __future__ import annotations

import argparse
import json
import os
import sys
from calendar import monthrange
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple


START_KEYS = {"bDate", "startDate", "start_date", "beginDate", "begin_date", "from", "start"}
END_KEYS = {"eDate", "endDate", "end_date", "finishDate", "finish_date", "to", "end"}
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


def parse_date(value: Any) -> Optional[date]:
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    for fmt, expected_len in DATE_FORMATS:
        try:
            return datetime.strptime(s[:expected_len], fmt).date()
        except ValueError:
            pass
    try:
        return datetime.fromisoformat(s).date()
    except ValueError:
        return None


def find_dates(obj: Any) -> Tuple[Optional[date], Optional[date], Dict[str, str]]:
    start: Optional[date] = None
    end: Optional[date] = None
    sources: Dict[str, str] = {}

    def walk(node: Any, path: str) -> None:
        nonlocal start, end
        if isinstance(node, dict):
            for key, value in node.items():
                p = f"{path}.{key}" if path else str(key)
                if key in START_KEYS and start is None:
                    d = parse_date(value)
                    if d:
                        start = d
                        sources["start"] = p
                if key in END_KEYS and end is None:
                    d = parse_date(value)
                    if d:
                        end = d
                        sources["end"] = p
                walk(value, p)
        elif isinstance(node, list):
            for i, item in enumerate(node):
                walk(item, f"{path}[{i}]")

    walk(obj, "")
    return start, end, sources


def load_dates(path: str) -> Tuple[date, date, Dict[str, str]]:
    with open(path, "r", encoding="utf-8-sig") as f:
        data = json.load(f)
    start, end, sources = find_dates(data)
    if not start or not end:
        raise ValueError(f"未能从 tradesetting 中识别回测起止日期: {path}")
    return start, end, sources


def add_months(d: date, months: int) -> date:
    m = d.month - 1 + months
    y = d.year + m // 12
    m = m % 12 + 1
    day = min(d.day, monthrange(y, m)[1])
    return date(y, m, day)


def fmt(d: date) -> str:
    return d.strftime("%Y-%m-%d")


def holdout(start: date, end: date, ratio: Optional[float]) -> List[Dict[str, Any]]:
    total_days = (end - start).days
    if total_days <= 0:
        raise ValueError("结束日期必须晚于开始日期")
    years = total_days / 365.0
    r = ratio if ratio is not None else (0.7 if years < 5 else 0.6)
    split = start + timedelta(days=int(total_days * r))
    return [
        {"name": "in_sample", "role": "train", "bDate": fmt(start), "eDate": fmt(split), "note": f"样本内窗口，train_ratio={r:.2f}"},
        {"name": "out_of_sample", "role": "test", "bDate": fmt(split + timedelta(days=1)), "eDate": fmt(end), "note": "样本外窗口；用于判断优化是否可迁移"},
    ]


def walk_forward(start: date, end: date, train_months: int, test_months: int, step_months: int) -> List[Dict[str, Any]]:
    windows: List[Dict[str, Any]] = []
    cursor = start
    idx = 1
    while True:
        train_start = cursor
        train_end = add_months(train_start, train_months) - timedelta(days=1)
        test_start = train_end + timedelta(days=1)
        test_end = add_months(test_start, test_months) - timedelta(days=1)
        if test_start > end:
            break
        if test_end > end:
            test_end = end
        windows.append(
            {
                "name": f"wf_{idx:02d}",
                "role": "walk_forward_test",
                "train": {"bDate": fmt(train_start), "eDate": fmt(train_end)},
                "test": {"bDate": fmt(test_start), "eDate": fmt(test_end)},
                "mcp_run_window": {"start": fmt(test_start), "end": fmt(test_end)},
                "note": "MCP 重跑通常使用 test 窗口作为验证段；若策略需要训练参数，应先在 train 段确定参数后再验证。",
            }
        )
        idx += 1
        cursor = add_months(cursor, step_months)
    return windows


def main() -> None:
    parser = argparse.ArgumentParser(description="生成样本外/滚动窗口日期配置，并映射为 MCP runParams.start/end")
    parser.add_argument("--tradesetting", help=".vscode/tradesetting.json 路径，可递归识别起止日期")
    parser.add_argument("--bDate", help="回测开始日期，YYYY-MM-DD")
    parser.add_argument("--eDate", help="回测结束日期，YYYY-MM-DD")
    parser.add_argument("--mode", choices=["holdout", "walk_forward", "both"], default="both")
    parser.add_argument("--train-ratio", type=float, help="holdout 样本内比例；不传则按区间长度自动选择")
    parser.add_argument("--train-months", type=int, default=36, help="walk-forward 训练窗口月数")
    parser.add_argument("--test-months", type=int, default=12, help="walk-forward 验证窗口月数")
    parser.add_argument("--step-months", type=int, default=12, help="walk-forward 步长月数")
    parser.add_argument("--output", help="输出 JSON 路径；不传则打印到 stdout")
    parser.add_argument("--pretty", action="store_true", help="格式化 JSON 输出")
    args = parser.parse_args()

    sources: Dict[str, str] = {}
    if args.tradesetting:
        start, end, sources = load_dates(args.tradesetting)
    else:
        start = parse_date(args.bDate)
        end = parse_date(args.eDate)
        if not start or not end:
            parser.error("需要提供 --tradesetting，或同时提供 --bDate 与 --eDate")
    if end <= start:
        parser.error("eDate 必须晚于 bDate")

    result: Dict[str, Any] = {
        "schema_version": "1.0",
        "source": {"tradesetting": os.path.abspath(args.tradesetting) if args.tradesetting else None, "detected_fields": sources},
        "input_range": {"bDate": fmt(start), "eDate": fmt(end)},
        "calendar_note": "窗口使用自然日生成；真实交易日对齐由 ZLT 回测引擎处理。",
        "windows": {},
    }
    if args.mode in {"holdout", "both"}:
        result["windows"]["holdout"] = holdout(start, end, args.train_ratio)
    if args.mode in {"walk_forward", "both"}:
        result["windows"]["walk_forward"] = walk_forward(start, end, args.train_months, args.test_months, args.step_months)

    text = json.dumps(result, ensure_ascii=False, indent=2 if args.pretty else None)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(text)
    else:
        print(text)


if __name__ == "__main__":
    main()

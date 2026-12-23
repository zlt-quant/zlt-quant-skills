#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
ZLT 策略未来函数 / 数据透视静态扫描脚本。

用法：
    python scripts/check_future_function.py --path <strategy_dir_or_file> --pretty

说明：
    本脚本只做静态扫描，不能单独证明策略没有未来函数。
    扫描结果必须结合 ZLT API 时序语义、外部数据源、真实回测和扰动测试复核。
"""

from __future__ import annotations

import argparse
import ast
import io
import json
import re
import sys
import tokenize
from pathlib import Path
from typing import Dict, Iterable, List, Set, Tuple


Rule = Dict[str, str]


RULES: List[Rule] = [
    {
        "id": "negative_shift",
        "severity": "high",
        "pattern": r"\.shift\s*\(\s*(?:periods\s*=\s*)?-\s*\d+",
        "message": "发现负向 shift，可能直接引用未来数据。",
    },
    {
        "id": "negative_pct_change",
        "severity": "high",
        "pattern": r"\.pct_change\s*\(\s*(?:periods\s*=\s*)?-\s*\d+",
        "message": "发现负向 pct_change，可能使用未来收益。",
    },
    {
        "id": "negative_diff",
        "severity": "high",
        "pattern": r"\.diff\s*\(\s*(?:periods\s*=\s*)?-\s*\d+",
        "message": "发现负向 diff，可能使用未来变化。",
    },
    {
        "id": "center_rolling",
        "severity": "high",
        "pattern": r"\.rolling\s*\([^\)]*center\s*=\s*True",
        "message": "发现居中 rolling 窗口，可能引用未来窗口数据。",
    },
    {
        "id": "future_time_delta",
        "severity": "high",
        "pattern": r"context\.(current_dt|previous_date)\s*\+|context\.(current_dt|previous_date)[^\n]{0,120}\+\s*(?:datetime\.)?timedelta\s*\(\s*days\s*=\s*[1-9]",
        "message": "发现基于当前时间向未来偏移的表达式，需要复核是否用于取数。",
    },
    {
        "id": "future_label_name",
        "severity": "high",
        "pattern": r"\b(future_return|next_return|future_ret|next_ret|future_price|next_close)\b",
        "message": "发现疑似未来收益 / 标签字段，需要复核是否参与策略信号。",
    },
    {
        "id": "iloc_last",
        "severity": "medium",
        "pattern": r"\.iloc\s*\[\s*-\s*1\s*\]",
        "message": "发现 iloc[-1]，若对象是全样本数据可能取到未来最后一行。",
    },
    {
        "id": "tail_one",
        "severity": "medium",
        "pattern": r"\.tail\s*\(\s*1\s*\)",
        "message": "发现 tail(1)，需要确认对象是否已按当前回测时点截断。",
    },
    {
        "id": "fit_transform",
        "severity": "medium",
        "pattern": r"\.fit_transform\s*\(",
        "message": "发现 fit_transform，需要确认是否在全样本上拟合导致样本泄露。",
    },
    {
        "id": "model_fit",
        "severity": "medium",
        "pattern": r"\.fit\s*\(",
        "message": "发现 fit，需要确认训练窗口是否只使用过去数据。",
    },
    {
        "id": "get_price_current_dt",
        "severity": "medium",
        "pattern": r"get_price\s*\([^\n]*end_date\s*=\s*context\.current_dt",
        "message": "get_price 使用当前策略时间；按已安装 SDK 复核频率、include_now 与触发时点。简单回测日线在默认 include_now=False 时，15:00 前截至上一交易日，15:00 起可见当天；但显式 include_now=True 或增量回测（write_type=1）运行当天会放宽至当天。",
    },
    {
        "id": "include_now_true",
        "severity": "medium",
        "pattern": r"include_now\s*=\s*True",
        "message": "发现 include_now=True：分钟/盘中场景可能纳入当前未完成 bar；日线类频率的简单回测中，显式 include_now=True 也会将 visible_date 放宽至 current_dt.date() 23:59:59（即使在 15:00 前也可窥视当天收盘日线），属于主动引入当日未来数据，必须复核。",
    },
    {
        "id": "history_usage",
        "severity": "info",
        "pattern": r"\bhistory\s*\(",
        "message": "发现 history 调用：当前 SDK 日线固定截至上一交易日（增量回测运行当天也不随之放开），可直接确认该时间边界；分钟以策略当前时刻为闭区间截止。按实际频率核对，不因函数名要求扰动回测。",
    },
    {
        "id": "pit_or_finance_usage",
        "severity": "info",
        "pattern": r"\b(?:get_fundamentals_pit|get_fundamentals|get_(?:valuation|efficiency|cash_flow|asset|growth)_indicators(?:_seq)?|get_dividend|get_factor|ext_data_range|ext_data_batch)\b",
        "message": "发现财务 / 估值 / 分红 / 因子 / 扩展数据查询，需要确认 date、除权/报告期与公告可见时间。",
    },
    {
        "id": "external_file",
        "severity": "info",
        "pattern": r"read_csv|read_excel|read_pickle|read_parquet|read_file\s*\(|\bopen\s*\(",
        "message": "发现外部文件读取，需要复核是否一次性读入全样本或不可审计因子。",
    },
]


def iter_python_files(path: Path) -> Iterable[Path]:
    code_suffixes = {".py", ".ipynb"}
    root = path.parent if path.is_file() else path
    ignored = {".git", "__pycache__", "log", "logs", "csv-data", ".zlt_audit",
               "backtest", "analysis", "results", ".venv", "venv", "node_modules"}

    def local(file: Path) -> bool:
        return (file.is_file() and file.resolve().is_relative_to(root.resolve())
                and not any(part in ignored for part in file.relative_to(root).parts))

    if path.is_file() and path.suffix.lower() in code_suffixes:
        pending = [path]
    elif path.is_dir():
        entry = next((root / name for name in ("main.py", "main.ipynb") if (root / name).is_file()), None)
        pending = [entry] if entry else sorted(file for file in root.rglob("*")
                                              if file.suffix.lower() in code_suffixes and local(file))
    else:
        return
    visited = set()
    while pending:
        file = pending.pop(0)
        identity = file.resolve()
        if identity in visited:
            continue
        visited.add(identity)
        yield file
        try:
            source = "\n".join(line for _, line in read_scan_lines(file))
            tree = ast.parse(source, filename=str(file))
        except (OSError, ValueError, SyntaxError):
            continue  # The normal scan reports read errors; syntax is checked separately.
        modules = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules.extend((root, alias.name) for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                base = file.parent if node.level else root
                for _ in range(max(0, node.level - 1)):
                    base = base.parent
                name = node.module or ""
                if name:
                    modules.append((base, name))
                modules.extend((base, ".".join(filter(None, (name, alias.name))))
                               for alias in node.names if alias.name != "*")
        for base, name in modules:
            parts = name.split(".")
            for length in range(1, len(parts) + 1):
                module = base.joinpath(*parts[:length])
                for candidate in (module.with_suffix(".py"), module / "__init__.py"):
                    if local(candidate):
                        pending.append(candidate)


def read_scan_lines(file_path: Path) -> List[tuple[int, str]]:
    text = file_path.read_text(encoding="utf-8-sig", errors="ignore")
    if file_path.suffix.lower() != ".ipynb":
        return list(enumerate(text.splitlines(), start=1))

    notebook = json.loads(text)
    lines: List[tuple[int, str]] = []
    synthetic_line = 1
    for cell in notebook.get("cells", []):
        if cell.get("cell_type") != "code":
            continue
        source = cell.get("source", [])
        if isinstance(source, str):
            source_lines = source.splitlines()
        else:
            source_lines = [str(line).rstrip("\n") for line in source]
        for line in source_lines:
            lines.append((synthetic_line, line))
            synthetic_line += 1
    return lines


def _docstring_positions(source: str) -> Tuple[Set[Tuple[int, int]], Set[int]]:
    starts: Set[Tuple[int, int]] = set()
    end_lines_py37: Set[int] = set()
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return starts, end_lines_py37
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if not node.body or not isinstance(node.body[0], ast.Expr):
                continue
            val = node.body[0].value
            is_str = (isinstance(val, ast.Constant) and isinstance(val.value, str)) or (
                sys.version_info < (3, 8) and hasattr(ast, "Str") and isinstance(val, ast.Str)
            )
            if not is_str:
                continue
            lineno = getattr(val, "lineno", -1)
            col = getattr(val, "col_offset", -1)
            if lineno > 0 and col >= 0:
                starts.add((lineno, col))
            elif lineno > 0:
                end_lines_py37.add(lineno)
    return starts, end_lines_py37


def _strip_comments_and_docstrings(lines: List[Tuple[int, str]]) -> List[Tuple[int, str, str]]:
    if not lines:
        return []
    source = "\n".join(line for _, line in lines)
    docstring_starts, docstring_end_lines = _docstring_positions(source)
    chars = [list(line) for _, line in lines]
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    except (tokenize.TokenError, IndentationError):
        return [(line_no, line, line) for line_no, line in lines]

    for tok in tokens:
        should_blank = tok.type == tokenize.COMMENT or (
            tok.type == tokenize.STRING
            and (tok.start in docstring_starts or tok.end[0] in docstring_end_lines)
        )
        if not should_blank:
            continue
        s_line, s_col = tok.start
        e_line, e_col = tok.end
        for ln in range(max(1, s_line), min(len(chars), e_line) + 1):
            row = chars[ln - 1]
            c_start = s_col if ln == s_line else 0
            c_end = e_col if ln == e_line else len(row)
            for idx in range(max(0, c_start), min(len(row), c_end)):
                row[idx] = " "

    return [
        (line_no, "".join(chars[i]), orig_line)
        for i, (line_no, orig_line) in enumerate(lines)
    ]


def scan_file(file_path: Path) -> List[Dict[str, object]]:
    findings: List[Dict[str, object]] = []
    try:
        lines = read_scan_lines(file_path)
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        return [{"file": str(file_path), "line": 0, "severity": "error", "rule_id": "read_error", "message": f"文件读取失败：{exc}", "snippet": ""}]

    compiled = [(rule, re.compile(rule["pattern"])) for rule in RULES]
    for line_no, code_line, orig_line in _strip_comments_and_docstrings(lines):
        for rule, pattern in compiled:
            if pattern.search(code_line):
                findings.append({"file": str(file_path), "line": line_no, "severity": rule["severity"], "rule_id": rule["id"], "message": rule["message"], "snippet": orig_line.strip()})
    return findings


def summarize(findings: List[Dict[str, object]]) -> Dict[str, int]:
    summary = {"high": 0, "medium": 0, "info": 0, "warning": 0, "error": 0}
    for item in findings:
        severity = str(item.get("severity", "info"))
        summary[severity] = summary.get(severity, 0) + 1
    return summary


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (OSError, AttributeError):
                pass
    parser = argparse.ArgumentParser(description="扫描 ZLT 策略代码中的未来函数风险模式")
    parser.add_argument("--path", required=True, help="策略目录（优先 main.py）或入口文件；扫描入口及静态本地依赖，排除历史回测/产物")
    parser.add_argument("--pretty", action="store_true", help="格式化 JSON 输出")
    args = parser.parse_args()

    target = Path(args.path).expanduser().resolve()
    files = list(iter_python_files(target))
    findings: List[Dict[str, object]] = []
    if not files:
        findings.append(
            {
                "file": str(target),
                "line": 0,
                "severity": "warning",
                "rule_id": "no_python_files",
                "message": "未找到 .py 或 .ipynb 代码文件，静态扫描未覆盖策略代码。",
                "snippet": "",
            }
        )
    for file in files:
        findings.extend(scan_file(file))

    result = {
        "target": str(target),
        "file_count": len(files),
        "summary": summarize(findings),
        "findings": findings,
        "note": "扫描入口及静态本地依赖；动态导入和运行时搜索路径需人工核对。结果结合 SDK 时序及外部数据解释，无命中不等于证明无未来函数。",
    }
    print(json.dumps(result, ensure_ascii=False, indent=2 if args.pretty else None))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

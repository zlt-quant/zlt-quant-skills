#!/usr/bin/env python3
"""Fail-fast semantic checks for a ZLT strategy workspace.

The checker intentionally covers only contracts that can be proved cheaply from
strategy-spec.json, tradesetting.json, and Python AST. Anything it cannot prove is
reported as inconclusive instead of being silently treated as passing.
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from _strategy_semantic_ast import (  # noqa: E402
    BACKTEST_FIELDS,
    CANDIDATE_NAME,
    CURRENT_DATA_STATUS_FIELDS,
    DAILY_PRICE_FIELDS,
    DEFAULT_ZLT_MODULE_ALIASES,
    PORTFOLIO_KEYS,
    STATUS_REDUCTIONS,
    StatusReductionVisitor,
    _collect_scope_bindings,
    _docstring_nodes,
    _string_literal,
    _target_names,
    assigned_names,
    assignment_value,
    attribute_names,
    call_name,
    comparable,
    current_data_aliases,
    derives_from_raw_multi_status,
    filtered_collections,
    is_current_collection,
    is_current_item,
    is_equal_weight,
    is_explicit_status_mapping,
    is_multi_status_call,
    is_named_call,
    is_status_normalizer,
    is_zero_literal,
    issue,
    load_json,
    nested,
    normalized,
    positive_slice_limit,
    sha256_file,
    truth_tested_atoms,
    zlt_module_aliases,
)
from _strategy_semantic_platform import (  # noqa: E402
    DAILY_FREQ_RE,
    JOINQUANT_ONLY_MODULES,
    JOINQUANT_UNSUPPORTED_FUTURES_APIS,
    JQ_ORDER_OBJECT_ATTRS,
    UNCONVERTED_SECURITY_RE,
    ZLT_ORDER_FUNCTIONS,
    OrderReturnAttrVisitor,
    UnboundGlobalGVisitor,
    extract_source_benchmarks,
    inspect_platform_failure_patterns,
    source_looks_daily_only,
)

__all__ = [
    "BACKTEST_FIELDS",
    "CANDIDATE_NAME",
    "CURRENT_DATA_STATUS_FIELDS",
    "DAILY_PRICE_FIELDS",
    "DEFAULT_ZLT_MODULE_ALIASES",
    "JOINQUANT_ONLY_MODULES",
    "JOINQUANT_UNSUPPORTED_FUTURES_APIS",
    "JQ_ORDER_OBJECT_ATTRS",
    "PORTFOLIO_KEYS",
    "STATUS_REDUCTIONS",
    "UNCONVERTED_SECURITY_RE",
    "ZLT_ORDER_FUNCTIONS",
    "OrderReturnAttrVisitor",
    "StatusReductionVisitor",
    "UnboundGlobalGVisitor",
    "_collect_scope_bindings",
    "_docstring_nodes",
    "_string_literal",
    "_target_names",
    "assigned_names",
    "assignment_value",
    "attribute_names",
    "call_name",
    "comparable",
    "compare_spec_and_config",
    "current_data_aliases",
    "derives_from_raw_multi_status",
    "filtered_collections",
    "inspect_platform_failure_patterns",
    "inspect_source",
    "is_current_collection",
    "is_current_item",
    "is_equal_weight",
    "is_explicit_status_mapping",
    "is_multi_status_call",
    "is_named_call",
    "is_status_normalizer",
    "is_zero_literal",
    "issue",
    "load_json",
    "main",
    "nested",
    "normalized",
    "positive_slice_limit",
    "sha256_file",
    "truth_tested_atoms",
    "zlt_module_aliases",
]


def inspect_source(
    tree: ast.AST,
    source_path: Path,
    spec: Optional[Dict[str, Any]],
    tradesetting: Optional[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    issues: List[Dict[str, Any]] = []
    issues.extend(inspect_platform_failure_patterns(tree, source_path, tradesetting, spec=spec))
    mod_aliases = zlt_module_aliases(tree)
    collections, items = current_data_aliases(tree)
    freq = nested(tradesetting or {}, ("freq",)) or nested(spec or {}, ("backtest", "freq"))
    is_daily_cfg = isinstance(freq, str) and bool(DAILY_FREQ_RE.match(freq.strip()))
    is_draft_daily = freq is None and source_looks_daily_only(tree)

    price_calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and call_name(node) in {"history", "get_price"}
    ]
    fetch_function = nested(spec or {}, ("dataPolicy", "fetchFunction"))
    declared_fetch = str(fetch_function).strip().lower()
    # Both SDK APIs are valid. Only an explicit, recognizable declaration
    # supplies a contract to compare; an absent policy needs no justification.
    if declared_fetch in {"history", "get_price"}:
        mismatches = [node for node in price_calls if call_name(node) != declared_fetch]
        if mismatches:
            observed_functions = sorted({call_name(node) for node in price_calls})
            mixed_apis = declared_fetch in observed_functions
            issues.append(issue(
                "signal-fetch-unproven" if mixed_apis else "fetch-function-drift",
                ("源码同时使用 history 和 get_price，无法静态确认哪条调用用于信号；"
                 "需人工核对信号取数与 dataPolicy.fetchFunction=%s 的声明。" % fetch_function)
                if mixed_apis else
                "源码取数 API 与 dataPolicy.fetchFunction=%s 的显式声明不一致。" % fetch_function,
                level="inconclusive" if mixed_apis else "blocked",
                path=str(source_path),
                lines=[getattr(node, "lineno", None) for node in price_calls],
                declaredFetchFunction=fetch_function,
                observedFetchFunctions=observed_functions,
            ))

    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr == "get" and is_current_collection(
                node.func.value, collections, module_aliases=mod_aliases
            ):
                issues.append(issue(
                    "current-data-get",
                    "get_current_data() 返回对象不支持 .get()；改用 current_data[security] 并处理 KeyError。",
                    path=str(source_path),
                    line=getattr(node, "lineno", None),
                ))
        if isinstance(node, ast.Compare):
            for op, comparator in zip(node.ops, node.comparators):
                if isinstance(op, (ast.In, ast.NotIn)) and is_current_collection(
                    comparator, collections, module_aliases=mod_aliases
                ):
                    issues.append(issue(
                        "current-data-contains",
                        "get_current_data() 返回的 CurrentLazyDict 不支持 in / not in 成员判断（会抛出 TypeError）；"
                        "改用 current_data[security] 并处理异常。",
                        path=str(source_path),
                        line=getattr(node, "lineno", None),
                    ))
                    break
        if (
            (is_daily_cfg or is_draft_daily)
            and isinstance(node, ast.Attribute)
            and node.attr in DAILY_PRICE_FIELDS
            and is_current_item(node.value, collections, items, module_aliases=mod_aliases)
        ):
            issues.append(issue(
                "daily-current-data-price",
                (
                    "日频回测中 get_current_data() 的 %s 为 NaN，不能用于判断。" % node.attr
                ) if is_daily_cfg else (
                    "源码仅请求日线行情且读取了 get_current_data().%s；在纯日频回测（freq='day', trade_type=2）中"
                    "该字段为 NaN，若作为下单前置条件会导致 0 成交，请确认是否运行在分钟撮合并提供日频回退口径。" % node.attr
                ),
                level="blocked" if is_daily_cfg else "inconclusive",
                path=str(source_path),
                line=getattr(node, "lineno", None),
                field=node.attr,
            ))

    condition_nodes: List[ast.AST] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.If, ast.While, ast.IfExp, ast.Assert)):
            condition_nodes.append(node.test)
        elif isinstance(node, ast.comprehension):
            condition_nodes.extend(node.ifs)
    reported_status_lines: Set[int] = set()
    for condition in condition_nodes:
        for atom in truth_tested_atoms(condition):
            if not (
                isinstance(atom, ast.Attribute)
                and atom.attr in CURRENT_DATA_STATUS_FIELDS
                and is_current_item(atom.value, collections, items, module_aliases=mod_aliases)
            ):
                continue
            line = getattr(atom, "lineno", None)
            if line in reported_status_lines:
                continue
            reported_status_lines.add(line)
            issues.append(issue(
                "current-data-status-truthiness",
                "get_current_data() 的 %s 运行时类型不稳定，不能直接按真假值判断；"
                "先把已知 0/1、布尔值或字符串显式归一化，未知值必须阻断。" % atom.attr,
                path=str(source_path),
                line=line,
                field=atom.attr,
            ))

    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and call_name(node) == "bool"
            and len(node.args) == 1
            and isinstance(node.args[0], ast.Attribute)
            and node.args[0].attr in CURRENT_DATA_STATUS_FIELDS
            and is_current_item(node.args[0].value, collections, items, module_aliases=mod_aliases)
        ):
            line = getattr(node, "lineno", None)
            if line not in reported_status_lines:
                reported_status_lines.add(line)
                issues.append(issue(
                    "current-data-status-truthiness",
                    "get_current_data() 的 %s 运行时类型不稳定，不能用 bool(...) 按真假值判断；"
                    "先把已知 0/1、布尔值或字符串显式归一化，未知值必须阻断。" % node.args[0].attr,
                    path=str(source_path),
                    line=line,
                    field=node.args[0].attr,
                ))

    status_visitor = StatusReductionVisitor()
    status_visitor.visit(tree)
    for node, raw_multi_status in status_visitor.reductions:
        issues.append(issue(
            "unnormalized-multi-status-reduction",
            "is_status 多状态结果可能含非数值对象；逐单元显式归一化并验证行列形状后，"
            "才能执行 %s(...) 聚合。" % node.func.attr,
            path=str(source_path),
            line=getattr(node, "lineno", None),
            collections=sorted(raw_multi_status),
            reduction=node.func.attr,
        ))

    portfolio = nested(spec or {}, ("portfolio",))
    max_holdings = portfolio.get("maxHoldings") if isinstance(portfolio, dict) else None
    for node in ast.walk(tree):
        if not isinstance(node, ast.Subscript):
            continue
        limit = positive_slice_limit(node)
        collection = node.value.id if isinstance(node.value, ast.Name) else None
        if limit is None or not collection or not CANDIDATE_NAME.search(collection):
            continue
        if spec is None:
            continue
        if max_holdings is None:
            issues.append(issue(
                "implicit-top-n",
                "代码把 %s 截为 Top %d，但 portfolio.maxHoldings 未声明。" % (collection, limit),
                path=str(source_path),
                line=getattr(node, "lineno", None),
                observed=limit,
            ))
        elif max_holdings != limit:
            issues.append(issue(
                "top-n-drift",
                "代码 Top %d 与 portfolio.maxHoldings=%s 不一致。" % (limit, max_holdings),
                path=str(source_path),
                line=getattr(node, "lineno", None),
                observed=limit,
                expected=max_holdings,
            ))

    if is_equal_weight(portfolio):
        target_calls = [
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.Call) and call_name(node) == "order_target_value"
        ]
        def _order_target_value_arg(call_node: ast.Call) -> Optional[ast.AST]:
            if len(call_node.args) >= 2:
                return call_node.args[1]
            for kw in call_node.keywords:
                if kw.arg == "value":
                    return kw.value
            return None

        nonzero_target_calls = []
        for node in target_calls:
            val = _order_target_value_arg(node)
            if val is not None and not is_zero_literal(val):
                nonzero_target_calls.append(node)
        if not nonzero_target_calls:
            issues.append(issue(
                "equal-weight-not-rebalanced",
                "portfolio.weight 声明等权，但源码没有对目标标的执行非零 "
                "order_target_value；只买入新标的会让保留仓偏离目标权重。",
                path=str(source_path),
                sellOnlyTargetLines=[
                    getattr(node, "lineno", None) for node in target_calls
                ],
            ))

    check_denominator = spec is None or is_equal_weight(portfolio) or (
        isinstance(portfolio, dict)
        and re.search(r"equal-at-entry|entry[- ]only", str(portfolio.get("weight", "")), re.I)
    )
    if not check_denominator:
        return issues
    proven_filtered = filtered_collections(tree)
    for node in ast.walk(tree):
        if not isinstance(node, ast.BinOp) or not isinstance(node.op, ast.Div):
            continue
        right = node.right
        if not (
            isinstance(right, ast.Call)
            and isinstance(right.func, ast.Name)
            and right.func.id == "len"
            and len(right.args) == 1
            and isinstance(right.args[0], ast.Name)
        ):
            continue
        if not ({"available_cash", "total_value"} & attribute_names(node.left)):
            continue
        denominator = right.args[0].id
        if denominator not in proven_filtered:
            level = "blocked" if CANDIDATE_NAME.search(denominator) else "inconclusive"
            issues.append(issue(
                "equal-weight-denominator",
                "无法证明 len(%s) 是已剔除停牌标的的目标集合；等权分母必须与实际目标调仓集合一致。" % denominator,
                level=level,
                path=str(source_path),
                line=getattr(node, "lineno", None),
                denominator=denominator,
            ))
    return issues


def compare_spec_and_config(
    spec: Optional[Dict[str, Any]],
    tradesetting: Optional[Dict[str, Any]],
    tree: Optional[ast.AST] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    issues: List[Dict[str, Any]] = []
    effective: Dict[str, Any] = {"specBacktest": {}, "tradesetting": {}}
    if tradesetting is None:
        return issues, effective
    for spec_key, config_path in BACKTEST_FIELDS:
        effective["tradesetting"][".".join(config_path)] = nested(
            tradesetting, config_path
        )
    if spec is None:
        return issues, effective
    backtest = spec.get("backtest")
    if not isinstance(backtest, dict):
        issues.append(issue("missing-spec-field", "strategy-spec.json 缺少 backtest 对象"))
        return issues, effective
    source_benchmarks = extract_source_benchmarks(tree) if tree is not None else []
    if source_benchmarks:
        effective["sourceBenchmark"] = source_benchmarks
    for spec_key, config_path in BACKTEST_FIELDS:
        expected = backtest.get(spec_key)
        observed = effective["tradesetting"][".".join(config_path)]
        effective["specBacktest"][spec_key] = expected
        if expected is None:
            continue
        if config_path[0] == "base_tpl_obj":
            if spec_key == "benchmark" and isinstance(expected, str) and expected.strip() and len(source_benchmarks) == 1:
                expected_bench = expected.strip().lower()
                if source_benchmarks[0] != expected_bench:
                    issues.append(issue(
                        "spec-source-drift",
                        "backtest.benchmark=%r 与源码 set_benchmark(%r) 不一致。"
                        % (expected, source_benchmarks[0]),
                        specField="backtest.benchmark",
                        sourceField="set_benchmark",
                        expected=expected,
                        observed=source_benchmarks[0],
                    ))
                continue
            issues.append(issue(
                "spec-config-unproven",
                "backtest.%s 是显式运行约束；tradesetting.%s 仅为声明元数据，"
                "不能证明实际运行值，需核对源码设置及最终运行证据。"
                % (spec_key, ".".join(config_path)),
                level="inconclusive",
                specField="backtest.%s" % spec_key,
                configField="tradesetting.%s" % ".".join(config_path),
                expected=expected,
                observed=observed,
                evidenceScope="declared-metadata",
            ))
            continue
        if observed is None:
            issues.append(issue(
                "spec-config-unproven",
                "backtest.%s=%r 是显式约束，但 tradesetting.%s 缺少可核对值。"
                % (spec_key, expected, ".".join(config_path)),
                level="inconclusive",
                specField="backtest.%s" % spec_key,
                configField="tradesetting.%s" % ".".join(config_path),
                expected=expected,
                observed=observed,
            ))
            continue
        if comparable(spec_key, expected) != comparable(spec_key, observed):
            issues.append(issue(
                "spec-config-drift",
                "backtest.%s=%r 与 tradesetting.%s=%r 不一致。"
                % (spec_key, expected, ".".join(config_path), observed),
                specField="backtest.%s" % spec_key,
                configField="tradesetting.%s" % ".".join(config_path),
                expected=expected,
                observed=observed,
            ))
    return issues, effective


def main() -> int:
    parser = argparse.ArgumentParser(description="Check ZLT strategy semantics before backtest.")
    parser.add_argument("--strategy-dir", required=True)
    parser.add_argument("--source", default="main.py")
    parser.add_argument("--spec", default="strategy-spec.json")
    parser.add_argument("--tradesetting", default=os.path.join(".vscode", "tradesetting.json"))
    parser.add_argument(
        "--draft",
        action="store_true",
        help="允许本地草稿在缺少 .vscode/tradesetting.json 时跳过平台配置对账，仅执行源码 AST/API 语义检查。",
    )
    parser.add_argument("--pretty", action="store_true")
    args = parser.parse_args()

    strategy_dir = Path(args.strategy_dir).resolve()
    source_path = strategy_dir / args.source
    spec_path = strategy_dir / args.spec
    tradesetting_path = strategy_dir / args.tradesetting
    issues: List[Dict[str, Any]] = []
    warnings: List[str] = []

    spec = load_json(spec_path, "strategy-spec.json", issues)
    tradesetting = load_json(tradesetting_path, "tradesetting.json", issues)
    spec_provenance = "present" if spec_path.is_file() else "absent"
    if spec_provenance == "absent":
        warnings.append("strategy-spec.json 不存在；specProvenance=absent，跳过规格对账。")
    draft_source_only = False
    if tradesetting is None and not tradesetting_path.is_file():
        if args.draft:
            draft_source_only = True
            warnings.append("draft 模式：缺少 .vscode/tradesetting.json，已跳过平台配置对账，仅执行源码 AST/API 语义检查。")
        else:
            issues.append(issue("missing-tradesetting", "缺少 .vscode/tradesetting.json", path=str(tradesetting_path)))

    tree: Optional[ast.AST] = None
    source_parse_error: Optional[Exception] = None
    try:
        source_text = source_path.read_text(encoding="utf-8-sig")
        tree = ast.parse(source_text, filename=str(source_path))
    except (OSError, SyntaxError, ValueError) as exc:
        source_parse_error = exc

    drift_issues, effective = compare_spec_and_config(spec, tradesetting, tree=tree)
    issues.extend(drift_issues)

    if isinstance(spec, dict):
        portfolio = spec.get("portfolio")
        if not isinstance(portfolio, dict):
            issues.append(issue("missing-spec-field", "strategy-spec.json 缺少 portfolio 对象", level="inconclusive"))
        else:
            missing = (
                [key for key in PORTFOLIO_KEYS if key not in portfolio]
                if is_equal_weight(portfolio) else []
            )
            if missing:
                issues.append(issue(
                    "missing-portfolio-contract",
                    "portfolio 缺少机器可核对字段: %s" % ", ".join(missing),
                    level="inconclusive",
                    missing=missing,
                ))
            denominator = portfolio.get("equalWeightDenominator")
            if is_equal_weight(portfolio) and denominator not in (
                None,
                "target-candidates",
            ):
                issues.append(issue(
                    "equal-weight-contract-drift",
                    "portfolio.weight=equal 时 equalWeightDenominator 必须是 "
                    "target-candidates，且包含继续持有的可交易目标标的。",
                    observed=denominator,
                    expected="target-candidates",
                ))

    if tree is not None:
        issues.extend(inspect_source(tree, source_path, spec, tradesetting))
    elif source_parse_error is not None:
        issues.append(issue("invalid-source", "策略入口无法解析: %s" % source_parse_error, path=str(source_path)))

    blocked = any(item["level"] == "blocked" for item in issues)
    inconclusive = any(item["level"] == "inconclusive" for item in issues)
    status = "blocked" if blocked else "inconclusive" if inconclusive else "passed"
    payload = {
        "ok": status == "passed",
        "schemaVersion": 1,
        "status": status,
        "checkScope": "draft-source-only" if draft_source_only else "full-workspace",
        "specProvenance": spec_provenance,
        "files": {
            "source": str(source_path),
            "spec": str(spec_path) if spec_path.is_file() else None,
            "tradesetting": str(tradesetting_path),
        },
        "hashes": {
            "sourceSha256": sha256_file(source_path),
            "specSha256": sha256_file(spec_path),
            "tradesettingSha256": sha256_file(tradesetting_path),
        },
        "effective": effective,
        "issues": issues,
        "warnings": warnings,
    }
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (OSError, AttributeError):
                pass
    json.dump(payload, sys.stdout, ensure_ascii=False, indent=2 if args.pretty else None)
    sys.stdout.write("\n")
    return 1 if blocked else 2 if inconclusive else 0


if __name__ == "__main__":
    raise SystemExit(main())

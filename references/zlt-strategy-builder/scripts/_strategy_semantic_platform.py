"""Platform migration and runtime failure pattern visitors for strategy semantic checks."""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from _strategy_semantic_ast import (
    DEFAULT_ZLT_MODULE_ALIASES,
    _collect_scope_bindings,
    _docstring_nodes,
    _string_literal,
    _target_names,
    assigned_names,
    call_name,
    issue,
    nested,
    zlt_module_aliases,
)


JOINQUANT_ONLY_MODULES = frozenset({"jqdata", "jqfactor", "jqlib"})
JOINQUANT_UNSUPPORTED_FUTURES_APIS = frozenset({
    "get_dominant_futures",
    "futures_margin_rate",
})
VALID_PRICE_LIMIT_FQ = frozenset({"pre", "none", "post"})
FORBIDDEN_ZLT_APIS = frozenset({
    "get_latest_price",
    "trade_order",
    "get_zbar",
    "init_trade_setting",
    "get_position",
    "get_positions",
    "query_position",
})
FLAT_BENCHMARK_CODES = {
    "sh000300": "sz399300",
    "sh000905": "sz399905",
    "sh000852": "sz399852",
}
DAILY_FREQ_LITERALS = frozenset({"daily", "1d", "day"})
DAILY_FREQ_RE = re.compile(r"^(?:daily|day|\d+d)$", re.I)
ZLT_ORDER_FUNCTIONS = frozenset({"order", "order_value", "order_target", "order_target_value"})
JQ_ORDER_OBJECT_ATTRS = frozenset({"filled", "amount", "status", "price", "is_buy", "add_time", "commission", "action"})
UNCONVERTED_SECURITY_RE = re.compile(
    r"^(?:\d{6}\.(?:XSHG|XSHE|BJ)|[A-Za-z]{1,4}\d{3,4}\.(?:CCFX|XDCE|XSGE|XZCE))$",
    re.I,
)
INTRADAY_FREQ_RE = re.compile(r"^(?:\d+[ms]|min(?:ute)?|tick)$", re.I)
CLOCK_TIME_RE = re.compile(r"^\s*(\d{1,2}):(\d{2})(?::(\d{2}))?\s*$")
SCHEDULE_TIME_ARG_INDEX = {
    "run_daily": 1,
    "run_weekly": 2,
    "run_monthly": 2,
}


class UnboundGlobalGVisitor(ast.NodeVisitor):
    """Detect JoinQuant `g.<attr>` usage when `g` is not bound in any enclosing scope."""

    def __init__(self, module_bindings: Set[str]) -> None:
        self.scopes: List[Set[str]] = [set(module_bindings)]
        self.hits: List[Tuple[int, str]] = []

    def _is_bound(self, name: str) -> bool:
        return any(name in scope for scope in self.scopes)

    def _visit_function(self, node: ast.AST, args: ast.arguments, body: List[ast.stmt]) -> None:
        local = _collect_scope_bindings(body)
        for arg in ast.walk(args):
            if isinstance(arg, ast.arg):
                local.add(arg.arg)
        self.scopes.append(local)
        for stmt in body:
            self.visit(stmt)
        self.scopes.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_function(node, node.args, node.body)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_function(node, node.args, node.body)

    def visit_Lambda(self, node: ast.Lambda) -> None:
        local = {arg.arg for arg in ast.walk(node.args) if isinstance(arg, ast.arg)}
        self.scopes.append(local)
        self.visit(node.body)
        self.scopes.pop()

    def _visit_comp(self, generators: List[ast.comprehension], exprs: List[ast.AST]) -> None:
        local: Set[str] = set()
        self.scopes.append(local)
        for gen in generators:
            self.visit(gen.iter)
            local.update(_target_names(gen.target))
            for cond in gen.ifs:
                self.visit(cond)
        for expr in exprs:
            self.visit(expr)
        self.scopes.pop()

    def visit_ListComp(self, node: ast.ListComp) -> None:
        self._visit_comp(node.generators, [node.elt])

    def visit_SetComp(self, node: ast.SetComp) -> None:
        self._visit_comp(node.generators, [node.elt])

    def visit_GeneratorExp(self, node: ast.GeneratorExp) -> None:
        self._visit_comp(node.generators, [node.elt])

    def visit_DictComp(self, node: ast.DictComp) -> None:
        self._visit_comp(node.generators, [node.key, node.value])

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if isinstance(node.value, ast.Name) and node.value.id == "g" and not self._is_bound("g"):
            self.hits.append((getattr(node, "lineno", 1), node.attr))
        self.generic_visit(node)


class OrderReturnAttrVisitor(ast.NodeVisitor):
    """Detect treating ZLT order*() string return values as JoinQuant Order objects."""

    def __init__(self, module_aliases: Optional[Set[str]] = None) -> None:
        self.module_aliases: Set[str] = (
            set(DEFAULT_ZLT_MODULE_ALIASES) if module_aliases is None else set(module_aliases)
        )
        self.order_vars: Dict[str, str] = {}
        self.hits: List[Tuple[int, str, str]] = []

    def _order_call_name(self, node: ast.AST) -> Optional[str]:
        if not isinstance(node, ast.Call):
            return None
        if isinstance(node.func, ast.Name) and node.func.id in ZLT_ORDER_FUNCTIONS:
            return node.func.id
        if (
            isinstance(node.func, ast.Attribute)
            and node.func.attr in ZLT_ORDER_FUNCTIONS
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id in self.module_aliases
        ):
            return node.func.attr
        return None

    def _visit_func(self, node: ast.AST, args: ast.arguments, body: List[ast.stmt]) -> None:
        saved = self.order_vars
        self.order_vars = saved.copy()
        for arg in ast.walk(args):
            if isinstance(arg, ast.arg):
                self.order_vars.pop(arg.arg, None)
        for stmt in body:
            self.visit(stmt)
        self.order_vars = saved

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_func(node, node.args, node.body)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_func(node, node.args, node.body)

    def visit_Assign(self, node: ast.Assign) -> None:
        self.visit(node.value)
        fn = self._order_call_name(node.value)
        for name in assigned_names(node):
            if fn is not None:
                self.order_vars[name] = fn
            else:
                self.order_vars.pop(name, None)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        if node.value is not None:
            self.visit(node.value)
        fn = self._order_call_name(node.value) if node.value is not None else None
        for name in assigned_names(node):
            if fn is not None:
                self.order_vars[name] = fn
            else:
                self.order_vars.pop(name, None)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if node.attr in JQ_ORDER_OBJECT_ATTRS:
            direct = self._order_call_name(node.value)
            if direct is not None:
                self.hits.append((getattr(node, "lineno", 1), direct, node.attr))
            elif isinstance(node.value, ast.Name) and node.value.id in self.order_vars:
                self.hits.append((getattr(node, "lineno", 1), self.order_vars[node.value.id], node.attr))
        self.generic_visit(node)


def _is_true_literal(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and node.value is True


def _positive_int_literal(node: ast.AST) -> Optional[int]:
    if isinstance(node, ast.Constant) and isinstance(node.value, int) and not isinstance(node.value, bool):
        return node.value if node.value > 0 else None
    if (
        sys.version_info < (3, 8)
        and hasattr(ast, "Num")
        and isinstance(node, ast.Num)
        and isinstance(node.n, int)
        and not isinstance(node.n, bool)
    ):
        return node.n if node.n > 0 else None
    return None


def _configured_kcount(tradesetting: Optional[Dict[str, Any]]) -> Optional[int]:
    if not isinstance(tradesetting, dict):
        return None
    for candidate in (tradesetting.get("kcount"), nested(tradesetting, ("base_tpl_obj", "kcount"))):
        if isinstance(candidate, int) and not isinstance(candidate, bool) and candidate > 0:
            return candidate
    return None


def _extract_bar_count(node: ast.Call, fn_name: str) -> Optional[int]:
    for kw in node.keywords:
        if kw.arg in {"count", "bar_count"}:
            return _positive_int_literal(kw.value)
    if fn_name == "history" and node.args:
        return _positive_int_literal(node.args[0])
    return None


def _is_intraday_frequency(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    return bool(INTRADAY_FREQ_RE.match(value.strip()))


def _is_explicit_daily_frequency(value: Optional[str]) -> bool:
    if not isinstance(value, str):
        return False
    return bool(DAILY_FREQ_RE.match(value.strip()))


def _extract_price_call_frequency(node: ast.Call, fn_name: str) -> Optional[str]:
    for kw in node.keywords:
        if kw.arg in {"frequency", "freq"}:
            return _string_literal(kw.value)
    if fn_name == "history" and len(node.args) >= 2:
        return _string_literal(node.args[1])
    if fn_name == "get_price" and len(node.args) >= 4:
        return _string_literal(node.args[3])
    return None


def source_looks_daily_only(tree: ast.AST) -> bool:
    saw_daily = False
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = call_name(node)
        if fn not in {"get_price", "history"}:
            continue
        lit = _extract_price_call_frequency(node, fn)
        if lit is None:
            continue
        if _is_intraday_frequency(lit):
            return False
        if _is_explicit_daily_frequency(lit):
            saw_daily = True
    return saw_daily


def _is_zero_market_order_style(
    node: ast.AST,
    module_aliases: Set[str],
    module_bindings: Set[str],
) -> bool:
    if not (
        isinstance(node, ast.Call)
        and _zlt_call_target(node, module_aliases, module_bindings) == "MarketOrderStyle"
    ):
        return False
    if not node.args and not node.keywords:
        return True
    if len(node.args) == 1 and not node.keywords:
        arg = node.args[0]
        if (
            isinstance(arg, ast.Constant)
            and isinstance(arg.value, (int, float))
            and not isinstance(arg.value, bool)
            and float(arg.value) == 0.0
        ):
            return True
    return False


def _zlt_call_target(node: ast.Call, module_aliases: Set[str], module_bindings: Set[str]) -> Optional[str]:
    if isinstance(node.func, ast.Name):
        return None if node.func.id in module_bindings else node.func.id
    if (
        isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id in module_aliases
    ):
        return node.func.attr
    return None


def _has_futures_subportfolio_type(call: ast.Call) -> bool:
    for child in ast.walk(call):
        if isinstance(child, ast.keyword) and child.arg == "type":
            val = _string_literal(child.value)
            if val is not None and val.strip().lower() in {"futures", "index_futures"}:
                return True
    return False


def _is_closing_auction_clock(value: Optional[str]) -> bool:
    if not isinstance(value, str):
        return False
    match = CLOCK_TIME_RE.match(value)
    if not match:
        return False
    hour, minute, sec = int(match.group(1)), int(match.group(2)), int(match.group(3) or "0")
    if not (0 <= hour <= 23 and 0 <= minute <= 59 and 0 <= sec <= 59):
        return False
    return (14, 57, 0) <= (hour, minute, sec) <= (15, 0, 0)


def _extract_schedule_time_literal(node: ast.Call, sched_fn: str) -> Optional[str]:
    for kw in node.keywords:
        if kw.arg == "time":
            return _string_literal(kw.value)
    idx = SCHEDULE_TIME_ARG_INDEX.get(sched_fn)
    if idx is not None and len(node.args) > idx:
        return _string_literal(node.args[idx])
    return None


def _extract_schedule_callback(node: ast.Call) -> Tuple[Optional[str], Optional[ast.AST]]:
    target_node: Optional[ast.AST] = node.args[0] if node.args else None
    if target_node is None:
        for kw in node.keywords:
            if kw.arg == "func":
                target_node = kw.value
                break
    if isinstance(target_node, ast.Name):
        return target_node.id, None
    if isinstance(target_node, ast.Lambda):
        return "<lambda>", target_node
    return None, None


def _is_limit_order_call(
    node: ast.Call,
    module_aliases: Set[str],
    module_bindings: Set[str],
) -> bool:
    style_node: Optional[ast.AST] = None
    for kw in node.keywords:
        if kw.arg == "style":
            style_node = kw.value
            break
    if style_node is None and len(node.args) >= 3:
        style_node = node.args[2]
    return bool(
        isinstance(style_node, ast.Call)
        and _zlt_call_target(style_node, module_aliases, module_bindings) == "LimitOrderStyle"
    )


def _collect_reachable_market_order_lines(
    root_node: ast.AST,
    top_level_funcs: Dict[str, ast.AST],
    module_aliases: Set[str],
    module_bindings: Set[str],
) -> List[int]:
    lines: List[int] = []
    visited: Set[int] = set()
    queue: List[ast.AST] = [root_node]
    while queue:
        current = queue.pop(0)
        if id(current) in visited:
            continue
        visited.add(id(current))
        for sub in ast.walk(current):
            if not isinstance(sub, ast.Call):
                continue
            target = _zlt_call_target(sub, module_aliases, module_bindings)
            if target in ZLT_ORDER_FUNCTIONS:
                if not _is_limit_order_call(sub, module_aliases, module_bindings):
                    lineno = getattr(sub, "lineno", None)
                    if isinstance(lineno, int):
                        lines.append(lineno)
            elif isinstance(sub.func, ast.Name) and sub.func.id in top_level_funcs:
                callee = top_level_funcs[sub.func.id]
                if id(callee) not in visited:
                    queue.append(callee)
    return sorted(set(lines))


def extract_source_benchmarks(tree: ast.AST) -> List[str]:
    found: List[str] = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and call_name(node) == "set_benchmark" and node.args):
            continue
        code_bench = _string_literal(node.args[0])
        if code_bench is None or not code_bench.strip():
            continue
        lowered = code_bench.strip().lower()
        if lowered not in found:
            found.append(lowered)
    return found


def inspect_platform_failure_patterns(
    tree: ast.AST,
    source_path: Path,
    tradesetting: Optional[Dict[str, Any]],
    spec: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    issues: List[Dict[str, Any]] = []
    module_bindings = _collect_scope_bindings(tree.body) if isinstance(tree, ast.Module) else set()
    mod_aliases = zlt_module_aliases(tree)
    docstrings = _docstring_nodes(tree)
    configured_freq = nested(tradesetting or {}, ("freq",)) or nested(spec or {}, ("backtest", "freq"))
    configured_kcount = _configured_kcount(tradesetting)
    inferred_daily_only = configured_freq is None and source_looks_daily_only(tree)

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                if top in JOINQUANT_ONLY_MODULES:
                    issues.append(issue(
                        "unsupported-joinquant-import",
                        "策略仍导入聚宽专属模块 %s，ZLT 运行时不提供该模块；需按迁移契约改写或如实上报平台缺口。" % alias.name,
                        path=str(source_path),
                        line=getattr(node, "lineno", None),
                        module=alias.name,
                    ))
        elif isinstance(node, ast.ImportFrom) and node.module:
            top = node.module.split(".")[0]
            if top in JOINQUANT_ONLY_MODULES:
                issues.append(issue(
                    "unsupported-joinquant-import",
                    "策略仍从聚宽专属模块 %s 导入符号，ZLT 运行时不提供该模块；需按迁移契约改写或如实上报平台缺口。" % node.module,
                    path=str(source_path),
                    line=getattr(node, "lineno", None),
                    module=node.module,
                ))
            elif top == "pandas" and any(alias.name == "Panel" for alias in node.names):
                issues.append(issue(
                    "deprecated-pandas-panel",
                    "pandas.Panel 已在现代 pandas 中移除；改用 get_fundamentals(...) / get_*_indicators_seq(...)（或按历史截点调用 get_fundamentals_pit(...)）返回长表 DataFrame 并按需 pivot。",
                    path=str(source_path),
                    line=getattr(node, "lineno", None),
                ))
            elif any(alias.name == "STK_XR_XD" for alias in node.names):
                issues.append(issue(
                    "unsupported-dividend-table",
                    "ZLT 不支持聚宽分红 ORM 表 finance.STK_XR_XD；请改用公开接口 get_dividend(security, start_date, end_date)（按 xr_date 筛选），并核实字段与本地覆盖，勿用复权价差无声替代。",
                    path=str(source_path),
                    line=getattr(node, "lineno", None),
                ))
        elif (
            isinstance(node, ast.Attribute)
            and node.attr == "STK_XR_XD"
            and isinstance(node.value, ast.Name)
            and node.value.id == "finance"
        ):
            issues.append(issue(
                "unsupported-dividend-table",
                "ZLT 不支持聚宽分红 ORM 表 finance.STK_XR_XD；请改用公开接口 get_dividend(security, start_date, end_date)（按 xr_date 筛选），并核实字段与本地覆盖，勿用复权价差无声替代。",
                path=str(source_path),
                line=getattr(node, "lineno", None),
            ))
        elif (
            isinstance(node, ast.Attribute)
            and node.attr == "Panel"
            and isinstance(node.value, ast.Name)
            and node.value.id in {"pd", "pandas"}
        ):
            issues.append(issue(
                "deprecated-pandas-panel",
                "pandas.Panel 已在现代 pandas 中移除；改用 get_fundamentals(...) / get_*_indicators_seq(...)（或按历史截点调用 get_fundamentals_pit(...)）返回长表 DataFrame 并按需 pivot。",
                path=str(source_path),
                line=getattr(node, "lineno", None),
            ))
        elif isinstance(node, ast.Call) and _zlt_call_target(node, mod_aliases, module_bindings) == "order_target_percent":
            issues.append(issue(
                "unsupported-order-target-percent",
                "ZLT SDK 不提供 order_target_percent(...)；改用 order_target_value(security, context.portfolio.total_value * pct)。",
                path=str(source_path),
                line=getattr(node, "lineno", None),
            ))
        elif isinstance(node, ast.Call) and _zlt_call_target(node, mod_aliases, module_bindings) == "read_file":
            extra: Dict[str, Any] = {}
            if node.args:
                arg0 = _string_literal(node.args[0])
                if arg0 is not None:
                    extra["filename"] = arg0
            issues.append(issue(
                "unsupported-joinquant-read-file",
                "ZLT 不提供聚宽研究环境函数 read_file(...)；请让用户提供外部文件后改用工作区相对路径与 pandas.read_csv/open 读取。",
                path=str(source_path),
                line=getattr(node, "lineno", None),
                **extra,
            ))
        elif isinstance(node, ast.Call) and _zlt_call_target(node, mod_aliases, module_bindings) in JOINQUANT_UNSUPPORTED_FUTURES_APIS:
            fn_target = _zlt_call_target(node, mod_aliases, module_bindings) or ""
            issues.append(issue(
                "unsupported-futures-api",
                "ZLT 公开 API 不导出独立函数 %s(...)；请按 functions/future-data.md 改用 get_dominant_future / get_future_contracts / set_option('futures_margin_rate', ...) / set_order_cost(..., type='futures')，或如实上报缺口。" % fn_target,
                path=str(source_path),
                line=getattr(node, "lineno", None),
                function=fn_target,
            ))
        elif isinstance(node, ast.Call) and _zlt_call_target(node, mod_aliases, module_bindings) in FORBIDDEN_ZLT_APIS:
            fn_target = _zlt_call_target(node, mod_aliases, module_bindings) or ""
            issues.append(issue(
                "forbidden-zlt-api",
                "ZLT SDK 不存在接口 %s(...)；请改用官方接口（行情用 get_price/history/get_current_data，下单用 order/order_value/order_target_value，持仓查 context.portfolio.positions）。"
                % fn_target,
                path=str(source_path),
                line=getattr(node, "lineno", None),
                function=fn_target,
            ))
        elif isinstance(node, ast.Call) and call_name(node) == "get_price_limit":
            for kw in node.keywords:
                if kw.arg == "fq":
                    fq_val = _string_literal(kw.value)
                    if fq_val is not None and fq_val not in VALID_PRICE_LIMIT_FQ:
                        issues.append(issue(
                            "invalid-api-keyword",
                            "get_price_limit(..., fq=%r) 取值非法；仅支持 'pre'、'none'、'post' 或 None。" % fq_val,
                            path=str(source_path),
                            line=getattr(node, "lineno", None),
                            function="get_price_limit",
                            keyword="fq",
                            value=fq_val,
                        ))
        elif (
            isinstance(node, ast.Call)
            and _zlt_call_target(node, mod_aliases, module_bindings) == "set_subportfolios"
            and _has_futures_subportfolio_type(node)
        ):
            issues.append(issue(
                "unsupported-futures-api",
                "ZLT 公开 API 不支持期货子账户配置 set_subportfolios(type='index_futures'/'futures')；请立即阻断并如实上报平台缺口。",
                path=str(source_path),
                line=getattr(node, "lineno", None),
                function="set_subportfolios",
            ))
        elif (
            isinstance(node, ast.Call)
            and _zlt_call_target(node, mod_aliases, module_bindings) == "order"
            and any(kw.arg == "offset" for kw in node.keywords)
            and (_is_explicit_daily_frequency(configured_freq) or inferred_daily_only)
        ):
            style_kw = next((kw.value for kw in node.keywords if kw.arg == "style"), None)
            if style_kw is not None and _is_zero_market_order_style(style_kw, mod_aliases, module_bindings):
                issues.append(issue(
                    "futures-daily-market-order-zero",
                    "期货纯日频回测中 get_current_data().last_price 为 NaN，直接传入 MarketOrderStyle(0) "
                    "会回退读取 last_price 并导致 order() 拒单返回 None；请改用显式有限正保护价"
                    "（如 get_trade_rules() 的 up_price/down_price 或 high_limit/low_limit）。",
                    level="inconclusive",
                    path=str(source_path),
                    line=getattr(node, "lineno", None),
                    function="order",
                ))
        elif isinstance(node, ast.Call) and call_name(node) in {"get_price", "history"}:
            fn_name = call_name(node) or ""
            if configured_kcount is not None:
                requested_count = _extract_bar_count(node, fn_name)
                if requested_count is not None and requested_count > configured_kcount:
                    issues.append(issue(
                        "kcount-below-window",
                        "%s(...) 请求 %d 根 K 线，但 tradesetting.json 的 kcount 仅为 %d；请将 kcount 至少提高至 %d（并留出停牌/缺失余量）避免预加载不足。"
                        % (fn_name, requested_count, configured_kcount, requested_count),
                        path=str(source_path),
                        line=getattr(node, "lineno", None),
                        function=fn_name,
                        requestedCount=requested_count,
                        configuredKcount=configured_kcount,
                    ))
            if fn_name == "get_price":
                call_freq = next(
                    (
                        _string_literal(kw.value)
                        for kw in node.keywords
                        if kw.arg in {"frequency", "freq"}
                    ),
                    None,
                )
                include_now_true = any(
                    kw.arg == "include_now" and _is_true_literal(kw.value)
                    for kw in node.keywords
                )
                if include_now_true:
                    effective_freq = call_freq if call_freq is not None else configured_freq
                    if _is_intraday_frequency(effective_freq):
                        issues.append(issue(
                            "intraday-include-now",
                            "分钟/tick 策略调用 get_price(..., include_now=True) 会消费尚未闭合的当前 bar；"
                            "默认应设为 include_now=False，确需使用时须在说明/params.json 中写清理由并人工复审。",
                            level="inconclusive",
                            path=str(source_path),
                            line=getattr(node, "lineno", None),
                            frequency=effective_freq,
                        ))
                    elif effective_freq is None or _is_explicit_daily_frequency(effective_freq):
                        issues.append(issue(
                            "daily-include-now",
                            "日线简单回测中显式调用 get_price(..., include_now=True) 会将 visible_date 放宽至 "
                            "current_dt.date() 23:59:59，即使在 15:00 前也能读取当天收盘日线（主动窥视当日未来数据）；"
                            "默认应设为 include_now=False，确需使用时须在说明/params.json 中写清理由并人工复审。",
                            level="inconclusive",
                            path=str(source_path),
                            line=getattr(node, "lineno", None),
                            frequency=effective_freq or "daily",
                        ))
                has_count = any(kw.arg == "count" for kw in node.keywords)
                has_end_date = any(kw.arg == "end_date" for kw in node.keywords) or len(node.args) >= 3
                if has_count and not has_end_date and _is_explicit_daily_frequency(call_freq):
                    issues.append(issue(
                        "daily-get-price-missing-end-date",
                        "日线 get_price(..., count=..., frequency=%r) 省略 end_date 可能返回非预期截止区间；"
                        "建议显式传入 end_date=f'{context.previous_date} 23:59:59'（或传 [security] 列表，规避 zltquant 0.1.11 单标纯日期漏掉 end_date 当天）或改用 history(...)。" % call_freq,
                        level="inconclusive",
                        path=str(source_path),
                        line=getattr(node, "lineno", None),
                        frequency=call_freq,
                    ))
        elif id(node) not in docstrings:
            literal = _string_literal(node)
            if literal is not None and UNCONVERTED_SECURITY_RE.match(literal):
                issues.append(issue(
                    "unconverted-security-code",
                    "发现未转换为 ZLT 格式的证券代码字面量 %r；必须转为 sh/sz/bj 或期货交易所前缀格式（注意 000300.XSHG 对应 sz399300）。" % literal,
                    path=str(source_path),
                    line=getattr(node, "lineno", None),
                    codeLiteral=literal,
                ))

    g_visitor = UnboundGlobalGVisitor(module_bindings)
    g_visitor.visit(tree)
    seen_g_lines: Set[int] = set()
    for line, attr in g_visitor.hits:
        if line in seen_g_lines:
            continue
        seen_g_lines.add(line)
        issues.append(issue(
            "joinquant-global-g",
            "未导入 zltquant.g（或未在作用域内绑定 g）就使用了 g.%s，运行时会抛出 NameError；"
            "请确认已通过 from zltquant import * / from zltquant import g 导入，或将策略状态迁至 context.*。" % attr,
            path=str(source_path),
            line=line,
            attribute=attr,
        ))

    order_visitor = OrderReturnAttrVisitor(module_aliases=mod_aliases)
    order_visitor.visit(tree)
    for line, fn, attr in order_visitor.hits:
        issues.append(issue(
            "order-return-attribute-access",
            "ZLT 的 %s(...) 返回 order_id 字符串而非订单对象，访问 .%s 会在运行时抛出 AttributeError；"
            "改用 get_orders(order_id) 或查询 context.portfolio.positions。" % (fn, attr),
            path=str(source_path),
            line=line,
            function=fn,
            attribute=attr,
        ))

    config_benchmark = nested(tradesetting or {}, ("base_tpl_obj", "benchmark"))
    expected_bench = config_benchmark.strip().lower() if isinstance(config_benchmark, str) and config_benchmark.strip() else None
    if expected_bench in FLAT_BENCHMARK_CODES:
        recommended = FLAT_BENCHMARK_CODES[expected_bench]
        issues.append(issue(
            "flat-benchmark-code",
            "tradesetting.json 的 base_tpl_obj.benchmark=%r 在 ZLT 回测中可能返回水平基准线；建议改用 %r。"
            % (config_benchmark, recommended),
            level="inconclusive",
            path=str(source_path),
            benchmark=config_benchmark,
            recommendedBenchmark=recommended,
            source="tradesetting",
        ))
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and call_name(node) == "set_benchmark" and node.args):
            continue
        code_bench = _string_literal(node.args[0])
        if code_bench is None or not code_bench.strip():
            continue
        lowered_bench = code_bench.strip().lower()
        if lowered_bench in FLAT_BENCHMARK_CODES:
            recommended = FLAT_BENCHMARK_CODES[lowered_bench]
            issues.append(issue(
                "flat-benchmark-code",
                "set_benchmark(%r) 在 ZLT 回测中可能返回水平基准线；建议改用 %r。"
                % (code_bench, recommended),
                level="inconclusive",
                path=str(source_path),
                line=getattr(node, "lineno", None),
                benchmark=code_bench,
                recommendedBenchmark=recommended,
                source="code",
            ))
        if expected_bench is not None and lowered_bench != expected_bench:
            issues.append(issue(
                "benchmark-code-config-drift",
                "源码 set_benchmark(%r) 与 tradesetting.json 的 base_tpl_obj.benchmark=%r 不一致；必须对齐两者避免静默偏差。"
                % (code_bench, config_benchmark),
                path=str(source_path),
                line=getattr(node, "lineno", None),
                codeBenchmark=code_bench,
                configBenchmark=config_benchmark,
            ))

    top_level_funcs: Dict[str, ast.AST] = {}
    if isinstance(tree, ast.Module):
        for stmt in tree.body:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                top_level_funcs[stmt.name] = stmt
    strategy_uses_futures = any(
        isinstance(n, ast.Call)
        and (
            (_zlt_call_target(n, mod_aliases, module_bindings) == "order" and any(kw.arg == "offset" for kw in n.keywords))
            or (_zlt_call_target(n, mod_aliases, module_bindings) == "set_order_cost" and _has_futures_subportfolio_type(n))
        )
        for n in ast.walk(tree)
    )
    is_daily_strategy = _is_explicit_daily_frequency(configured_freq) or inferred_daily_only
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        sched_fn = _zlt_call_target(node, mod_aliases, module_bindings)
        if sched_fn not in SCHEDULE_TIME_ARG_INDEX:
            continue
        time_lit = _extract_schedule_time_literal(node, sched_fn)
        if not _is_closing_auction_clock(time_lit):
            continue
        cb_name, inline_cb = _extract_schedule_callback(node)
        cb_node = inline_cb if inline_cb is not None else (top_level_funcs.get(cb_name) if cb_name else None)
        if cb_node is None:
            continue
        order_lines = _collect_reachable_market_order_lines(cb_node, top_level_funcs, mod_aliases, module_bindings)
        if not order_lines:
            continue
        issues.append(issue(
            "closing-auction-market-order",
            "%s(%s, time=%r) 位于 A 股收盘集合竞价时段（14:57–15:00），ZLT 引擎在该时段会拒绝市价单"
            "（当前时间不允许申报市价单）且回测仍可能以 status=5 静默结束；日频请改用 handle_data / "
            "run_daily(time='open') / 连续竞价时点（如 14:55），或显式使用 LimitOrderStyle。"
            % (sched_fn, cb_name or "", time_lit),
            level="blocked" if (is_daily_strategy and not strategy_uses_futures) else "inconclusive",
            path=str(source_path),
            line=getattr(node, "lineno", None),
            scheduleFunction=sched_fn,
            callback=cb_name,
            time=time_lit,
            orderLines=order_lines,
        ))

    return issues

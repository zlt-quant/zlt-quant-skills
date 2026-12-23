"""Core AST helpers, constants, and status-reduction visitor for strategy semantic checks."""

from __future__ import annotations

import ast
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple


DEFAULT_ZLT_MODULE_ALIASES = frozenset({"zlt", "zltquant"})
DAILY_PRICE_FIELDS = {"last_price", "day_open"}
CURRENT_DATA_STATUS_FIELDS = {"paused", "is_st"}
STATUS_REDUCTIONS = {"all", "any", "max", "min", "sum"}
CANDIDATE_NAME = re.compile(
    r"(?:candidate|rank|score|stock|selected|target|universe|tradable|pool)", re.I
)
PORTFOLIO_KEYS = (
    "activeHolding",
    "maxHoldings",
    "ranking",
    "weight",
    "targetCash",
    "reentry",
    "equalWeightDenominator",
    "minOrderValue",
)
BACKTEST_FIELDS = (
    ("start", ("start",)),
    ("end", ("end",)),
    ("freq", ("freq",)),
    ("tradeType", ("trade_type",)),
    ("benchmark", ("base_tpl_obj", "benchmark")),
    ("initialCapital", ("initial_capital",)),
    ("matchingMode", ("base_tpl_obj", "matching_mode")),
    ("market", ("marketIds",)),
    ("kcount", ("kcount",)),
)


def issue(code: str, message: str, level: str = "blocked", **evidence: Any) -> Dict[str, Any]:
    result = {"code": code, "level": level, "message": message}
    result.update(evidence)
    return result


def load_json(path: Path, label: str, issues: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not path.is_file():
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        issues.append(issue("invalid-json", "%s 无法解析: %s" % (label, exc), path=str(path)))
        return None
    if not isinstance(value, dict):
        issues.append(issue("invalid-json", "%s 顶层必须是对象" % label, path=str(path)))
        return None
    return value


def nested(value: Dict[str, Any], keys: Iterable[str]) -> Any:
    current: Any = value
    for key in keys:
        if not isinstance(current, dict) or key not in current:
            return None
        current = current[key]
    return current


def normalized(value: Any) -> Any:
    if isinstance(value, list):
        return sorted(str(item) for item in value)
    if isinstance(value, str):
        return value.strip()
    return value


def comparable(field: str, value: Any) -> Any:
    normalized_value = normalized(value)
    if field == "matchingMode" and isinstance(normalized_value, str):
        return re.split(r"[\s(（]", normalized_value, maxsplit=1)[0]
    return normalized_value


def sha256_file(path: Path) -> Optional[str]:
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def assigned_names(node: ast.AST) -> List[str]:
    targets: List[ast.AST] = []
    if isinstance(node, ast.Assign):
        targets = list(node.targets)
    elif isinstance(node, ast.AnnAssign):
        targets = [node.target]
    return [target.id for target in targets if isinstance(target, ast.Name)]


def assignment_value(node: ast.AST) -> Optional[ast.AST]:
    if isinstance(node, ast.Assign):
        return node.value
    if isinstance(node, ast.AnnAssign):
        return node.value
    return None


def zlt_module_aliases(tree: ast.AST) -> Set[str]:
    """Return local names referencing the ``zltquant`` top-level module."""
    aliases: Set[str] = set(DEFAULT_ZLT_MODULE_ALIASES)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "zltquant":
                    aliases.add(alias.asname or "zltquant")
    return aliases


def is_named_call(
    node: ast.AST,
    name: str,
    module_aliases: Optional[Set[str]] = None,
) -> bool:
    if not isinstance(node, ast.Call):
        return False
    if isinstance(node.func, ast.Name) and node.func.id == name:
        return True
    if isinstance(node.func, ast.Attribute) and node.func.attr == name:
        allowed = DEFAULT_ZLT_MODULE_ALIASES if module_aliases is None else module_aliases
        return isinstance(node.func.value, ast.Name) and node.func.value.id in allowed
    return False


def call_name(node: ast.Call) -> Optional[str]:
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return None


def is_zero_literal(node: ast.AST) -> bool:
    if isinstance(node, ast.Constant):
        return node.value == 0
    if sys.version_info < (3, 8) and hasattr(ast, "Num") and isinstance(node, ast.Num):
        return node.n == 0
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        return is_zero_literal(node.operand)
    return False


def is_equal_weight(portfolio: Any) -> bool:
    if not isinstance(portfolio, dict):
        return False
    value = portfolio.get("weight")
    if value is None:
        return False
    text = str(value).strip()
    if re.search(r"equal-at-entry|entry[- ]only", text, re.I):
        return False
    if re.search(r"\b(?:not|non)[\s-]+equal\b", text, re.I):
        return False
    if re.search(r"(?:^|[^a-z])equal(?:[^a-z]|$)", text, re.I):
        return True
    compact_text = re.sub(r"\s+", "", text)
    if re.search(r"(?:非|不(?:是|采用|使用|按|实行|执行|采取)?)等权", compact_text):
        return False
    return "等权" in compact_text


def is_current_collection(
    node: ast.AST,
    aliases: Set[str],
    module_aliases: Optional[Set[str]] = None,
) -> bool:
    return is_named_call(node, "get_current_data", module_aliases=module_aliases) or (
        isinstance(node, ast.Name) and node.id in aliases
    )


def current_data_aliases(tree: ast.AST) -> Tuple[Set[str], Set[str]]:
    mod_aliases = zlt_module_aliases(tree)
    collections: Set[str] = set()
    items: Set[str] = set()
    changed = True
    while changed:
        changed = False
        for node in ast.walk(tree):
            value = assignment_value(node)
            if value is None:
                continue
            names = assigned_names(node)
            if is_named_call(value, "get_current_data", module_aliases=mod_aliases):
                for name in names:
                    if name not in collections:
                        collections.add(name)
                        changed = True
            if isinstance(value, ast.Name) and value.id in collections:
                for name in names:
                    if name not in collections:
                        collections.add(name)
                        changed = True
            if isinstance(value, ast.Subscript) and is_current_collection(
                value.value, collections, module_aliases=mod_aliases
            ):
                for name in names:
                    if name not in items:
                        items.add(name)
                        changed = True
    return collections, items


def is_current_item(
    node: ast.AST,
    collections: Set[str],
    items: Set[str],
    module_aliases: Optional[Set[str]] = None,
) -> bool:
    if isinstance(node, ast.Name) and node.id in items:
        return True
    if isinstance(node, ast.Subscript):
        return is_current_collection(node.value, collections, module_aliases=module_aliases)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        return node.func.attr == "get" and is_current_collection(
            node.func.value, collections, module_aliases=module_aliases
        )
    return False


def positive_slice_limit(node: ast.Subscript) -> Optional[int]:
    part = node.slice
    if sys.version_info < (3, 9) and hasattr(ast, "Index") and isinstance(part, ast.Index):  # pragma: no cover - Python 3.8
        part = part.value
    if not isinstance(part, ast.Slice) or part.lower is not None or part.step is not None:
        return None
    upper = part.upper
    if isinstance(upper, ast.Constant) and isinstance(upper.value, int):
        return upper.value if upper.value > 0 else None
    if sys.version_info < (3, 8) and hasattr(ast, "Num") and isinstance(upper, ast.Num) and isinstance(upper.n, int):
        return upper.n if upper.n > 0 else None
    return None


def attribute_names(node: ast.AST) -> Set[str]:
    return {child.attr for child in ast.walk(node) if isinstance(child, ast.Attribute)}


def truth_tested_atoms(node: ast.AST) -> Iterable[ast.AST]:
    """Yield expressions whose values Python coerces directly to bool."""
    if isinstance(node, ast.BoolOp):
        for value in node.values:
            yield from truth_tested_atoms(value)
        return
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        yield from truth_tested_atoms(node.operand)
        return
    yield node


def is_multi_status_call(node: ast.AST, literal_state_lists: Set[str]) -> bool:
    if not isinstance(node, ast.Call) or call_name(node) != "is_status":
        return False
    status_type = next(
        (keyword.value for keyword in node.keywords if keyword.arg == "status_type"),
        node.args[2] if len(node.args) >= 3 else None,
    )
    return (
        isinstance(status_type, (ast.List, ast.Tuple, ast.Set)) and len(status_type.elts) > 1
    ) or (isinstance(status_type, ast.Name) and status_type.id in literal_state_lists)


def is_status_normalizer(node: ast.AST) -> bool:
    return isinstance(node, ast.Name) and node.id == "normalize_status_flag"


def is_explicit_status_mapping(node: ast.Call) -> bool:
    if not isinstance(node.func, ast.Attribute) or not node.args:
        return False
    if node.func.attr in {"applymap", "map"}:
        return is_status_normalizer(node.args[0])
    if node.func.attr != "apply" or not isinstance(node.args[0], ast.Lambda):
        return False
    mapper = node.args[0]
    if len(mapper.args.args) != 1:
        return False
    column_name = mapper.args.args[0].arg
    body = mapper.body
    return (
        isinstance(body, ast.Call)
        and isinstance(body.func, ast.Attribute)
        and body.func.attr == "map"
        and isinstance(body.func.value, ast.Name)
        and body.func.value.id == column_name
        and bool(body.args)
        and is_status_normalizer(body.args[0])
    )


def derives_from_raw_multi_status(node: ast.AST, aliases: Set[str]) -> bool:
    """Track DataFrame method chains until the documented cell normalizer."""
    if isinstance(node, ast.Name):
        return node.id in aliases
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        if is_explicit_status_mapping(node):
            return False
        return derives_from_raw_multi_status(node.func.value, aliases)
    if isinstance(node, ast.Subscript):
        return derives_from_raw_multi_status(node.value, aliases)
    return False


class StatusReductionVisitor(ast.NodeVisitor):
    """Track local bindings in order; conditional writes cannot prove normalization."""

    def __init__(self) -> None:
        self.raw: Set[str] = set()
        self.state_lists: Set[str] = set()
        self.reductions: List[Tuple[ast.Call, List[str]]] = []
        self.seen_reductions: Set[ast.Call] = set()
        self.loop_jumps: List[Tuple[Set[str], Set[str]]] = []

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        saved_raw, saved_lists = self.raw, self.state_lists
        saved_jumps, self.loop_jumps = self.loop_jumps, []
        self.raw, self.state_lists = saved_raw.copy(), saved_lists.copy()
        arguments = getattr(node, "args", None)
        if arguments is not None:
            for argument in ast.walk(arguments):
                if isinstance(argument, ast.arg):
                    self.raw.discard(argument.arg)
                    self.state_lists.discard(argument.arg)
        body = node.body if isinstance(node.body, list) else [node.body]
        for statement in body:
            self.visit(statement)
        self.raw, self.state_lists = saved_raw, saved_lists
        self.loop_jumps = saved_jumps

    visit_AsyncFunctionDef = visit_FunctionDef
    visit_Lambda = visit_FunctionDef

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        # Class attributes do not shadow the enclosing cells captured by methods.
        saved_raw, saved_lists = self.raw.copy(), self.state_lists.copy()
        self.generic_visit(node)
        self.raw, self.state_lists = saved_raw, saved_lists

    def visit_Assign(self, node: ast.Assign) -> None:
        value = assignment_value(node)
        if value is None:
            return
        # Inspect the RHS against the old binding before replacing any target.
        self.visit(value)
        raw = is_multi_status_call(value, self.state_lists) or derives_from_raw_multi_status(value, self.raw)
        state_list = (
            isinstance(value, (ast.List, ast.Tuple, ast.Set)) and len(value.elts) > 1
        ) or (isinstance(value, ast.Name) and value.id in self.state_lists)
        for name in assigned_names(node):
            (self.raw.add if raw else self.raw.discard)(name)
            (self.state_lists.add if state_list else self.state_lists.discard)(name)

    visit_AnnAssign = visit_Assign

    def visit_Call(self, node: ast.Call) -> None:
        if (
            isinstance(node.func, ast.Attribute)
            and node.func.attr in STATUS_REDUCTIONS
            and derives_from_raw_multi_status(node.func.value, self.raw)
            and node not in self.seen_reductions
        ):
            self.seen_reductions.add(node)
            self.reductions.append((node, sorted(self.raw)))
        self.generic_visit(node)

    def visit_If(self, node: ast.If) -> None:
        self.visit(node.test)
        before_raw, before_lists = self.raw.copy(), self.state_lists.copy()
        for statement in node.body:
            self.visit(statement)
        body_raw, body_lists = self.raw, self.state_lists
        self.raw, self.state_lists = before_raw, before_lists
        for statement in node.orelse:
            self.visit(statement)
        self.raw |= body_raw
        self.state_lists |= body_lists

    def visit_block(self, statements: List[ast.stmt]) -> Tuple[Set[str], Set[str]]:
        """Visit in execution order and retain states for exceptional exits."""
        possible_raw, possible_lists = self.raw.copy(), self.state_lists.copy()
        for statement in statements:
            self.visit(statement)
            possible_raw |= self.raw
            possible_lists |= self.state_lists
        return possible_raw, possible_lists

    def visit_For(self, node: ast.For) -> None:
        self.visit(node.iter)
        self.visit_loop(node)

    visit_AsyncFor = visit_For

    def visit_While(self, node: ast.While) -> None:
        self.visit_loop(node)

    def visit_loop(self, node: ast.AST) -> None:
        entry_raw, entry_lists = self.raw.copy(), self.state_lists.copy()
        jumps: Tuple[Set[str], Set[str]] = (set(), set())
        self.loop_jumps.append(jumps)
        # Bindings form finite sets. Join the back edge until no new raw alias
        # or status-list alias can reach a subsequent iteration.
        while True:
            self.raw, self.state_lists = entry_raw.copy(), entry_lists.copy()
            if isinstance(node, ast.While):
                self.visit(node.test)
            self.visit_block(node.body)
            next_raw = entry_raw | self.raw | jumps[0]
            next_lists = entry_lists | self.state_lists | jumps[1]
            if next_raw == entry_raw and next_lists == entry_lists:
                break
            entry_raw, entry_lists = next_raw, next_lists
        self.loop_jumps.pop()
        self.raw, self.state_lists = next_raw, next_lists
        self.visit_block(node.orelse)
        # A break skips the else suite; zero iterations retain the entry state.
        self.raw |= jumps[0]
        self.state_lists |= jumps[1]

    def visit_Break(self, node: ast.Break) -> None:
        if self.loop_jumps:
            self.loop_jumps[-1][0].update(self.raw)
            self.loop_jumps[-1][1].update(self.state_lists)

    visit_Continue = visit_Break

    def visit_With(self, node: ast.With) -> None:
        for item in node.items:
            self.visit(item.context_expr)
        possible_raw, possible_lists = self.visit_block(node.body)
        # A context manager may suppress an exception before normalization.
        self.raw |= possible_raw
        self.state_lists |= possible_lists

    visit_AsyncWith = visit_With

    def visit_Try(self, node: ast.Try) -> None:
        interrupted_raw, interrupted_lists = self.visit_block(node.body)
        self.visit_block(node.orelse)
        exit_raw = self.raw | interrupted_raw
        exit_lists = self.state_lists | interrupted_lists
        for handler in node.handlers:
            self.raw, self.state_lists = interrupted_raw.copy(), interrupted_lists.copy()
            if handler.type is not None:
                self.visit(handler.type)
            self.visit_block(handler.body)
            exit_raw |= self.raw
            exit_lists |= self.state_lists
        self.raw, self.state_lists = exit_raw, exit_lists
        self.visit_block(node.finalbody)

    def generic_visit(self, node: ast.AST) -> None:
        # Other compound statements (loops, try, with) are conservatively joined
        # with their entry state: a body may not finish or may not execute at all.
        compound = isinstance(node, ast.stmt) and any(
            isinstance(child, (ast.stmt, ast.ExceptHandler))
            for child in ast.iter_child_nodes(node)
        )
        if not compound:
            super().generic_visit(node)
            return
        possible_raw, possible_lists = self.raw.copy(), self.state_lists.copy()
        for child in ast.iter_child_nodes(node):
            self.raw |= possible_raw
            self.state_lists |= possible_lists
            self.visit(child)
            possible_raw |= self.raw
            possible_lists |= self.state_lists
        self.raw, self.state_lists = possible_raw, possible_lists


def filtered_collections(tree: ast.AST) -> Set[str]:
    result: Set[str] = set()
    empty_lists: Set[str] = set()
    for node in ast.walk(tree):
        value = assignment_value(node)
        if value is None:
            continue
        names = assigned_names(node)
        if isinstance(value, ast.ListComp):
            attrs = attribute_names(value)
            if "paused" in attrs:
                result.update(names)
        elif isinstance(value, ast.List) and not value.elts:
            empty_lists.update(names)
    for node in ast.walk(tree):
        if not isinstance(node, (ast.For, ast.While)):
            continue
        attrs = attribute_names(node)
        if "paused" not in attrs:
            continue
        for child in ast.walk(node):
            if not isinstance(child, ast.Call) or not isinstance(child.func, ast.Attribute):
                continue
            if child.func.attr == "append" and isinstance(child.func.value, ast.Name):
                name = child.func.value.id
                if name in empty_lists:
                    result.add(name)
    return result


def _string_literal(node: ast.AST) -> Optional[str]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if sys.version_info < (3, 8) and hasattr(ast, "Str") and isinstance(node, ast.Str):
        return node.s
    return None


def _target_names(target: ast.AST) -> Set[str]:
    names: Set[str] = set()
    if isinstance(target, ast.Name):
        names.add(target.id)
    elif isinstance(target, (ast.Tuple, ast.List)):
        for elt in target.elts:
            names.update(_target_names(elt))
    elif isinstance(target, ast.Starred):
        names.update(_target_names(target.value))
    return names


ZLT_GLOBAL_G_STAR_MODULES = frozenset({
    "zltquant",
    "zltquant.util",
    "zltquant.util.zlt_object",
})


def _collect_scope_bindings(body: List[ast.stmt]) -> Set[str]:
    bound: Set[str] = set()

    def walk_same_scope(node: ast.AST) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bound.add(node.name)
            return
        if isinstance(node, (ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            return
        if isinstance(node, ast.Assign):
            for target in node.targets:
                bound.update(_target_names(target))
        elif isinstance(node, ast.AnnAssign):
            bound.update(_target_names(node.target))
        elif isinstance(node, (ast.For, ast.AsyncFor)):
            bound.update(_target_names(node.target))
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            for item in node.items:
                if item.optional_vars is not None:
                    bound.update(_target_names(item.optional_vars))
        elif isinstance(node, ast.ExceptHandler) and isinstance(node.name, str):
            bound.add(node.name)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                bound.add(alias.asname or alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name == "*":
                    if node.module in ZLT_GLOBAL_G_STAR_MODULES:
                        bound.add("g")
                else:
                    bound.add(alias.asname or alias.name.split(".")[0])
        for child in ast.iter_child_nodes(node):
            walk_same_scope(child)

    for stmt in body:
        walk_same_scope(stmt)
    return bound


def _docstring_nodes(tree: ast.AST) -> Set[int]:
    ids: Set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if node.body and isinstance(node.body[0], ast.Expr) and _string_literal(node.body[0].value) is not None:
                ids.add(id(node.body[0].value))
    return ids

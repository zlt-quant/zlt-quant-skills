"""Data readers, column resolution, and shared constants for backtest_summary."""
from __future__ import annotations

import csv
import json
import os
from typing import Any


SCHEMA_VERSION = 4

# Encodings to try, in order. ZLTClient writes UTF-8 (CSV exports with BOM);
# the gbk/gb18030/cp936 tail is a defensive fallback for older artifacts only.
ENCODINGS = ("utf-8-sig", "utf-8", "gbk", "gb18030", "cp936")

NORMAL_REJECTION_PATTERNS: tuple[tuple[str, str], ...] = (
    ("MINIMUM_TRADABLE_QUANTITY", "最大可购买数量低于最小申报数"),
    ("MINIMUM_EXECUTABLE_QUANTITY", "可成交数量少于最小申报量"),
    ("INSUFFICIENT_CASH", "账户资金不足"),
    ("SECURITY_PAUSED", "停牌中，停止交易"),
    ("ZERO_ORDER_QUANTITY", "委托数量不能为0"),
    ("TARGET_VALUE_ALREADY_REACHED", "目标市值已经达到指定值，不能做仓位调整"),
)
STRUCTURAL_FAILURE_PATTERNS: tuple[tuple[str, str], ...] = (
    ("MARKET_ORDER_TIME_REJECTED", "当前时间不允许申报市价单"),
)
EXPECTED_FOLLOWUP_PATTERNS: tuple[tuple[str, str], ...] = (
    ("BUY_ORDER_RETURNED_NONE", "买入委托失败，本次信号放弃"),
    ("SELL_ORDER_RETURNED_NONE", "到期卖出委托失败，下一交易日重试"),
)
UNKNOWN_FAILURE_MARKERS = ("失败", "错误", "[error]", "exception", "traceback")

# Column aliases. KEYS are the canonical labels we use in the output JSON
# and the markdown report. VALUES are the candidate column headers we
# accept (Chinese first, English fallback to the SQL column name). The
# resolver matches in order and never falls back to positional access,
# so a CSV with the columns shuffled still produces correct output and
# a CSV missing a required column fails loudly.
DETAIL_COL_ALIASES: dict[str, tuple[str, ...]] = {
    "累计收益率": ("策略收益", "strategy_profit"),
    "年化收益率": ("策略年化收益", "年化收益", "annualized_profit"),
    "累计超额收益率": ("超额收益", "excess_profit"),
    "基准收益率": ("基准收益", "benchmark_profit"),
    "阿尔法": ("阿尔法", "alpha"),
    "贝塔": ("贝塔", "beta"),
    "夏普比率": ("夏普比率", "sharpe_ratio"),
    "胜率": ("胜率", "win_rate"),
    "盈亏比": ("盈亏比", "profit_loss_ratio"),
    "最大回撤": ("最大回撤", "max_drawdown"),
    "索提诺比率": ("索提诺比率", "sortino_ratio"),
    "日均超额收益": ("日均超额收益", "daily_excess_profit"),
    "超额收益最大回撤": ("超额收益最大回撤", "excess_profit_max_drawdown"),
    "超额收益夏普比率": ("超额收益夏普比率", "excess_profit_sharpe_ratio"),
    "日胜率": ("日胜率", "daily_win_rate"),
    "盈利次数": ("盈利次数", "num_winning_trades"),
    "亏损次数": ("亏损次数", "num_losing_trades"),
    "信息比率": ("信息比率", "information_ratio"),
    "策略波动率": ("策略波动率", "strategy_volatility"),
    "基准波动率": ("基准波动率", "benchmark_volatility"),
    # Non-DB columns enriched by the MCP exporter:
    "总资产": ("总资产", "total_asset"),
    # 初始资金 was named as an input by derived_metrics ("detail.初始资金") long before
    # anything read it. Without it, every run read straight from a run directory left
    # end_asset.initial_capital null, which nulls 净利润金额, 手续费占收益比,
    # 盈亏平衡滑点 and the whole 滑点敏感性 block — the three most cost-relevant
    # outputs — while the number sat in this very CSV.
    "初始资金": ("初始资金", "initial_capital"),
    "可用资金": ("可用资金", "可用金额", "available_cash"),
    "仓位比例": ("仓位比例", "当前仓位", "position_rate", "position_ratio"),
    "仓位": ("仓位", "position"),
    "换手率": ("换手率", "turnover_rate", "turnover"),
    "日期": ("日期", "date"),
}

# Metric kind drives both unit handling and markdown formatting.
# pct  = stored as a percentage number (10.46 means 10.46%)
# ratio = unitless ratio rendered as a 4-decimal number
# int  = integer count
METRIC_KIND: dict[str, str] = {
    "累计收益率": "pct",
    "年化收益率": "pct",
    "基准收益率": "pct",
    "累计超额收益率": "pct",
    "阿尔法": "ratio",
    "贝塔": "ratio",
    "信息比率": "ratio",
    "夏普比率": "ratio",
    "索提诺比率": "ratio",
    "最大回撤": "pct",
    "策略波动率": "pct",
    "基准波动率": "pct",
    "胜率": "pct",
    "盈亏比": "ratio",
    "日均超额收益": "pct",
    "超额收益最大回撤": "pct",
    "超额收益夏普比率": "ratio",
    "日胜率": "pct",
    "盈利次数": "int",
    "亏损次数": "int",
}

# Metric label → output order. Keeps JSON insertion order stable and
# matches the markdown table row order.
METRIC_ORDER: tuple[str, ...] = tuple(METRIC_KIND.keys())


def parse_float(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        s = str(value).strip()
        if not s or s.lower() in {"nan", "none", "null"}:
            return None
        return float(s)
    except (TypeError, ValueError):
        return None


def parse_int(value: Any) -> int | None:
    f = parse_float(value)
    if f is None:
        return None
    return int(f)


def epoch_ms_to_iso(ms: Any) -> str | None:
    n = parse_float(ms)
    if n is None:
        return None
    import datetime as dt

    exchange_tz = dt.timezone(dt.timedelta(hours=8))
    return dt.datetime.fromtimestamp(n / 1000, tz=exchange_tz).date().isoformat()


def read_csv_rows(path: str) -> tuple[list[str], list[list[str]], str]:
    """Read a CSV, trying encodings until headers are clean (no U+FFFD).
    Returns (headers, data rows, chosen encoding)."""
    last_error: Exception | None = None
    for enc in ENCODINGS:
        try:
            with open(path, "r", encoding=enc, newline="") as f:
                reader = csv.reader(f)
                rows = list(reader)
        except (UnicodeDecodeError, csv.Error) as exc:
            last_error = exc
            continue
        if not rows:
            continue
        headers = [h.strip() for h in rows[0]]
        # Reject if the decoded headers contain replacement chars — we
        # decoded with the wrong codec and got mojibake.
        if any("�" in h for h in headers):
            continue
        return headers, rows[1:], enc
    raise ValueError(
        f"无法解码 CSV（尝试了 {ENCODINGS}，最后一次错误：{last_error}）：{path}"
    )


def resolve_columns(
    headers: list[str], alias_map: dict[str, tuple[str, ...]]
) -> dict[str, int]:
    """Build {canonical_label: column_index} for every alias group that
    matches at least one header. Missing labels are simply absent from
    the returned dict — caller decides which are required."""
    out: dict[str, int] = {}
    header_to_idx = {h: i for i, h in enumerate(headers)}
    for canonical, aliases in alias_map.items():
        for alias in aliases:
            if alias in header_to_idx:
                out[canonical] = header_to_idx[alias]
                break
    return out


def fetch_detail_metrics(
    rows: list[list[str]], col_idx: dict[str, int]
) -> dict[str, Any]:
    if not rows:
        return {}
    last = rows[-1]
    out: dict[str, Any] = {}
    for label in METRIC_ORDER:
        idx = col_idx.get(label)
        if idx is None or idx >= len(last):
            out[label] = None
            continue
        if METRIC_KIND[label] == "int":
            out[label] = parse_int(last[idx])
        else:
            out[label] = parse_float(last[idx])
    return out


def fetch_detail_extras(
    rows: list[list[str]], col_idx: dict[str, int]
) -> dict[str, Any]:
    if not rows:
        return {}
    last = rows[-1]
    first = rows[0]
    date_idx = col_idx.get("日期")
    cum_return_idx = col_idx.get("累计收益率")
    turnover_idx = col_idx.get("换手率")
    position_idx = col_idx.get("仓位比例")
    if position_idx is None:
        position_idx = col_idx.get("仓位")

    def cell(label: str, row: list[str]) -> str | None:
        idx = col_idx.get(label)
        if idx is None or idx >= len(row):
            return None
        return row[idx]

    return {
        "total_asset": parse_float(cell("总资产", last)),
        # 取**首行**：初始资金是常量列，但末行也可能被引擎改写，首行才是入场那笔。
        "initial_capital": parse_float(cell("初始资金", first)),
        "available_cash": parse_float(cell("可用资金", last)),
        "position_rate": parse_float(cell("仓位比例", last)) or parse_float(cell("仓位", last)),
        "turnover_rate": parse_float(cell("换手率", last)),
        "avg_turnover_rate": _column_avg(rows, turnover_idx),
        "annual_turnover_rate": _annualized_turnover_rate(rows, date_idx, turnover_idx),
        "max_position_rate": _column_max(rows, position_idx),
        "annual_returns": _annual_returns(rows, date_idx, cum_return_idx),
        "start_date": epoch_ms_to_iso(cell("日期", first)),
        "end_date": epoch_ms_to_iso(cell("日期", last)),
    }


def _annual_returns(
    rows: list[list[str]], date_idx: int | None, cum_return_idx: int | None
) -> dict[str, float]:
    """逐年策略收益，口径「年末累计 / 上年末累计 - 1，首年以 0 为基」。

    这是本仓已有的房规，不是新发明：report_html 的 annual_benchmark() 一直用它算
    基准的逐年收益。在此之前策略腿却按「当年首行 → 当年末行」算，于是分年度表把
    两套口径相减当成超额（实测 2020 年那一格 13.07 − 27.21 = −14.15pp）。两腿统一后
    才是同口径相减。

    旧口径的第二个洞是自己对不上自己：每跨一年就丢掉上年末行到当年首行那一段，
    逐年连乘因此不等于期末累计收益率（实测一次真实运行连乘 -8.98%、累计 -8.28%，
    差 0.70pp）。接链后逐年连乘恒等于累计收益率。

    读「策略收益」列而不是从「总资产」反推：累计收益率是引擎自己的记账口径，
    而「总资产」在 CSV 里是可选列，缺它时旧实现整块返回 {}。

    **行序不作任何假设**：按日期取每年的最后一行（同日多行取靠后那行，与渲染端
    「同一天多行只取最后一行」一致），而不是取插入顺序的末元素。旧实现直接信
    `assets[0]` / `assets[-1]`，明细一旦不是按日期排好就静默算错。
    """
    if date_idx is None or cum_return_idx is None:
        return {}
    last_of_year: dict[str, tuple[float, float]] = {}
    for row in rows:
        if date_idx >= len(row) or cum_return_idx >= len(row):
            continue
        date_value = parse_float(row[date_idx])
        date = epoch_ms_to_iso(date_value)
        cumulative = parse_float(row[cum_return_idx])
        if date is None or date_value is None or cumulative is None:
            continue
        year = date[:4]
        seen = last_of_year.get(year)
        if seen is None or date_value >= seen[0]:
            last_of_year[year] = (date_value, cumulative)

    out: dict[str, float] = {}
    previous = 0.0
    for year in sorted(last_of_year):
        current = last_of_year[year][1]
        base = 1.0 + previous / 100.0
        # 先推进链条再判跳过：被跳过的年份仍然把年末累计交给下一年，不断链。
        previous = current
        if base == 0:
            continue
        out[year] = ((1.0 + current / 100.0) / base - 1.0) * 100.0
    return out


def _annualized_turnover_rate(
    rows: list[list[str]], date_idx: int | None, turnover_idx: int | None
) -> float | None:
    if turnover_idx is None:
        return None

    total = 0.0
    count = 0
    seen_dates: set[str] = set()
    for row in rows:
        if turnover_idx >= len(row):
            continue
        value = parse_float(row[turnover_idx])
        if value is None:
            continue
        total += value
        count += 1
        if date_idx is not None and date_idx < len(row):
            date = epoch_ms_to_iso(row[date_idx])
            if date:
                seen_dates.add(date)

    if count == 0:
        return None

    # Detail rows are normally daily. Annualize the observed average daily
    # turnover rate to make SKILL.md's annual_turnover_rate contract usable.
    observed_days = len(seen_dates) if seen_dates else count
    if observed_days <= 0:
        return None
    return total / observed_days * 252.0


def _column_max(rows: list[list[str]], idx: int | None) -> float | None:
    if idx is None:
        return None
    best: float | None = None
    for row in rows:
        if idx >= len(row):
            continue
        v = parse_float(row[idx])
        if v is None:
            continue
        if best is None or v > best:
            best = v
    return best


def _column_avg(rows: list[list[str]], idx: int | None) -> float | None:
    if idx is None:
        return None
    total = 0.0
    count = 0
    for row in rows:
        if idx >= len(row):
            continue
        v = parse_float(row[idx])
        if v is None:
            continue
        total += v
        count += 1
    if count == 0:
        return None
    return total / count


def fetch_orders(headers: list[str], rows: list[list[str]]) -> dict[str, Any]:
    """Order metrics from the entrust CSV.

    Per the session evidence, the exporter's `order_side` column is
    unreliable (always 1). The authoritative direction lives in the
    `direction` / `买卖(方向)` column from the underlying DB. We match
    by name with several aliases and refuse to guess by position.
    """
    out = {
        "总委托数": 0,
        "已成交委托数": 0,
        "买入委托数": 0,
        "卖出委托数": 0,
        "手续费合计": 0.0,
        "卖出已实现盈亏合计": 0.0,
        "成交金额合计": 0.0,
        "买入成交金额": 0.0,
        "卖出成交金额": 0.0,
    }
    if not rows:
        return out

    aliases = {
        "order_status": ("委托状态", "order_status"),
        "commission": ("手续费", "commission"),
        "pnl": ("平仓盈亏", "pnl"),
        "trade_amount": ("成交金额", "trade_amount"),
        "trade_volume": ("成交数量", "volume_traded", "成交量"),
    }
    cols = resolve_columns(headers, aliases)
    header_to_idx = {h: i for i, h in enumerate(headers)}
    dir_idx = None
    dir_mode = "unknown"
    for name, mode in (
        ("买卖标记", "mark_0_buy_1_sell"),
        ("买卖(方向)", "one_buy_two_sell"),
        ("买卖方向", "one_buy_two_sell"),
        ("方向", "one_buy_two_sell"),
        ("direction", "one_buy_two_sell"),
        ("操作(多空)", "one_buy_two_sell"),
    ):
        if name in header_to_idx:
            dir_idx = header_to_idx[name]
            dir_mode = mode
            break
    status_idx = cols.get("order_status")
    comm_idx = cols.get("commission")
    pnl_idx = cols.get("pnl")
    amount_idx = cols.get("trade_amount")
    volume_idx = cols.get("trade_volume")

    total = 0
    buys = 0
    sells = 0
    filled = 0
    commission_total = 0.0
    sell_pnl_total = 0.0
    trade_amount_total = 0.0
    buy_amount_total = 0.0
    sell_amount_total = 0.0
    for row in rows:
        total += 1
        direction = row[dir_idx].strip() if dir_idx is not None and dir_idx < len(row) else ""
        status = row[status_idx].strip() if status_idx is not None and status_idx < len(row) else ""
        traded_qty = parse_float(row[volume_idx]) if volume_idx is not None and volume_idx < len(row) else None
        is_filled = status == "9" or (traded_qty is not None and traded_qty > 0)
        if is_filled:
            filled += 1
        if dir_mode == "mark_0_buy_1_sell":
            is_buy = direction in {"0", "buy", "BUY", "买入"}
            is_sell = direction in {"1", "sell", "SELL", "卖出"}
        else:
            is_buy = direction in {"1", "buy", "BUY", "买入"}
            is_sell = direction in {"2", "sell", "SELL", "卖出"}
        if is_buy:
            buys += 1
        elif is_sell:
            sells += 1
        if is_filled and comm_idx is not None and comm_idx < len(row):
            v = parse_float(row[comm_idx])
            if v is not None:
                commission_total += v
        amount = parse_float(row[amount_idx]) if amount_idx is not None and amount_idx < len(row) else None
        if is_filled and amount is not None:
            trade_amount_total += amount
            if is_buy:
                buy_amount_total += amount
            elif is_sell:
                sell_amount_total += amount
        if is_filled and is_sell and pnl_idx is not None and pnl_idx < len(row):
            v = parse_float(row[pnl_idx])
            if v is not None:
                sell_pnl_total += v
    out["总委托数"] = total
    out["已成交委托数"] = filled
    out["买入委托数"] = buys
    out["卖出委托数"] = sells
    out["手续费合计"] = round(commission_total, 2)
    out["卖出已实现盈亏合计"] = round(sell_pnl_total, 2)
    out["成交金额合计"] = round(trade_amount_total, 2)
    out["买入成交金额"] = round(buy_amount_total, 2)
    out["卖出成交金额"] = round(sell_amount_total, 2)
    return out


def fetch_final_positions(
    headers: list[str], rows: list[list[str]], end_date: str | None = None
) -> dict[str, Any]:
    # Position exports can omit empty days. Their latest row is a dated
    # historical snapshot, not evidence of holdings at the end of the return series.
    out: dict[str, Any] = {"期末持仓数": None, "期末仓位": None}
    if not rows or end_date is None:
        return out
    aliases = {
        "date": ("日期", "date"),
        "instrument_id": ("证券代码", "instrument_id"),
        "quantity": ("数量", "持仓数量", "quantity"),
        "position_ratio": ("仓位占比", "仓位比例", "position_ratio"),
    }
    cols = resolve_columns(headers, aliases)
    date_idx = cols.get("date")
    quantity_idx = cols.get("quantity")
    pr_idx = cols.get("position_ratio")
    if date_idx is None or quantity_idx is None:
        return out
    last_date: float | None = None
    for row in rows:
        if date_idx >= len(row):
            continue
        v = parse_float(row[date_idx])
        if v is None:
            continue
        if last_date is None or v > last_date:
            last_date = v
    if last_date is None or epoch_ms_to_iso(last_date) != end_date:
        return out
    held = 0
    ratio_sum = 0.0
    for row in rows:
        if date_idx >= len(row):
            continue
        if parse_float(row[date_idx]) != last_date:
            continue
        qty = parse_float(row[quantity_idx]) if quantity_idx is not None and quantity_idx < len(row) else None
        # A missing quantity is unknown evidence, not a zero holding. Partial
        # snapshots cannot establish either a zero count or a complete positive count.
        if qty is None:
            return out
        if qty <= 0:
            continue
        held += 1
        if pr_idx is not None and pr_idx < len(row):
            r = parse_float(row[pr_idx])
            if r is not None:
                ratio_sum += r
    out["期末持仓数"] = held
    out["期末仓位"] = ratio_sum if held > 0 else None
    return out


def load_json_object(path: str) -> dict[str, Any] | None:
    """Read a JSON object, tolerating a BOM and any malformed input."""
    for encoding in ("utf-8-sig", "utf-8"):
        try:
            with open(path, "r", encoding=encoding) as f:
                data = json.load(f)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        return data if isinstance(data, dict) else None
    return None


def read_initial_capital_from_tradesetting(path: str) -> float | None:
    data = load_json_object(path)
    if data is None:
        return None
    return parse_float(data.get("initial_capital"))


# tradesetting.json 的 ratio_tpl_obj 按资产类别分行（fund / stock / bond / future）。
# 选错行就是选错费率：复盘过的一份报告把 stock 行（双边万三 + 卖出千一印花税）
# 套在了一只 ETF（sh510300）上，而真实生效的是 fund 行（双边万分之 0.1、无印花税）。
# 因此这里只认沪深两市里没有歧义的号段，认不出来就报 null + reason，绝不猜。
FUND_CODE_PREFIXES: tuple[str, ...] = (
    "5",   # 沪市 500/501-509 LOF・封闭式，510-518・560-563 ETF，588 科创 ETF
    "15",  # 深市 ETF
    "16",  # 深市 LOF
    "18",  # 深市封闭式基金
)
STOCK_CODE_PREFIXES: tuple[str, ...] = (
    "6",   # 沪市 600/601/603/605 主板，688/689 科创板
    "00",  # 深市 000/001 主板，002/003 中小板
    "30",  # 深市 300/301 创业板
    "20",  # 深市 B 股
    "90",  # 沪市 B 股
)


def security_code_digits(raw: Any) -> str | None:
    """Return the 6-digit core of sh510300 / 510300.SH / 510300, else None."""
    if not isinstance(raw, str):
        return None
    digits = ""
    for ch in raw.strip():
        if ch in "0123456789":
            digits += ch
        elif digits:
            break
    return digits if len(digits) == 6 else None


def classify_asset_class(codes: Any) -> tuple[str | None, str | None]:
    """Best-effort (asset_class, reason). Ambiguity returns (None, reason)."""
    classes: set[str] = set()
    unknown: set[str] = set()
    for raw in codes or []:
        digits = security_code_digits(raw)
        if digits is None:
            # A non-empty identifier that cannot be reduced to a six-digit
            # A-share code is still evidence about the traded instrument. Do
            # not silently discard it: doing so can turn a mixed ETF/futures
            # run into a falsely confident single asset-class result.
            label = str(raw).strip() if raw is not None else ""
            if label:
                unknown.add(label)
            continue
        if digits.startswith(FUND_CODE_PREFIXES):
            classes.add("fund")
        elif digits.startswith(STOCK_CODE_PREFIXES):
            classes.add("stock")
        else:
            unknown.add(digits)
    if not classes and not unknown:
        return None, "委托与持仓明细里没有可识别的证券代码，无法判定适用的费率行"
    if unknown:
        return None, "存在未归类的证券代码（示例：%s），不猜测适用的费率行" % "、".join(
            sorted(unknown)[:3]
        )
    if len(classes) > 1:
        return None, "本次运行同时交易 %s，费率行不唯一" % "、".join(sorted(classes))
    return classes.pop(), None


def collect_traded_securities(
    entrust_headers: list[str],
    entrust_rows: list[list[str]],
    position_headers: list[str],
    position_rows: list[list[str]],
) -> list[str]:
    aliases = {"security": ("证券代码", "标的代码", "instrument_id")}
    out: set[str] = set()
    for headers, rows in ((entrust_headers, entrust_rows), (position_headers, position_rows)):
        idx = resolve_columns(headers, aliases).get("security")
        if idx is None:
            continue
        for row in rows:
            if idx < len(row):
                code = row[idx].strip()
                if code:
                    out.add(code)
    return sorted(out)


def extract_backtest_id_from_detail_path(detail_path: str) -> str | None:
    """Return BT id from a ZLT detail CSV filename like BT-XXX_detail_123.csv."""
    filename = os.path.basename(detail_path)
    marker = "_detail_"
    if marker not in filename:
        return None
    backtest_id = filename.split(marker, 1)[0]
    return backtest_id or None


def extract_backtest_ids_from_detail(
    headers: list[str], rows: list[list[str]]
) -> list[str]:
    aliases = ("回测ID", "backtest_id", "runId")
    index = next((headers.index(name) for name in aliases if name in headers), None)
    if index is None:
        return []
    return sorted(
        {
            row[index].strip()
            for row in rows
            if index < len(row) and row[index].strip()
        }
    )


def validate_output_basename(path: str, expected_filename: str, label: str) -> None:
    actual = os.path.basename(os.path.abspath(path))
    if actual != expected_filename:
        raise ValueError(
            f"{label} 文件名必须为 {expected_filename}，当前为 {actual}。"
            "归档文件名只允许使用 backtest_id 主键，禁止拼接策略名、日期、版本或人工标签。"
        )


def read_text_lines(path: str) -> tuple[list[str], str]:
    last_error: Exception | None = None
    for encoding in ENCODINGS:
        try:
            with open(path, "r", encoding=encoding) as handle:
                return handle.read().splitlines(), encoding
        except UnicodeDecodeError as exc:
            last_error = exc
    raise ValueError(f"无法解码文本文件（尝试了 {ENCODINGS}，最后一次错误：{last_error}）：{path}")


def artifact_info(path: str | None) -> dict[str, Any]:
    if not path:
        return {"path": None, "exists": False, "size_bytes": None}
    absolute_path = os.path.abspath(path)
    exists = os.path.isfile(absolute_path)
    return {
        "path": absolute_path,
        "exists": exists,
        "size_bytes": os.path.getsize(absolute_path) if exists else None,
    }

"""Constants, CSV/JSON readers, curve alignment, and value formatters for report_html."""
from __future__ import annotations

import csv
import io
import json
import re
import sys
from datetime import datetime, timedelta, timezone


SCHEMA_VERSIONS_SUPPORTED = (4,)

COLUMN_ALIASES = {
    "date": ("日期",),
    "total_asset": ("总资产",),
    "benchmark_price": ("基准价格",),
    "position_rate": ("仓位", "仓位比例"),
    "turnover_rate": ("换手率",),
    "initial_capital": ("初始资金",),
    # 明细 CSV 自己就带着这三条累计收益率（百分数），末行与摘要 metrics 分毫不差：
    # 策略收益→累计收益率，基准收益→基准收益率，超额收益→累计超额收益率。
    # 优先读它们，不要自己归一。基准价格归一出来的末值是 -6.28%，而摘要写的是
    # -6.70%，同一页上 KPI 卡片和曲线就会给出两个不同的基准。超额更要命：摘要的
    # 累计超额是几何口径（276.41%），两条收益率相减只有 257.45%，差了 19 个点。
    "strategy_return": ("策略收益",),
    "benchmark_return": ("基准收益",),
    "excess_return": ("超额收益",),
}

# The export writes Beijing midnight as an epoch-millisecond value. Decoding it
# in UTC lands on the previous calendar day for every row in the file.
BEIJING = timezone(timedelta(hours=8))

MAX_CHART_POINTS = 1500

# A 股口径的指标评级阈值。**单一事实源是
# skills/zlt-backtest-result-analysis/references/metric-rating.md**，这里是受测试
# 看管的副本（ci.tests.test_report_html 会把两边逐行比对）。副本存在的理由与
# _shared/ 一样：技能可能被单独安装，`../` 到不了兄弟技能。
# 每项是 (取值越大越好, [优秀, 良好, 及格] 的分界)。
RATING_TABLE = {
    "年化收益率": (True, [20.0, 15.0, 10.0]),
    "夏普比率": (True, [2.0, 1.5, 1.0]),
    "Calmar 比率": (True, [1.5, 1.0, 0.5]),
    "最大回撤": (False, [10.0, 20.0, 30.0]),
    # 名字照抄正本（带「（IR）」），测试按名对账；摘要 JSON 里的字段名是「信息比率」。
    "信息比率（IR）": (True, [1.0, 0.7, 0.4]),
    "年化换手率": (False, [200.0, 500.0, 1000.0]),
    "手续费占收益比": (False, [5.0, 15.0, 30.0]),
}
RATING_LABELS = ["优秀", "良好", "及格", "需关注"]
RATING_CLASS = {"优秀": "r-a", "良好": "r-b", "及格": "r-c", "需关注": "r-d"}

# 股票池 → 该池的对标指数。基准挂错是 A 股回测里最会系统性虚增 alpha 的一件事：
# 一个创业板策略拿沪深300 当基准，某一年能从「跑赢」翻成「跑输十个点」。
# 摘要只记基准的**数值**，不记它是谁，所以这里只能核对调用方申明的两个名字 ——
# 核不出来就说核不出来，绝不假装通过。
POOL_BENCHMARKS = {
    "创业板": "创业板指",
    "科创板": "科创50",
    "北交所": "北证50",
    "沪深300": "沪深300",
    "中证500": "中证500",
    "中证1000": "中证1000",
    "上证50": "上证50",
    "全市场": "中证全指",
}

# 绝对收益为负、超额为正时，结论正文要同时说出这两件事。阈值不是精度问题：
# +0.01pp 的超额说明不了任何东西，写进结论只会稀释「这一期是亏的」。
MEANINGFUL_EXCESS_PCT = 1.0

# 报告提示需核验的执行限制，不推断某次引擎的撮合实现。
A_SHARE_CAVEATS = [
    ("涨跌停成交",
     "核对目标证券、交易日的涨跌停规则，以及涨跌停时的委托、排队与成交记录；"
     "需结合 SDK 撮合规则和实际日志判断成交是否可实现。"),
    ("T+1",
     "核对目标证券的回转交易规则，以及买入日期、可卖数量和卖出时间；"
     "检查策略与撮合是否执行了适用限制。"),
    ("停牌",
     "核对停复牌数据、期间委托与成交记录，以及持仓估值方式；"
     "据此评估未成交与估值处理对结果的影响。"),
    ("成交与容量证据",
     "结合成交量、参与率、成交率与冲击成本证据评估可执行性；"
     "缺少这些证据时，不给回测收益套用固定折扣。"),
]

# 成本假设的固定五项。用固定清单而不是自由文本，是为了让**缺哪一项看得见** ——
# 自由文本漏写一条就是无声消失，而成本没申明的回测数字不可解读。
COST_FIELDS = [
    ("commission", "佣金费率", "如：双边万三"),
    ("min_commission", "最低佣金", "如：每笔 5 元"),
    ("stamp_duty", "印花税", "如：卖出单边千一"),
    ("transfer_fee", "过户费", "如：沪市双边十万分之一"),
    ("slippage", "滑点", "如：0.02 元/股 或 5bp"),
]

# Reproducibility is a checklist, not a prose-presence check. Each entry lists
# groups of patterns; every group must match somewhere in the supplied rules.
METHODOLOGY_REQUIREMENTS = [
    ("股票池时点口径", ((r"历史成分|当期成分|成分股.{0,8}(?:调入|调出|时点)|"
                       r"(?:上市|退市).{0,24}(?:状态|每日|时点|日期|未来)|"
                       r"固定(?:单只|单一|单个)?(?:标的|股票池|证券池|名单)|point[- ]?in[- ]?time",),)),
    ("信号与执行时点", ((r"信号.{0,10}(?:时点|时间|收盘|开盘)|执行时点|次日(?:开盘|收盘)",),)),
    ("成交价格与复权", ((r"成交价|开盘价|收盘价|VWAP",), (r"前复权|后复权|不复权|复权",))),
    ("完整风控规则", ((r"(?:明确无|无|没有)(?:独立|额外)?(?:止损|止盈|风控)|(?:组合仓位|个股|回撤|止损|止盈).{0,24}"
                      r"(?:\d+(?:\.\d+)?\s*%|阈值|顺序|先后)",),)),
    ("数据来源与版本", ((r"数据来源|数据供应商|数据厂商|行情(?:快照|数据)|"
                       r"Wind|聚宽|JoinQuant|智量通",), (r"版本|日期|快照",))),
    ("样本内外划分", ((r"样本内|样本外|训练集|验证集|滚动验证|walk[- ]?forward",),)),
    ("公司行为、停牌与退市处理", ((r"公司行为|分红|送转|除权",), (r"停牌|退市",))),
]

OLD_STAMP_DUTY_RE = re.compile(
    r"千一|千分之一|(?<![\d.])0\.1\s*%|(?<![\d.])0\.001(?![\d.])|"
    r"(?<!\d)10\s*(?:bp|bps|个?基点)", re.I)
NEW_STAMP_DUTY_RE = re.compile(
    r"万五|万分之五|(?<![\d.])0\.05\s*%|(?<![\d.])0\.0005(?![\d.])|"
    r"(?<!\d)5\s*(?:bp|bps|个?基点)", re.I)


def rate(name, value):
    """Deterministic rating off the house table. Never a model judgement."""
    spec = RATING_TABLE.get(name)
    if spec is None or value is None:
        return None
    higher_better, cuts = spec
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not higher_better:
        number = abs(number)
    for index, cut in enumerate(cuts):
        if (number > cut) if higher_better else (number < cut):
            return RATING_LABELS[index]
    return RATING_LABELS[3]

# 智量通 logo palette, taken from the wordmark itself and cross-checked against
# packages/shell-ui/src/styles/tokens.css.
BRAND_BLUE = "#1B469A"
BRAND_RED = "#D62C26"
# Series palette for the white sheet: primary brand blue, then restrained brick,
# pine and graphite comparisons. Line patterns repeat the identity in grayscale
# and keep dense crossings readable without depending on hue alone.
SERIES_COLORS = ["#1B469A", "#B24C3D", "#2B7164", "#626B78", "#9A742F", "#4F6C88"]
SERIES_LINE_TYPES = ["solid", "solid", "dashed", "dotted", "dashed", "dotted"]


def die(message):
    sys.stderr.write(message.rstrip() + "\n")
    raise SystemExit(2)


CSV_ENCODINGS = ("utf-8-sig", "utf-8", "gb18030", "gbk")


def read_csv_text(path):
    last_exc = None
    for enc in CSV_ENCODINGS:
        try:
            with io.open(path, encoding=enc, newline="") as handle:
                text = handle.read()
            if "\ufffd" in text:
                continue
            return text
        except UnicodeError as exc:
            last_exc = exc
    if last_exc is not None:
        raise last_exc
    with io.open(path, encoding="utf-8-sig", newline="") as handle:
        return handle.read()


def read_json(path):
    try:
        with io.open(path, encoding="utf-8-sig") as handle:
            return json.load(handle)
    except OSError as exc:
        die("读不到摘要 JSON %s：%s" % (path, exc))
    except ValueError as exc:
        die("摘要 JSON %s 解析失败：%s" % (path, exc))


def resolve_columns(header):
    index_of = {}
    for position, raw in enumerate(header):
        index_of.setdefault(raw.strip(), position)
    resolved = {}
    for logical, names in COLUMN_ALIASES.items():
        for name in names:
            if name in index_of:
                resolved[logical] = index_of[name]
                break
    return resolved


def as_dict(value):
    """摘要 JSON 里的每个容器都可能不是它该有的形状。

    `x = summary.get("k") or {}` 只在键缺失或为 null 时兜底；键存在但类型不对（数组、
    字符串）时它原样穿过去，下一行 `.get()` 就是 AttributeError 加一整页 traceback。
    脚本其余部分对坏数据一律降级成「—」，容器也该照办。
    """
    return value if isinstance(value, dict) else {}


def as_list(value):
    return value if isinstance(value, list) else []


def as_number(value):
    """JSON 里来的数：非数一律当缺失，不要让 float() 抛到用户脸上。"""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return None if value != value else float(value)  # NaN
    return parse_float(value)


def parse_float(value):
    try:
        text = (value or "").strip()
    except AttributeError:
        return None
    if not text:
        return None
    try:
        number = float(text)
    except ValueError:
        return None
    if number != number:  # NaN
        return None
    return number


def epoch_ms_to_date(value):
    number = parse_float(value)
    if number is None:
        return None
    try:
        return datetime.fromtimestamp(number / 1000.0, BEIJING).strftime("%Y-%m-%d")
    except (OverflowError, OSError, ValueError):
        return None


def even_stride(items, limit):
    """Subsample keeping both endpoints, so the span stays honest.

    Keeping the tail instead would hand back a curve that silently starts
    partway through the run — it plots as a different backtest.
    """
    if len(items) <= limit or limit < 2:
        return items
    last = len(items) - 1
    return [items[int(round(i * last / float(limit - 1)))] for i in range(limit)]


def load_series(csv_path):
    try:
        text = read_csv_text(csv_path)
        reader = csv.reader(io.StringIO(text, newline=""))
        header = next(reader, None)
        if not header:
            return empty_series()
        columns = resolve_columns(header)
        rows = [row for row in reader if row]
    except (OSError, UnicodeError) as exc:
        die("读不到收益明细 CSV %s：%s" % (csv_path, exc))

    missing = [name for name in ("date", "total_asset") if name not in columns]
    if missing:
        die(
            "收益明细 CSV 缺列 %s：%s\n"
            "本脚本按列名解析，不按下标。上游改了表头就要在 COLUMN_ALIASES 里补别名，"
            "不要改成写死的列号。" % ("/".join(missing), csv_path)
        )

    def cell(row, logical):
        index = columns.get(logical)
        if index is None or index >= len(row):
            return None
        return row[index]

    points = []
    for row in rows:
        date = epoch_ms_to_date(cell(row, "date"))
        if not date:
            continue
        points.append((
            date,
            parse_float(cell(row, "total_asset")),
            parse_float(cell(row, "benchmark_price")),
            parse_float(cell(row, "position_rate")),
            parse_float(cell(row, "initial_capital")),
            parse_float(cell(row, "strategy_return")),
            parse_float(cell(row, "benchmark_return")),
            parse_float(cell(row, "excess_return")),
        ))
    points.sort(key=lambda item: item[0])
    initial = next((p[4] for p in points if p[4]), None)
    if initial is None:
        initial = next((p[1] for p in points if p[1]), None)

    # Aggregates come off the FULL series. The summary JSON has no
    # average-position field at all — `detail_extras.position_rate` is the LAST
    # row (0.0 for a run that ends flat), and reading it as "平均仓位" turns a
    # fully-invested strategy into an idle one. Thinning happens later, once,
    # across all runs at the same time (see build_axis), so nothing here may
    # thin: an average taken off a thinned series drifts with the stride.
    positions = [p[3] for p in points if p[3] is not None]
    avg_position = sum(positions) / float(len(positions)) if positions else None
    max_position = max(positions) if positions else None

    def column(index):
        """整列都没有数才算「这列不存在」，有一格空不算。"""
        values = [p[index] for p in points]
        return values if any(v is not None for v in values) else None

    # 曲线按日期查值，同一天出现两行时后一行会顶掉前一行 —— 无缺口、无报错，
    # 而且「明细 N 行 / 图上 M 点」那句披露会把这次吞行说成是等距抽样的结果。
    # 数得出来就必须说出来。
    seen, duplicates = set(), 0
    for point in points:
        if point[0] in seen:
            duplicates += 1
        seen.add(point[0])

    return {
        "duplicateDates": duplicates,
        "dates": [p[0] for p in points],
        "asset": [p[1] for p in points],
        "benchmark": [p[2] for p in points],
        "position": [p[3] for p in points],
        "strategyReturn": column(5),
        "benchmarkReturn": column(6),
        "excessReturn": column(7),
        "initial": initial,
        "rows": len(points),
        "avg_position": avg_position,
        "max_position": max_position,
    }


def empty_series():
    return {"dates": [], "asset": [], "benchmark": [], "position": [], "initial": None,
            "strategyReturn": None, "benchmarkReturn": None, "excessReturn": None,
            "rows": 0, "avg_position": None, "max_position": None, "duplicateDates": 0}


def to_growth(values, base):
    anchor = base or next((v for v in values if v), None)
    if not anchor:
        return [None] * len(values)
    return [None if v is None else round((v / anchor - 1.0) * 100.0, 4) for v in values]


def drawdown_curve(values):
    peak = None
    out = []
    for value in values:
        if value is None:
            out.append(None)
            continue
        peak = value if peak is None or value > peak else peak
        out.append(round((value / peak - 1.0) * 100.0, 4) if peak else None)
    return out


def excess_curve(growth, benchmark):
    """策略累计收益 − 基准累计收益，算术差。

    与 backtest_summary.py 的 monthly_returns.excess_return 同一口径（那里也是
    两条收益率直接相减），所以曲线与月度表能对上。这条曲线由本脚本现算，摘要里
    没有逐日超额字段 —— 报告里必须注明是现算的，和平均仓位同理。
    """
    out = []
    for index, value in enumerate(growth):
        base = benchmark[index] if index < len(benchmark) else None
        out.append(None if value is None or base is None else round(value - base, 4))
    return out


CHART_KEYS = ("growth", "benchmark", "drawdown", "position", "excess")


def build_axis(runs):
    """One x-axis for every run, thinned once, on the union of all dates.

    The previous shape gave each run its own thinned array and then plotted all
    of them against whichever run happened to be longest. ECharts matches a flat
    array to a category axis BY INDEX, so a run covering a different or shorter
    window was drawn at the wrong dates — silently, with no gap and no error.
    A 120-day run landed on the first 120 slots of a 300-day axis: six months to
    the left of where it belongs. Runs that thin at different strides break the
    same way even when they cover the identical window.

    So: union the dates, thin the union once, then look each run's value up BY
    DATE and leave None where that run has no row. Missing values render as a
    gap, which is the truth.
    """
    dates = sorted({d for run in runs for d in run["full"]["dates"]})
    axis = even_stride(dates, MAX_CHART_POINTS)
    for run in runs:
        full = run["full"]
        position_of = {}
        for index, date in enumerate(full["dates"]):
            position_of[date] = index
        series = {}
        for key in CHART_KEYS:
            values = full[key]
            series[key] = [values[position_of[d]] if d in position_of else None for d in axis]
        run["series"] = series
        # 「画了多少点」按这条曲线真正落在轴上的日期数算，不看数值是否为空 ——
        # 区间比别人短的版本本来就该只在自己那段有点。
        run["plottedPoints"] = sum(1 for d in axis if d in position_of)
    return axis


def snap_to_axis(date, axis):
    """把摘要给的日期吸附到轴上最近的一格。

    markArea 按类目名匹配；轴被抽稀之后，回撤区间的起止日很可能已经不在轴上，
    那时整块阴影不会渲染 —— 不报错，只是没有。
    """
    if not date or not axis:
        return None
    if date in axis:
        return date
    try:
        target = datetime.strptime(date, "%Y-%m-%d")
    except ValueError:
        return None
    best, best_gap = None, None
    for candidate in axis:
        try:
            gap = abs((datetime.strptime(candidate, "%Y-%m-%d") - target).days)
        except ValueError:
            continue
        if best_gap is None or gap < best_gap:
            best, best_gap = candidate, gap
    return best


def load_trade_chart(artifacts, run_id, dates, price_series=None):
    """Plot recorded executions, with an optional separate daily close series."""
    notes = []
    securities = {}
    run_days = set(dates)
    axis = run_days
    def number(value):
        value = as_number(value)
        return value if value is not None and abs(value) != float("inf") else None
    def rows(key):
        path = as_dict(artifacts.get(key)).get("path")
        if not path:
            notes.append("缺少" + key + "，对应数据未提供。")
            return []
        try:
            text = read_csv_text(path)
            return list(csv.DictReader(io.StringIO(text, newline="")))
        except (OSError, UnicodeError, csv.Error):
            notes.append("无法读取" + key + "，对应数据未提供。")
            return []
    def security(code):
        return securities.setdefault(code, {"code": code, "prices": {}, "trades": []})
    def bound(row):
        return not row.get("回测ID") or row["回测ID"] == run_id
    if price_series:
        prices = read_json(price_series)
        if (not isinstance(prices, dict) or prices.get("schema_version") != 1
                or prices.get("backtest_id") != run_id or prices.get("frequency") != "1d"
                or prices.get("fq") != "none"):
            die("买卖点行情快照的回测 ID、日线频率或不复权口径不匹配")
        calendar = prices.get("trading_dates")
        if calendar is not None:
            if not isinstance(calendar, list) or not all(isinstance(day, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) for day in calendar):
                die("买卖点行情快照的交易日历无效")
            if calendar:
                start, end = (min(dates), max(dates)) if dates else ("", "9999")
                dates = sorted(set(day for day in calendar if start <= day <= end))
                axis = set(dates)
        for entry in as_list(prices.get("securities")):
            code = as_dict(entry).get("code")
            if not isinstance(code, str) or not code:
                continue
            for row in as_list(entry.get("rows")):
                row = as_dict(row)
                date = row.get("date")
                price = number(row.get("close"))
                if date in axis and price is not None and price > 0:
                    existing = security(code)["prices"]
                    if date in existing and existing[date] != price:
                        die("买卖点行情快照包含冲突价格")
                    existing[date] = price
        notes.append("附加行情：指定快照的不复权收盘价，独立展示；快照中缺失的交易日价格留空。")
        for error in as_list(prices.get("errors")):
            notes.append("行情读取提示：" + str(error))
    for row in rows("csv_entrust"):
        qty = number(row.get("成交数量"))
        code = row.get("证券代码")
        if not bound(row) or not code or qty is None or qty <= 0:
            continue
        date, stamp, time_source = None, None, None
        for key in ("成交时间", "委托时间", "委托日期"):
            stamp = row.get(key)
            date = epoch_ms_to_date(stamp)
            if date:
                time_source = key
                break
        if date not in run_days:
            continue
        if "买卖标记" in row:
            side = {"0": "buy", "1": "sell"}.get(row["买卖标记"], "unknown")
        else:
            side = {"1": "buy", "2": "sell"}.get(row.get("买卖方向"), "unknown")
        price = number(row.get("成交均价") or row.get("成交价格"))
        if price is not None and price <= 0:
            price = None
        timestamp_ms = int(float(stamp))
        time = (date if time_source == "委托日期" else
                datetime.fromtimestamp(timestamp_ms / 1000, BEIJING).strftime("%Y-%m-%d %H:%M:%S"))
        security(code)["trades"].append({"date": date, "side": side, "price": price,
                                        "quantity": qty, "time": time, "time_source": time_source,
                                        "timestamp_ms": timestamp_ms})
    result = []
    for code in sorted(securities):
        item = securities[code]
        item["prices"] = [item["prices"].get(date) for date in dates] if price_series else []
        item["trades"].sort(key=lambda trade: trade["timestamp_ms"])
        result.append(item)
    notes.append("散点按报告记录的成交价绘制，缺少有效成交价的记录在图下列出。横轴为北京时间。")
    notes.append("仅展示成交数量大于零的委托汇总记录；非逐笔成交。无成交时间时使用委托时间或日期，并在提示中注明。")
    return {"dates": dates, "securities": result, "notes": notes}


def collect(summary_path, label, price_series=None):
    summary = read_json(summary_path)
    if not isinstance(summary, dict):
        die("摘要 %s 的顶层不是一个对象（读到 %s）。这不是 backtest_summary.py 的输出。"
            % (summary_path, type(summary).__name__))
    if not summary.get("ok"):
        die("摘要 %s 的 ok=false（%s）。先把 backtest_summary.py 跑通再来渲染——"
            "本脚本不猜缺失的数字。" % (summary_path, summary.get("reason") or "未给出原因"))
    if summary.get("schema_version") not in SCHEMA_VERSIONS_SUPPORTED:
        sys.stderr.write("警告：摘要 schema_version=%r，本脚本按 %s 写的；字段对不上时显示为 —。\n"
                         % (summary.get("schema_version"),
                            "/".join(str(v) for v in SCHEMA_VERSIONS_SUPPORTED)))

    # 下面每个容器都过 as_dict / as_list：形状不对就当空的，绝不让一个数组类型的
    # annual_returns 变成一页 traceback。
    artifacts = as_dict(summary.get("artifacts"))
    detail = (as_dict(artifacts.get("csv_detail")).get("path")
              or as_dict(summary.get("inputs")).get("csv_detail"))
    series = load_series(detail) if detail else empty_series()
    extras = as_dict(summary.get("detail_extras"))
    derived = as_dict(summary.get("derived_metrics"))
    orders = as_dict(summary.get("orders"))

    def dnode(key):
        """derived_metrics 的 value 原样取回（可能是 dict，不是数）。"""
        node = derived.get(key)
        return node.get("value") if isinstance(node, dict) else node

    def dval(key):
        return as_number(dnode(key))

    # 手续费占收益比 is a rated metric, but the summary reports it as null whenever
    # `end_asset.initial_capital` is missing — which is every run read straight
    # from a run directory, because that fallback only consults tradesetting.json.
    # 初始资金 is a column in the very CSV we just parsed, so recover it here
    # rather than render a dash on a metric the house table grades.
    fees = as_number(orders.get("手续费合计"))
    final = as_number(as_dict(summary.get("end_asset")).get("期末资产"))
    initial = series.get("initial")
    profit = dval("profit_amount")
    if profit is None and final is not None and initial is not None:
        profit = final - initial

    fee_ratio = dval("cost_to_profit_ratio")
    fee_ratio_note = None
    if profit is not None and profit <= 0:
        # 亏损的一期没有「收益」可占。上游照样会算（它只跳过 profit==0），
        # 得到一个负百分比；评级表对它取绝对值，于是一次亏损被评成一个手续费
        # 等级。宁可不给数，也不给一个读起来像成本控制良好的负号。
        fee_ratio = None
        fee_ratio_note = "不适用（本期无盈利）"
    elif fee_ratio is None and fees and profit and profit > 0:
        fee_ratio = fees / profit * 100.0

    # 门禁区分通过、非阻断观察、未通过及缺少结果；缺少结果不能并进通过 ——
    # `passed is False` 对「没有这个键」也是 False，于是一份没做过审查的摘要会被
    # 报告写成「各版本均通过前置审查」。和「区间未申明不等于同区间」是同一条纪律。
    audit = as_dict(summary.get("trading_anomaly_audit"))
    behavior = as_dict(audit.get("behavior_metrics"))
    if audit.get("passed") is True:
        audit_state = "warning" if audit.get("status") == "warning" else "passed"
    elif audit.get("passed") is False:
        audit_state = "failed"
    else:
        audit_state = "unknown"

    # 三条收益率优先取明细 CSV 的同名列（与摘要 metrics 同源，末行分毫不差）；
    # 列缺失时才退回自己归一，并把这件事写进报告，别让读者以为都是一个来源。
    derived_curves = []
    growth = series.get("strategyReturn")
    if growth is None:
        growth = to_growth(series["asset"], series["initial"])
        derived_curves.append("累计收益")
    benchmark = series.get("benchmarkReturn")
    if benchmark is None:
        benchmark = to_growth(series["benchmark"], None)
        derived_curves.append("基准")
    excess = series.get("excessReturn")
    if excess is None:
        excess = excess_curve(growth, benchmark)
        derived_curves.append("超额")

    full = {
        "dates": series["dates"],
        "growth": growth,
        "benchmark": benchmark,
        "excess": excess,
        # 回撤只能从总资产现算 —— 明细里没有逐日回撤列。
        "drawdown": drawdown_curve(series["asset"]),
        "position": series["position"],
    }

    # 上游从 tradesetting.json 抓回来的实际费率。**键缺失是常态，不是错误** ——
    # 这个字段是后加的，早先跑出来的摘要里根本没有。None 表示「没捕获到」，
    # 报告据此写「未与实际配置核对」，绝不退回去假设调用方申明的就是对的。
    config_node = summary.get("effective_config")
    effective_config = config_node if isinstance(config_node, dict) else None

    return {
        "tradeChart": load_trade_chart(artifacts, summary.get("backtest_id"), series["dates"], price_series),
        "label": label,
        "backtestId": summary.get("backtest_id"),
        "period": as_dict(summary.get("backtest_period")),
        "effectiveConfig": effective_config,
        "metrics": as_dict(summary.get("metrics")),
        "annual": as_dict(extras.get("annual_returns")),
        "drawdown": as_dict(extras.get("drawdown_detail")),
        # 平均仓位 is derived here, not read from the summary — see load_series().
        "avgPosition": series.get("avg_position"),
        "endPosition": as_number(extras.get("position_rate")),
        "endPositionCount": as_number(as_dict(summary.get("final_positions")).get("期末持仓数")),
        "avgTurnover": as_number(extras.get("avg_turnover_rate")),
        "orders": orders,
        "gate": audit,
        "auditState": audit_state,
        "duplicateDates": series.get("duplicateDates") or 0,
        "detailCsv": detail,
        # 摘要自带的两条告知通道，一条都不许丢：`notes` 是脚本给出的口径陈述，
        # `data_quality.warnings` 是数据本身的问题。健康的回测里 warnings 是空的，
        # 所以它一旦有内容就必须显眼 —— 报告要是把它吞掉，一次「产物与请求不是同一次
        # 回测」的事故就会以一份数字齐整、毫无标记的研报交付出去。
        "notes": as_list(summary.get("notes")),
        "warnings": as_list(as_dict(summary.get("data_quality")).get("warnings")),
        # 上游已经分好级，这里按字段路由，不靠文案匹配去猜哪条该阻断。
        "advisories": as_list(as_dict(summary.get("data_quality")).get("advisories")),
        "detailRows": series.get("rows"),
        "calmar": dval("calmar_ratio"),
        "feeRatio": fee_ratio,
        "feeRatioNote": fee_ratio_note,
        "feeToAmount": dval("fee_to_trade_amount_ratio"),
        "profit": profit,
        "filledRatio": as_number(behavior.get("filled_ratio")),
        "annualTurnover": as_number(extras.get("annual_turnover_rate")),
        "concentration": as_dict(extras.get("position_concentration")),
        "positionSnapshotDate": extras.get("position_snapshot_date"),
        "avgPositionCount": as_number(extras.get("avg_position_count")),
        "avgHoldingDays": as_number(extras.get("avg_holding_days")),
        "regime": as_dict(extras.get("market_condition_breakdown")),
        "monthly": as_list(extras.get("monthly_returns")),
        # 收益分布：最大连续亏损天数 / 偏度 / 峰度。摘要一直带着，报告从没印过 ——
        # 峰度 13 配偏度 1.8 说明收益重尾，那直接改写读者对夏普的看法。
        "distribution": as_dict(extras.get("return_distribution")),
        "slippage": as_dict(dnode("slippage_sensitivity")),
        "breakeven": as_number(as_dict(dnode("slippage_sensitivity"))
                               .get("breakeven_slippage_bps")),
        # 最大仓位优先取摘要字段，缺了才用 load_series 现算的那个
        # （那个值以前算出来就扔掉了）。不能用 `or`：0.0 是合法仓位。
        "maxPosition": (as_number(extras.get("max_position_rate"))
                        if as_number(extras.get("max_position_rate")) is not None
                        else series.get("max_position")),
        "derivedCurves": derived_curves,
        # 实测区间：逐日明细的首末日。摘要缺 backtest_period 时，「各版本是不是同区间」
        # 只能靠它回答 —— 拿两个都缺的 (None, None) 去比相等，会把「不知道」判成「相同」。
        "observedStart": (series["dates"] or [None])[0],
        "observedEnd": (series["dates"] or [None])[-1],
        # 全量逐日曲线。抽稀推迟到 build_axis()，那里所有版本共用一条轴。
        "full": full,
        "series": {},
        "plottedPoints": 0,
    }


def dedupe(items):
    """保序去重。计数与列表必须读同一份数据，否则两处会给出不同的条数。"""
    out = []
    for item in items:
        if item and item not in out:
            out.append(item)
    return out


def escape(text):
    return (str("" if text is None else text)
            .replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def fmt(value, digits=2, suffix=""):
    if value is None:
        return "—"
    try:
        return ("{:,.%df}" % digits).format(float(value)) + suffix
    except (TypeError, ValueError):
        return "—"


def tone(value, invert=False):
    """A-share convention: gains red, losses green. invert=True for drawdown."""
    if value is None:
        return ""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return ""
    if invert:
        return " dd"
    return " up" if number > 0 else (" down" if number < 0 else "")

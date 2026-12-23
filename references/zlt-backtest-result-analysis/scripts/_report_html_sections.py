"""HTML section builders, narrative rendering, and research gate checks for report_html."""
from __future__ import annotations

import re

from _report_html_data import (
    A_SHARE_CAVEATS,
    MEANINGFUL_EXCESS_PCT,
    METHODOLOGY_REQUIREMENTS,
    POOL_BENCHMARKS,
    RATING_CLASS,
    as_dict,
    as_list,
    as_number,
    die,
    escape,
    fmt,
    rate,
    read_json,
    tone,
)


def build_cards(primary, benchmark_valid=True):
    """Beginner-facing metrics as a ruled band, not four boxes.

    Hairline dividers instead of card borders: the numbers are the subject, and
    boxing each one gives four competing rectangles that read as chrome.
    """
    m = primary["metrics"]
    dd = primary["drawdown"] or {}
    window = (escape(dd.get("start") or "—") + " → " + escape(dd.get("end") or "—")) if dd else "—"
    cumulative = fmt(m.get("累计收益率"), 2, "%")
    cumulative_note = "整个回测区间"
    benchmark_note = "同期被动对照" if benchmark_valid else "已记录收益，基准适配性待确认"
    cells = [
        ("策略收益", cumulative, tone(m.get("累计收益率")), cumulative_note),
        ("基准收益",
         fmt(m.get("基准收益率"), 2, "%") if m.get("基准收益率") is not None else "未提供",
         tone(m.get("基准收益率")), benchmark_note),
        ("超额收益",
         fmt(m.get("累计超额收益率"), 2, "%") if m.get("累计超额收益率") is not None else "未提供",
         tone(m.get("累计超额收益率")), "净值之比（几何口径）"),
        ("最大回撤", fmt(m.get("最大回撤"), 2, "%"), " dd", window),
    ]
    out = []
    for label, value, cls, note in cells:
        out.append(
            '<div class="metric"><div class="m-label">' + escape(label) + '</div>'
            + '<div class="m-value' + cls + '">' + value + '</div>'
            + '<div class="m-note">' + note + '</div></div>'
        )
    return "".join(out)


RESEARCH_LIMITATIONS = {"基准有效性未确认", "基准适配性待确认", "基准与股票池不匹配", "复现信息不完整", "缺少同标的买入持有对照"}


def hard_research_blockers(blockers):
    return [item for item in blockers if item not in RESEARCH_LIMITATIONS]


def build_decision(primary, blockers, benchmark_valid=True, cost_reliability=None):
    """Turn the primary result into a cautious, plain-language next decision."""
    m = primary["metrics"]
    total = as_number(m.get("累计收益率"))
    benchmark = as_number(m.get("基准收益率"))
    excess = as_number(m.get("累计超额收益率"))
    sharpe = as_number(m.get("夏普比率"))

    if blockers and not hard_research_blockers(blockers):
        orders = primary.get("orders") or {}
        return ('<div class="result-summary"><b>本次回测结果</b><p>累计收益 '
                + fmt(total, 2, "%") + '，最大回撤 ' + fmt(m.get("最大回撤"), 2, "%")
                + '，已成交 ' + fmt(orders.get("已成交委托数"), 0)
                + ' 笔。</p></div>')
    if blockers:
        state = "先修证据"
        title = "暂时不能判断这个策略是否有效"
        # blockers 已在调用处去重，这里的计数与门禁块里的条目数是同一份。
        # 两边各自去重时，会出现「有 2 个研究阻断项」压着一条列表项的画面。
        body = "有 %d 个研究阻断项。收益数字只能用于排错，不能用于选择策略。" % len(blockers)
        action = "先核对下方异常及原始记录，再决定是否需要重跑。"
        cls = " blocked"
    elif benchmark_valid and excess is not None and excess <= 0:
        state = "候选未通过"
        title = "这次回测没有跑赢基准"
        body = ("策略收益 %s，同期基准 %s，累计超额 %s（几何口径）。夏普比率 %s。"
                % (fmt(total, 2, "%"), fmt(benchmark, 2, "%"),
                   fmt(excess, 2, "%"), fmt(sharpe, 2)))
        action = "不建议直接使用。保留它作为基线，换一个候选或只改一个规则后同口径重跑。"
        cls = " reject"
    elif total is not None and total <= 0:
        state = "候选未通过"
        title = "这次回测没有获得正收益"
        body = "策略收益 %s，夏普比率 %s。" % (fmt(total, 2, "%"), fmt(sharpe, 2))
        # 绝对亏损但跑赢基准时，这段以前只说亏损，而两英寸之下的 KPI 条写着
        # 「超额收益 +16.00%」—— 同一屏里两句话互相打脸。结论仍是「候选未通过」
        # （对这类读者，亏损就是亏损），但正文不许把唯一的正面事实藏起来。
        if (benchmark_valid and excess is not None
                and excess >= MEANINGFUL_EXCESS_PCT):
            body += ("同期基准 %s，累计超额 %s（几何口径），相对跑赢但绝对亏损。"
                     % (fmt(benchmark, 2, "%"), fmt(excess, 2, "%")))
        action = "不建议直接使用。先换一个候选，或提出一个可验证的单一改进。"
        cls = " reject"
    elif benchmark_valid:
        state = "继续验证"
        title = "这次回测跑赢基准，但还不能直接使用"
        body = ("策略收益 %s，超额收益 %s，夏普比率 %s。"
                % (fmt(total, 2, "%"), fmt(excess, 2, "%"), fmt(sharpe, 2)))
        action = "下一步应补样本外、成本压力和成交可实现性验证。"
        cls = ""
    else:
        state = "先补对照"
        title = "这次回测获得正收益，但缺少可靠基准"
        body = "策略收益 %s，夏普比率 %s。" % (fmt(total, 2, "%"), fmt(sharpe, 2))
        action = "先确认可交易基准并重出报告，再判断它是否真的有优势。"
        cls = " blocked"

    # 执行口径与真实成交、资金容量并列写在这里：报告在折叠区里印着「信号与执行
    # 时点　已申明」，那个徽标量的是披露完整性，不是引擎真的做了这件事。
    # `avoid_future` 不被 `proxy.run_main()` 消费，防未来数据由策略自己负责
    # （见 strategy-spec-contract.md），所以它属于「尚未验证」这一列。
    reliability = "实盘成交可实现性、资金容量与执行口径（信号与执行时点、防未来数据）尚未验证"
    if cost_reliability:
        reliability = cost_reliability + "；" + reliability
    return ('<div class="decision' + cls + '"><div class="decision-state">' + state + '</div>'
            '<div class="decision-copy"><div class="decision-title">' + title + '</div><p>'
            + body + '</p><p class="decision-action"><b>下一步：</b>' + action + '</p>'
            '<p class="decision-reliability"><b>可信度边界：</b>' + reliability
            + '。</p></div></div>')


def build_rows(runs):
    head = ("<tr><th>版本</th><th>累计收益</th><th>年化</th><th>最大回撤</th><th>夏普</th>"
            "<th>平均仓位</th><th>期末仓位</th><th>换手率(年化)</th><th>买入/卖出</th></tr>")
    body = []
    for index, run in enumerate(runs):
        m = run["metrics"]
        orders = run["orders"] or {}
        # 买入/卖出 separately, straight from the summary's own counters. A single
        # "交易次数" would need a round-trip definition this script does not own,
        # and summing the two sides silently doubles what a reader expects.
        buys, sells = orders.get("买入委托数"), orders.get("卖出委托数")
        trades = "—" if buys is None and sells is None else "%s / %s" % (fmt(buys, 0), fmt(sells, 0))
        star = '<span class="tag-primary">主版本</span>' if index == 0 else ""
        body.append(
            '<tr class="' + ("row-star" if index == 0 else "") + '">'
            + '<td class="tname">' + escape(run["label"]) + star + '</td>'
            + '<td class="' + tone(m.get("累计收益率")).strip() + '">'
            + fmt(m.get("累计收益率"), 2, "%") + '</td>'
            + '<td class="' + tone(m.get("年化收益率")).strip() + '">' + fmt(m.get("年化收益率"), 2, "%") + '</td>'
            + '<td class="dd">' + fmt(m.get("最大回撤"), 2, "%") + '</td>'
            + '<td>' + fmt(m.get("夏普比率"), 3) + '</td>'
            + '<td>' + fmt(run["avgPosition"], 1, "%") + '</td>'
            + '<td>' + fmt(run["endPosition"], 1, "%") + '</td>'
            # 这一列的表头写着「年化」，就必须给年化的那个字段。以前给的是
            # avg_turnover_rate（日均），于是 01 节评级表写 1,459.2%、02 节写 5.8%,
            # 同一个量在同一页上差 252 倍，读者只能以为其中一个算错了。
            # 摘要里两者恰好是 annual = avg × 252，四个版本无一例外。
            + '<td>' + fmt(run["annualTurnover"], 1, "%") + '</td>'
            + '<td class="twin">' + trades + '</td></tr>'
        )
    return head + "".join(body)


def annual_benchmark(run, years):
    """逐年基准收益，由明细 CSV 的「基准收益」累计列现算。

    摘要只给策略的 annual_returns，没有基准的。没有它，「2024 年 +2.8%」读不出是
    跑赢还是跑输 —— 而这正是基准挂错时唯一能看出问题的地方。

    口径：年末累计 / 上年末累计 - 1，首年以 0 为基 —— 也就是**接链**。摘要的
    `annual_returns` 现在是同一口径，所以下面那行「主版本超额」是两个同口径年度收益的差。
    以前不是：这一行一直接链，策略那行按「当年首行」起算，相减等于混用两种口径
    （实测 2020：13.07 − 27.21 = −14.15pp）。

    「现算」标的是**出处** —— 这一行在本页算出来，摘要里没有。它不表示口径与策略行不同。
    """
    dates, series = run["full"]["dates"], run["full"]["benchmark"]
    if not dates or not series:
        return {}
    last_of_year = {}
    for date, value in zip(dates, series):
        if value is not None:
            last_of_year[date[:4]] = value
    out, prev = {}, 0.0
    for year in sorted(last_of_year):
        current = last_of_year[year]
        out[year] = ((1.0 + current / 100.0) / (1.0 + prev / 100.0) - 1.0) * 100.0
        prev = current
    return {y: out.get(y) for y in years}


def build_annual_rows(runs, benchmark_valid=True):
    years = []
    for run in runs:
        for year in run["annual"]:
            if year not in years:
                years.append(year)
    years.sort()
    head = "<tr><th>版本</th>" + "".join("<th>" + escape(y) + "</th>" for y in years) + "</tr>"
    body = []
    for index, run in enumerate(runs):
        cells = "".join('<td class="' + tone(run["annual"].get(y)).strip() + '">'
                        + fmt(run["annual"].get(y), 2, "%") + "</td>" for y in years)
        body.append('<tr class="' + ("row-star" if index == 0 else "") + '">'
                    + '<td class="tname">' + escape(run["label"]) + "</td>" + cells + "</tr>")

    # 基准行 + 主版本超额行。没有这两行，分年度表只能看出策略自己涨没涨。
    # 三行现在同一口径（都按「上年末 → 本年末」接链），超额行因此是可以直接读的差值。
    bench = annual_benchmark(runs[0], years)
    if any(v is not None for v in bench.values()):
        body.append('<tr class="row-bench"><td class="tname">基准<span class="drv">现算</span></td>'
                    + "".join('<td class="' + tone(bench.get(y)).strip() + '">'
                              + fmt(bench.get(y), 2, "%") + "</td>" for y in years) + "</tr>")
        primary = runs[0]["annual"]
        body.append('<tr class="row-bench"><td class="tname">主版本超额<span class="drv">现算</span></td>'
                    + "".join(_excess_cell(primary.get(y), bench.get(y)) for y in years) + "</tr>")
    return head + "".join(body)


def _excess_cell(strategy, benchmark):
    if strategy is None or benchmark is None:
        return "<td>—</td>"
    diff = strategy - benchmark
    return '<td class="' + tone(diff).strip() + '">' + fmt(diff, 2, "pp") + "</td>"


def build_slippage(run):
    """滑点敏感性：额外 N bp 的成本拖累。摘要一直算，报告从没印过。"""
    block = run["slippage"] or {}
    scenarios = as_list(block.get("scenarios"))
    breakeven = as_number(block.get("breakeven_slippage_bps"))
    if not scenarios:
        reason = block.get("reason")
        if not reason:
            return ""
        return ('<div class="src" style="margin-top:10px">滑点敏感性不可用：'
                + escape(reason) + "。</div>")
    head = "<tr><th>额外滑点</th><th>成本拖累</th><th>调整后净利润</th><th>调整后收益率</th></tr>"
    rows = []
    for item in scenarios:
        item = as_dict(item)
        rows.append("<tr><td class=\"tname\">+" + fmt(item.get("extra_slippage_bps"), 0) + " bp</td>"
                    + "<td>" + fmt(item.get("cost_drag"), 2) + "</td>"
                    + "<td>" + fmt(item.get("adjusted_profit"), 2) + "</td>"
                    + '<td class="' + tone(item.get("adjusted_return_pct")).strip() + '">'
                    + fmt(item.get("adjusted_return_pct"), 2, "%") + "</td></tr>")
    tail = ""
    if breakeven is not None:
        if breakeven < 0:
            breakeven_text = ("当前已亏损；按这组静态口径，单边成本需降低 <b>"
                              + fmt(abs(breakeven), 1) + " bp</b> 才能回到盈亏平衡。")
        else:
            breakeven_text = ("单边成本还可提高 <b>" + fmt(breakeven, 1)
                              + " bp</b>，之后净利润归零。")
        tail = ('<div class="src" style="margin-top:8px">盈亏平衡滑点 <b>'
                + fmt(breakeven, 1) + " bp</b>：" + breakeven_text
                + "以成交金额合计为基数的静态测算，不等于真实盘口容量或冲击成本。</div>")
    table = ('<div class="table-scroll" role="region" aria-label="滑点敏感性" tabindex="0">'
             '<table class="st" style="margin-top:12px">')
    return table + head + "".join(rows) + "</table></div>" + tail


def build_ratings(run, suspended=False, benchmark_valid=True):
    """The seven metrics the house table grades, with the grade attached.

    `suspended` when the run failed the trading-record audit: the numbers stay
    (they are what the summary says) but the grades come off. Grading a backtest
    that never traded hands the reader a 优秀 badge on a strategy that produced
    no trades at all, which is worse than showing nothing.
    """
    m = run["metrics"]
    rows = [
        ("年化收益率", m.get("年化收益率"), 2, "%"),
        ("夏普比率", m.get("夏普比率"), 3, ""),
        ("Calmar 比率", run["calmar"], 3, ""),
        ("最大回撤", m.get("最大回撤"), 2, "%"),
        ("信息比率（IR）", m.get("信息比率"), 3, ""),
        ("年化换手率", run["annualTurnover"], 1, "%"),
        ("手续费占收益比", run["feeRatio"], 2, "%"),
    ]
    head = "<tr><th>指标</th><th>取值</th><th>评级</th><th>口径</th></tr>"
    bands = {
        "年化收益率": "优秀 &gt;20% ・ 良好 15–20% ・ 及格 10–15%",
        "夏普比率": "优秀 &gt;2.0 ・ 良好 1.5–2.0 ・ 及格 1.0–1.5",
        "Calmar 比率": "优秀 &gt;1.5 ・ 良好 1.0–1.5 ・ 及格 0.5–1.0",
        "最大回撤": "优秀 &lt;10% ・ 良好 10–20% ・ 及格 20–30%",
        "信息比率（IR）": "优秀 &gt;1.0 ・ 良好 0.7–1.0 ・ 及格 0.4–0.7",
        "年化换手率": "优秀 &lt;200% ・ 良好 200–500% ・ 及格 500–1000%",
        "手续费占收益比": "优秀 &lt;5% ・ 良好 5–15% ・ 及格 15–30%",
    }
    body = []
    for name, value, digits, unit in rows:
        relative_paused = name == "信息比率（IR）" and not benchmark_valid
        grade = None if suspended or relative_paused else rate(name, value)
        badge = ('<span class="rate ' + RATING_CLASS[grade] + '">' + grade + "</span>") if grade else "—"
        shown = fmt(value, digits, unit)
        if value is None and name == "手续费占收益比" and run.get("feeRatioNote"):
            shown = '<span class="na">' + escape(run["feeRatioNote"]) + "</span>"
        body.append("<tr><td class=\"tname\">" + escape(name) + "</td><td>"
                    + shown + "</td><td>" + badge
                    + '</td><td class="band">' + bands[name] + "</td></tr>")
    return head + "".join(body)


def build_cost(run):
    """委托与成本：摘要的 orders 计数与费用，原样列出。

    手续费合计一直被读进来算「手续费占收益比」，却从没显示过 —— 分母出问题时
    读者连分子是多少都看不到。成本是这类策略最容易被忽略的那一半，单列一块。
    """
    orders = run["orders"] or {}
    filled = run.get("filledRatio")
    pairs = [
        ("总委托数 / 已成交", fmt(orders.get("总委托数"), 0) + " / " + fmt(orders.get("已成交委托数"), 0)),
        ("成交率", fmt(filled if filled is None else filled * 100.0, 1, "%")),
        ("买入 / 卖出委托数", fmt(orders.get("买入委托数"), 0) + " / " + fmt(orders.get("卖出委托数"), 0)),
        ("成交金额合计", fmt(orders.get("成交金额合计"), 0)),
        ("买入 / 卖出成交金额", fmt(orders.get("买入成交金额"), 0) + " / " + fmt(orders.get("卖出成交金额"), 0)),
        ("手续费合计", fmt(orders.get("手续费合计"), 2)),
        ("手续费占成交金额比", fmt(run.get("feeToAmount"), 3, "%")),
        ("净利润金额", fmt(run.get("profit"), 2)),
        ("卖出已实现盈亏合计", fmt(orders.get("卖出已实现盈亏合计"), 2)),
    ]
    return "".join('<div class="kv"><span class="k">' + escape(k) + '</span>'
                   + '<span class="v">' + v + "</span></div>" for k, v in pairs)


MONTH_LABELS = ["01", "02", "03", "04", "05", "06", "07", "08", "09", "10", "11", "12"]


def build_monthly(run, benchmark_valid=True):
    """月度收益热力表（主版本）。数值原样取自 detail_extras.monthly_returns。

    上游逐月**接链**，接在**累计收益率列**（`策略收益` / `基准收益`）上，每个月以上一个月
    的末行为基线，**首期以 0 为基**。`annual_returns` 同列同口径。所以年内逐月连乘等于该年
    的年度收益，逐年连乘等于期末累计收益率 —— 这条恒等式**无条件成立**。这条对账关系印在
    表下面，读者可以自己核。

    **首期基准必须是 0，不是「自己的首行」。** 两种写法只在明细首行的累计收益率本来就是 0
    时才一致。非零首日盈亏保留在首月与首年之内，不在展示阶段扣除。

    **这是一次口径反转。** 旧口径是「当月首行到当月末行」，每跨一个月丢一次月间涨跌
    （实测 2020 年：逐月连乘 4.29%，年度行 13.1%）。旧说法断言两者不相等，那条已被推翻，
    不要照旧写回来。理由与实测数字见 references/report-contract.md。

    本页只渲染不重算：月度口径归上游，在这里另算一套就是第二个事实源。
    """
    monthly = run.get("monthly") or []
    if not monthly:
        return ""
    by_month, peak = {}, 0.0
    for raw in monthly:
        item = as_dict(raw)
        month = item.get("month")
        # as_number，不是 float()：这份 JSON 里其他每个数都能降级成「—」，
        # 唯独这里裸 float() 会把一个 "N/A" 变成整页 traceback。
        value = as_number(item.get("strategy_return"))
        if not month or value is None:
            continue
        by_month[month] = item
        peak = max(peak, abs(value))
    if not by_month:
        return ""
    # 色阶上限取本表最大绝对值，下限钉 8%：一个全年都在 ±1% 的策略，
    # 否则会被染成满屏深色，看着像大起大落。
    scale = max(peak, 8.0)
    years = sorted({m[:4] for m in by_month})
    head = ("<tr><th>年份</th>"
            + "".join("<th>" + label + "</th>" for label in MONTH_LABELS)
            + "<th>全年</th></tr>")
    body = []
    for year in years:
        cells = []
        for label in MONTH_LABELS:
            item = by_month.get(year + "-" + label)
            if item is None:
                cells.append('<td class="mt-void"></td>')
                continue
            value = as_number(item.get("strategy_return"))
            alpha = min(abs(value) / scale, 1.0) * 0.30
            rgb = "214,44,38" if value > 0 else ("14,122,85" if value < 0 else "0,0,0")
            hint = "基准 %s ・ 超额 %s" % (fmt(item.get("benchmark_return"), 2, "%"),
                                          fmt(item.get("excess_return"), 2, "%"))
            if not benchmark_valid:
                hint += " ・ 基准适配性待确认，暂不评价相对优势"
            # 一个 -0.03% 的月份四舍五入后是 "-0.0%"，一列负零看着像排版事故。
            shown = fmt(value, 1, "%")
            if shown == "-0.0%":
                shown = "0.0%"
            print_detail = '<span class="print-mt-detail">' + escape(hint) + "</span>"
            cells.append('<td class="mt" style="background:rgba(%s,%.3f)" title="%s">%s%s</td>'
                         % (rgb, alpha, escape(hint), shown, print_detail))
        annual = run["annual"].get(year)
        cells.append('<td class="mt-year' + tone(annual) + '">' + fmt(annual, 1, "%") + "</td>")
        body.append('<tr><td class="tname">' + escape(year) + "</td>" + "".join(cells) + "</tr>")
    return head + "".join(body)


def build_rules(rules):
    """策略规则原文。没申明就明说没申明 —— 不是省略一节。

    没有选股池、过滤条件、调仓频率，一个收益率数字是不可复现也不可解读的。
    这里宁可印一块「未申明」，也不让它悄悄不存在。
    """
    if not rules:
        return ('<div class="note-block nb-miss"><h4>策略规则未申明</h4>'
                "<p>本报告未收到选股池、过滤条件与调仓频率的说明。"
                "缺这一段，下面所有收益数字都无法复现，也无法判断是否过拟合。"
                "请在调用时通过 <code>--rule</code> 或叙述文件的 <code>rules</code> 传入。</p></div>")
    items = []
    for raw in rules:
        title, body = split_pair(raw)
        items.append("<li>" + ("<b>" + escape(title) + "</b>　" if title else "")
                     + escape(body) + "</li>")
    return '<ul class="rules">' + "".join(items) + "</ul>"


def build_benchmark_check(benchmark, pool):
    """基准是否配得上股票池。核不出来就说核不出来。"""
    declared = ('<div class="kv"><span class="k">股票池</span><span class="v">'
                + (escape(pool) if pool else '<span class="miss">未申明</span>') + "</span></div>"
                + '<div class="kv"><span class="k">对标基准</span><span class="v">'
                + (escape(benchmark) if benchmark else '<span class="miss">未申明</span>')
                + "</span></div>")
    if not pool or not benchmark:
        verdict = ('<div class="note-block nb-miss"><h4>基准匹配无法核对</h4>'
                   "<p>股票池与对标基准至少缺一项。基准挂错是 A 股回测里最会系统性虚增 alpha "
                   "的一件事 —— 一个创业板策略拿沪深300 当基准，某一年能从「跑赢」翻成"
                   "「跑输十个点」。请用 <code>--pool</code> 与 <code>--benchmark</code> 申明后重出。</p></div>")
        return declared, verdict, "missing"

    fixed_codes = set(re.findall(r"(?<![A-Za-z0-9])(?:sh|sz|bj)\d{6}(?!\d)", pool, re.I))
    if len(fixed_codes) == 1 and re.search(r"固定(?:单只|单一|单个)?(?:标的|股票|证券)", pool) and re.search(r"沪深\s*300|sz399300|sh000300", benchmark, re.I):
        verdict = ('<div class="note-block nb-risk"><h4>沪深300作为市场参考</h4>'
                   '<p>该对照用于比较资金相对宽基市场的表现，不单独证明择时增益。'
                   '本报告尚未提供同标的买入持有对照，无法区分个股表现、持仓暴露和买卖时机的贡献。'
                   '比较时需统一日期、分红复权和成本口径，并在查看结果前确定基准。</p></div>')
        return declared, verdict, "market_reference"
    expected = None
    for key, canonical in POOL_BENCHMARKS.items():
        if key in pool:
            expected = canonical
            break
    if expected is None:
        verdict = ('<div class="note-block nb-miss"><h4>基准匹配需人工确认</h4>'
                   "<p>股票池「" + escape(pool) + "」不在本技能的对照表里，无法自动核对。"
                   "请自行确认「" + escape(benchmark) + "」是否为该池的合适基准。</p></div>")
        state = "manual"
    elif expected in benchmark:
        verdict = ('<div class="note-block nb-ok"><h4>基准匹配</h4><p>股票池「'
                   + escape(pool) + "」对标「" + escape(benchmark) + "」，与本技能对照表一致。</p></div>")
        state = "passed"
    else:
        verdict = ('<div class="note-block nb-warn"><h4>基准与股票池不匹配（基准可能不匹配）</h4><p>股票池「'
                   + escape(pool) + "」按对照表应对标 <b>" + escape(expected)
                   + "</b>，实际申明的是「" + escape(benchmark) + "」。"
                   "基准偏松会系统性虚增超额与阿尔法，分年度的跑赢/跑输结论可能整年翻转 —— "
                   "请先确认基准，再读下面任何超额类数字。</p></div>")
        state = "mismatch"
    return declared, verdict, state


def build_caveats():
    items = []
    for title, body in A_SHARE_CAVEATS:
        items.append("<li><b>" + escape(title) + "</b>　" + escape(body) + "</li>")
    return ('<div class="note-block nb-risk"><h4>A 股成交约束未验证（本报告未对其建模）</h4>'
            "<ul>" + "".join(items) + "</ul>"
            "<p><b>容量未评估</b>：缺少 ADV、参与率、成交率、持仓集中度与非线性冲击证据，"
            "不支持任何资金规模阈值。</p>"
            "<p>以上限制需用 SDK 规则、运行配置和成交记录核验；"
            "本报告<b>不做检查也不做扣减</b>，不据此推断引擎行为或实盘偏差方向。</p></div>")


def build_audit_banner(runs):
    """交易记录前置审查未通过时的横幅。

    在这之前它是版本对比表底下一行 11.5px 的灰字。审查不通过意味着上面每一个
    绩效数字都不成立 —— 那是全篇最该先被看到的一句话，不是脚注。
    """
    failed = [run for run in runs if run["auditState"] == "failed"]
    observed = [run for run in runs if run["auditState"] == "warning"]
    if not failed and not observed:
        return ""
    blocks = []
    for run in failed + observed:
        gate = as_dict(run["gate"])
        items = []
        for flag in gate.get("abnormal_flags") or []:
            level = escape((flag or {}).get("level") or "")
            code = escape((flag or {}).get("code") or "")
            message = escape((flag or {}).get("message") or "")
            evidence = (flag or {}).get("evidence")
            items.append("<li><b>[" + level + "] " + code + " " + message + "</b>"
                         + ("　" + escape(evidence) if evidence else "") + "</li>")
        if not items:
            items.append("<li>" + escape(gate.get("decision_reason") or "未给出原因") + "</li>")
        blocks.append("<div class=\"au-run\"><b>" + escape(run["label"]) + "</b>"
                      + "<ul>" + "".join(items) + "</ul></div>")
    if not failed:
        return ('<div class="note-block nb-risk"><h4>交易记录观察项</h4>'
                '<p>以下为非阻断提示，可继续解读回测表现；请结合策略规则与原始记录核对。</p>'
                + "".join(blocks) + "</div>")
    return ('<div class="audit"><div class="au-h">交易记录前置审查未通过 —— '
            "本报告的绩效数字不成立</div>"
            "<div class=\"au-sub\">以下版本存在 critical/high 级交易行为异常。"
            "按 <code>backtest_summary.py</code> 的门禁口径，应先排查策略逻辑，"
            "再解读任何收益指标；本报告的指标评级与版本结论已整体暂停。</div>"
            + "".join(blocks) + "</div>")


def build_supplementary(run, benchmark_valid=True):
    m = run["metrics"]
    conc = run["concentration"] or {}
    regime = run["regime"] or {}
    dist = run["distribution"] or {}
    pairs = [
        ("策略波动率", fmt(m.get("策略波动率") and m["策略波动率"] * 100, 2, "%")),
        ("基准波动率", (fmt(m.get("基准波动率") and m["基准波动率"] * 100, 2, "%")
                      )),
        # 偏度/峰度紧挨波动率：三者一起才说得清收益分布长什么样。重尾的分布用
        # 波动率和夏普描述会系统性低估风险。
        ("偏度 / 峰度", fmt(dist.get("skewness"), 2) + " / " + fmt(dist.get("kurtosis"), 2)),
        ("索提诺比率", fmt(m.get("索提诺比率"), 3)),
        ("阿尔法 / 贝塔", (fmt(m.get("阿尔法"), 3) + " / " + fmt(m.get("贝塔"), 3)
                         )),
        ("盈亏比", fmt(m.get("盈亏比"), 2)),
        # 胜率是**成交笔数**口径（盈利次数 /(盈利+亏损)），日胜率是**交易日**口径，
        # 两个分母不是一回事。次数摆在旁边，「40.1%」才读得出是低胜率高赔率。
        ("胜率 / 日胜率", fmt(m.get("胜率") and m["胜率"] * 100, 1, "%")
         + " / " + fmt(m.get("日胜率") and m["日胜率"] * 100, 1, "%")),
        ("盈利 / 亏损次数", fmt(m.get("盈利次数"), 0) + " / " + fmt(m.get("亏损次数"), 0)),
        ("最大连续亏损天数", fmt(dist.get("max_consecutive_loss_days"), 0)),
        ("平均持有天数", fmt(run["avgHoldingDays"], 1)),
        ("平均持仓只数", fmt(run["avgPositionCount"], 2)),
        ("平均仓位", fmt(run["avgPosition"], 1, "%")),
        ("期末仓位", fmt(run["endPosition"], 1, "%")),
        ("最大仓位", fmt(run["maxPosition"], 1, "%")),
        # 日均口径只在这里出现一次，且写明是日均。年化那个在评级表和版本对比表里。
        ("日均换手率", fmt(run["avgTurnover"], 2, "%")),
        ("涨月 / 跌月数", (fmt(regime.get("up_month_count"), 0) + " / "
                          + fmt(regime.get("down_month_count"), 0))),
        ("涨月均收益（策略/基准）", (fmt(regime.get("up_months_strategy_avg"), 2, "%")
         + " / " + fmt(regime.get("up_months_benchmark_avg"), 2, "%"))),
        ("跌月均收益（策略/基准）", (fmt(regime.get("down_months_strategy_avg"), 2, "%")
         + " / " + fmt(regime.get("down_months_benchmark_avg"), 2, "%"))),
    ]
    # A zero return-series position ratio is not an ending holding snapshot.
    # Suppress concentration only when an actual same-day snapshot proves zero holdings.
    dates = as_list(as_dict(run.get("full")).get("dates"))
    if run.get("endPositionCount") == 0 and dates and run.get("positionSnapshotDate") == dates[-1]:
        pairs.insert(13, ("持仓集中度", "期末空仓，集中度不适用"))
    else:
        snapshot = escape(run.get("positionSnapshotDate") or "日期未知")
        pairs.insert(13, ("截至 %s 的持仓集中度 Top1 / Top5" % snapshot,
                          fmt(conc.get("top1_ratio"), 1, "%") + " / "
                          + fmt(conc.get("top5_ratio"), 1, "%")))
        pairs.insert(14, ("截至 %s 的持仓集中度 HHI" % snapshot, fmt(conc.get("hhi"), 3)))
    return "".join('<div class="kv"><span class="k">' + escape(k) + '</span>'
                   + '<span class="v">' + v + "</span></div>" for k, v in pairs)


def split_pair(raw):
    """'标题|正文' -> (标题, 正文); a bare string becomes body-only."""
    if "|" in raw:
        head, _, body = raw.partition("|")
        return head.strip(), body.strip()
    return "", raw.strip()


def methodology_review(rules):
    """Return missing reproducibility fields and a visible checklist."""
    parsed = [split_pair(str(item or "")) for item in rules]
    missing = []
    items = []
    for label, groups in METHODOLOGY_REQUIREMENTS:
        bodies = [body for title, body in parsed if title.strip() == label]
        present = any(
            len(re.sub(r"\s+", "", body)) >= 8
            and all(any(re.search(pattern, body, re.I) for pattern in group)
                    for group in groups)
            for body in bodies
        )
        if not present:
            missing.append(label)
        state = "已申明" if present else "已提供，待核对" if any(body.strip() for body in bodies) else "未申明"
        cls = "check-ok" if present else "check-miss"
        items.append('<li><span class="' + cls + '">' + state + "</span>" + escape(label) + "</li>")
    if missing:
        heading = "复现信息不完整（%d / %d 项待补）" % (len(missing), len(METHODOLOGY_REQUIREMENTS))
        box = "nb-miss"
        intro = ("未申明项需补充说明；已提供但待核对的项，表示自动规则无法确认其完整性。"
                 "本清单只检查报告披露，不据此断言策略无法复现；复现仍需核对代码、配置和数据证据。")
    else:
        heading = "复现信息清单已申明"
        box = "nb-ok"
        intro = "以下字段已在规则输入中出现；本页只核对披露完整性，不验证其实现正确性。"
    # 免责句贴着徽标，不只写在上面那段引言里：读者扫到一排绿色「已申明」时不会
    # 回头读引言，而「信号与执行时点　已申明」看起来就像执行时点已经被验证过。
    # 它没有 —— `avoid_future` 不被 `proxy.run_main()` 消费，防未来数据由策略
    # 自己负责（见 strategy-spec-contract.md）。
    disclaimer = ('<p class="method-note">「已申明」只表示这一项收到了可核对的正文，'
                  "不表示实现正确。执行时点与防未来数据本页无法验证，回测引擎也不代为阻止"
                  "未来函数。</p>")
    html = ('<div class="note-block ' + box + ' methodology"><h4>' + heading + '</h4><p>'
            + intro + '</p><ul class="method-list">' + "".join(items) + "</ul>"
            + disclaimer + "</div>")
    return missing, html


def universe_review(lead, rules, pool=None):
    """Catch mutually exclusive universe declarations in lead/rule inputs."""
    declarations = []
    if pool:
        declarations.append("--pool " + str(pool))
    if lead and re.search(r"股票池|选股池|标的池", str(lead)):
        declarations.append(str(lead))
    for raw in rules:
        title, body = split_pair(str(raw or ""))
        if re.search(r"股票池|选股池|标的池|投资范围", title + body):
            declarations.append((title + " " + body).strip())

    modes = set()
    for text in declarations:
        if "成分股" in text:
            modes.add("index-members")
        if re.search(r"全部标的|全部股票|全市场|全 A", text, re.I):
            modes.add("all-listed")
    if len(modes) <= 1:
        return False, ""
    quoted = "；".join("「" + escape(text) + "」" for text in declarations)
    return True, ('<div class="note-block nb-warn"><h4>股票池口径冲突</h4><p>'
                  + quoted + "。指数成分股与板块全部标的是不同的可投资集合；"
                  "请保留一个权威口径，并补充历史时点成分规则后重出报告。</p></div>")


def rich_text(body):
    """A deliberately tiny prose renderer: blank line = paragraph, '- ' = bullet.

    Not a Markdown parser. The model writes per-backtest commentary here, and a
    full parser would invite it to embed raw HTML into a document we escape on
    purpose. Everything is escaped; only paragraph and list structure survives.
    """
    blocks, bullets = [], []

    def flush():
        if bullets:
            blocks.append("<ul>" + "".join("<li>" + escape(b) + "</li>" for b in bullets) + "</ul>")
            del bullets[:]

    for chunk in str(body or "").replace("\r\n", "\n").split("\n"):
        line = chunk.strip()
        if not line:
            flush()
            continue
        if line.startswith("- ") or line.startswith("・"):
            bullets.append(line[2:].strip() if line.startswith("- ") else line[1:].strip())
            continue
        flush()
        blocks.append("<p>" + escape(line) + "</p>")
    flush()
    return "".join(blocks)


TONE_CLASS = {"good": "nb-find", "warn": "nb-risk", "info": ""}


def build_free_sections(sections):
    """Model-authored, per-backtest sections. Arbitrary count, arbitrary titles.

    This is the room the template leaves for judgement: the deterministic half
    above is the same shape for every run, and everything specific to THIS
    backtest lives here, written by whoever read the numbers.
    """
    out = []
    for item in sections or []:
        if not isinstance(item, dict):
            die("narrative.sections 的每一项都要是对象，含 title / body。")
        title = (item.get("title") or "").strip()
        body = rich_text(item.get("body"))
        if not title and not body:
            continue
        cls = TONE_CLASS.get((item.get("tone") or "info").strip(), "")
        out.append('<div class="note-block ' + cls + '">'
                   + ("<h4>" + escape(title) + "</h4>" if title else "")
                   + body + "</div>")
    return "".join(out)


def load_narrative(path):
    if not path:
        return {}
    data = read_json(path)
    if not isinstance(data, dict):
        die("narrative 文件的顶层要是一个对象：%s" % path)
    return data


def build_list_section(items, box_class, heading):
    if not items:
        return ""
    lis = []
    for raw in items:
        title, body = split_pair(raw)
        lis.append("<li>" + ("<b>" + escape(title) + "</b>　" if title else "") + escape(body) + "</li>")
    return ('<div class="note-block ' + box_class + '"><h4>' + escape(heading) + "</h4><ul>"
            + "".join(lis) + "</ul></div>")


def effective_span(run):
    """Use the plotted CSV interval when present; it owns the visible charts."""
    declared = run["period"] or {}
    return (run.get("observedStart") or declared.get("start"),
            run.get("observedEnd") or declared.get("end"))


def period_conflict(run):
    declared = run["period"] or {}
    observed = (run.get("observedStart"), run.get("observedEnd"))
    stated = (declared.get("start"), declared.get("end"))
    return bool(all(stated) and all(observed) and stated != observed)


def build_period_warning(runs):
    conflicts = [run for run in runs if period_conflict(run)]
    if not conflicts:
        return ""
    items = []
    for run in conflicts:
        declared = run["period"] or {}
        items.append("<li><b>" + escape(run["label"]) + "</b>　摘要申明 "
                     + escape(declared.get("start")) + " ～ " + escape(declared.get("end"))
                     + "；明细实测 " + escape(run.get("observedStart")) + " ～ "
                     + escape(run.get("observedEnd")) + "。本页报头与图表采用明细实测区间。</li>")
    return ('<div class="note-block nb-warn period-warning"><h4>区间口径冲突</h4><ul>'
            + "".join(items) + "</ul></div>")


def build_research_gate(blockers, primary=None):
    """研究门禁块。**blockers 由调用方去重后传入**，这里不再自己去重。

    两边各去一次重，就会出现结论里写「有 2 个研究阻断项」、门禁块下面只列一条
    的画面 —— 同一份状态被数了两遍，读者只能猜哪个数是真的。
    """
    trade_note = ""
    if primary and primary.get("auditState") == "passed":
        count = (primary.get("orders") or {}).get("已成交委托数")
        if as_number(count) is not None and as_number(count) > 0:
            trade_note = "本次 " + fmt(count, 0) + " 笔回测成交记录检查通过。"
    if blockers and not hard_research_blockers(blockers):
        items = "".join("<li>" + escape(item) + "</li>" for item in blockers)
        return ('<details class="research-gate limitations"><summary>研究限制：'
                + escape("、".join(blockers)) + '</summary><ul>' + items
                + '</ul><p>' + trade_note + '这些限制影响策略有效性判断，不改变已记录的回测数值。'
                '单次历史结果不代表稳定有效；实盘成交可实现性、信号与成交时点的一致性及资金容量尚未验证。'
                '<a href="#assumptions">查看回测假设</a></p></details>')
    if blockers:
        heading = "数据与交易证据需核对"
        intro = "以下异常影响结果可信度，核对前暂不作绩效判断。"
        blocker_html = "<ul>" + "".join("<li>" + escape(item) + "</li>" for item in blockers) + "</ul>"
        state = " blocked"
    else:
        # 通过态只说「能自动核的都过了」。写成「证据可复核」会被读成证据已核实，
        # 而执行时点与防未来数据这两件最要命的事，本页从来没有核过。
        heading = "自动检查无阻断项，交易记录仍有观察项" if primary and primary.get("auditState") == "warning" else "自动检查已通过"
        intro = ("只核对了能自动核对的项：披露清单、基准与股票池是否匹配、"
                 "区间口径、交易记录前置审查与数据质量告警。"
                 "执行时点与防未来数据不在其中，本页无法验证；这也仍是一份历史回测，"
                 "不等于可以实盘。")
        blocker_html = ""
        state = ""
    notices = ('<div class="gate-notices"><p><b>尚未验证：</b>实盘成交可实现性、T+1及涨跌停约束的实现，'
               '以及执行时点与防未来数据；容量未评估。'
               '<a href="#assumptions">查看回测假设</a></p></div>')
    return ('<div class="research-gate' + state + '"><div class="rg-h">' + heading + '</div><p>'
            + intro + "</p>" + blocker_html + notices + "</div>")

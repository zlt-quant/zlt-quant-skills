#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Render one or more ZLT backtest summaries into a single offline HTML report.

Input is the JSON that `backtest_summary.py` writes (the FULL output, not
`--compact` — the charts need `detail_extras.annual_returns` and
`derived_metrics`, which compact drops). Pass `--summary` once per version;
the first one is the primary and is highlighted throughout.

Numbers are rendered, never invented. Narrative (findings, risks, the current
signal) is NOT derivable from a summary JSON, so it arrives through explicit
flags and the corresponding section is simply omitted when not supplied.

Four deliberate choices, all of them scars:

  * All runs share ONE x-axis, thinned once over the union of their dates, and
    each run's values are looked up BY DATE. ECharts matches a flat array to a
    category axis by index, so the old per-run thinning drew a short or
    differently-strided run at the wrong dates — a 120-day run landed on the
    first 120 slots of a 300-day axis with no gap, no warning, and a curve that
    looked entirely plausible.


  * Columns are resolved BY NAME from the file's own header, never by a frozen
    index. The sibling `backtest_summary.py` exists because a positional reader
    once swapped 基准收益 and 累计超额 silently; a hand-written report generator
    reintroduced the same hardcoded layout on 2026-08-28. Position 5/6 are
    exactly that pair. Do not "optimise" this back into a constant table.

  * ECharts and the brand mark are INLINED, not linked. A report is a
    deliverable: it gets copied to a share, mailed, opened on a machine with no
    network. A CDN <script> renders a blank page there, which is how the
    2026-08-28 report shipped. One self-contained file has no path to break.

  * The zltquant.com footer link is an ANCHOR, never a resource. Offline the
    line is still readable text that simply does not open; a <link>, a script
    src, or a CSS url() there would make the whole report depend on the network.
    Keep this rationale here and NOT in an HTML comment inside the template:
    such a comment ships to the reader, and one written literally as
    "don't use <script>" put a third script tag in the document (2026-08-31,
    caught by test_a_label_cannot_break_the_page_or_pull_in_the_chart_library).

  * Colours follow the A-share convention — up is red, down is green. That is
    the opposite of the Western default and it happens to match the ZLT logo
    red (#D62C26). Getting it backwards makes a losing strategy look green.

Stdlib only, and the target interpreter is the runtime's cp310
(`<zlt_root>\\python\\python.exe`) — not whatever python happens to be on PATH.

Usage:
    python report_html.py --summary a.json --summary b.json \\
        --label "改进版 v2" --label "原版模板 A4" \\
        --title "创业板动量择时策略回测报告" \\
        --lead "创业板动量轮动 + 指数择时 + 个股止损" \\
        --finding "回撤改善来自择时|单独加择时，回撤从 76% 砍到 37%。" \\
        --risk "收益极度集中|+203% 全部来自 2025 年，只有一个牛市样本。" \\
        --signal "空仓。创业板指已跌破 60 日均线，按规则观望。" \\
        --out report.html
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import sys
from datetime import datetime


def _configure_stdio_utf8():
    """Keep Chinese JSON output deterministic on Windows-hosted terminals."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (OSError, AttributeError):
                pass


_configure_stdio_utf8()

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from _report_html_assets import (  # noqa: E402
    GLYPH_PNG_BASE64,
    WORDMARK_PNG_BASE64,
    read_asset,
)
from _report_html_costs import (  # noqa: E402
    CN_SMALL_NUMERALS,
    COMMISSION_BOTH_RE,
    COMMISSION_BUY_RE,
    COMMISSION_SELL_RE,
    COMMISSION_SINGLE_RE,
    PAREN_SPAN_RE,
    RATE_TOKEN_RE,
    RATE_TOLERANCE,
    RECONCILE_BADGE,
    YUAN_TOKEN_RE,
    YUAN_TOLERANCE,
    ZERO_FEE_RE,
    _commission_in,
    _rate_tokens,
    _rates_in,
    _stamp_declaration_rates,
    _stamp_without_background,
    _yuan_in,
    build_config_provenance,
    build_costs,
    config_cost_view,
    cost_reliability_line,
    declared_commission,
    declared_rates,
    declared_stamp_duty,
    declared_yuan,
    reconcile_cost,
    strip_parentheticals,
    trim_number,
)
from _report_html_data import (  # noqa: E402
    A_SHARE_CAVEATS,
    BEIJING,
    BRAND_BLUE,
    BRAND_RED,
    COLUMN_ALIASES,
    COST_FIELDS,
    MAX_CHART_POINTS,
    MEANINGFUL_EXCESS_PCT,
    METHODOLOGY_REQUIREMENTS,
    NEW_STAMP_DUTY_RE,
    OLD_STAMP_DUTY_RE,
    POOL_BENCHMARKS,
    RATING_CLASS,
    RATING_LABELS,
    RATING_TABLE,
    SCHEMA_VERSIONS_SUPPORTED,
    SERIES_COLORS,
    SERIES_LINE_TYPES,
    as_dict,
    as_list,
    as_number,
    build_axis,
    collect,
    dedupe,
    die,
    drawdown_curve,
    empty_series,
    epoch_ms_to_date,
    escape,
    even_stride,
    excess_curve,
    fmt,
    load_series,
    load_trade_chart,
    parse_float,
    rate,
    read_json,
    resolve_columns,
    snap_to_axis,
    to_growth,
    tone,
)
from _report_html_sections import (  # noqa: E402
    _excess_cell,
    annual_benchmark,
    build_annual_rows,
    build_audit_banner,
    build_benchmark_check,
    build_cards,
    build_caveats,
    build_cost,
    build_decision,
    build_free_sections,
    build_list_section,
    build_monthly,
    build_period_warning,
    build_ratings,
    build_research_gate,
    build_rows,
    build_rules,
    build_slippage,
    build_supplementary,
    effective_span,
    hard_research_blockers,
    load_narrative,
    methodology_review,
    period_conflict,
    rich_text,
    split_pair,
    universe_review,
)
from _report_html_template import (  # noqa: E402
    COMPARISON_SECTION,
    TEMPLATE,
    TOKEN_RE,
    js_json,
    substitute,
)

__all__ = [
    "A_SHARE_CAVEATS",
    "BEIJING",
    "BRAND_BLUE",
    "BRAND_RED",
    "CN_SMALL_NUMERALS",
    "COLUMN_ALIASES",
    "COMMISSION_BOTH_RE",
    "COMMISSION_BUY_RE",
    "COMMISSION_SELL_RE",
    "COMMISSION_SINGLE_RE",
    "COMPARISON_SECTION",
    "COST_FIELDS",
    "GLYPH_PNG_BASE64",
    "MAX_CHART_POINTS",
    "MEANINGFUL_EXCESS_PCT",
    "METHODOLOGY_REQUIREMENTS",
    "NEW_STAMP_DUTY_RE",
    "OLD_STAMP_DUTY_RE",
    "PAREN_SPAN_RE",
    "POOL_BENCHMARKS",
    "RATE_TOKEN_RE",
    "RATE_TOLERANCE",
    "RATING_CLASS",
    "RATING_LABELS",
    "RATING_TABLE",
    "RECONCILE_BADGE",
    "SCHEMA_VERSIONS_SUPPORTED",
    "SERIES_COLORS",
    "SERIES_LINE_TYPES",
    "TEMPLATE",
    "TOKEN_RE",
    "WORDMARK_PNG_BASE64",
    "YUAN_TOKEN_RE",
    "YUAN_TOLERANCE",
    "ZERO_FEE_RE",
    "_commission_in",
    "_configure_stdio_utf8",
    "_excess_cell",
    "_rate_tokens",
    "_rates_in",
    "_stamp_declaration_rates",
    "_stamp_without_background",
    "_yuan_in",
    "annual_benchmark",
    "as_dict",
    "as_list",
    "as_number",
    "bound_run_facts",
    "build_annual_rows",
    "build_audit_banner",
    "build_axis",
    "build_benchmark_check",
    "build_cards",
    "build_caveats",
    "build_config_provenance",
    "build_cost",
    "build_costs",
    "build_decision",
    "build_free_sections",
    "build_list_section",
    "build_monthly",
    "build_period_warning",
    "build_ratings",
    "build_research_gate",
    "build_rows",
    "build_rules",
    "build_slippage",
    "build_supplementary",
    "collect",
    "config_cost_view",
    "cost_reliability_line",
    "data_preparation_html",
    "declared_commission",
    "declared_rates",
    "declared_stamp_duty",
    "declared_yuan",
    "dedupe",
    "die",
    "drawdown_curve",
    "effective_span",
    "empty_series",
    "epoch_ms_to_date",
    "escape",
    "even_stride",
    "excess_curve",
    "fmt",
    "hard_research_blockers",
    "has_runtime_timing_claim",
    "js_json",
    "load_narrative",
    "load_series",
    "load_trade_chart",
    "main",
    "methodology_review",
    "parse_float",
    "period_conflict",
    "rate",
    "read_asset",
    "read_json",
    "reconcile_cost",
    "render",
    "resolve_columns",
    "rich_text",
    "snap_to_axis",
    "split_pair",
    "strip_parentheticals",
    "substitute",
    "timing_evidence",
    "to_growth",
    "tone",
    "trim_number",
    "universe_review",
]


def bound_run_facts(runs, args):
    path = getattr(args, "run_facts", None)
    if not path:
        return None
    facts = read_json(path)
    with open(args.summary[0], "rb") as handle:
        summary_hash = hashlib.sha256(handle.read()).hexdigest()
    if (not isinstance(facts, dict) or facts.get("schema_version") != 1
            or facts.get("backtest_id") != runs[0]["backtestId"]
            or facts.get("summary_sha256") != summary_hash
            or facts.get("metrics") != runs[0]["metrics"]
            or facts.get("period") != runs[0]["period"]):
        die("运行事实与本次摘要不一致，停止生成报告")
    if facts.get("execution") not in ("completed", "unknown"):
        die("运行事实未表明可展示普通绩效的执行状态")
    preparation = facts.get("data_preparation")
    if preparation is not None and (not isinstance(preparation, dict)
            or preparation.get("backtest_id") != facts["backtest_id"]
            or not isinstance(preparation.get("status"), str)
            or not isinstance(preparation.get("explanation_text"), str)
            or not preparation["explanation_text"].strip()):
        die("数据准备事实与本次运行不一致或缺少披露，停止生成报告")
    return facts


def data_preparation_html(facts):
    preparation = as_dict(as_dict(facts).get("data_preparation"))
    if not preparation:
        return ""
    return ('<div class="note-block nb-risk data-preparation"><h4>数据准备</h4><p>'
            + escape(preparation["explanation_text"]).replace("\n", "<br/>") + '</p></div>')


def timing_evidence(facts):
    timing = as_dict(facts.get("timing"))
    mode = timing.get("configured_matching_mode") or "未提供"
    orders = "、".join(as_list(timing.get("order_times"))) or "未记录"
    fills = as_list(timing.get("fill_times"))
    return ("配置撮合模式：%s（配置请求）；委托记录时间：%s（北京时间）；%s。信号计算时点未自动验证。"
            % (mode, orders, "成交记录时间：" + "、".join(fills) if fills else "实际成交时点未记录"))


def has_runtime_timing_claim(text):
    # Only known timing assertions are handled; this is not general prose verification.
    return bool(re.search(r"当日|当天|次日|收盘后|开盘后|盘中|\d{1,2}:\d{2}", str(text)))


def render(runs, args, echarts_js, logos):
    facts = bound_run_facts(runs, args)
    replaced_claims = []
    dates = build_axis(runs)
    years = sorted({y for run in runs for y in run["annual"]})

    period = runs[0]["period"] or {}
    stamp = datetime.now(BEIJING).strftime("%Y-%m-%d %H:%M")

    # 「同区间」以前是无条件写死的一句话。共用一条日期轴之后，区间不一致是可以
    # 正常呈现的（各画各的那一段），但绝不能还宣称它们同区间 —— 那正是对比表
    # 里最容易被读成「同条件下 A 比 B 好」的地方。
    #
    # 报头与图表使用逐日明细实测区间；摘要申明值冲突时另行阻断并同时披露两套日期。
    spans = {effective_span(run) for run in runs}
    known = all(start and end for start, end in spans)
    if len(runs) == 1:
        scope = "单次回测"
    elif not known:
        scope = "%d 个版本对比（部分版本区间未知，未作同区间断言）" % len(runs)
    elif len(spans) == 1:
        scope = "%d 个版本同区间对比" % len(runs)
    else:
        scope = "%d 个版本对比（回测区间不一致，逐版本区间见文末「数据来源与口径」）" % len(runs)

    head_start, head_end = effective_span(runs[0])
    subtitle = "回测区间 %s ～ %s ・ %s 个交易日 ・ %s ・ 生成于 %s" % (
        head_start or "?", head_end or "?",
        period.get("trading_days") or len(runs[0]["full"]["dates"]) or "?", scope, stamp,
    )

    common_note = ("指标口径以摘要 JSON 为准，本页只渲染不重算；平均仓位由逐日明细现算，"
                   "期末仓位取自摘要；换手率按<b>年化</b>列出，与 01 节评级表同一字段，"
                   "日均口径见「补充指标」。")
    failed = [r["label"] for r in runs if r["auditState"] == "failed"]
    unknown = [r["label"] for r in runs if r["auditState"] == "unknown"]
    observed = [r["label"] for r in runs if r["auditState"] == "warning"]
    if failed:
        gate_note = ("⚠ 以下版本未通过 <code>backtest_summary.py</code> 的交易记录前置审查，"
                     "其绩效解读不成立：" + escape("、".join(failed)))
    elif unknown:
        # 「没做过审查」不等于「审查通过」。摘要里没有 trading_anomaly_audit 时照旧写
        # 「均通过」，等于替一份从没体检过的回测出体检合格证。
        gate_note = ("以下版本的摘要里没有交易记录前置审查结果，本页无法据此判断，"
                     "<b>不代表已通过</b>：" + escape("、".join(unknown)) + "。" + common_note)
    elif observed:
        gate_note = ("以下版本有非阻断交易记录观察项，可继续解读回测表现："
                     + escape("、".join(observed)) + "。" + common_note)
    else:
        gate_note = ("各版本均通过 <code>backtest_summary.py</code> 的交易记录前置审查。"
                     + common_note)

    # 阈值表自己就写着「不同策略类型（趋势 / 高频 / 套利）可适配调整，但要说明依据」。
    # 报告把评级印成确定性结果是对的（它确实是脚本算的），但不能连这句话一起吞掉 ——
    # 一个年化换手 1,459% 的高频策略被判「需关注」，恰恰是那句话要处理的情形。
    rate_note = ("评级阈值取自本技能包 <code>references/metric-rating.md</code>"
                 "（A 股口径，与 zlt-backtest-result-analysis 同表）。评级由脚本按阈值判定，"
                 "不是模型意见。阈值为通用口径，不同策略类型（趋势 / 高频 / 套利）可适配，"
                 "但需在「解读与判断」里写明依据 —— 表中文字不因此改动。")
    drawdown_detail = runs[0]["drawdown"] or {}
    dd_window = [snap_to_axis(drawdown_detail.get("start"), dates),
                 snap_to_axis(drawdown_detail.get("end"), dates)]
    dd_label = "最大回撤 " + fmt(runs[0]["metrics"].get("最大回撤"), 2, "%")
    # 零宽阴影等于没画。峰谷同日就改画竖线，两边都拿不到就什么都不画。
    if not (dd_window[0] and dd_window[1]):
        dd_mode = "none"
    elif dd_window[0] == dd_window[1]:
        dd_mode = "line"
    else:
        dd_mode = "area"
    dd_note = ""
    if drawdown_detail.get("start") and drawdown_detail.get("end"):
        dd_note = "主版本最大回撤区间　%s → %s" % (
            escape(drawdown_detail["start"]), escape(drawdown_detail["end"]))
        if drawdown_detail.get("duration_days") is not None:
            dd_note += "　历时 %s 天" % fmt(drawdown_detail["duration_days"], 0)
        dd_note += ("　恢复于 " + escape(drawdown_detail["recovery_date"])
                    if drawdown_detail.get("recovery_date") else "　尚未恢复")

    # 曲线出处要讲清楚，因为这里有一个会被当成 bug 报回来的真差异：明细 CSV 的
    # 「超额收益」是几何口径（策略与基准两条净值相除），而摘要 monthly_returns 的
    # excess_return 是算术差。两个数不相等是对的，不写出来才是错的。
    derived = sorted({name for run in runs for name in run["derivedCurves"]})
    if derived:
        curve_src = ("累计收益、基准、超额三条曲线优先取明细 CSV 的同名列；本次其中 "
                     + escape("、".join(derived))
                     + " 列缺失，改由总资产与基准价格归一现算，末值可能与摘要指标略有出入。")
    else:
        curve_src = ("三条曲线直接取自明细 CSV 的「策略收益 / 基准收益 / 超额收益」列，"
                     "与摘要 <code>metrics</code> 同源，末值与上方 KPI 完全一致，本页不做归一。"
                     "注意其中的超额是几何口径（两条净值相除），与下方分月表的 "
                     "<code>excess_return</code>（算术差）不是同一个定义，数值本就不同。")

    # 口径与假设：CLI 与叙述文件合并，CLI 优先。规则/成本/基准三样都允许缺，
    # 但缺了要**印出来**，不是静默省略 —— 缺成本假设的收益数字不可解读。
    # `nar` 在下面的叙述合并处才定义，这里直接读源，别把它提前 —— 提前会让
    # 两处对同一个字典的读取顺序变得依赖行距。
    narrative_data = args.narrative_data
    rules = list(as_list(narrative_data.get("rules"))) + list(args.rule)
    default_lead = "单次回测结果" if len(runs) == 1 else "多版本回测对比"
    lead_text = args.lead or narrative_data.get("lead") or default_lead
    if facts:
        evidence = timing_evidence(facts)
        retained = []
        for raw in rules:
            title, body = split_pair(raw)
            if title in ("信号与执行时点", "调仓频率", "成交价格与复权") or has_runtime_timing_claim(body):
                replaced_claims.append({"field": "rule", "title": title, "reason": "execution timing is supplied by run evidence"})
            else:
                retained.append(raw)
        rules = retained + ["信号与执行时点|" + evidence]
        if has_runtime_timing_claim(lead_text):
            replaced_claims.append({"field": "lead", "reason": "unverified timing assertion"})
            lead_text = "策略说明见下方规则；执行时点以本次运行记录为准。"
    if facts:
        def independent_claim(value):
            text = str(value)
            return (has_runtime_timing_claim(text)
                    or bool(re.search(r"(?:研究门禁|交易记录检查|执行状态).{0,12}(?:通过|成功|完成|passed|completed)", text))
                    or bool(re.search(r"(?:收益|回撤|超额|夏普).{0,20}[-+]?\d+(?:\.\d+)?\s*(?:%|pp|个百分点)", text)))
        def retained_items(values, field):
            kept = []
            for value in values:
                if independent_claim(value):
                    replaced_claims.append({"field": field, "reason": "use canonical run facts instead of independent claims"})
                else:
                    kept.append(value)
            return kept
        args.finding = retained_items(args.finding, "finding")
        args.risk = retained_items(args.risk, "risk")
        narrative_data = dict(narrative_data)
        for field in ("sections", "findings", "risks"):
            narrative_data[field] = retained_items(as_list(narrative_data.get(field)), "narrative." + field)
        if independent_claim(args.signal or narrative_data.get("signal") or ""):
            args.signal = None
            narrative_data.pop("signal", None)
            replaced_claims.append({"field": "signal", "reason": "unverified runtime assertion"})
        if independent_claim(lead_text):
            lead_text = "策略说明见下方规则，运行结论以本次证据为准。"
            replaced_claims.append({"field": "lead", "reason": "use canonical run facts"})
        args.narrative_data = narrative_data
    pool = args.pool or narrative_data.get("pool")
    benchmark = args.benchmark or narrative_data.get("benchmark")
    methodology_gaps, methodology_html = methodology_review(rules)
    universe_conflict, universe_html = universe_review(lead_text, rules, pool)
    costs = dict(as_dict(narrative_data.get("costs")))
    for key, _label, _hint in COST_FIELDS:
        value = getattr(args, "cost_" + key, None)
        if value:
            costs[key] = value
    # 成本假设与摘要抓回来的实际配置对账。首屏那句可信度边界读的是对账结论，
    # 不是「填了几项」—— 按打字数量计分，一份写错的成本假设会排在留空之前。
    cost_html, cost_state = build_costs(costs, head_start, head_end,
                                        effective_config=runs[0].get("effectiveConfig"))
    bench_declared, bench_verdict, benchmark_state = build_benchmark_check(benchmark, pool)
    benchmark_valid = benchmark_state == "passed"
    if benchmark_state == "market_reference":
        curve_src = '<b>沪深300为市场参考；相对收益不能单独证明择时增益，尚缺同标的买入持有对照。</b> ' + curve_src
    elif not benchmark_valid:
        curve_src = ('<b>基准适配性待确认：保留已记录的基准与超额数值，暂不据此判断相对优势。</b> '
                     + curve_src)

    monthly_rows = build_monthly(runs[0], benchmark_valid=benchmark_valid)
    monthly_block = ""
    if monthly_rows:
        monthly_block = ('<h3>分月收益　<span class="src">主版本　' + escape(runs[0]["label"])
                         + "</span></h3>"
                         + '<div class="table-scroll" role="region" aria-label="分月收益" tabindex="0">'
                         + '<table class="mt-table">' + monthly_rows + "</table></div>"
                         + '<div class="src" style="margin-top:8px">数值取自摘要 '
                         + "<code>detail_extras.monthly_returns</code>，在累计收益率列上"
                         + "逐月接链：每个月以上一个月的末行为基线，首期以 0 为基。"
                         + "年度收益同一口径，因此年内逐月连乘等于该年全年收益，"
                         + "逐年连乘等于期末累计收益。悬停单元格可看该月基准与超额。"
                         + "底色深浅表示幅度，涨红跌绿。</div>")

    # CLI flags and the narrative file merge; the file carries the long-form
    # per-backtest prose, the flags stay for one-liners.
    nar = args.narrative_data
    findings = list(nar.get("findings") or []) + list(args.finding)
    risks = list(nar.get("risks") or []) + list(args.risk)
    signal = args.signal or nar.get("signal")

    decision_prose_supplied = bool(nar.get("sections") or findings or risks)

    # 逐个版本报出「明细多少行 / 图上画了多少点」。等距抽样过的曲线看不出被抽稀，
    # 不写出来就等于让读者以为每个交易日都在图上 —— 这正是 backtest_results
    # 的 includeSeries 描述曾经犯过的错，别在上一层再犯一次。
    def source_line(run):
        rows, plotted = run.get("detailRows"), run.get("plottedPoints")
        dupes = run.get("duplicateDates") or 0
        # 重复日期会让 rows > plotted，而那正是「抽样了」的判据 —— 不先把重复摘出来，
        # 这句话就会把一次静默吞行说成等距抽样，属于用披露掩盖问题。
        unique = (rows - dupes) if rows else rows
        if dupes:
            shape = "明细 %d 行（含 %d 个重复日期，同日按最后一行取值）" % (rows, dupes)
            if unique and plotted and unique > plotted:
                shape += "，去重后等距抽样为 %d 点绘图（首尾保留，跨度完整）" % plotted
            else:
                shape += "，去重后逐日全量绘图，未抽样"
        elif rows and plotted and rows > plotted:
            shape = "明细 %d 行，等距抽样为 %d 点绘图（首尾保留，跨度完整）" % (rows, plotted)
        elif rows:
            shape = "明细 %d 行，逐日全量绘图，未抽样" % rows
        else:
            shape = "未读到逐日明细"
        declared = run["period"] or {}
        start, end = effective_span(run)
        if period_conflict(run):
            interval = ("区间口径冲突：摘要申明 " + escape(declared.get("start")) + " ～ "
                        + escape(declared.get("end")) + "；明细实测 "
                        + escape(run.get("observedStart")) + " ～ " + escape(run.get("observedEnd")))
        else:
            origin = "（实测自明细）" if run.get("observedStart") and run.get("observedEnd") else "（摘要申明）"
            interval = "区间 " + escape(start or "?") + " ～ " + escape(end or "?") + origin
        raw_detail = str(run.get("detailCsv") or "")
        artifact = re.split(r"[\\/]", raw_detail)[-1] if raw_detail else "未记录 CSV 文件名"
        return (escape(run["label"]) + " ・ <code>" + escape(run["backtestId"] or "?") + "</code>"
                + " ・ " + interval + " ・ " + shape + " ・ 文件 <code>" + escape(artifact) + "</code>")

    sources = "<br/>".join(source_line(run) for run in runs)

    # notes 是脚本级口径，各版本相同，去重后原样列出，一个字不改也不筛
    # ——「哪条告知重要」不该由渲染层替读者决定。
    seen, notes = set(), []
    for run in runs:
        for note in run["notes"]:
            if note not in seen:
                seen.add(note)
                notes.append(note)
    notes_html = ("<ul>" + "".join("<li>" + escape(n) + "</li>" for n in notes) + "</ul>") if notes else ""

    # 摘要自带的告警，加上本页渲染时发现的。后者要标明出处，否则读者会去摘要里
    # 找一条根本不在那儿的告警。
    #
    # **告警分两级，不要再并回一条。**
    #   阻断级：摘要 data_quality.warnings（上游对数据本身的告警）与重复日期
    #     （曲线按日期查值，同日多行会静默吞行 —— 曲线本身就不成立了）。
    # 提示级来自摘要 advisories；不根据首日收益推断记账异常。
    blocking_alerts = [(run["label"], w) for run in runs for w in run["warnings"]]
    advisory_alerts = [(run["label"], a) for run in runs for a in run["advisories"]]
    for run in runs:
        if run["duplicateDates"]:
            blocking_alerts.append((run["label"],
                                    "逐日明细有 %d 个重复日期，同一天多行时曲线只取最后一行；"
                                    "行数与绘图点数因此对不上（本页渲染时发现，不在摘要 "
                                    "data_quality 里）。" % run["duplicateDates"]))

    def alert_items(alerts):
        return "".join("<li><b>" + escape(label) + "</b>　" + escape(text) + "</li>"
                       for label, text in alerts)

    warnings_html = ""
    if blocking_alerts or advisory_alerts:
        box = "nb-warn" if blocking_alerts else "nb-risk"
        warnings_html = '<div class="note-block ' + box + '"><h4>数据质量告警</h4>'
        if blocking_alerts:
            warnings_html += "<ul>" + alert_items(blocking_alerts) + "</ul>"
        if advisory_alerts:
            warnings_html += ('<p class="alert-advisory">以下为提示项，不阻断研究结论；'
                              '原始数值保持不变。</p>'
                              '<ul class="alert-advisory-list">'
                              + alert_items(advisory_alerts) + "</ul>")
        warnings_html += "</div>"

    blockers = []
    for index, run in enumerate(runs):
        scope = "主版本" if index == 0 else "对照版本「%s」" % run["label"]
        if run["auditState"] == "failed":
            blockers.append(scope + "交易记录前置审查未通过")
        elif run["auditState"] == "unknown":
            blockers.append(scope + "缺少交易记录前置审查结果")
    if universe_conflict:
        blockers.append("股票池口径冲突")
    if benchmark_state == "mismatch":
        blockers.append("基准与股票池不匹配")
    elif benchmark_state == "market_reference":
        blockers.append("缺少同标的买入持有对照")
    elif not benchmark_valid:
        blockers.append("基准适配性待确认")
    if methodology_gaps:
        blockers.append("复现信息不完整")
    if any(period_conflict(run) for run in runs):
        blockers.append("摘要申明与明细实测区间冲突")
    if blocking_alerts:
        blockers.append("数据质量告警未关闭")
    # 去重就这一次。结论正文数 len(blockers)，门禁块列同一份列表 —— 两处再各自
    # 去一次重，就会写出「有 2 个研究阻断项」压着一条列表项。
    blockers = dedupe(blockers)
    ratings_suspended = bool(blockers)
    if ratings_suspended:
        rate_note = ("<b>研究阻断项未关闭，本表评级已暂停。</b>"
                     "取值仍照摘要原样列出，可以描述本次历史收益与回撤；评级暂停不等于回测无效，不能据此认定策略稳定有效。")
    research_gate = build_research_gate(blockers, runs[0])
    fact_html = ""
    if facts:
        states = {"completed": "完成", "passed": "通过", "unknown": "未确认", "blocked": "受限", "failed": "未通过"}
        fact_html = ('<p class="runmeta">执行：' + escape(states.get(facts["execution"], "未确认"))
                     + ' · 交易记录：' + escape(states.get(facts.get("trading"), "未确认"))
                     + ' · 研究：' + ("受限" if blockers else "自动检查通过") + '</p>')
    period_warning = build_period_warning(runs)

    narrative_suppressed = bool(ratings_suspended and decision_prose_supplied)
    if narrative_suppressed:
        narrative = ('<div class="note-block nb-miss"><h4>研究解读已暂停</h4><p>'
                     '研究阻断项未关闭，收益来源、版本优选、容量判断与风险归因均不展示。'
                     '补齐或核对相关证据后再生成解读，无需为补充说明自动重跑。</p></div>')
    else:
        narrative = (build_free_sections(nar.get("sections"))
                     + build_list_section(findings, "nb-find", "值得注意的发现")
                     + build_list_section(risks, "nb-risk", "风险与局限"))
    if signal:
        signal_date = head_end or "日期未知"
        narrative += ('<div class="signal"><div class="txt"><b>截至 ' + escape(signal_date)
                      + ' 的历史截面信号</b>　' + escape(signal)
                      + '<div class="signal-note">仅供复核，不构成交易指令</div></div></div>')
    has_comparison = len(runs) > 1
    growth_section_no = 3 if has_comparison else 2
    if narrative:
        narrative = ('<section><h2><span class="no">%02d</span>这次回测说明什么</h2>'
                     % (growth_section_no + 1)
                     + narrative + "</section>")

    payload = {
        "tradeChart": runs[0].get("tradeChart", {}),
        "dates": dates, "years": years,
        "ddWindow": dd_window, "ddLabel": dd_label, "ddMode": dd_mode,
        "runs": [{"label": r["label"], "annual": r["annual"], "series": r["series"]} for r in runs],
    }

    comparison_section = ""
    if has_comparison:
        comparison_section = substitute(COMPARISON_SECTION, {
            "__ROWS__": build_rows(runs),
            "__GATENOTE__": gate_note,
        })

    html = substitute(TEMPLATE, {
        "__RUNFACTS__": fact_html,
        "__TITLE__": escape(args.title),
        "__LEAD__": escape(lead_text),
        "__DECISION__": build_decision(runs[0], blockers,
                                        benchmark_valid=benchmark_valid,
                                        cost_reliability=cost_reliability_line(cost_state)),
        "__DATAPREPARATION__": data_preparation_html(facts),
        "__RESEARCHGATE__": research_gate,
        "__PERIODWARNING__": period_warning,
        "__AUDIT__": build_audit_banner(runs),
        "__RATINGS__": build_ratings(runs[0], suspended=ratings_suspended,
                                     benchmark_valid=benchmark_valid),
        "__RATENOTE__": rate_note,
        "__SUPP__": build_supplementary(runs[0], benchmark_valid=benchmark_valid),
        "__COST__": build_cost(runs[0]),
        "__SLIPPAGE__": build_slippage(runs[0]),
        "__RULES__": build_rules(rules),
        "__UNIVERSECHECK__": universe_html,
        "__METHODOLOGY__": methodology_html,
        "__COSTASSUMPTIONS__": cost_html,
        "__BENCHDECL__": bench_declared,
        "__BENCHCHECK__": bench_verdict,
        "__CAVEATS__": build_caveats(),
        "__COMPARISON__": comparison_section,
        "__NGROWTH__": "%02d" % growth_section_no,
        "__NTRADES__": "%02d" % (growth_section_no + 1),
        "__MONTHLY__": monthly_block,
        "__CURVESRC__": curve_src,
        "__DDNOTE__": dd_note,
        "__SUBTITLE__": escape(subtitle),
        "__PRIMARY__": escape(runs[0]["label"]),
        "__CARDS__": build_cards(runs[0], benchmark_valid=benchmark_valid),
        "__ANNUAL__": build_annual_rows(runs, benchmark_valid=benchmark_valid),
        "__NARRATIVE__": narrative,
        "__WARNINGS__": warnings_html,
        "__NOTES__": notes_html,
        "__SOURCES__": sources,
        "__STAMP__": escape(stamp),
        "__PALETTE__": js_json(SERIES_COLORS),
        "__LINETYPES__": js_json(SERIES_LINE_TYPES),
        "__DATA__": js_json(payload),
        "__WORDMARK__": logos["wordmark"],
        "__GLYPH__": logos["glyph"],
        "__ECHARTS__": echarts_js,
    })
    return html, {
        "run_facts_checked": facts is not None,
        "replaced_claims": replaced_claims,
        "axis_points": len(dates),
        "benchmark_valid": benchmark_valid,
        "research_blocked": ratings_suspended,
        "research_blockers": blockers,
        "narrative_suppressed": narrative_suppressed,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="把 backtest_summary.py 的摘要 JSON 渲染成离线 HTML 回测研报。")
    parser.add_argument("--summary", action="append", required=True,
                        help="摘要 JSON 路径，可重复；第一个是主版本。")
    parser.add_argument("--label", action="append", default=[],
                        help="与 --summary 一一对应的显示名；不给就用简短策略序号；回测 ID 保留在审计详情。")
    parser.add_argument("--out", required=True, help="输出 HTML 路径。")
    parser.add_argument("--run-facts", default=None, help="收尾程序生成的本次运行事实 JSON。")
    parser.add_argument("--price-series", default=None, help="主版本绑定回测 ID 的不复权日线行情 JSON。")
    parser.add_argument("--title", default="智量通回测研报", help="报告标题。")
    parser.add_argument("--lead", default=None, help="标题下方一句话策略描述。")
    parser.add_argument("--finding", action="append", default=[],
                        help="值得注意的发现，格式「标题|正文」，可重复。不给则不出该节。")
    parser.add_argument("--risk", action="append", default=[],
                        help="风险与局限，格式「标题|正文」，可重复。")
    parser.add_argument("--signal", default=None, help="当前信号一句话。")
    parser.add_argument("--rule", action="append", default=[],
                        help="策略规则，格式「标题|正文」，可重复。选股池、过滤条件、"
                             "调仓频率至少要有；不给则报告显式印出「未申明」。")
    parser.add_argument("--pool", default=None, help="股票池，如「创业板」。用于基准匹配核对。")
    parser.add_argument("--benchmark", default=None, help="对标基准，如「创业板指」。")
    for key, label, hint in COST_FIELDS:
        parser.add_argument("--" + key.replace("_", "-"), default=None,
                            dest="cost_" + key, help="成本假设：%s（%s）" % (label, hint))
    parser.add_argument("--narrative", default=None,
                        help="叙述 JSON 路径：{lead, sections:[{title,body,tone}], findings, risks, signal}。"
                             "sections 是留给模型按本次回测自由写的小节，数量与标题不限。")
    parser.add_argument("--echarts", default=None, help="ECharts 路径；默认用技能自带的。")
    args = parser.parse_args(argv)
    args.narrative_data = load_narrative(args.narrative)

    if len(args.label) > len(args.summary):
        die("--label 比 --summary 多，两者要一一对应。")

    runs = []
    for index, path in enumerate(args.summary):
        label = args.label[index] if index < len(args.label) else None
        run = collect(path, label or "版本 %d" % (index + 1), args.price_series if index == 0 else None)
        if not label:
            run["label"] = "本次策略" if len(args.summary) == 1 else "策略 %d" % (index + 1)
        runs.append(run)

    assets = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, "assets")
    echarts_path = os.path.abspath(args.echarts or os.path.join(assets, "echarts.common.min.js"))
    echarts_js = read_asset(echarts_path, "ECharts").decode("utf-8")
    logos = {
        "wordmark": WORDMARK_PNG_BASE64,
        "glyph": GLYPH_PNG_BASE64,
    }

    html, info = render(runs, args, echarts_js, logos)
    out = os.path.abspath(args.out)
    directory = os.path.dirname(out)
    if directory and not os.path.isdir(directory):
        os.makedirs(directory)
    with io.open(out, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(html)

    sys.stdout.write(json.dumps({
        "ok": True, "out": out, "size_bytes": os.path.getsize(out),
        # 共用一条日期轴，所以点数是全篇一个数；逐版本真正落在轴上的点数另报，
        # 区间不一致时两者不同，那正是需要看见的信息。
        "runs": [{"label": r["label"], "backtest_id": r["backtestId"],
                  "detail_rows": r["detailRows"], "plotted_points": r["plottedPoints"]}
                 for r in runs],
        "run_facts_checked": info["run_facts_checked"],
        "replaced_claims": info["replaced_claims"],
        "chart_points": info["axis_points"],
        "audit_blocked": [r["label"] for r in runs if r["auditState"] == "failed"],
        "audit_unknown": [r["label"] for r in runs if r["auditState"] == "unknown"],
        "research_blocked": info["research_blocked"],
        "research_blockers": info["research_blockers"],
        "narrative_suppressed": info["narrative_suppressed"],
        "duplicate_dates": {r["label"]: r["duplicateDates"] for r in runs
                            if r["duplicateDates"]},
        "sections": {
            "free": (0 if info["narrative_suppressed"] else
                     len((args.narrative_data.get("sections") or []))),
            "findings": (0 if info["narrative_suppressed"] else
                         len(args.finding) + len(args.narrative_data.get("findings") or [])),
            "risks": (0 if info["narrative_suppressed"] else
                      len(args.risk) + len(args.narrative_data.get("risks") or [])),
            "signal": bool(args.signal or args.narrative_data.get("signal")),
        },
        # 主版本被门禁拦下时，HTML 里的评级已暂停；stdout 这份要跟着暂停，
        # 否则转述的人会从这里抄到一个报告上并不存在的「优秀」。
        "ratings": {} if info["research_blocked"] else {
            name: rate(name, value) for name, value in (
            ("年化收益率", runs[0]["metrics"].get("年化收益率")),
            ("夏普比率", runs[0]["metrics"].get("夏普比率")),
            ("Calmar 比率", runs[0]["calmar"]),
            ("最大回撤", runs[0]["metrics"].get("最大回撤")),
            ("信息比率（IR）", (runs[0]["metrics"].get("信息比率")
                             if info["benchmark_valid"] else None)),
            ("年化换手率", runs[0]["annualTurnover"]),
            ("手续费占收益比", runs[0]["feeRatio"]),
        )},
        "offline": True,
    }, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

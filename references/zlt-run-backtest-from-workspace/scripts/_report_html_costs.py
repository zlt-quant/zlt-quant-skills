"""Cost declaration parsing, tradesetting reconciliation, and cost tables for report_html."""
from __future__ import annotations

import re

from _report_html_data import (
    COST_FIELDS,
    NEW_STAMP_DUTY_RE,
    OLD_STAMP_DUTY_RE,
    as_number,
    escape,
    parse_float,
)


CN_SMALL_NUMERALS = {"零": 0.0, "一": 1.0, "二": 2.0, "两": 2.0, "三": 3.0, "四": 4.0,
                     "五": 5.0, "六": 6.0, "七": 7.0, "八": 8.0, "九": 9.0, "十": 10.0}

# 申明文本里的费率写法。四种口径都换算成同一个「占成交金额的比例」：
# 万分之 N = N/1e4、千分之 N = N/1e3、P% = P/100、N bp = N/1e4。
# 「十万分之一」不是「万分之一」，所以 万/千 前面跟着十或百时整块跳过。
RATE_TOKEN_RE = re.compile(
    r"(?<![十百])(万|千)(?:分之)?\s*([0-9]+(?:\.[0-9]+)?|[零一二两三四五六七八九十])"
    r"|([0-9]+(?:\.[0-9]+)?)\s*%"
    r"|([0-9]+(?:\.[0-9]+)?)\s*(?:bp|bps|个?基点)"
    r"|(?<![0-9.])(0\.[0-9]+)(?![0-9]*\s*(?:%|元|股|bp|bps|个?基点))")
YUAN_TOKEN_RE = re.compile(r"([0-9]+(?:\.[0-9]+)?)\s*元")

# 括号里装的是注解，主张在括号外。中英文括号都算。
PAREN_SPAN_RE = re.compile(r"（[^（）]*）|\([^()]*\)")

# 零费率的中文写法没有数字。`config_cost_view()` 自己生成的就是「无印花税」「双边免佣金」
# 「无最低佣金」，读不回来的话，把配置那一列的原话抄进申明反而判成「无法自动比对」。
# **必须紧跟一个具体费目**：只认「免/无 + 佣金|印花税|滑点…」，不认句子里随便一个「无」。
#
# 费目后面再跟「优惠|减免…」就是**否定之否定**，必须排除：「无手续费优惠」说的是没有折扣、
# 照常收费，跟「无手续费」正好相反。三种写法实测都会误读成 0：无手续费优惠、无佣金减免政策、
# 该账户无印花税减免。（`无成本假设` 不在此列 —— 费目表里本来就没有「成本」。）
ZERO_FEE_RE = re.compile(
    r"(?:免|无|零|不收|没有)\s*(?:收取)?\s*(?:最低|单边|双边)?\s*"
    r"(?:印花税|过户费|手续费|佣金|滑点|税)"
    r"(?!\s*(?:优惠|减免|折扣|返还|返佣|政策))")

COMMISSION_BUY_RE = re.compile(r"买入|买方|开仓|买(?!卖)")
COMMISSION_SELL_RE = re.compile(r"卖出|卖方|平仓|卖(?!买)")
COMMISSION_BOTH_RE = re.compile(r"双边|买卖(?:两边|双方)?")
COMMISSION_SINGLE_RE = re.compile(r"单边")

RATE_TOLERANCE = 1e-9
YUAN_TOLERANCE = 1e-6


def trim_number(value):
    """把 3.0 写成 3、0.100000 写成 0.1。费率写成「万分之 3.0」读起来像精度声明。"""
    try:
        text = "%.6f" % float(value)
    except (TypeError, ValueError):
        return None
    text = text.rstrip("0").rstrip(".")
    return text or "0"


def strip_parentheticals(text):
    """去掉成对括号里的内容。嵌套时反复剥，括号不成对时原样返回。"""
    out = str(text or "")
    for _ in range(4):
        stripped = PAREN_SPAN_RE.sub("", out)
        if stripped == out:
            break
        out = stripped
    return out


def _rate_tokens(text):
    """费率 token 的位置和值；佣金解析需要位置来保留买卖方向。"""
    out = []
    for match in RATE_TOKEN_RE.finditer(text):
        scale, amount, percent, basis, plain = match.groups()
        if scale:
            number = CN_SMALL_NUMERALS.get(amount)
            if number is None:
                number = parse_float(amount)
            value = None if number is None else number / (10000.0 if scale == "万" else 1000.0)
        elif percent is not None:
            value = (parse_float(percent) or 0.0) / 100.0
        elif basis is not None:
            value = (parse_float(basis) or 0.0) / 10000.0
        else:
            value = parse_float(plain)
        if value is not None:
            out.append((match.start(), match.end(), value))
    return out


def _rates_in(text):
    """一段文本里的全部费率 token，换算成占成交金额的比例。"""
    out = []
    for _start, _end, value in _rate_tokens(text):
        if not any(abs(value - seen) <= RATE_TOLERANCE for seen in out):
            out.append(value)
    return out


def _commission_in(text):
    """佣金费率按买卖方向解析；无方向的一条费率仍保持单项。"""
    tokens = _rate_tokens(text)
    if len(tokens) == 1:
        value = tokens[0][2]
        buy = bool(COMMISSION_BUY_RE.search(text))
        sell = bool(COMMISSION_SELL_RE.search(text))
        if COMMISSION_BOTH_RE.search(text) or (buy and sell):
            return {"buy": value, "sell": value}
        if buy:
            return {"buy": value}
        if sell:
            return {"sell": value}
        key = "single" if COMMISSION_SINGLE_RE.search(text) else "unspecified"
        return {key: value}

    if tokens:
        sides = {}
        previous_end = 0
        for index, (start, end, value) in enumerate(tokens, 1):
            context = text[previous_end:start]
            buy = bool(COMMISSION_BUY_RE.search(context))
            sell = bool(COMMISSION_SELL_RE.search(context))
            if buy and not sell and "buy" not in sides:
                key = "buy"
            elif sell and not buy and "sell" not in sides:
                key = "sell"
            else:
                key = "unspecified_%d" % index
            sides[key] = value
            previous_end = end
        return sides

    if not ZERO_FEE_RE.search(text):
        return {}
    buy = bool(COMMISSION_BUY_RE.search(text))
    sell = bool(COMMISSION_SELL_RE.search(text))
    if COMMISSION_BOTH_RE.search(text) or (not buy and not sell) or (buy and sell):
        return {"buy": 0.0, "sell": 0.0}
    if buy:
        return {"buy": 0.0}
    if sell:
        return {"sell": 0.0}
    return {"single": 0.0}


def _yuan_in(text):
    out = []
    for match in YUAN_TOKEN_RE.finditer(text):
        value = parse_float(match.group(1))
        if value is None:
            continue
        if not any(abs(value - seen) <= YUAN_TOLERANCE for seen in out):
            out.append(value)
    return out


def declared_rates(text):
    """申明文本里的费率（占成交金额的比例）。解析不出就是空集。

    **这四步的顺序就是这个函数的全部内容，不要重排。**

    1. 只看括号外的主张。括号里是注解 —— `双边万分之 0.1（基金费率，股票为万分之三）`
       申明的是 0.1，那个 3 是对照说明；把两个数一起拿去比对，会把一条完全正确的申明
       判成「不一致」。而报告自己那句「印花税率跨期，必须分段」正是在鼓励作者写第二个税率。
    2. 括号外解析出数就返回。**这一步同时是第 3 步那条启发式的安全阀**：任何写出了具体
       费率的文本都在这里返回，所以「不收超过千分之一的费用」不会被读成 0。
    3. 括号外没有数、但写着「免/无 + 某个费目」时返回 0。零费率的中文写法本来就没有数字，
       而 `close_tax_per_mille: 0.0` 是基金 / ETF 配置的常态 —— 没有这一步，把配置那一列
       生成的「无印花税」原样抄进申明反而判成「无法自动比对」，这个功能就自我否定了。
    4. 都没有，才去看整段（含括号）。有人把主张本身写进括号里，如 `佣金（双边万三）`。

    **第 3 步必须早于第 4 步**：否则 `ETF 免印花税（股票卖出千分之一）` 会捡起括号里的
    千分之一，跟一个零费率配置又变回「不一致」。
    """
    raw = str(text or "")
    primary = strip_parentheticals(raw)
    rates = _rates_in(primary)
    if rates:
        return rates
    if ZERO_FEE_RE.search(primary):
        return [0.0]
    return _rates_in(raw)


# close_tax 是占成交额比例；快照 close_tax_per_mille 是千分数。
TAX_PARAMETER_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?P<name>close_tax_per_mille|close_tax)\s*[:=]\s*"
    r"(?P<value>[0-9]+(?:\.[0-9]+)?)(?![A-Za-z0-9_.%])")
TAX_BACKGROUND_RE = re.compile(r"(?:A股|市场).*?(?:实际|现行)|(?:背景|对照)(?:税率)?|(?:实际|现行)税率|实际为")


TAX_ASSIGNMENT_RE = re.compile(
    r"(?<![A-Za-z0-9_])['\"]?[A-Za-z_][A-Za-z0-9_.]*['\"]?\s*[:=]\s*"
    r"[+-]?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?")


def _stamp_declaration_rates(text):
    """Parse a declaration span; unrelated key assignments cannot become bare rates."""
    rates = []
    for assignment in TAX_ASSIGNMENT_RE.finditer(text):
        match = TAX_PARAMETER_RE.match(text, assignment.start())
        if match and match.end() == assignment.end():
            value = float(match.group("value"))
            if match.group("name") == "close_tax_per_mille":
                value /= 1000.0
            rates.append(value)
    prose = TAX_ASSIGNMENT_RE.sub("", text)
    return rates + declared_rates(prose)


def _stamp_without_background(text):
    relevant = []
    for clause in re.split(r"[；;。，,]", text):
        if re.search(r"示例|注释|举例", clause):
            continue
        if TAX_BACKGROUND_RE.search(clause):
            # Do not erase a declared value in a mixed declaration/background clause.
            if re.search(r"本次|声明|申明|模板|回测", clause) and _rates_in(clause):
                return None
            continue
        relevant.append(clause)
    return "，".join(relevant)


def declared_stamp_duty(text):
    """正文主张优先；括号示例不是声明，明确标注的声明冲突留作无法核验。"""
    raw = str(text or "")
    primary = strip_parentheticals(raw)
    if re.search(r"未(?:声明|申明|确定|提供)", primary):
        return []
    annotation_only = bool(re.search(r"示例|注释|举例", primary))
    primary = _stamp_without_background(primary)
    if primary is None:
        return []
    rates = _stamp_declaration_rates(primary)
    has_primary = bool(rates)
    if annotation_only and not has_primary:
        return []
    for match in PAREN_SPAN_RE.finditer(raw):
        annotation = match.group()[1:-1]
        if re.search(r"示例|注释|举例", annotation):
            continue
        # Preserve prose/zero-fee precedence. A separately labelled declaration
        # remains evidence and can reveal a conflict with that primary claim.
        if has_primary and not re.search(r"声明|申明", annotation):
            continue
        annotation = _stamp_without_background(annotation)
        if annotation is None:
            return []
        rates.extend(_stamp_declaration_rates(annotation))
    unique = []
    for value in rates:
        if not any(abs(value - seen) <= RATE_TOLERANCE for seen in unique):
            unique.append(value)
    return unique if len(unique) == 1 else []


def declared_commission(text):
    """佣金申明按方向和边数解析；括号处理与 declared_rates 相同。"""
    raw = str(text or "")
    primary = strip_parentheticals(raw)
    parsed = _commission_in(primary)
    return parsed or _commission_in(raw)


def declared_yuan(text):
    """申明文本里的金额（元）。四步顺序与 declared_rates 相同，理由见那里。

    「无最低佣金」要能解析成 0 —— 那正是 `config_cost_view()` 在
    `min_commission_yuan: 0` 时写出来的字。
    """
    raw = str(text or "")
    primary = strip_parentheticals(raw)
    amounts = _yuan_in(primary)
    if amounts:
        return amounts
    if ZERO_FEE_RE.search(primary):
        return [0.0]
    return _yuan_in(raw)


def config_cost_view(config):
    """effective_config → 每个成本项的「配置快照」文字与可比数值。

    单位由上游契约固定，换算只写在这里：`_bps` 是万分之 N，`_per_mille` 是
    千分之 N，`slippage_pct` 是百分数。任一字段都可能为 null，缺字段的项返回
    None，页面写「配置未捕获」，不拿别的项去补。
    """
    if not config:
        return {}
    view = {}

    opens = as_number(config.get("open_commission_bps"))
    closes = as_number(config.get("close_commission_bps"))
    sides = [value for value in (opens, closes) if value is not None]
    if sides:
        if opens is not None and closes is not None and abs(opens - closes) <= RATE_TOLERANCE:
            text = "双边免佣金" if opens == 0 else "双边万分之 " + trim_number(opens)
        else:
            parts = []
            if opens is not None:
                parts.append("买入万分之 " + trim_number(opens))
            if closes is not None:
                parts.append("卖出万分之 " + trim_number(closes))
            text = " ・ ".join(parts)
        values = {}
        if opens is not None:
            values["buy"] = opens / 10000.0
        if closes is not None:
            values["sell"] = closes / 10000.0
        view["commission"] = (text, values, "commission")

    minimum = as_number(config.get("min_commission_yuan"))
    if minimum is not None:
        text = "无最低佣金" if minimum == 0 else "每笔 " + trim_number(minimum) + " 元"
        view["min_commission"] = (text, [minimum], "yuan")

    tax = as_number(config.get("close_tax_per_mille"))
    if tax is not None:
        text = "无印花税" if tax == 0 else "卖出千分之 " + trim_number(tax)
        view["stamp_duty"] = (text, [tax / 1000.0], "stamp_duty")

    slippage = as_number(config.get("slippage_pct"))
    if slippage is not None:
        view["slippage"] = (trim_number(slippage) + "%", [slippage / 100.0], "rate")

    # 过户费不在 tradesetting.json 的费率模板里，配置侧永远核不了这一项。
    # 写「配置未涵盖」，不要留空 —— 留空会被读成「一致」。
    view["transfer_fee"] = (None, None, "absent")
    return view


def reconcile_cost(declared, entry):
    """一行成本假设的对账结论。

    五种结局各有各的意思，不许合并：申明缺失、配置缺这一项、配置压根没捕获、
    申明文本解析不出数、以及真的比对过了（一致 / 不一致）。
    """
    if not declared:
        return "undeclared", None
    if entry is None:
        return "nodata", None
    text, values, kind = entry
    if kind == "absent" or values is None:
        return "absent", text
    if kind == "commission":
        parsed = declared_commission(declared)
        if not parsed:
            return "unknown", text
        # A bare/single-side declaration has one value but no direction. It
        # can only reconcile against a one-sided captured config; accepting it
        # against two sides recreates the old cardinality bug. For two
        # explicitly directed sides, compare the labels as well as values so
        # asymmetric rates cannot be reversed and still pass.
        unspecified = [key for key in parsed if key in ("single", "unspecified")
                       or key.startswith("unspecified_")]
        if unspecified:
            if len(parsed) != 1 or len(values) != 1:
                return "mismatch", text
            declared_value = next(iter(parsed.values()))
            config_value = next(iter(values.values()))
            return ("match" if abs(declared_value - config_value) <= RATE_TOLERANCE
                    else "mismatch"), text
        if parsed.keys() != values.keys():
            return "mismatch", text
        covered = all(abs(parsed[side] - value) <= RATE_TOLERANCE
                      for side, value in values.items())
        return ("match" if covered else "mismatch"), text
    if kind == "stamp_duty":
        parsed = declared_stamp_duty(declared)
    else:
        parsed = declared_yuan(declared) if kind == "yuan" else declared_rates(declared)
    if not parsed:
        return "unknown", text
    tolerance = YUAN_TOLERANCE if kind == "yuan" else RATE_TOLERANCE
    covered = all(any(abs(a - b) <= tolerance for b in parsed) for a in values)
    reverse = all(any(abs(a - b) <= tolerance for a in values) for b in parsed)
    return ("match" if covered and reverse else "mismatch"), text


RECONCILE_BADGE = {
    "match": '<span class="rc-ok">一致</span>',
    "mismatch": '<span class="rc-bad">不一致</span>',
    "unknown": '<span class="rc-na">无法自动比对</span>',
    "absent": '<span class="rc-na">配置未涵盖</span>',
    "nodata": '<span class="rc-na">配置未捕获</span>',
    "undeclared": "—",
}


def build_costs(costs, start=None, end=None, effective_config=None):
    """成本假设固定五行：调用方申明与配置快照并排，对不上必须看得见。

    只数「填了几项」是错的激励：实测那份报告五项全填、其中两项与实际费率相反，
    首屏却写着成本假设完整。写错比留空更坏，计数分不出这两者。
    """
    view = config_cost_view(effective_config)
    rows = []
    missing = 0
    mismatched = []
    unverified = 0
    for key, label, hint in COST_FIELDS:
        value = (costs or {}).get(key)
        if value:
            cell = escape(value)
        else:
            missing += 1
            cell = '<span class="miss">未申明</span>　<span class="hint">' + escape(hint) + "</span>"
        state, config_text = reconcile_cost(value, view.get(key))
        if state == "mismatch":
            mismatched.append(label)
        elif state in ("unknown", "nodata"):
            # 申明了却比不了：文本解析不出数，或配置本身就没抓到这一项。
            # 「配置未涵盖」（过户费）不计 —— 那是结构性缺口，永远存在，
            # 计进去就等于永远说不出「一致」。
            unverified += 1
        rows.append('<tr><td class="tname">' + escape(label) + '</td><td class="cost-v">'
                    + cell + '</td><td class="cost-v">'
                    + (escape(config_text) if config_text else '<span class="hint">—</span>')
                    + '</td><td class="cost-rc">' + RECONCILE_BADGE[state] + "</td></tr>")
    head = "<tr><th>成本项</th><th>调用方申明</th><th>配置快照</th><th>对账</th></tr>"
    note = build_config_provenance(effective_config)
    if mismatched:
        note += ('<div class="note-block nb-warn" style="margin-top:10px">'
                 "<h4>成本假设与配置快照不一致（%s）</h4>"
                 "<p>申明与捕获的配置值不同，配置快照不证明引擎实际采用的费用和滑点。"
                 "请结合策略初始化设置与运行证据核对，不据此要求重跑回测。</p></div>"
                 % escape("、".join(mismatched)))
    if missing:
        note += ('<div class="note-block nb-miss" style="margin-top:10px">'
                 "<h4>成本假设不完整（%d / %d 项未申明）</h4>"
                 "<p>A 股的双边佣金、最低佣金、卖出印花税与滑点会显著改变高换手策略的净收益。"
                 "未申明的部分，本报告无法替你假设，收益数字请按「成本未完全计入」阅读。</p></div>"
                 % (missing, len(COST_FIELDS)))
    stamp = str((costs or {}).get("stamp_duty") or "")
    dated_schedule = "2023-08-28" in stamp and NEW_STAMP_DUTY_RE.search(stamp)
    if OLD_STAMP_DUTY_RE.search(stamp) and not dated_schedule:
        crosses = bool(start and end and start < "2023-08-28" <= end)
        heading = "印花税率跨期，必须分段" if crosses else "印花税制度提示"
        note += ('<div class="note-block nb-warn" style="margin-top:10px"><h4>' + heading + '</h4>'
                 '<p>证券交易印花税自 <b>2023-08-28</b> 起由卖出单边千一下调为<b>万五</b>。'
                 + ("当前回测跨越调整日，固定按千一会系统性高估后半段成本；请按成交日分段计费。"
                    if crosses else
                    "固定写成卖出单边千一只适用于调整日前；跨越该日期的回测必须按成交日分段计费。")
                 + "</p></div>")
    table = '<div class="table-scroll" role="region" aria-label="成本假设" tabindex="0"><table class="ct">'
    state = {
        "missing": missing,
        "mismatched": mismatched,
        "unverified": unverified,
        "captured": bool(effective_config),
        "config_matches_run": (effective_config or {}).get("matches_run"),
    }
    return table + head + "".join(rows) + "</table></div>" + note, state


def build_config_provenance(config):
    """配置快照这一列的出处。没有配置也要说出来，不能空着让人当作已核对。"""
    if not config:
        return ('<div class="src" style="margin-top:8px">'
                "本次摘要没有 <code>effective_config</code>，费用配置未捕获，"
                "上表只能列出调用方申明的假设，不构成核对结论。</div>")
    parts = []
    source = config.get("source")
    if source:
        parts.append("配置快照取自 <code>" + escape(source) + "</code>")
    else:
        parts.append("配置快照来源未记录")
    asset_class = config.get("asset_class")
    if asset_class:
        parts.append("资产类别 " + escape(asset_class))
    config_id = config.get("config_backtest_id")
    if config_id:
        parts.append("配置回测 <code>" + escape(config_id) + "</code>")
    line = ("，".join(parts) + "。策略初始化可能覆盖费用和滑点；"
            "本表仅核对申明与配置快照，引擎实际生效值尚未核验。")
    # matches_run 为 false 时既不能当真，也不能藏起来：那份配置可能是后来某次回测
    # 留下的，用它对账会把「不一致」错判成本次回测的问题，或者反过来。
    if config.get("matches_run") is False:
        line += ("<b>该配置与本次回测 ID 不一致，可能属于之后的另一次回测；"
                 "对账结论按此打折。</b>")
    elif config.get("matches_run") is None:
        line += "配置与本次回测是否同一份未记录。"
    reason = config.get("reason")
    if reason:
        line += "捕获说明：" + escape(reason) + "。"
    return '<div class="src" style="margin-top:8px">' + line + "</div>"


def cost_reliability_line(state):
    """首屏可信度边界里那半句成本状态。**说对账结论，不说填了几项。**

    按打字数量计分，会让一份写错的成本假设排在留空之前 —— 实测那次五项全填、
    佣金与印花税都与实际费率相反，首屏却显示成本假设完整。
    """
    if not state:
        return None
    if state["mismatched"]:
        text = "成本假设与配置快照不一致（%s）" % "、".join(state["mismatched"])
        if state["config_matches_run"] is False:
            text += "，且该配置可能来自另一次回测"
        return text
    if not state["captured"]:
        return "成本假设未与配置快照核对，引擎实际生效值尚未核验"
    if state["config_matches_run"] is False:
        return "成本假设只与另一次回测的配置比对过，本次配置未捕获"
    if state["missing"]:
        return "成本假设有 %d 项未申明，未能全部对账；引擎实际生效值尚未核验" % state["missing"]
    if state["unverified"]:
        return "成本假设有 %d 项无法与配置快照比对；引擎实际生效值尚未核验" % state["unverified"]
    # 过户费在配置里没有对应字段，永远核不了，所以这句只敢说「可比项」。
    return "成本假设与配置快照在可比项上一致；引擎实际生效值尚未核验"

"""Formatting helpers and Markdown summary renderer for backtest_summary."""
from __future__ import annotations

from typing import Any

from _backtest_summary_io import METRIC_KIND


def fmt_pct(v: float | None) -> str:
    if v is None:
        return "—"
    return f"{v:.2f}%"


def fmt_ratio(v: float | None) -> str:
    if v is None:
        return "—"
    return f"{v:.4f}"


def fmt_int(v: int | None) -> str:
    if v is None:
        return "—"
    return f"{v}"


def fmt_money(v: float | None) -> str:
    if v is None:
        return "—"
    return f"{v:,.2f}"


def build_markdown_report(
    period: dict[str, Any],
    metrics: dict[str, Any],
    orders: dict[str, Any],
    final_positions: dict[str, Any],
    end_asset_block: dict[str, Any],
    detail_extras: dict[str, Any],
    inputs: dict[str, str],
) -> str:
    lines: list[str] = []
    lines.append("### 回测结果摘要")
    lines.append("")
    lines.append(f"- 收益明细：`{inputs['csv_detail']}`")
    lines.append(f"- 委托明细：`{inputs['csv_entrust']}`")
    lines.append(f"- 持仓明细：`{inputs['csv_position']}`")
    lines.append(
        f"- 回测区间：{period.get('start') or '—'} 至 {period.get('end') or '—'}（{period.get('trading_days', 0)} 条日线）"
    )
    lines.append("")
    lines.append("**核心指标**")
    lines.append("")
    lines.append("| 指标 | 数值 |")
    lines.append("|---|---|")
    for label, value in metrics.items():
        kind = METRIC_KIND.get(label, "ratio")
        if kind == "pct":
            cell = fmt_pct(value)
        elif kind == "int":
            cell = fmt_int(value)
        else:
            cell = fmt_ratio(value)
        lines.append(f"| {label} | {cell} |")
    lines.append("")
    lines.append("**委托与成本**")
    lines.append("")
    lines.append("| 指标 | 数值 |")
    lines.append("|---|---|")
    lines.append(f"| 总委托数 | {fmt_int(orders.get('总委托数'))} |")
    lines.append(f"| 已成交委托数 | {fmt_int(orders.get('已成交委托数'))} |")
    lines.append(f"| 买入委托数 | {fmt_int(orders.get('买入委托数'))} |")
    lines.append(f"| 卖出委托数 | {fmt_int(orders.get('卖出委托数'))} |")
    lines.append(f"| 手续费合计 | {fmt_money(orders.get('手续费合计'))} |")
    lines.append(f"| 成交金额合计 | {fmt_money(orders.get('成交金额合计'))} |")
    lines.append(f"| 卖出已实现盈亏合计 | {fmt_money(orders.get('卖出已实现盈亏合计'))} |")
    lines.append("")
    lines.append("**期末状态**")
    lines.append("")
    lines.append("| 指标 | 数值 |")
    lines.append("|---|---|")
    lines.append(f"| 期末持仓数 | {fmt_int(final_positions.get('期末持仓数'))} |")
    lines.append(f"| 期末仓位 | {fmt_pct(final_positions.get('期末仓位'))} |")
    lines.append(f"| 最高仓位 | {fmt_pct(detail_extras.get('max_position_rate'))} |")
    lines.append(f"| 期末换手率 | {fmt_pct(detail_extras.get('turnover_rate'))} |")
    lines.append(f"| 期末资产 | {fmt_money(end_asset_block.get('期末资产'))} |")
    lines.append(f"| 可用资金 | {fmt_money(detail_extras.get('available_cash'))} |")
    return "\n".join(lines)

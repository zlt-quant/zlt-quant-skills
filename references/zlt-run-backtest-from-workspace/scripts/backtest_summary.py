#!/usr/bin/env python3
"""
Deterministic summary of a ZLT backtest run directory or CSV export trio.

Reads the three CSV files produced by ZLTClient's exporters
(`backtest_results`, result DB exports, or existing CSV files)
and emits a canonical JSON to stdout. Designed to remove LLM-side
hallucination of metric labels and values — the JSON keys ARE the
canonical Chinese labels and columns are matched by name, not position,
so the historic 基准收益 ↔ 累计超额 swap bug is structurally impossible.

The CSVs are UTF-8 (the backtest exports carry a BOM), not GBK — measured
2026-08-10. Stdlib-only (csv / json / argparse).

Usage:
    python backtest_summary.py \
        --backtest-dir <zlt_backtest_...> \
        --backtest-id <RN-...> \
        --compact

Or with exported CSVs:
    python backtest_summary.py \
        --csv-detail <BT-..._detail_*.csv> \
        --csv-entrust <BT-..._entrust_*.csv> \
        --csv-position <BT-..._position_*.csv>

Optional:
    --initial-capital <float>     Override initial capital (rarely needed; the CSV
                                  carries 总资产 directly).
    --tradesetting <path>         Read initial_capital from .vscode/tradesetting.json
                                  (cross-check, not required for 期末资产).
    --output-json <path>          Persist the canonical summary JSON for later
                                  multi-strategy comparison. Basename must be
                                  <backtest_id>_summary.json.
    --output-md <path>            Persist report_markdown for later review.
                                  Basename must be <backtest_id>_report.md.

Exit codes:
    0  summary emitted (ok=true)
    1  evidence-insufficient (CSV missing required columns, empty data, etc.)
    2  invocation error (bad args, file not found)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any


def _configure_stdio_utf8() -> None:
    """Keep Chinese JSON output readable on Windows-hosted terminals."""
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

from _backtest_summary_analytics import (  # noqa: E402
    MAX_EXPECTED_TRADING_GAP_DAYS,
    MAX_REPORTED_DATE_GAPS,
    _month_key,
    _row_dicts,
    build_data_quality,
    build_derived_metrics,
    build_drawdown_detail,
    build_effective_config,
    build_end_asset,
    build_market_condition_breakdown,
    build_monthly_returns,
    build_position_analytics,
    build_raw_fields,
    build_return_distribution,
    build_trade_analytics,
    detect_trading_date_gaps,
)
from _backtest_summary_execution import (  # noqa: E402
    _failure_bucket,
    build_execution_summary,
    build_slippage_sensitivity,
    build_trading_anomaly_audit,
    summarize_strategy_log,
)
from _backtest_summary_io import (  # noqa: E402
    DETAIL_COL_ALIASES,
    ENCODINGS,
    EXPECTED_FOLLOWUP_PATTERNS,
    FUND_CODE_PREFIXES,
    METRIC_KIND,
    METRIC_ORDER,
    NORMAL_REJECTION_PATTERNS,
    SCHEMA_VERSION,
    STOCK_CODE_PREFIXES,
    STRUCTURAL_FAILURE_PATTERNS,
    UNKNOWN_FAILURE_MARKERS,
    _annual_returns,
    _annualized_turnover_rate,
    _column_avg,
    _column_max,
    artifact_info,
    classify_asset_class,
    collect_traded_securities,
    epoch_ms_to_iso,
    extract_backtest_id_from_detail_path,
    extract_backtest_ids_from_detail,
    fetch_detail_extras,
    fetch_detail_metrics,
    fetch_final_positions,
    fetch_orders,
    load_json_object,
    parse_float,
    parse_int,
    read_csv_rows,
    read_initial_capital_from_tradesetting,
    read_text_lines,
    resolve_columns,
    security_code_digits,
    validate_output_basename,
)
from _backtest_summary_markdown import (  # noqa: E402
    build_markdown_report,
    fmt_int,
    fmt_money,
    fmt_pct,
    fmt_ratio,
)

__all__ = [
    "DETAIL_COL_ALIASES",
    "ENCODINGS",
    "EXPECTED_FOLLOWUP_PATTERNS",
    "FUND_CODE_PREFIXES",
    "MAX_EXPECTED_TRADING_GAP_DAYS",
    "MAX_REPORTED_DATE_GAPS",
    "METRIC_KIND",
    "METRIC_ORDER",
    "NORMAL_REJECTION_PATTERNS",
    "SCHEMA_VERSION",
    "STOCK_CODE_PREFIXES",
    "STRUCTURAL_FAILURE_PATTERNS",
    "UNKNOWN_FAILURE_MARKERS",
    "_annual_returns",
    "_annualized_turnover_rate",
    "_column_avg",
    "_column_max",
    "_configure_stdio_utf8",
    "_failure_bucket",
    "_month_key",
    "_row_dicts",
    "artifact_info",
    "build_data_quality",
    "build_derived_metrics",
    "build_drawdown_detail",
    "build_effective_config",
    "build_end_asset",
    "build_execution_summary",
    "build_markdown_report",
    "build_market_condition_breakdown",
    "build_monthly_returns",
    "build_position_analytics",
    "build_raw_fields",
    "build_return_distribution",
    "build_slippage_sensitivity",
    "build_trade_analytics",
    "build_trading_anomaly_audit",
    "classify_asset_class",
    "collect_traded_securities",
    "detect_trading_date_gaps",
    "emit_failure",
    "epoch_ms_to_iso",
    "extract_backtest_id_from_detail_path",
    "extract_backtest_ids_from_detail",
    "fetch_detail_extras",
    "fetch_detail_metrics",
    "fetch_final_positions",
    "fetch_orders",
    "fmt_int",
    "fmt_money",
    "fmt_pct",
    "fmt_ratio",
    "load_json_object",
    "main",
    "parse_float",
    "parse_int",
    "read_csv_rows",
    "read_initial_capital_from_tradesetting",
    "read_text_lines",
    "resolve_columns",
    "security_code_digits",
    "summarize_strategy_log",
    "validate_output_basename",
]


def emit_failure(reason: str, code: int = 1, **extra: Any) -> int:
    payload = {"ok": False, "schema_version": SCHEMA_VERSION, "reason": reason, **extra}
    json.dump(payload, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return code


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Canonical summary of a ZLT backtest CSV trio."
    )
    parser.add_argument(
        "--backtest-dir",
        default=None,
        help="回测运行目录；自动读取 log 下的收益、委托、持仓和策略日志，以及 results/results.db。",
    )
    parser.add_argument("--backtest-id", default=None, help="回测 ID；直接读取运行目录时必须提供。")
    parser.add_argument("--csv-detail", default=None, help="收益明细 CSV（_detail_*.csv）")
    parser.add_argument("--csv-entrust", default=None, help="委托明细 CSV（_entrust_*.csv）")
    parser.add_argument("--csv-position", default=None, help="每日持仓 CSV（_position_*.csv）")
    parser.add_argument("--strategy-log", default=None, help="可选；strategy_user.log。")
    parser.add_argument("--results-db", default=None, help="可选；results.db。")
    parser.add_argument(
        "--compact",
        action="store_true",
        help="只输出报告所需的指标、成交/持有期/失败分类和证据路径。",
    )
    parser.add_argument(
        "--max-examples",
        type=int,
        default=5,
        help="每类证券、持仓或日志示例的最大数量。",
    )
    parser.add_argument(
        "--initial-capital",
        type=float,
        default=None,
        help="可选；用于在缺「总资产」列时推导期末资产。",
    )
    parser.add_argument(
        "--tradesetting",
        default=None,
        help="可选；从 .vscode/tradesetting.json 读取 initial_capital。",
    )
    parser.add_argument(
        "--output-json",
        default=None,
        help="可选；把完整摘要 JSON 保存到指定路径；文件名必须为 <backtest_id>_summary.json。",
    )
    parser.add_argument(
        "--output-md",
        default=None,
        help="可选；把 report_markdown 保存到指定路径；文件名必须为 <backtest_id>_report.md。",
    )
    args = parser.parse_args()

    if args.max_examples < 1:
        parser.error("--max-examples 必须大于 0")
    if args.backtest_dir:
        if any((args.csv_detail, args.csv_entrust, args.csv_position)):
            parser.error("--backtest-dir 不能与 --csv-detail/--csv-entrust/--csv-position 同时使用")
        backtest_dir = os.path.abspath(args.backtest_dir)
        log_dir = os.path.join(backtest_dir, "log")
        detail_path = os.path.join(log_dir, "zlt_backtest_profit_detail.csv")
        entrust_path = os.path.join(log_dir, "zlt_entrust.csv")
        position_path = os.path.join(log_dir, "zlt_daily_position_profit.csv")
        strategy_log_path = os.path.join(log_dir, "strategy_user.log")
        results_db_path = os.path.join(backtest_dir, "results", "results.db")
    else:
        if not all((args.csv_detail, args.csv_entrust, args.csv_position)):
            parser.error(
                "请提供 --backtest-dir，或同时提供 --csv-detail、--csv-entrust 和 --csv-position"
            )
        backtest_dir = None
        detail_path = os.path.abspath(args.csv_detail)
        entrust_path = os.path.abspath(args.csv_entrust)
        position_path = os.path.abspath(args.csv_position)
        strategy_log_path = os.path.abspath(args.strategy_log) if args.strategy_log else None
        results_db_path = os.path.abspath(args.results_db) if args.results_db else None
    backtest_id = args.backtest_id or extract_backtest_id_from_detail_path(detail_path)

    if not backtest_id:
        return emit_failure(
            "无法识别 backtest_id；直接读取回测运行目录时请传 --backtest-id，"
            "CSV 模式期望收益文件名为 <backtest_id>_detail_<timestamp>.csv。",
            code=2,
            csv_detail=detail_path,
        )

    try:
        if args.output_json:
            validate_output_basename(args.output_json, f"{backtest_id}_summary.json", "summary JSON")
        if args.output_md:
            validate_output_basename(args.output_md, f"{backtest_id}_report.md", "report Markdown")
    except ValueError as exc:
        return emit_failure(str(exc), code=2, backtest_id=backtest_id)

    for label, path in (
        ("收益明细", detail_path),
        ("委托明细", entrust_path),
        ("持仓明细", position_path),
    ):
        if not os.path.isfile(path):
            sys.stderr.write(f"error: {label} CSV not found: {path}\n")
            return 2

    tradesetting_path = os.path.abspath(args.tradesetting) if args.tradesetting else None
    initial_capital: float | None = args.initial_capital
    if initial_capital is None and tradesetting_path:
        initial_capital = read_initial_capital_from_tradesetting(tradesetting_path)

    try:
        d_headers, d_rows, d_enc = read_csv_rows(detail_path)
        e_headers, e_rows, _ = read_csv_rows(entrust_path)
        p_headers, p_rows, _ = read_csv_rows(position_path)
    except ValueError as exc:
        return emit_failure(str(exc))

    if not d_rows:
        return emit_failure(
            "收益明细 CSV 为空（没有数据行）",
            csv_detail=detail_path,
        )

    artifact_backtest_ids = extract_backtest_ids_from_detail(d_headers, d_rows)
    if len(artifact_backtest_ids) > 1:
        return emit_failure(
            "收益明细包含多个回测 ID，不能证明这些行属于同一次运行。",
            code=2,
            backtest_id=backtest_id,
            artifact_backtest_ids=artifact_backtest_ids,
            csv_detail=detail_path,
        )
    if artifact_backtest_ids and artifact_backtest_ids[0] != backtest_id:
        return emit_failure(
            "请求的 backtest_id 与收益明细中的回测 ID 不一致。",
            code=2,
            backtest_id=backtest_id,
            artifact_backtest_id=artifact_backtest_ids[0],
            csv_detail=detail_path,
        )

    d_cols = resolve_columns(d_headers, DETAIL_COL_ALIASES)
    missing_required = [
        label
        for label in ("累计收益率", "年化收益率", "基准收益率", "累计超额收益率")
        if label not in d_cols
    ]
    if missing_required:
        return emit_failure(
            "收益明细 CSV 缺少必备列：" + ", ".join(missing_required),
            csv_detail=detail_path,
            detected_encoding=d_enc,
            headers=d_headers,
        )

    metrics = fetch_detail_metrics(d_rows, d_cols)
    detail_extras = fetch_detail_extras(d_rows, d_cols)
    # 第三级回落：明细 CSV 自己的「初始资金」列。derived_metrics 的 inputs 早就写着
    # "detail.初始资金 或 tradesetting.initial_capital"，却只实现了后者 —— 从运行目录
    # 直接读的回测没有 tradesetting.json，于是 initial_capital 为 null，连带
    # 净利润金额 / 手续费占收益比 / 盈亏平衡滑点 / 滑点敏感性 全灭，而值就在 CSV 里。
    # 必须放在 detail_extras 之后：它是从那里来的。
    if initial_capital is None:
        initial_capital = detail_extras.get("initial_capital")
    orders = fetch_orders(e_headers, e_rows)
    final_positions = fetch_final_positions(p_headers, p_rows, detail_extras.get("end_date"))
    end_asset_block = build_end_asset(detail_extras, metrics, initial_capital)
    raw_fields = build_raw_fields(metrics, orders, final_positions, detail_extras, end_asset_block)
    derived_metrics = build_derived_metrics(metrics, orders, final_positions, detail_extras, end_asset_block)
    monthly_block = build_monthly_returns(d_headers, d_rows)
    return_dist_block = build_return_distribution(d_headers, d_rows)
    drawdown_block = build_drawdown_detail(d_headers, d_rows)
    position_block = build_position_analytics(p_headers, p_rows)
    trade_block = build_trade_analytics(e_headers, e_rows)
    execution_summary = build_execution_summary(
        e_headers,
        e_rows,
        p_headers,
        p_rows,
        d_headers,
        d_rows,
        strategy_log_path,
        args.max_examples,
    )
    slippage_block = build_slippage_sensitivity(orders, end_asset_block)
    market_condition_block = build_market_condition_breakdown(monthly_block)
    trading_anomaly_audit = build_trading_anomaly_audit(
        e_headers,
        e_rows,
        orders,
        detail_extras,
        position_block,
        trade_block,
        derived_metrics,
    )
    derived_metrics["monthly_returns"] = {
        "label": "月度收益与月度超额",
        "value": monthly_block,
        "method": "逐月接链：每月取该月日期最大的一行，按「本月末累计 / 上月末累计 - 1」计算策略月收益与基准月收益，首期以 0 为基；月度超额是两者的算术差。与 annual_returns 同口径，年内逐月连乘等于该年年度收益",
        "inputs": ["detail.日期", "detail.策略收益", "detail.基准收益"],
    }
    derived_metrics["return_distribution"] = {
        "label": "收益分布特征",
        "value": return_dist_block,
        "method": "按日资产序列计算最大连续亏损天数、偏度、峰度",
        "inputs": ["detail.日期", "detail.总资产"],
    }
    derived_metrics["drawdown_detail"] = {
        "label": "最大回撤区间与恢复日",
        "value": drawdown_block,
        "method": "基于 detail.总资产 曲线逐日扫描峰值、谷值与恢复日",
        "inputs": ["detail.日期", "detail.总资产"],
    }
    derived_metrics["position_analytics"] = {
        "label": "持仓集中度与Top持仓",
        "value": position_block,
        "method": "基于 position 末日持仓计算 Top 持仓、Top1/5/10 集中度和 HHI",
        "inputs": ["position.日期", "position.证券代码", "position.数量", "position.市值/价值", "position.仓位占比"],
    }
    derived_metrics["trade_analytics"] = {
        "label": "Top盈利/亏损交易与交易聚合",
        "value": trade_block,
        "method": "基于 entrust.平仓盈亏、手续费、成交金额聚合排序；不做复杂买卖配对",
        "inputs": ["entrust.证券代码", "entrust.证券名称", "entrust.平仓盈亏", "entrust.手续费", "entrust.成交金额"],
    }
    derived_metrics["market_condition_breakdown"] = {
        "label": "市场环境适应性",
        "value": market_condition_block,
        "method": "按月度基准收益正负划分上行/下行月份，并计算月均收益与捕获率",
        "inputs": ["detail.日期", "detail.策略收益", "detail.基准收益", "monthly_returns"],
    }
    derived_metrics["slippage_sensitivity"] = {
        "label": "滑点敏感性",
        "value": slippage_block,
        "method": "以成交金额合计为基数，模拟额外 1/3/5/10/20bps 滑点对净利润的拖累",
        "inputs": ["entrust.成交金额", "end_asset.期末资产", "end_asset.initial_capital"],
    }
    derived_metrics["trading_anomaly_audit"] = {
        "label": "交易行为异常前置审查",
        "value": trading_anomaly_audit,
        "method": "基于委托、成交、持仓、换手和成本指标识别阻断级交易行为异常；若存在 critical/high 异常，应先排查策略逻辑，再解读收益表现",
        "inputs": ["entrust.买卖方向", "entrust.成交数量", "entrust.委托状态", "position.仓位", "detail.换手率", "derived_metrics.cost_to_profit_ratio"],
    }
    data_quality = build_data_quality(d_headers, e_headers, p_headers, d_rows, e_rows, p_rows, {
        "detected_encoding": d_enc,
    })
    effective_config = build_effective_config(
        tradesetting_path,
        backtest_id,
        collect_traded_securities(e_headers, e_rows, p_headers, p_rows),
    )

    period = {
        "start": detail_extras.get("start_date"),
        "end": detail_extras.get("end_date"),
        "trading_days": len(d_rows),
    }

    inputs = {
        "csv_detail": detail_path,
        "csv_entrust": entrust_path,
        "csv_position": position_path,
        "strategy_log": strategy_log_path,
        "results_db": results_db_path,
        "detected_encoding": d_enc,
    }

    artifacts = {
        "backtest_dir": {"path": backtest_dir, "exists": bool(backtest_dir and os.path.isdir(backtest_dir))},
        "csv_detail": artifact_info(detail_path),
        "csv_entrust": artifact_info(entrust_path),
        "csv_position": artifact_info(position_path),
        "strategy_log": artifact_info(strategy_log_path),
        "results_db": artifact_info(results_db_path),
    }

    report_md = build_markdown_report(
        period, metrics, orders, final_positions, end_asset_block, detail_extras, inputs
    )

    payload = {
        "ok": True,
        "schema_version": SCHEMA_VERSION,
        "backtest_id": backtest_id,
        "inputs": inputs,
        "effective_config": effective_config,
        "backtest_period": period,
        "metrics": metrics,
        "orders": orders,
        "execution_summary": execution_summary,
        "artifacts": artifacts,
        "final_positions": final_positions,
        "end_asset": end_asset_block,
        "raw_fields": raw_fields,
        "derived_metrics": derived_metrics,
        "trading_anomaly_audit": trading_anomaly_audit,
        "data_quality": data_quality,
        "detail_extras": {
            "max_position_rate": detail_extras.get("max_position_rate"),
            "available_cash": detail_extras.get("available_cash"),
            "position_rate": detail_extras.get("position_rate"),
            "turnover_rate": detail_extras.get("turnover_rate"),
            "avg_turnover_rate": detail_extras.get("avg_turnover_rate"),
            "annual_turnover_rate": detail_extras.get("annual_turnover_rate"),
            "annual_returns": detail_extras.get("annual_returns"),
            "monthly_returns": monthly_block.get("monthly_returns"),
            "monthly_excess_returns": monthly_block.get("monthly_excess_returns"),
            "return_distribution": return_dist_block,
            "drawdown_detail": drawdown_block,
            "market_condition_breakdown": market_condition_block,
            "avg_position_count": position_block.get("avg_position_count"),
            "position_snapshot_date": position_block.get("final_date"),
            "position_concentration": position_block.get("position_concentration"),
            "top_positions": position_block.get("top_positions"),
            "top_profit_trades": trade_block.get("top_profit_trades"),
            "top_loss_trades": trade_block.get("top_loss_trades"),
            "breakeven_slippage_bps": slippage_block.get("breakeven_slippage_bps"),
            "avg_holding_days": trade_block.get("avg_holding_days"),
            "trading_anomaly_audit": trading_anomaly_audit,
        },
        "report_markdown": report_md,
        "notes": [
            "metrics 中的百分比类指标在 CSV 中已经是百分比数值（10.46 == 10.46%），渲染时直接附上 % 即可，不要再乘 100。",
            "report_markdown 仅用于摘要审计；默认回测交付使用 finalization.json 的 delivery.text 与 HTML 入口，不在聊天重复完整表格。",
            "期末资产 优先取明细 CSV 末行的「总资产」列；该列缺失时才用 initial_capital 推导，仍取不到就保持 null。",
            "委托方向优先使用「买卖标记」列（0=买入，1=卖出）；若不存在，再使用「买卖(方向)/方向/direction/操作(多空)」（1=买入，2=卖出）；不使用可能恒为 1 的 order_side 作为权威方向。",
            "data_quality 用于明确区分原始字段、脚本加工字段和缺失字段，避免大模型替代脚本做数值加工。",
            "月度与年度收益都按「本期末累计 / 上期末累计 - 1」接链，首期以 0 为基；策略腿读「策略收益」列，基准腿读「基准收益」列，两腿同口径，月度超额是二者的算术差。因此年内逐月连乘等于该年年度收益、逐年连乘等于期末累计收益率，且不依赖明细首行的累计收益率是否为 0。",
            "Top 盈利/亏损交易基于 entrust.平仓盈亏 的卖出委托排序，不等同于完整买卖配对归因。",
            "滑点敏感性基于成交金额合计做静态压力测算，不等同于真实盘口容量或冲击成本评估。",
            "平均持有周期为基于 entrust 里买卖日期的近似匹配结果，仅用于描述持有长度，不等同于完整交易归因。",
            "trading_anomaly_audit 是回测分析前置门禁；存在 critical/high 级异常时，应停止收益表现解读并优先排查策略逻辑。",
        ],
    }
    full_payload = payload
    if args.compact:
        log_status = execution_summary["log_failures"]["status"]
        if not trading_anomaly_audit["passed"] or log_status == "blocked":
            gate_status = "blocked"
        elif log_status in {"warning", "unavailable"} or trading_anomaly_audit["status"] == "warning":
            gate_status = "review_required"
        else:
            gate_status = "passed"
        compact_warnings = list(
            dict.fromkeys(
                [
                    *execution_summary.get("warnings", []),
                    *data_quality.get("warnings", []),
                    *[f"{flag['code']}: {flag['message']}（{flag['evidence']}）"
                      for flag in trading_anomaly_audit["abnormal_flags"]],
                ]
            )
        )
        payload = {
            "ok": True,
            "schema_version": SCHEMA_VERSION,
            "backtest_id": backtest_id,
            # 成本假设不能再由调用方凭印象写：这一块是脚本读到的实际配置，
            # 连同 matches_run 的时效性判定一起交给下游，compact 视图也必须带。
            "effective_config": effective_config,
            "backtest_period": period,
            "metrics": metrics,
            "final_positions": final_positions,
            "execution_summary": execution_summary,
            "analysis_gate": {
                "status": gate_status,
                "trading_anomaly_status": trading_anomaly_audit["status"],
                "strategy_log_status": log_status,
            },
            "artifacts": artifacts,
            "warnings": compact_warnings,
            # 提示项单列一键，不并进 warnings。并进去等于把「值得看一眼」和
            # 「不能这么用」交给调用方去猜；单列出来，compact 的读者仍然看得见日期缺口，
            # 但不会据此停下。
            "advisories": list(dict.fromkeys(data_quality.get("advisories", []))),
        }
    output_json = os.path.abspath(args.output_json) if args.output_json else None
    output_md = os.path.abspath(args.output_md) if args.output_md else None
    for output_payload in (full_payload, payload):
        if output_json:
            output_payload.setdefault("outputs", {})["summary_json"] = output_json
        if output_md:
            output_payload.setdefault("outputs", {})["report_markdown"] = output_md
    if output_json:
        os.makedirs(os.path.dirname(output_json), exist_ok=True)
        with open(output_json, "w", encoding="utf-8") as f:
            json.dump(full_payload, f, ensure_ascii=False, indent=2)
            f.write("\n")

    if args.output_md:
        assert output_md is not None
        os.makedirs(os.path.dirname(output_md), exist_ok=True)
        with open(output_md, "w", encoding="utf-8") as f:
            f.write(report_md)
            f.write("\n")

    json.dump(
        payload,
        sys.stdout,
        ensure_ascii=False,
        indent=None if args.compact else 2,
        separators=(",", ":") if args.compact else None,
    )
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

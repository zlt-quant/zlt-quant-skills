#!/usr/bin/env python3
"""Finalize existing backtest evidence without starting or modifying a run.

Use the client's Python 3.10+ interpreter with --backtest-dir, --backtest-id,
and --output-dir (analysis root). Each call creates a new evidence directory.
--run-result accepts the original CLI JSON when the run has no configuration
snapshot; --terminal-result accepts an explicitly saved wait/state response.
Both response files may contain a formal zlt-agent-result-v1 journal, the original
MCP envelope or decoded ErrNo/Data JSON. Journals must record a terminal CLI state
and response_received; CLI completion alone is not backtest completion.
A compact CLI receipt is insufficient. The terminal response must bind
runId to --backtest-id. MCP backtestOutcome/isTerminal determine execution
outcome. Responses without these fields require a new MCP state query.
Query errors cannot establish successful completion.
The fallback launch response must bind runId, evidence.backtestId and
evidence.runDir, and supply evidence.effectiveRunParams. With a configuration
snapshot present, --run-result is unused. Saved inputs are redacted and their
source hashes recorded for provenance; unrelated query responses are not needed.
Without terminal evidence execution remains unknown, even when HTML exists.
Explicit unsuccessful execution produces diagnostic summary only, never a
performance HTML report from possibly partial artifacts.
--report-options takes a FILE PATH, not inline JSON. The file contains a flat
JSON string array of alternating options and values: ["--title", "Example"].
Usage: --report-options report-options.json. Nested arrays are not supported.
By default, the chart uses recorded execution prices without fetching market data.
An explicit --price-series report option may overlay an existing, ID-bound daily
price snapshot.
Bound strategy/configuration labels and captured cost assumptions fill missing report options; caller declarations are kept.
Configuration snapshots can be overridden by strategy initialization and do not verify engine-effective costs.

stdout is the finalization record, also saved atomically as finalization.json.
delivery.text is the concise user-facing handoff; detailed evidence stays in the record.
--brief-record FILE --backtest-id ID [--include-data] reads only a saved record
and prints its deterministic Chinese brief, without creating or updating files.
Exit 0 means evidence processing completed, not that execution, trading or
research passed. Exit 1 means a recorded failure (including engine failure);
exit 2 is an invalid CLI or an output directory that cannot be created.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone, timedelta
import hashlib
import json
import math
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys


SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
REPORT_OPTIONS = {
    "--label", "--title", "--lead", "--finding", "--risk", "--signal", "--rule",
    "--pool", "--benchmark", "--commission", "--min-commission", "--stamp-duty",
    "--transfer-fee", "--slippage", "--narrative", "--echarts", "--price-series",
}


def create_unique_output_dir(output_root: Path, prefix: str) -> Path:
    """Create a unique output directory inheriting parent ACLs (Windows AppContainer-safe)."""
    for _ in range(64):
        candidate = output_root / ("%s%s" % (prefix, secrets.token_hex(4)))
        try:
            candidate.mkdir(exist_ok=False)
            return candidate
        except FileExistsError:
            continue
    raise OSError("exhausted unique directory attempts under %s" % output_root)


def read_object(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError("expected a JSON object: %s" % path)
    return value


def response_data(value: dict) -> tuple[dict, dict]:
    """Read received business evidence, keeping CLI and backtest outcomes separate."""
    journal = value.get("format") == "zlt-agent-result-v1"
    if journal:
        execution = value.get("execution")
        if not isinstance(execution, dict) or execution.get("state") not in ("completed", "failed"):
            raise ValueError("agent journal must have a terminal CLI execution state")
        if execution.get("toolExecution") != "response_received":
            raise ValueError("agent journal does not establish response_received")
        value = value.get("result")
        if not isinstance(value, dict):
            raise ValueError("agent journal has no MCP result object")
    if "content" in value:
        content = value["content"]
        if not isinstance(content, list):
            raise ValueError("CLI response content must be an array")
        texts = [item.get("text") for item in content
                 if isinstance(item, dict) and item.get("type") == "text"]
        if len(texts) != 1:
            raise ValueError("CLI response must contain one JSON text block")
        text = texts[0]
        if journal and isinstance(text, dict):
            value = text.get("parsedJson")
        else:
            value = json.loads(text)
    if not isinstance(value, dict) or not isinstance(value.get("Data"), dict):
        raise ValueError("response has no Data object")
    return value, value["Data"]


def save_json(path: Path, value: dict) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def data_preparation(run_dir: Path, backtest_id: str) -> dict:
    """Extract task payload accounting, never network traffic or strategy inputs.

    DCM's completed counters include skipped cache entries. Only subtract a
    consistent cache-filter snapshot for the same task after successful terminal
    progress. Deduplicate by uuid, retaining the latest attempt/snapshot.
    """
    source = run_dir / "log" / "strategy.log"
    result = {"schema_version": 1, "backtest_id": backtest_id,
              "status": "unavailable", "source": str(source), "tasks": [],
              "scope": "DCM tasks observed in this run's strategy.log; not all run downloads",
              "byte_basis": "compressed file payload counters, including cached entries in totals",
              "network_wire_bytes": None, "disk_bytes": None,
              "strategy_dependency_bytes": None, "actual_indicator_window": None,
              "explanation_text": "引擎自动补数的新增载荷未知：本次日志尚无可量化的成功任务证据。本地覆盖通过（covered=true）、未调用显式下载或任务列表为空，都不能证明新增下载为 0；总网络流量未计量。"}
    try:
        raw = source.read_bytes()
        result["source_sha256"] = hashlib.sha256(raw).hexdigest()
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("gb18030")
    except (OSError, UnicodeError) as exc:
        result["reason"] = "engine log unavailable: %s" % type(exc).__name__
        return result

    tasks = {}
    for line_number, line in enumerate(text.splitlines(), 1):
        if "dcm:" not in line and "DCM" not in line:
            continue
        identity = re.search(r"\buuid=([A-Za-z0-9_-]+)(?=[,\s]|$)", line)
        if not identity:
            continue
        is_cache = "sync files cache filter:" in line
        # Summaries embed "progress=status=..."; they are metadata rather than
        # new progress snapshots and must not erase successful counters.
        is_progress = bool(re.search(r"(?<![A-Za-z_=])status=TASK_STATUS_", line))
        is_outcome = "TASK_DIAG outcome" in line
        is_submission = "下载任务已提交" in line
        if not (is_cache or is_progress or is_outcome or is_submission or "下载任务已完成" in line):
            continue
        task = tasks.setdefault(identity[1], {"uuid": identity[1], "cache": None,
                                "completion": None, "status": "unknown", "source_lines": {}})
        if is_submission:
            task.update(cache=None, completion=None, status="unknown",
                        source_lines={"submission": line_number})
            task.pop("engine_request", None)
        # Metadata is allowlisted: never copy free-form native messages or paths.
        for field in ("exchange_id", "data_type"):
            match = re.search(r"\b" + field + r"=([A-Za-z0-9_-]+)(?=[,\s]|$)", line)
            if match:
                task[field] = match[1]
        request = re.search(r"\bdownload_request(?:_half_open)?=\[(\d{14}),(\d{14})([)\]])", line)
        if request:
            task["engine_request"] = {"start": request[1], "end": request[2],
                                      "notation": "[start,end" + request[3],
                                      "source_line": line_number}
        fields = dict(re.findall(r"\b([a-z_]+)=([^,\s]+)", line))
        if is_cache:
            names = ("candidates", "pending", "skipped", "skipped_size")
            task["cache"] = ({name: int(fields[name]) for name in names}
                             if all(re.fullmatch(r"\d+", fields.get(name, "")) for name in names) else None)
            task["source_lines"]["cache_filter"] = line_number
            task.update(completion=None, status="unknown")
        elif is_progress:
            task["source_lines"]["progress"] = line_number
            task.update(completion=None, status="unknown")
            files = re.fullmatch(r"(\d+)/(\d+)", fields.get("downloaded_file", ""))
            size = re.fullmatch(r"(\d+)/(\d+)", fields.get("downloaded_size", ""))
            if fields.get("status") == "TASK_STATUS_DONE" and fields.get("errno") == "0" and fields.get("terminal") == "true":
                if files and size and files[1] == files[2] and size[1] == size[2]:
                    task.update(status="completed", completion={"files": int(files[2]), "bytes": int(size[2])})
            elif fields.get("terminal") == "true" or fields.get("errno", "0") != "0":
                task["status"] = "failed"
        elif is_outcome and fields.get("err_no", "0") != "0":
            task.update(completion=None, status="failed")
            task["source_lines"]["error"] = line_number

    for task in tasks.values():
        cache, total = task.pop("cache"), task.pop("completion")
        task.update(total_payload=total, cached_payload=None, new_payload=None)
        if cache is not None:
            task["cached_payload"] = {"files": cache["skipped"], "bytes": cache["skipped_size"]}
        if total is not None and cache is not None:
            if (cache["candidates"] == total["files"] and
                    cache["pending"] + cache["skipped"] == total["files"] and
                    cache["skipped_size"] <= total["bytes"] and
                    (cache["pending"] != 0 or cache["skipped_size"] == total["bytes"])):
                task["new_payload"] = {"files": cache["pending"], "bytes": total["bytes"] - cache["skipped_size"]}
            else:
                task["accounting_reason"] = "inconsistent cache and terminal counters"
        elif total is not None:
            task["accounting_reason"] = "cache-filter counters missing; new payload unknown"
        else:
            task["accounting_reason"] = "successful terminal payload counters unavailable"
        result["tasks"].append(task)
    if tasks:
        result["status"] = "observed" if all(task["new_payload"] is not None for task in result["tasks"]) else "partial"
        explanations = []
        for task in result["tasks"]:
            label = "/".join(task[key] for key in ("exchange_id", "data_type") if key in task) or "DCM任务"
            label += "（%s）" % task["uuid"]
            if task["new_payload"] is not None:
                total, cached, new = task["total_payload"], task["cached_payload"], task["new_payload"]
                explanations.append("%s：任务总载荷 %s 文件/%s B，其中缓存 %s 文件/%s B，本次新增 %s 文件/%s B。" %
                                    (label, total["files"], total["bytes"], cached["files"], cached["bytes"], new["files"], new["bytes"]))
            else:
                explanations.append("%s：新增载荷未知，缺少成功终态或一致的缓存/总量证据。" % label)
        result["explanation_text"] = "引擎自动补数（压缩文件载荷）：\n" + "\n".join(explanations)
        result["explanation_text"] += "\n以上仅为本次引擎日志中各任务的计量；不能相加冒充去重后的全程下载总量。网络流量、磁盘占用、策略实际读取量与指标实际输入日期未在此计量。"
    else:
        result["reason"] = "no recognized DCM task accounting; absence does not establish zero downloads"
    return result


def redact(value):
    """Saved CLI envelopes can contain credentials, including inside JSON text."""
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            normalized = re.sub(r"[^a-z0-9]", "", key.lower())
            if any(secret in normalized for secret in ("apikey", "token", "password", "secret", "authorization", "cookie")):
                result[key] = "[REDACTED]"
            elif key == "text" and isinstance(item, str):
                try:
                    result[key] = json.dumps(redact(json.loads(item)), ensure_ascii=False)
                except ValueError:
                    result[key] = item
            else:
                result[key] = redact(item)
        return result
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value


def summary_config(config: dict) -> dict:
    """Allowlisted summary fields and report labels; no runtime credentials."""
    result = {key: config[key] for key in ("backtest_id", "initial_capital", "slippage", "strategy_name", "freq") if key in config}
    base = config.get("base_tpl_obj")
    if isinstance(base, dict):
        result["base_tpl_obj"] = {key: base[key] for key in ("slippage", "benchmark", "matching_mode") if key in base}
    ratios = config.get("ratio_tpl_obj")
    if isinstance(ratios, dict):
        result["ratio_tpl_obj"] = {
            asset: {key: row[key] for key in ("open_commission", "close_commission", "min_commission", "close_tax") if key in row}
            for asset, row in ratios.items() if asset in ("stock", "fund", "bond", "future") and isinstance(row, dict)}
    return result


def snapshot(path: str | Path, name: str, output: Path, record: dict) -> Path:
    source = Path(path).resolve()
    raw = source.read_bytes()
    dest = output / (name + ".json")
    value = json.loads(raw.decode("utf-8-sig"))
    if name == "run_config":
        if not isinstance(value, dict):
            raise ValueError("run configuration is not a JSON object")
        value = summary_config(value)
    save_json(dest, redact(value))
    record["inputs"][name] = {"source": str(source), "copy": str(dest),
                              "source_sha256": hashlib.sha256(raw).hexdigest(),
                              "redacted": True}
    return dest


def fail(record: dict, phase: str, exc: Exception | str) -> None:
    record["errors"].append({"phase": phase, "reason": str(exc)})


def same_directory(value: str, run_dir: Path) -> bool:
    return Path(value).resolve() == run_dir


def select_config(args, run_dir: Path, output: Path, record: dict) -> Path | None:
    source = run_dir / ".vscode" / "tradesetting.json"
    try:
        if source.is_file():
            path = snapshot(source, "run_config", output, record)
            config = read_object(path)
            if config.get("backtest_id") != args.backtest_id:
                raise ValueError("run snapshot backtest_id missing or mismatch")
            kind = "run_snapshot"
        elif args.run_result:
            path = snapshot(args.run_result, "run_result", output, record)
            response, data = response_data(read_object(path))
            if response.get("ErrNo") not in (0, "0"):
                raise ValueError("run response ErrNo is not zero")
            evidence = data.get("evidence")
            if not isinstance(evidence, dict):
                raise ValueError("run response has no evidence object")
            if evidence.get("backtestId") != args.backtest_id or data.get("runId") != args.backtest_id:
                raise ValueError("run response backtestId/runId mismatch")
            if not isinstance(evidence.get("runDir"), str) or not same_directory(evidence["runDir"], run_dir):
                raise ValueError("run response evidence.runDir missing or mismatch")
            for key in ("runDir", "codePath"):
                if key in data and (not isinstance(data[key], str) or not same_directory(data[key], run_dir)):
                    raise ValueError("run response %s mismatch" % key)
            params = evidence.get("effectiveRunParams")
            if not isinstance(params, dict) or not params:
                raise ValueError("run response has no effectiveRunParams")
            if "backtest_id" in params and params["backtest_id"] != args.backtest_id:
                raise ValueError("effectiveRunParams backtest_id mismatch")
            config = summary_config(dict(params, backtest_id=args.backtest_id))
            path = output / "effective_run_config.json"
            save_json(path, config)
            kind = "run_result_effective_params"
        else:
            raise ValueError("run .vscode/tradesetting.json absent; supply original --run-result with bound effectiveRunParams")
        record["config"] = {"status": "resolved", "source_kind": kind, "path": str(path)}
        return path
    except (OSError, ValueError, TypeError) as exc:
        record["config"] = {"status": "failed", "reason": str(exc)}
        fail(record, "config", exc)
        return None


def response_outcome(response: dict, data: dict) -> tuple[str, str | None]:
    """Consume MCP business semantics without decoding native status or codes."""
    if "backtestOutcome" not in data:
        raise ValueError("MCP backtestOutcome missing; query the same run through an updated MCP and save its response")
    state = data["backtestOutcome"]
    terminal_states = ("completed", "cancelled", "terminated", "failed")
    if not isinstance(state, str) or state not in terminal_states + ("running", "unknown"):
        raise ValueError("invalid MCP backtestOutcome")
    if type(data.get("isTerminal")) is not bool or data["isTerminal"] != (state in terminal_states):
        raise ValueError("MCP isTerminal missing, invalid or inconsistent with backtestOutcome")
    if "reason" in data and not isinstance(data["reason"], str):
        raise ValueError("invalid MCP outcome reason")
    reason = data.get("reason")
    if response.get("ErrNo") not in (0, "0"):
        return ("unknown" if state == "completed" else state), reason or response.get("ErrMsg") or "terminal response ErrNo is not zero"
    return state, reason


def execution_status(args, run_dir: Path, output: Path, record: dict) -> None:
    record["execution"] = {"status": "unknown", "reason": "no explicit --terminal-result; artifacts are not execution proof"}
    if not args.terminal_result:
        return
    try:
        path = snapshot(args.terminal_result, "terminal_result", output, record)
        response, data = response_data(read_object(path))
        outcome_source = "mcp" if "backtestOutcome" in data else "missing"
        record["execution"]["outcome_source"] = outcome_source
        if data.get("runId") != args.backtest_id:
            raise ValueError("terminal response runId missing or mismatch")
        for key in ("runDir", "codePath"):
            if key in data and (not isinstance(data[key], str) or not same_directory(data[key], run_dir)):
                raise ValueError("terminal response %s mismatch" % key)
        record["execution"] = {"status": "unknown", "source": str(path), "raw": data, "outcome_source": outcome_source,
                               "ErrNo": response.get("ErrNo"), "ErrMsg": response.get("ErrMsg")}
        state, reason = response_outcome(response, data)
        record["execution"]["status"] = state
        if reason is not None:
            record["execution"]["reason"] = reason
        if response.get("ErrNo") not in (0, "0") and state not in ("failed", "cancelled", "terminated"):
            fail(record, "terminal", response.get("ErrMsg") or "terminal response ErrNo is not zero")
        if state in ("failed", "cancelled", "terminated"):
            fail(record, "execution", reason or data.get("error_msg") or response.get("ErrMsg") or "terminal engine failure")
        elif state in ("running", "unknown") and reason is None:
            record["execution"]["reason"] = "response does not establish a terminal outcome"
    except (OSError, ValueError, TypeError) as exc:
        record["execution"].update(status="unknown", reason=str(exc), evidence_invalid=True)
        fail(record, "terminal", exc)


def report_options(args, output: Path, record: dict) -> list[str] | None:
    if not args.report_options:
        return []
    try:
        if str(args.report_options).lstrip().startswith(("[", "{")):
            raise ValueError('--report-options expects a file path, not inline JSON. Write ["--title", "Example"] to report-options.json and pass --report-options report-options.json')
        path = snapshot(args.report_options, "report_options", output, record)
        values = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(values, list) or not all(isinstance(value, str) for value in values):
            raise ValueError('--report-options expects a file path whose contents are a flat JSON string array: ["--title", "Example"]. Keep the file path; flatten nested option/value arrays')
        index = 0
        while index < len(values):
            option = values[index].split("=", 1)[0]
            if option not in REPORT_OPTIONS:
                raise ValueError("unsupported report option (summary/out are managed by finalizer): %s" % option)
            if "=" not in values[index]:
                index += 1
                if index >= len(values) or values[index].startswith("--"):
                    raise ValueError("report option missing value: %s" % option)
            index += 1
        return values
    except (OSError, ValueError, TypeError) as exc:
        fail(record, "report_options", exc)
        return None


def run_phase(name: str, command: list[str], output: Path, record: dict) -> dict | None:
    stdout_path, stderr_path = output / (name + ".stdout.log"), output / (name + ".stderr.log")
    phase = {"command": command, "status": "failed", "exit_code": None,
             "stdout_path": str(stdout_path), "stderr_path": str(stderr_path)}
    record["phases"][name] = phase
    try:
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
        phase["exit_code"] = result.returncode
        stdout_path.write_text(result.stdout, encoding="utf-8")
        stderr_path.write_text(result.stderr, encoding="utf-8")
        if result.returncode != 0:
            raise ValueError("%s exited %s; see phase stdout/stderr" % (name, result.returncode))
        value = json.loads(result.stdout)
        if not isinstance(value, dict) or value.get("ok") is not True:
            raise ValueError("%s did not return ok=true JSON" % name)
        phase["status"] = "completed"
        return value
    except (OSError, ValueError) as exc:
        if not stderr_path.exists():
            stderr_path.write_text(str(exc), encoding="utf-8")
        if not stdout_path.exists():
            stdout_path.write_text("", encoding="utf-8")
        fail(record, name, exc)
        return None


def chart_price_options(options: list[str], record: dict) -> list[str]:
    """Record a caller-supplied market snapshot without fetching one."""
    supplied = option_values(options).get("--price-series")
    if not supplied:
        return options
    path = Path(supplied).resolve()
    try:
        from collect_chart_prices import validate_export
        value = read_object(path)
        validate_export(value, record["backtest_id"])
        record["chart_prices"] = {"status": "partial" if value["errors"] else "available", "source": str(path)}
        record["outputs"]["chart_prices_json"] = str(path)
        record.setdefault("chart_diagnostics", []).extend(value["errors"])
        return options
    except (OSError, ValueError, TypeError, KeyError, ImportError) as exc:
        record["chart_prices"] = {"status": "unavailable"}
        # Preserve the explicit input for the renderer to validate.
        record.setdefault("chart_diagnostics", []).append({"phase": "chart_prices", "reason": str(exc)})
        return options


def option_values(options: list[str]) -> dict:
    result = {}
    index = 0
    while index < len(options):
        key, separator, value = options[index].partition("=")
        if not separator:
            index += 1
            value = options[index]
        result[key] = value
        index += 1
    return result


def fill_context_options(options: list[str], config: Path | None, record: dict) -> list[str]:
    """Copy bound labels only; never infer strategy rules or an effective benchmark."""
    values = read_object(config) if config else {}
    supplied = option_values(options)
    narrative = {}
    if supplied.get("--narrative"):
        try:
            narrative = read_object(Path(supplied["--narrative"]))
        except (OSError, ValueError):
            pass  # Renderer retains the input failure.
    name = values.get("strategy_name")
    if not isinstance(name, str) or not name.strip() or name.startswith(("zlt_backtest_", "ST-", "RN-")):
        name = "本次策略"
    additions = {}
    if "--title" not in supplied:
        additions["--title"] = name + "回测报告"
    base = values.get("base_tpl_obj", {})
    benchmark = base.get("benchmark") if isinstance(base, dict) else None
    if isinstance(benchmark, str) and benchmark.strip() and "--benchmark" not in supplied and not narrative.get("benchmark"):
        additions["--benchmark"] = "配置基准 %s（实际生效待核对）" % benchmark
    record["report_auto_context"] = additions
    record["report_context"] = {"name": supplied.get("--title", name),
                                 "source": record.get("config", {}).get("source_kind"),
                                 "strategy_rules_inferred": False}
    return options + [part for pair in additions.items() for part in pair]


def save_run_facts(record: dict, compact: dict, full_path: Path, config: Path | None, output: Path) -> Path:
    from backtest_summary import read_csv_rows
    values = read_object(config) if config else {}
    timing = {"configured_matching_mode": values.get("base_tpl_obj", {}).get("matching_mode"),
              "frequency": values.get("freq"), "order_times": [], "fill_times": []}
    artifact = compact.get("artifacts", {}).get("csv_entrust", {})
    source = artifact.get("path")
    if source:
        try:
            headers, rows, _ = read_csv_rows(source)
            clocks = {"order_times": set(), "fill_times": set()}
            for values_row in rows:
                row = dict(zip(headers, values_row))
                if row.get("回测ID") not in (None, "", record["backtest_id"]):
                    raise ValueError("timing records contain another run ID")
                for key, column in (("order_times", "委托时间"), ("fill_times", "成交时间")):
                    try:
                        stamp = float(row.get(column, ""))
                        if math.isfinite(stamp) and stamp > 0:
                            clocks[key].add(datetime.fromtimestamp(stamp / 1000, timezone(timedelta(hours=8))).strftime("%H:%M:%S"))
                    except (ValueError, OverflowError, OSError):
                        continue
            for key in clocks:
                timing[key] = sorted(clocks[key])
        except (OSError, ValueError) as exc:
            timing["diagnostic"] = str(exc)
    facts = {"schema_version": 1, "backtest_id": record["backtest_id"],
             "summary_sha256": hashlib.sha256(full_path.read_bytes()).hexdigest(),
             "execution": record["execution"]["status"], "trading": record["trading"]["status"],
             "metrics": compact.get("metrics", {}), "period": compact.get("backtest_period", {}),
             "timing": timing}
    preparation = record.get("data_preparation")
    if isinstance(preparation, dict):
        facts["data_preparation"] = {key: preparation[key] for key in
                                     ("backtest_id", "status", "explanation_text") if key in preparation}
    path = output / "run-facts.json"
    save_json(path, facts)
    record["outputs"]["run_facts_json"] = str(path)
    return path


def delivery_text(record: dict, compact: dict | None) -> str:
    """Short factual handoff; rendering success never certifies engine success."""
    state = record["execution"]["status"]
    if state in ("failed", "cancelled", "terminated"):
        return {"failed": "回测失败。已保留诊断记录，请先核对失败原因。",
                "cancelled": "回测已取消。已保留诊断记录。",
                "terminated": "回测已终止。已保留诊断记录。"}[state]
    if not record["ok"] or compact is None:
        return "报告收尾未完成。请查看阶段错误记录，暂不引用绩效指标。"
    if state != "completed":
        return "已有结果已整理，执行终态尚未确认；请核对终态证据后再解读。"
    if record["trading"]["status"] == "review_required":
        return "回测已结束，报告已整理。交易记录存在观察项或待补证据，请核对报告中的具体提示后解读。"
    if record["trading"]["status"] != "passed":
        return "回测已结束，交易记录检查尚未通过。请先核对报告中的交易异常或缺失证据。"
    def percent(value):
        return ("%.2f%%" % value if isinstance(value, (int, float)) and not isinstance(value, bool)
                and math.isfinite(value) else "未提供")
    metrics = compact.get("metrics", {})
    period = compact.get("backtest_period", {})
    count = compact.get("execution_summary", {}).get("filled_orders")
    count_text = str(count) if isinstance(count, int) and not isinstance(count, bool) else "未提供"
    name = record.get("report_context", {}).get("name", "本次策略")
    text = ("%s：回测完成，%s 至 %s，累计收益 %s，最大回撤 %s，成交 %s 笔。"
            % (name, period.get("start") or "日期未提供", period.get("end") or "日期未提供",
               percent(metrics.get("累计收益率")), percent(metrics.get("最大回撤")), count_text))
    blockers = record["research"].get("blockers", [])
    limitations = "、".join(blockers) if blockers else "单次历史回测不能证明策略稳定有效"
    return text + "\n\n研究限制：" + limitations + "。"


def preparation_delivery_text(record: dict) -> str:
    """Return an additive disclosure even when a partial run has no evidence text."""
    preparation = record.get("data_preparation")
    if isinstance(preparation, dict) and isinstance(preparation.get("explanation_text"), str):
        return preparation["explanation_text"]
    return "数据准备范围未能确认；本次收尾没有可用的计量证据。"


def brief_data_text(data: dict | None) -> str:
    """Format embedded accounting only; never infer dates, totals or cache identity."""
    lines = ["数据准备（压缩文件载荷）："]
    tasks = data.get("tasks") if isinstance(data, dict) else None
    if not isinstance(tasks, list) or not tasks:
        lines.append("新增与缓存载荷未计量，数据准备完成情况尚未确认。")
    for index, task in enumerate(tasks if isinstance(tasks, list) else [], 1):
        task = task if isinstance(task, dict) else {}
        request = task.get("engine_request")
        date_text = "请求日期边界尚未确认"
        if isinstance(request, dict) and request.get("notation") == "[start,end)":
            try:
                stamps = [request[key] for key in ("start", "end")]
                if not all(isinstance(stamp, str) and re.fullmatch(r"\d{14}", stamp) for stamp in stamps):
                    raise ValueError("unsupported date")
                dates = [datetime.strptime(stamp, "%Y%m%d%H%M%S") for stamp in stamps]
                if dates[0] >= dates[1]:
                    raise ValueError("invalid range")
                date_text = "请求 [%s, %s)" % tuple(
                    date.strftime("%Y-%m-%d" if date.time() == datetime.min.time() else "%Y-%m-%d %H:%M:%S")
                    for date in dates)
                date_text += "（不含结束日）" if dates[1].time() == datetime.min.time() else "（不含结束时点）"
            except (KeyError, ValueError, TypeError):
                pass

        def payload(value):
            return (isinstance(value, dict) and all(
                isinstance(value.get(key), int) and not isinstance(value[key], bool) and value[key] >= 0
                for key in ("files", "bytes")) and (value["files"] != 0 or value["bytes"] == 0))

        total, cached, new = [task.get(key) for key in ("total_payload", "cached_payload", "new_payload")]
        measured = (task.get("status") == "completed" and all(payload(value) for value in (total, cached, new))
                    and all(cached[key] + new[key] == total[key] for key in ("files", "bytes"))
                    and not task.get("accounting_reason"))
        if measured:
            def amount(value):
                # Decimal MB, retaining exact bytes below one MB.
                if value < 1000000:
                    return "%s 字节" % value
                tenths = (value + 50000) // 100000
                return "约 %s.%s MB" % divmod(tenths, 10)
            counters = "缓存 %s 个文件、%s；新增 %s 个文件、%s" % (
                cached["files"], amount(cached["bytes"]), new["files"], amount(new["bytes"]))
        else:
            counters = "缓存与新增文件数、载荷未计量"
        state = "；任务失败" if task.get("status") == "failed" else (
            "；任务完成情况尚未确认" if task.get("status") != "completed" else "")
        lines.append("数据任务%s：%s；%s%s。" % (index, date_text, counters, state))
    lines.append("请求范围不是策略或指标实际输入日期；各任务载荷不相加。总网络流量、磁盘占用与实际读取量未计量。")
    return "\n".join(lines)


def brief_text(record: dict, backtest_id: str, include_data: bool = False) -> str:
    """Read a saved finalization, guarding status before reusing its delivery text."""
    if type(record.get("schema_version")) is not int or record["schema_version"] != 1 or record.get("backtest_id") != backtest_id:
        raise ValueError("finalization schema or backtest_id mismatch")
    if not isinstance(record.get("ok"), bool):
        raise ValueError("finalization ok must be boolean")
    for key in ("execution", "trading", "research"):
        if not isinstance(record.get(key), dict) or not isinstance(record[key].get("status"), str):
            raise ValueError("finalization has malformed %s status" % key)
    delivery = record.get("delivery")
    if not isinstance(delivery, dict) or not isinstance(delivery.get("text"), str) or not delivery["text"].strip():
        raise ValueError("finalization has no delivery text")
    data = record.get("data_preparation")
    if data is not None and (not isinstance(data, dict) or data.get("backtest_id") != backtest_id):
        raise ValueError("data_preparation backtest_id mismatch")
    errors = record.get("errors", [])
    if not isinstance(errors, list) or any(not isinstance(error, dict) or not isinstance(error.get("reason"), str) for error in errors):
        raise ValueError("finalization has malformed errors")
    safe = (record["ok"] and not errors and record["execution"]["status"] == "completed"
            and not record["execution"].get("evidence_invalid") and record["trading"]["status"] == "passed")
    if safe:
        text = delivery["text"].strip()
    else:
        # Never repeat stale success metrics when the record's status disagrees.
        text = delivery_text(record, {} if record["ok"] and not errors else None)
        if record["execution"].get("evidence_invalid"):
            text = "执行证据无效，回测完成情况尚未确认。"
        reason = record["execution"].get("reason")
        if isinstance(reason, str) and reason.strip() and reason not in [error["reason"] for error in errors]:
            text += "\n\n执行说明：" + reason.strip() + "。"
        if errors:
            text += "\n\n收尾问题：" + "；".join(error["reason"] for error in errors) + "。"
    # Research limitations remain material even if execution or report processing failed.
    if record["research"]["status"] == "blocked":
        blockers = record["research"].get("blockers")
        if not isinstance(blockers, list) or not all(isinstance(item, str) for item in blockers):
            raise ValueError("finalization has malformed research blockers")
        reasons = "、".join(blockers) or "研究检查未通过"
        if reasons not in text:
            text += "\n\n研究结论暂受限：" + reasons + "。"
    elif safe and record["research"]["status"] != "passed":
        text += "\n\n研究结论尚未确认。"
    return text + ("\n\n" + brief_data_text(data) if include_data else "")


def fill_cost_options(options: list[str], compact: dict, record: dict) -> list[str]:
    # Reuse the renderer's exact units and directional commission formatting.
    from report_html import config_cost_view

    supplied = option_values(options)
    narrative_costs = {}
    if supplied.get("--narrative"):
        try:
            narrative = read_object(Path(supplied["--narrative"]))
            if isinstance(narrative.get("costs"), dict):
                narrative_costs = narrative["costs"]
        except (OSError, ValueError):
            pass  # The renderer records the actual narrative input failure.
    additions = []
    record["report_auto_costs"] = {}
    for key, entry in config_cost_view(compact.get("effective_config")).items():
        flag = "--" + key.replace("_", "-")
        text = entry[0]
        if text is not None and flag not in supplied and not narrative_costs.get(key):
            # A run-bound JSON snapshot still precedes initialize() setters.
            # Keep its value as a configuration assumption, never runtime proof.
            declared = "配置假设：" + text + "（引擎实际生效值尚未核验）"
            additions.extend([flag, declared])
            record["report_auto_costs"][key] = declared
    return options + additions


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backtest-id", required=True)
    for flag in ("backtest-dir", "output-dir", "brief-record"):
        parser.add_argument("--" + flag)
    parser.add_argument("--include-data", action="store_true")
    for flag in ("run-result", "terminal-result"):
        parser.add_argument("--" + flag)
    parser.add_argument("--report-options", metavar="FILE", help='Path to a JSON file containing a flat array, e.g. ["--title", "Example"]; not inline JSON or nested arrays')
    args = parser.parse_args(argv)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", args.backtest_id):
        parser.error("--backtest-id must be a filename-safe run identifier")
    if args.brief_record:
        if any((args.backtest_dir, args.output_dir, args.run_result, args.terminal_result, args.report_options)):
            parser.error("--brief-record conflicts with normal finalization arguments")
        try:
            print(brief_text(read_object(Path(args.brief_record)), args.backtest_id, args.include_data))
        except (OSError, ValueError, TypeError) as exc:
            parser.error(str(exc))
        return 0
    if args.include_data:
        parser.error("--include-data requires --brief-record")
    if not args.backtest_dir or not args.output_dir:
        parser.error("normal finalization requires --backtest-dir and --output-dir")
    run_dir = Path(args.backtest_dir).resolve()
    output_root = Path(args.output_dir).resolve()
    if output_root == run_dir or run_dir in output_root.parents:
        parser.error("--output-dir must be outside the read-only run directory")
    try:
        output_root.mkdir(parents=True, exist_ok=True)
        output = create_unique_output_dir(output_root, args.backtest_id + "_")
    except OSError as exc:
        parser.error("cannot create output directory: %s" % exc)
    record = {"schema_version": 1, "ok": False, "backtest_id": args.backtest_id,
              "backtest_dir": str(run_dir), "inputs": {}, "phases": {}, "errors": [],
              "outputs": {"finalization_json": str(output / "finalization.json")},
              "trading": {"status": "unknown"}, "research": {"status": "unknown"}}
    config = select_config(args, run_dir, output, record)
    execution_status(args, run_dir, output, record)
    record["data_preparation"] = data_preparation(run_dir, args.backtest_id)
    data_path = output / "data-preparation.json"
    save_json(data_path, record["data_preparation"])
    record["outputs"]["data_preparation_json"] = str(data_path)
    options = report_options(args, output, record)
    full_path = output / (args.backtest_id + "_summary.json")
    summary_cmd = [sys.executable, "-B", str(SCRIPTS / "backtest_summary.py"), "--backtest-dir", str(run_dir),
                   "--backtest-id", args.backtest_id, "--compact", "--output-json", str(full_path)]
    if config:
        summary_cmd += ["--tradesetting", str(config)]
    compact = run_phase("summary", summary_cmd, output, record)
    summary_outputs = compact.get("outputs") if compact is not None else None
    if compact is not None and (compact.get("backtest_id") != args.backtest_id or
                                not isinstance(summary_outputs, dict) or
                                summary_outputs.get("summary_json") != str(full_path)):
        fail(record, "summary", "summary returned a mismatched run ID or output path")
        compact = None
    if compact is not None and full_path.is_file():
        compact_path = output / (args.backtest_id + "_compact.json")
        # Preserve the authoritative compact stdout, including its exact labels.
        compact_path.write_bytes(Path(record["phases"]["summary"]["stdout_path"]).read_bytes())
        record["outputs"].update(summary_json=str(full_path), compact_json=str(compact_path))
        record["trading"] = {"status": compact.get("analysis_gate", {}).get("status", "unknown"),
                             "analysis_gate": compact.get("analysis_gate", {})}
        execution = record["execution"]
        if (execution.get("evidence_invalid") or execution["status"] in ("failed", "cancelled", "terminated") or
                (execution.get("outcome_source") == "mcp" and execution["status"] != "completed")):
            record["phases"]["html"] = {"status": "skipped", "exit_code": None,
                                         "reason": "execution not completed; diagnostic summary only"}
        elif options is not None:
            options = fill_context_options(options, config, record)
            options = fill_cost_options(options, compact, record)
            options = chart_price_options(options, record)
            facts_path = save_run_facts(record, compact, full_path, config, output)
            options += ["--run-facts", str(facts_path)]
            html_path = output / (args.backtest_id + "_report.html")
            rendered = run_phase("html", [sys.executable, "-B", str(SCRIPTS / "report_html.py"),
                                         "--summary", str(full_path), "--out", str(html_path)] + options, output, record)
            if rendered is not None and html_path.is_file() and rendered.get("out") == str(html_path):
                record["outputs"]["report_html"] = str(html_path)
                checked = rendered.get("run_facts_checked") is True
                record["consistency"] = {"passed": checked, "replaced_claims": rendered.get("replaced_claims", [])}
                if not checked:
                    fail(record, "consistency", "renderer did not verify bound run facts")
                blocked = rendered.get("research_blocked")
                record["research"] = {"status": "blocked" if blocked is True else "passed" if blocked is False else "unknown",
                                      "blockers": rendered.get("research_blockers", [])}
            elif rendered is not None:
                fail(record, "html", "renderer returned success without HTML at the expected output path")
        else:
            record["phases"]["html"] = {"status": "skipped", "reason": "invalid report options", "exit_code": None}
    else:
        if compact is not None:
            fail(record, "summary", "summary returned success without full summary JSON")
        record["phases"]["html"] = {"status": "skipped", "reason": "canonical summary unavailable", "exit_code": None}
    record["ok"] = not record["errors"]
    # Data-preparation evidence is an additive disclosure.  A sandbox or an
    # older run record may not contain it; that must not prevent the primary
    # summary/report and the accurate failure record from being delivered.
    preparation_text = preparation_delivery_text(record)
    record["delivery"] = {"text": delivery_text(record, compact),
                          "data_preparation_text": preparation_text}
    record["delivery"]["text"] += "\n\n数据准备：" + preparation_text
    if record.get("chart_prices", {}).get("status") in ("partial", "unavailable"):
        record["delivery"]["text"] += "\n\n完整日行情图未能获取，请查看图表诊断。"
    record["delivery"]["brief_text"] = brief_text(record, args.backtest_id)
    record["delivery"]["brief_with_data_text"] = brief_text(record, args.backtest_id, include_data=True)
    delivery_path = output / "delivery.txt"
    delivery_path.write_text(record["delivery"]["text"] + "\n", encoding="utf-8")
    record["outputs"]["delivery_text"] = str(delivery_path)
    # Delivery metadata precedes potentially large native responses and commands.
    # Preserve every evidence field; only the JSON presentation order changes.
    execution = record["execution"]
    execution = {"status": execution["status"],
                 **{key: value for key, value in execution.items() if key != "status"}}
    record = {key: record[key] for key in
              ("schema_version", "ok", "backtest_id", "delivery", "outputs", "trading", "research")} | {
                  "execution": execution,
                  **{key: value for key, value in record.items()
                     if key not in ("schema_version", "ok", "backtest_id", "delivery", "outputs",
                                    "trading", "research", "execution")}}
    save_json(output / "finalization.json", record)
    # Host shells may decode native pipes through a legacy Windows code page.
    # Escape JSON on the wire so any ASCII-compatible capture is lossless.
    # The authoritative files and human-readable brief remain UTF-8.
    print(json.dumps(record, ensure_ascii=True, separators=(",", ":")))
    return 0 if record["ok"] else 1


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())

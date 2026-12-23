#!/usr/bin/env python3
"""Read local daily chart prices for an existing, ID-bound full summary.

Run with the client's Python. Research initialization disables automatic data
downloads; no strategy, order, or backtest is executed. SDK diagnostic output
goes to stderr. The JSON artifact uses raw prices (SDK fq=None), never fills
suspensions or missing days, and is separate from canonical backtest evidence.
"""
from __future__ import annotations

import argparse
import contextlib
from datetime import date, datetime
import json
import math
import os
from pathlib import Path
import re
import sys
import sysconfig


_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)


def iso_day(value) -> str:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = str(value)
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        raise ValueError("expected ISO calendar date")
    return date.fromisoformat(text).isoformat()


def validate_export(value: dict, backtest_id: str) -> None:
    if (value.get("schema_version") != 1 or value.get("backtest_id") != backtest_id
            or value.get("frequency") != "1d" or value.get("fq") != "none"
            or value.get("source") != "zltquant.get_price"):
        raise ValueError("chart price schema or run binding mismatch")
    if not isinstance(value.get("errors"), list) or not isinstance(value.get("securities"), list):
        raise ValueError("chart prices require securities and errors arrays")
    seen = set()
    for security in value["securities"]:
        if not isinstance(security, dict):
            raise ValueError("chart security must be an object")
        code = security.get("code")
        if not isinstance(code, str) or not code or code in seen:
            raise ValueError("invalid or duplicate chart security")
        seen.add(code)
        previous = ""
        if not isinstance(security.get("rows"), list):
            raise ValueError("chart security rows must be an array")
        for row in security["rows"]:
            if not isinstance(row, dict) or "date" not in row or "close" not in row:
                raise ValueError("chart row requires date and close")
            day = iso_day(row["date"])
            close = row["close"]
            if day <= previous or isinstance(close, bool) or not isinstance(close, (int, float)) or not math.isfinite(close) or close <= 0:
                raise ValueError("chart rows require sorted unique dates and finite positive prices")
            previous = day
    dates = value.get("trading_dates", [])
    if not isinstance(dates, list) or dates != sorted(set(iso_day(day) for day in dates)):
        raise ValueError("chart trading dates must be sorted and unique")


def summary_request(summary: dict, backtest_id: str):
    from backtest_summary import read_csv_rows

    if summary.get("backtest_id") != backtest_id or summary.get("ok") is not True:
        raise ValueError("full summary must be successful and bound to --backtest-id")
    period = summary["backtest_period"]
    start, end = iso_day(period["start"]), iso_day(period["end"])
    if start > end:
        raise ValueError("summary period is reversed")
    artifact = summary["artifacts"]["csv_entrust"]
    headers, rows, _ = read_csv_rows(artifact["path"])
    aliases = ("证券代码", "股票代码", "security", "code", "symbol")
    column = next((headers.index(key) for key in aliases if key in headers), None)
    if column is None:
        raise ValueError("entrust CSV has no security column")
    id_column = next((headers.index(key) for key in ("回测ID", "backtest_id") if key in headers), None)
    codes = set()
    for row in rows:
        if id_column is not None and row[id_column].strip() != backtest_id:
            raise ValueError("entrust CSV contains another backtest ID")
        code = row[column].strip()
        if code:
            if not re.fullmatch(r"[A-Za-z]{2}[A-Za-z0-9_.-]+", code):
                raise ValueError("entrust CSV contains an invalid security code")
            codes.add(code[:2].lower() + code[2:])
    return start, end, sorted(codes)


def read_install_info(identity: Path):
    from xml.etree import ElementTree

    payload = identity.read_bytes()
    declaration = re.match(br'\A(?:\xef\xbb\xbf)?<\?xml\s+[^?]*\?>', payload)
    if declaration:
        encoding = re.search(br'''\bencoding\s*=\s*(["'])([^"']+)\1''',
                             declaration.group(), re.IGNORECASE)
        if encoding and encoding.group(2).lower() in (b"gbk", b"gb18030", b"cp936"):
            # Expat cannot parse these multibyte declarations from raw bytes.
            # Decode first, keeping all installation identity checks below.
            payload = payload.decode("gb18030")
    return ElementTree.fromstring(payload)


def resolve_posix_install_root(*, linux: bool) -> Path:
    """Validate the owned ClientLite full Python prefix before any SDK import."""
    host = "Linux" if linux else "Mac"
    prefix_path = Path(sys.prefix)
    if not prefix_path.is_absolute() or prefix_path.name != "python":
        raise ValueError(f"{host} ClientLite Python prefix must be <installation>/python")
    root = prefix_path.parent.resolve()
    prefix = prefix_path.resolve()
    if prefix != root / "python" or Path(sys.base_prefix).resolve() != prefix:
        raise ValueError(f"{host} ClientLite requires its owned full Python prefix")
    executable_path = Path(sys.executable)
    executable = executable_path.resolve()
    valid_launcher = (
        executable_path == prefix_path / "bin" / "zlt-sdk-python"
        and executable == prefix / "bin" / "zlt-sdk-python"
        if linux else re.fullmatch(r"python3(?:\.\d+)?", executable.name)
    )
    if (not executable.is_relative_to(prefix) or not executable.is_file()
            or executable.parent != prefix / "bin"
            or not valid_launcher):
        raise ValueError(f"{host} ClientLite Python executable must belong to its owned prefix")
    selected = os.environ.get("ZLT_CLIENT_ROOT")
    if selected and Path(selected).resolve() != root:
        raise ValueError("ZLT_CLIENT_ROOT does not match the running client Python")
    stdlib_path = Path(sysconfig.get_path("stdlib"))
    stdlib = stdlib_path.resolve()
    if not stdlib_path.is_absolute() or not stdlib.is_relative_to(prefix) or not stdlib.is_dir():
        raise ValueError(f"{host} ClientLite stdlib must belong to its owned Python prefix")
    identity = root / "InstallInfo.xml"
    if not identity.is_file() or not identity.resolve().is_relative_to(root):
        raise ValueError(f"{host} ClientLite requires InstallInfo.xml installation identity")
    try:
        fields = read_install_info(identity).findall(".//InstallInfo")
    except Exception as exc:
        raise ValueError("invalid InstallInfo.xml installation identity") from exc
    if len(fields) != 1:
        raise ValueError("invalid InstallInfo.xml installation identity")
    info = fields[0]
    types = info.findall("InstallType")
    if len(types) != 1 or (types[0].text or "").lower() != "clientlite":
        raise ValueError(f"{host} ClientLite requires InstallType clientlite")
    for name, expected in (("InstallDir", root), ("InstallDocRedir", root), ("PythonDir", stdlib)):
        matches = info.findall(name)
        value = matches[0].text if len(matches) == 1 else None
        if not value or not Path(value).is_absolute() or Path(value).resolve() != expected:
            raise ValueError("InstallInfo.xml " + name + " does not match client Python")
    receipt_path = root / "clientlite-npm-receipt.json"
    if not receipt_path.is_file() or not receipt_path.resolve().is_relative_to(root):
        raise ValueError(f"{host} ClientLite requires its npm receipt")
    receipt = json.loads(receipt_path.read_text(encoding="utf-8-sig"))
    if not isinstance(receipt, dict):
        raise ValueError("invalid ClientLite receipt installation identity")
    root_field = "root" if linux else "installDir"
    for name, expected in ((root_field, root), ("pythonPath", executable)):
        value = receipt.get(name)
        if not isinstance(value, str) or not Path(value).is_absolute() or Path(value).resolve() != expected:
            raise ValueError(f"ClientLite receipt {name} does not match client Python")
    return root


def resolve_install_root(summary: dict) -> Path:
    """Bind the running interpreter to an Assistant or ClientLite installation.

    Windows ClientLite uses a venv; Linux and macOS use owned full prefixes.
    No runtime process needs to run.
    """
    if sys.platform in ("darwin", "linux"):
        return resolve_posix_install_root(linux=sys.platform == "linux")
    executable = Path(sys.executable).resolve()
    if executable.name.lower() != "python.exe":
        raise ValueError("use the selected installed client's Python interpreter")
    if executable.parent.name.lower() == "scripts" and executable.parent.parent.name.lower() == "python":
        root = executable.parent.parent.parent
        clientlite = True
        if Path(sys.prefix).resolve() != root / "python":
            raise ValueError("ClientLite Python prefix does not match its installation")
    elif executable.parent.name.lower() == "python":
        root = executable.parent.parent
        clientlite = False
    else:
        raise ValueError("use the selected installed client's Python interpreter")
    selected = os.environ.get("ZLT_CLIENT_ROOT")
    if selected and Path(selected).resolve() != root:
        raise ValueError("ZLT_CLIENT_ROOT does not match the running client Python")
    if not executable.is_file():
        raise ValueError("selected client Python does not exist")

    identity = root / "InstallInfo.xml"
    if clientlite or identity.is_file():
        fields = read_install_info(identity).findall(".//InstallInfo")
        if len(fields) != 1:
            raise ValueError("invalid InstallInfo.xml installation identity")
        info = fields[0]
        if Path(info.findtext("InstallDir", "")).resolve() != root:
            raise ValueError("InstallInfo.xml InstallDir does not match client Python")
        if clientlite:
            if info.findtext("InstallType", "").lower() != "clientlite":
                raise ValueError("ClientLite Python requires ClientLite InstallInfo.xml")
            if Path(info.findtext("PythonDir", "")).resolve() != root / "python":
                raise ValueError("InstallInfo.xml PythonDir does not match client Python")
            receipt_path = root / "clientlite-npm-receipt.json"
            if not receipt_path.is_file():
                receipt_path = root / "clientlite-local-receipt.json"
            receipt = json.loads(receipt_path.read_text(encoding="utf-8-sig"))
            if (Path(receipt.get("installDir", "")).resolve() != root
                    or Path(receipt.get("pythonPath", "")).resolve() != executable):
                raise ValueError("ClientLite receipt pythonPath/installDir mismatch")
    return root


def collect(summary: dict, backtest_id: str) -> dict:
    start, end, codes = summary_request(summary, backtest_id)
    result = {"schema_version": 1, "backtest_id": backtest_id, "frequency": "1d",
              "fq": "none", "source": "zltquant.get_price", "securities": [],
              "trading_dates": [], "errors": []}
    if not codes:
        return result
    root = resolve_install_root(summary)
    # Import only after validating the bound evidence. No SDK runs on import.
    from zltquant.zlt_research import init_research
    from zltquant import get_price, get_trade_days

    init_research(research_name="existing_report_chart_prices", frequency="day",
                  start_time=start + " 00:00:00", end_time=end + " 23:59:59",
                  install_path=str(root), dcm_auto_download_enabled=False,
                  dcm_exdata_auto_download_enabled=False,
                  dcm_factor_auto_download_enabled=False)
    trading_dates = set()
    for code in codes:
        try:
            days = get_trade_days(code, start_date=start, end_date=end)
            trading_dates.update(iso_day(day) for day in days if start <= iso_day(day) <= end)
            frame = get_price(code, start_date=start, end_date=end + " 23:59:59",
                              frequency="1d", fields=["time", "close"], fq=None,
                              skip_paused=True, fill_suspend=False, df=True)
            rows = []
            seen = set()
            for row in frame.to_dict("records"):
                day = iso_day(row["time"])
                close = float(row["close"])
                if not start <= day <= end or day in seen:
                    raise ValueError("SDK returned out-of-period or duplicate dates")
                seen.add(day)
                if math.isfinite(close) and close > 0:
                    rows.append({"date": day, "close": close})
            rows.sort(key=lambda row: row["date"])
            result["securities"].append({"code": code, "rows": rows})
            if not rows:
                result["errors"].append({"code": code, "reason": "no local daily prices available"})
        except Exception as exc:
            result["errors"].append({"code": code, "reason": str(exc)})
    result["trading_dates"] = sorted(trading_dates)
    validate_export(result, backtest_id)
    return result


def main(argv=None, receipt_stream=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("summary", "backtest-id", "out"):
        parser.add_argument("--" + name, required=True)
    args = parser.parse_args(argv)
    try:
        summary = json.loads(Path(args.summary).read_text(encoding="utf-8-sig"))
        with contextlib.redirect_stdout(sys.stderr):
            result = collect(summary, args.backtest_id)
        out = Path(args.out).resolve()
        temporary = out.with_name(out.name + ".tmp")
        temporary.write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        os.replace(temporary, out)
        print(json.dumps({"ok": True, "backtest_id": args.backtest_id, "out": str(out),
                          "errors": result["errors"]}, ensure_ascii=False), file=receipt_stream, flush=True)
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "backtest_id": args.backtest_id, "error": str(exc)}, ensure_ascii=False), file=receipt_stream, flush=True)
        return 1


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    # Native DLL initialization/destruction writes directly to fd 1, bypassing
    # contextlib. Keep that fd on stderr until process exit; only the receipt
    # uses this saved original pipe, so finalizer stdout remains one JSON value.
    sys.stdout.flush()
    receipt_stream = os.fdopen(os.dup(sys.stdout.fileno()), "w", encoding="utf-8")
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    sys.exit(main(receipt_stream=receipt_stream))

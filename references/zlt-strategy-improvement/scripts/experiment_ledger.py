#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Append-only experiment ledger (analysis/experiments.jsonl) for ZLT strategy improvement.

Keeps a machine-readable history of hypotheses, backtest IDs, metrics, and decisions so
subsequent sessions never waste runs re-testing already falsified hypotheses.
Python 3.7+ stdlib only.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional


VALID_DECISIONS = frozenset({
    "retain_baseline",
    "accept_candidate",
    "candidate_needs_validation",
    "reject_candidate",
    "evidence_insufficient",
})

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def load_entries(ledger_path: Path) -> List[Dict[str, Any]]:
    if not ledger_path.is_file():
        return []
    entries: List[Dict[str, Any]] = []
    for raw in ledger_path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict):
            entries.append(item)
    return entries


def append_entry(
    ledger_path: Path,
    hypothesis: str,
    decision: str,
    hypothesis_key: Optional[str] = None,
    baseline_id: Optional[str] = None,
    candidate_id: Optional[str] = None,
    candidate_dir: Optional[str] = None,
    primary_metric: Optional[str] = None,
    baseline_value: Optional[str] = None,
    candidate_value: Optional[str] = None,
    notes: Optional[str] = None,
) -> Dict[str, Any]:
    if decision not in VALID_DECISIONS:
        raise ValueError(
            "Invalid decision %r; expected one of %s"
            % (decision, ", ".join(sorted(VALID_DECISIONS)))
        )
    if not hypothesis.strip():
        raise ValueError("hypothesis must be non-empty")

    existing = load_entries(ledger_path)
    next_id = "EXP-%03d" % (len(existing) + 1)
    key = (hypothesis_key or "").strip() or hypothesis.strip().lower()[:80]
    entry: Dict[str, Any] = {
        "schemaVersion": 1,
        "id": next_id,
        "recordedAt": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "hypothesisKey": key,
        "hypothesis": hypothesis.strip(),
        "decision": decision,
    }
    if baseline_id:
        entry["baselineBacktestId"] = baseline_id.strip()
    if candidate_id:
        entry["candidateBacktestId"] = candidate_id.strip()
    if candidate_dir:
        entry["candidateDir"] = candidate_dir.strip()
    if primary_metric:
        entry["primaryMetric"] = primary_metric.strip()
    if baseline_value is not None:
        entry["baselineValue"] = baseline_value
    if candidate_value is not None:
        entry["candidateValue"] = candidate_value
    if notes:
        entry["notes"] = notes.strip()

    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    with ledger_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def check_duplicate(ledger_path: Path, hypothesis_key: str) -> Dict[str, Any]:
    needle = hypothesis_key.strip().lower()
    entries = load_entries(ledger_path)
    matches = [
        item for item in entries
        if str(item.get("hypothesisKey", "")).strip().lower() == needle
    ]
    return {
        "ledger": str(ledger_path),
        "hypothesisKey": hypothesis_key.strip(),
        "alreadyTested": bool(matches),
        "matchCount": len(matches),
        "matches": matches,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Append and query analysis/experiments.jsonl")
    sub = parser.add_subparsers(dest="command", required=True)

    p_append = sub.add_parser("append", help="Append one experiment decision record")
    p_append.add_argument("--ledger", required=True, type=Path)
    p_append.add_argument("--hypothesis", required=True)
    p_append.add_argument("--decision", required=True, choices=sorted(VALID_DECISIONS))
    p_append.add_argument("--hypothesis-key")
    p_append.add_argument("--baseline-id")
    p_append.add_argument("--candidate-id")
    p_append.add_argument("--candidate-dir")
    p_append.add_argument("--primary-metric")
    p_append.add_argument("--baseline-value")
    p_append.add_argument("--candidate-value")
    p_append.add_argument("--notes")
    p_append.add_argument("--pretty", action="store_true")

    p_list = sub.add_parser("list", help="List recent experiment records")
    p_list.add_argument("--ledger", required=True, type=Path)
    p_list.add_argument("--limit", type=int, default=20)
    p_list.add_argument("--pretty", action="store_true")

    p_dup = sub.add_parser("check-duplicate", help="Check whether a hypothesisKey was already tested")
    p_dup.add_argument("--ledger", required=True, type=Path)
    p_dup.add_argument("--hypothesis-key", required=True)
    p_dup.add_argument("--pretty", action="store_true")

    args = parser.parse_args(argv)
    indent = 2 if getattr(args, "pretty", False) else None
    if args.command == "append":
        result: Any = append_entry(
            args.ledger,
            hypothesis=args.hypothesis,
            decision=args.decision,
            hypothesis_key=args.hypothesis_key,
            baseline_id=args.baseline_id,
            candidate_id=args.candidate_id,
            candidate_dir=args.candidate_dir,
            primary_metric=args.primary_metric,
            baseline_value=args.baseline_value,
            candidate_value=args.candidate_value,
            notes=args.notes,
        )
    elif args.command == "list":
        entries = load_entries(args.ledger)
        limit = max(1, args.limit)
        result = {
            "ledger": str(args.ledger),
            "totalCount": len(entries),
            "entries": list(reversed(entries[-limit:])),
        }
    else:
        result = check_duplicate(args.ledger, args.hypothesis_key)

    print(json.dumps(result, ensure_ascii=False, indent=indent))
    return 0


if __name__ == "__main__":
    sys.exit(main())

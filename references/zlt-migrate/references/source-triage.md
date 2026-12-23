# Source Preflight Contract

Use this reference for both `preflight-only` and `migrate` modes. It defines the read-only scan that must finish before any ZLT strategy files are written.

## Outcome

For every source file, produce a reproducible migration verdict:

- `migratable`: ZLT exposes the required platform capabilities and no unresolved semantic blocker remains.
- `partial`: migration needs a documented workaround, external file, or explicit semantic approximation.
- `blocked`: the strategy depends on an unsupported asset class or data capability and must not enter migration.

The preflight answers whether faithful migration is possible. It is not an optimization review, future-function verdict, backtest assessment, or simulation-readiness decision.

## Inputs

- One or more runnable `.md`, `.py`, or `.ipynb` strategy sources.
- The user-provided workspace, or the workspace containing the source files.
- Relevant installed API documentation under `../../docs/api/zltquant/api/`, resolved according to the host's runtime documentation rules.

If the input is prose, a report, or screenshots without runnable code, route to `zlt-strategy-builder`. If the source is an existing ZLT strategy needing a small edit, edit it directly instead of invoking migration.

For `.ipynb`, inspect code cells in notebook order rather than treating markdown cells or serialized output as executable dependencies.

## 1. Identify The Source Platform

Use imports and platform-specific calls. Do not infer from a filename alone.

| Import or call | Platform |
|---|---|
| `from jqdata import *`, `jqfactor`, `jqlib.technical_analysis` | JoinQuant |
| `import rqalpha`, `from rqalpha.api import *` | RiceQuant |
| `from gm.api import *` | MyQuant / gm.api |
| `from xtquant`, `miniqmt` | miniQMT / xtquant |
| `import backtrader as bt` | backtrader |
| `from zipline.api import *` | zipline |
| `from vnpy` | vn.py |

If no platform can be established, set `platform: unknown`. Ask the user only when that ambiguity changes API semantics or the verdict.

## 2. Identify Asset Class And Scheduling

| Pattern | Classification |
|---|---|
| `set_universe`, `get_index_stocks`, `.XSHE`, `.XSHG` | `asset_class: A股` |
| ETF codes beginning with `5` or `1`, simple rotation with `order_target_value` | `asset_class: ETF` |
| `get_dominant_future`, `get_future_contracts`, `set_subportfolios(type='index_futures')`, `futures_margin_rate`, `.CCFX`/`.XDCE`/`.XSGE`/`.XZCE` | `asset_class: 商品期货` |
| `get_opt_contract_info`, `opt_*` | `asset_class: 期权` |
| `convertible_bond`, `cb_*` | `asset_class: 可转债` |
| `run_daily`, ordinary `handle_data` | `frequency: daily` |
| `run_weekly` | `frequency: weekly` |
| `run_monthly` | `frequency: monthly` |
| `run_daily(..., time='every_bar')`, `frequency='1m'` | `frequency: minute` |
| `handle_tick`, `get_ticks`, `get_current_tick` | `frequency: tick` |
| `get_call_auction` | `frequency: call_auction` |

A strategy can have more than one scheduling pattern. Record all material callbacks and preserve their ordering requirements.

## 3. Scan Data And API Dependencies

Validate each required capability against the current Skill's API evidence rules and the installed public API documentation. An undocumented name is not supported merely because it resembles another platform's API.

| Source dependency | ZLT treatment | Preflight result |
|---|---|---|
| `attribute_history`, `history`, `get_price` | Use documented `get_price` semantics | supported |
| `get_fundamentals(query(valuation...))` | `get_valuation_indicators` | supported |
| multi-period `get_fundamentals(..., statDate=...)`, `pd.Panel` | Preserve all periods with documented historical/PIT financial APIs; never collapse to one period | rewrite required |
| growth/income/cash-flow queries | Verify the exact documented growth or PIT fields | supported when documented |
| `jqfactor.get_factor_values(name)` | No 1:1 namespace; identify every factor and a data-backed reconstruction | `factor-missing:<name>` |
| `finance.STK_XR_XD.run_query` | No direct JoinQuant ORM table; rewrite to documented `zltquant.get_dividend(security, start_date, end_date)` (filters by `xr_date`, check fields & local coverage) | rewrite required (`data-missing:dividend_records` if coverage/field insufficient) |
| `get_price_limit` | Use documented `get_price_limit` (supports `fq='pre'/'none'/'post'`) | supported |
| `get_hl_stock`, `get_ever_hl_stock`, `rise_low_volume`, other `jqlib` helpers | Rebuild from documented OHLC and limit-price data | `helper-missing:jqlib_technical_analysis` |
| `get_call_auction` | Use documented auction API | supported |
| `get_ticks`, `handle_tick` | Supported when the required signature is documented; complexity is high | supported or `unknown` |
| futures contract/margin/order (`get_dominant_future`, `get_future_contracts`, margin, short side) | Supported in `zltquant 0.1.11` (`functions/future-data.md`): `get_dominant_future`, `get_future_contracts`, `set_option('futures_margin_rate', ...)`, `set_order_cost(..., type='futures')`, `order(..., side='short', ...)`; map continuous codes (`L*`) to real month contracts for positions. Standalone `futures_margin_rate(...)` / `get_dominant_futures(...)` require rewrite | supported / rewrite required |
| multi-subportfolio `set_subportfolios(type='index_futures'/'futures')` | No verified public multi-subportfolio API | `platform-missing:subportfolios` |
| option contract APIs | No verified public option support | `platform-missing:options` |
| convertible-bond APIs (`get_cbond_conversion` / `get_cbond_analysis` vs intraday helpers) | Clause & daily analysis APIs are documented in `functions/bond-data.md`; undocumented intraday CB-specific helpers are unsupported | supported when documented, else `platform-missing:convertible_bond` |
| `read_file('file.csv')`, including wrapper helpers | Require the file and rewrite the whole helper to a workspace-relative `pd.read_csv` path | `external-csv:<filename>` |
| `get_billboard_list` | No verified public equivalent | `data-missing:billboard_list` |

For wrapped calls, follow the full helper call chain. Replacing one inner call while leaving `/home/jquser/` or multi-path fallbacks is incomplete.

## 4. Record Future-Risk Hints

Record static patterns that the later future-function check must examine, including negative shifts, current-bar inclusion, PIT queries without an explicit decision date, and callbacks whose data cutoff is ambiguous. These hints do not replace the dedicated future-function verdict and do not by themselves change migration feasibility.

## 5. Score Migration Complexity

Use the score to describe implementation effort; never let a low score override a hard blocker.

| Pattern | Score |
|---|---:|
| Single instrument, daily, ordinary `order` / `order_value` | +0 |
| Multi-instrument weekly/monthly rotation | +1 |
| Non-stock subportfolios or multi-account semantics | +3 |
| every-bar scheduling plus a state machine | +2 |
| tick callbacks plus order-status polling | +3 |
| several intraday callbacks at different times | +2 |
| `order_target_percent` rewrite | +1 |
| multi-period `pd.Panel` rewrite | +1 |
| external CSV path rewrite | +0 |
| fund-specific cost model requiring runtime confirmation | +1 |

Map the total to `complexity`:

- `0-1`: `low`
- `2-4`: `high`
- `5+`: `very_high`

## 6. Assign The Verdict

Apply hard blockers before considering the score:

| Condition | Verdict |
|---|---|
| No unresolved blocker | `migratable` |
| Only `factor-missing`, `helper-missing`, `external-csv`, or another concrete workaround/approximation | `partial` |
| Any `platform-missing` or unresolved `data-missing` | `blocked` |
| Documentation cannot confirm a required API | `partial` or `blocked`, with the capability marked `unknown`; never guess support |

Every `partial` item must name the exact workaround, required external input, semantic difference, and validation needed. In `migrate` mode, stop before writing strategy files until the user explicitly accepts those concrete tradeoffs.

## Report Location

Write one report per source file:

```text
<workspace>\triage\<date>-<slug>-triage.md
```

- `<workspace>` is the user-provided workspace or the workspace containing the source.
- `<slug>` is a stable kebab-case name derived from the source filename.
- `<date>` is the local date in `YYYY-MM-DD` form.

Batch scans must also provide a short aggregate table, but the per-file JSON remains authoritative.

## JSON Contract

The report contains this machine-readable structure plus a concise Chinese explanation:

```json
{
  "source": "/absolute/path/to/strategy.py",
  "platform": "JoinQuant",
  "asset_class": "A股",
  "frequency": "minute",
  "mode": "preflight-only",
  "verdict": "partial",
  "complexity": "high",
  "complexity_score": 3,
  "blockers": [
    {
      "type": "factor-missing",
      "detail": "jqfactor.get_factor_values('turnover_volatility')",
      "workaround": "Reconstruct from documented turnover data with an explicit window",
      "semantic_delta": "Must reproduce the source factor definition and neutralization rules",
      "requires_user_acceptance": true
    }
  ],
  "future_risk_hints": [
    "include_now=True requires a decision-time review"
  ],
  "recommended_chain": [
    "Resolve and approve the factor workaround",
    "zlt-migrate",
    "zlt-future-function-check",
    "zlt-run-backtest-from-workspace",
    "zlt-backtest-result-analysis",
    "zlt-strategy-improvement"
  ],
  "notes": "Preserve every-bar state and the source callback order"
}
```

Set `mode` to the requested mode. In a full migration, retain the preflight JSON and reference it from the platform migration report.

## Stop Rules

- `preflight-only` always stops after writing the triage report; it never writes a strategy project.
- `blocked` always stops before migration writes.
- `partial` stops before migration writes until the user accepts the named workaround or supplies the missing external input.
- A preflight verdict is not permission to optimize, run a paid service, publish, or declare simulation readiness.
- Each batch item is inspected independently, including the final item.

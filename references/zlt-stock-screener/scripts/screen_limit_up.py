"""Screen one historical close using the installed ZLT research SDK.

Supports two execution modes (no automatic downloads or trading actions):
1. Managed `research exec --script` mode (Windows / macOS / Linux): reads
   target date and output directory from `ZLT_RESEARCH_CONTEXT` and emits the
   receipt via `zlt_emit`.
2. Direct `<zlt_python>` CLI mode: pass `--date YYYY-MM-DD --output-dir <abs>`
   and optional `--install-root <abs>`.
"""
import argparse
import datetime as dt
import inspect
import json
import math
import os
import sys
import time
from pathlib import Path

_CST = dt.timezone(dt.timedelta(hours=8))


def _configure_utf8_stdio():
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, 'reconfigure', None)
        if callable(reconfigure):
            try:
                reconfigure(encoding='utf-8', errors='replace')
            except Exception:
                pass


def _infer_install_root():
    env_root = os.environ.get('ZLT_CLIENT_ROOT', '').strip()
    if env_root:
        candidate = Path(env_root)
        if candidate.is_absolute() and candidate.is_dir():
            return candidate
    exe = Path(sys.executable).resolve()
    candidates = []
    if len(exe.parents) >= 2:
        candidates.append(exe.parents[1])
    if len(exe.parents) >= 3:
        candidates.append(exe.parents[2])
    for candidate in candidates:
        if any((candidate / marker).exists() for marker in (
            'InstallInfo.xml', 'clientlite-npm-receipt.json', 'zltHost', 'zlthost'
        )):
            return candidate
    return None


def _parse_trade_dates(series, pd):
    if pd.api.types.is_numeric_dtype(series):
        non_null = series.dropna()
        if not non_null.empty:
            abs_vals = non_null.astype(float).abs()
            if float(abs_vals.max()) >= 1e11:
                return pd.to_datetime(series, unit='ms', utc=True).dt.tz_convert(_CST).dt.strftime('%Y-%m-%d')
            if float(abs_vals.min()) >= 19000101 and float(abs_vals.max()) <= 29991231:
                return pd.to_datetime(series.astype('Int64').astype(str), format='%Y%m%d', errors='coerce').dt.strftime('%Y-%m-%d')
    return pd.to_datetime(series, errors='coerce').dt.strftime('%Y-%m-%d')


def _is_finite_positive(value):
    try:
        numeric = float(value)
        return math.isfinite(numeric) and numeric > 0
    except (TypeError, ValueError):
        return False


def _is_finite_non_negative(value):
    try:
        numeric = float(value)
        return math.isfinite(numeric) and numeric >= 0
    except (TypeError, ValueError):
        return False


def _is_finite_number(value):
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def _run_screen(day, output_dir, started, initialized, context_type, create_output_dir=True):
    if create_output_dir:
        output_dir.mkdir(parents=True, exist_ok=False)
    else:
        output_dir.mkdir(parents=True, exist_ok=True)
    import pandas as pd
    from zltquant import get_all_securities, get_price, get_price_limit
    universe = get_all_securities(type=[13, 14, 18, 19], date=day)
    if universe is None or universe.empty or not universe.index.is_unique:
        raise RuntimeError('Empty or duplicate universe; screening is blocked')
    universe.to_csv(output_dir / 'universe.csv', encoding='utf-8-sig')
    pool = list(universe.index)
    prices, limits = [], []
    print('PHASE=querying UNIVERSE=' + str(len(pool)), flush=True)
    for offset in range(0, len(pool), 500):
        batch = pool[offset:offset + 500]
        bars = get_price(batch, end_date=day, count=1, frequency='daily',
                         fields=['time', 'close', 'volume'], fq='none',
                         fill_suspend=False, df=True)
        bands = get_price_limit(batch, end_date=day, count=1, fq='none')
        if bars is None or bars.empty or bands is None or bands.empty:
            raise RuntimeError('Empty batch at offset %s; screening is blocked' % offset)
        prices.append(bars)
        limits.append(bands)
    bars = pd.concat(prices, ignore_index=True)
    bands = pd.concat(limits, ignore_index=True)
    for frame in (bars, bands):
        frame['date'] = _parse_trade_dates(frame['time'], pd)
        if frame.duplicated(['security', 'date']).any():
            raise RuntimeError('Duplicate security/date input; inspect raw data')
    bars.to_csv(output_dir / 'raw-prices.csv', index=False, encoding='utf-8-sig')
    bands.to_csv(output_dir / 'raw-limits.csv', index=False, encoding='utf-8-sig')
    if set(bars['security']) != set(pool):
        raise RuntimeError('Price coverage differs from the requested universe; screening is blocked')
    if bars['security'].duplicated().any():
        raise RuntimeError('Expected one price row per requested security; screening is blocked')
    if not set(bands['security']).issubset(set(pool)):
        raise RuntimeError('Unexpected security in limit records; screening is blocked')
    if bars['date'].isna().any() or (bars['date'] > day).any():
        raise RuntimeError('Invalid or future price date; screening is blocked')
    if not bars['volume'].map(_is_finite_non_negative).all():
        raise RuntimeError('Invalid traded volume; screening is blocked')
    stale_codes = set(bars.loc[bars['date'] != day, 'security'])
    if stale_codes.intersection(set(bands.loc[bands['date'] == day, 'security'])):
        raise RuntimeError('Target limit exists but target price is missing; coverage is inconsistent')
    target = bars.loc[(bars['date'] == day) & bars['volume'].map(_is_finite_positive)].copy()
    if target.empty:
        raise RuntimeError('No traded target-date bars; missing data is not zero matches')
    joined = target.merge(bands[['security', 'date', 'high_limit']], on=['security', 'date'], how='left', validate='one_to_one', indicator=True)
    if (joined['_merge'] != 'both').any():
        raise RuntimeError('Target-date limit records missing; screening is blocked')
    if not joined['close'].map(_is_finite_number).all():
        raise RuntimeError('Non-finite target close; screening is blocked')
    finite = joined['high_limit'].map(_is_finite_positive)
    eligible = joined.loc[finite].copy()
    if not eligible.empty and (eligible['close'].astype(float) > eligible['high_limit'].astype(float) + 0.000001).any():
        raise RuntimeError('Target close is above the upper limit; inspect price/limit alignment')
    if eligible.empty:
        hits = eligible.copy()
    else:
        hits = eligible.loc[(eligible['close'].astype(float) - eligible['high_limit'].astype(float)).abs() <= 0.000001].copy()
    hits['display_name'] = hits['security'].map(universe['display_name'])
    result = hits[['date', 'security', 'display_name', 'close', 'high_limit', 'volume']].sort_values('security')
    destination = output_dir / 'limit_up.csv'
    result.to_csv(destination, index=False, encoding='utf-8-sig')
    receipt = {'targetDate': day, 'universe': len(pool), 'returnedSecurities': int(bars['security'].nunique()),
               'noTargetDate': len(stale_codes),
               'targetZeroVolume': int(((bars['date'] == day) & (bars['volume'] == 0)).sum()),
               'targetTraded': len(target), 'finiteLimits': len(eligible), 'noPriceLimit': int((~finite).sum()),
               'matches': len(result), 'automaticDownloads': False, 'adjustment': 'none',
               'initSeconds': initialized - started, 'totalSeconds': time.perf_counter() - started,
               'contextType': context_type, 'csv': str(destination)}
    (output_dir / 'receipt.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding='utf-8')
    print('RECEIPT=' + json.dumps(receipt, ensure_ascii=False), flush=True)
    print('RESULT_PATH=' + str(destination), flush=True)
    print('RESULT_ROWS=' + str(len(result)), flush=True)
    return receipt


def _run_managed(research_context, emit_fn):
    started = time.perf_counter()
    ctx_args = research_context.get('args')
    if not isinstance(ctx_args, dict):
        ctx_args = {}
    day_value = ctx_args.get('date') or research_context.get('endDate')
    if not isinstance(day_value, str) or not day_value.strip():
        raise RuntimeError('Missing target date in ZLT_RESEARCH_CONTEXT (endDate or args.date)')
    target_date = dt.date.fromisoformat(day_value.strip())
    market_today = dt.datetime.now(_CST).date()
    if target_date >= market_today:
        raise RuntimeError('This helper is for historical closes. Confirm today\'s actual intraday/close data separately; do not change the requested date.')
    out_dir_value = research_context.get('outDir')
    if not isinstance(out_dir_value, str) or not out_dir_value.strip():
        raise RuntimeError('Missing outDir in ZLT_RESEARCH_CONTEXT')
    output_dir = Path(out_dir_value)
    if not output_dir.is_absolute():
        raise RuntimeError('ZLT_RESEARCH_CONTEXT.outDir must be an absolute path')
    receipt = _run_screen(target_date.isoformat(), output_dir, started, started, 'ManagedResearchContext', create_output_dir=False)
    if callable(emit_fn):
        emit_fn(receipt)


def main():
    _configure_utf8_stdio()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--date', required=True, type=dt.date.fromisoformat)
    parser.add_argument('--output-dir', required=True, type=Path)
    parser.add_argument('--install-root', type=Path)
    args = parser.parse_args()
    market_today = dt.datetime.now(_CST).date()
    if args.date >= market_today:
        parser.error('This helper is for historical closes. Confirm today\'s actual intraday/close data separately; do not change the requested date.')
    if not args.output_dir.is_absolute():
        parser.error('--output-dir must be an absolute, new directory')
    if args.install_root is not None and not args.install_root.is_absolute():
        parser.error('--install-root must be absolute')
    install_root = args.install_root if args.install_root is not None else _infer_install_root()
    started = time.perf_counter()
    from zltquant.zlt_research import init_research
    switches = {name: False for name in (
        'dcm_auto_download_enabled', 'dcm_exdata_auto_download_enabled',
        'dcm_factor_auto_download_enabled')}
    if not set(switches).issubset(inspect.signature(init_research).parameters):
        raise RuntimeError('Installed init_research cannot explicitly disable all automatic downloads; inspect its contract before proceeding')
    day = args.date.isoformat()
    options = dict(research_name='limit_up_' + args.date.strftime('%Y%m%d') + '_' + str(time.time_ns()),
                   frequency='day', start_time=day, end_time=day,
                   market_ids='sh,sz', **switches)
    if install_root is not None:
        options['install_path'] = str(install_root)
    print('PHASE=initializing AUTOMATIC_DOWNLOADS=false', flush=True)
    context = init_research(**options)
    initialized = time.perf_counter()
    _run_screen(day, args.output_dir, started, initialized, type(context).__name__, create_output_dir=True)


if __name__ == '__main__':
    if 'ZLT_RESEARCH_CONTEXT' in globals() and isinstance(globals()['ZLT_RESEARCH_CONTEXT'], dict):
        _run_managed(globals()['ZLT_RESEARCH_CONTEXT'], globals().get('zlt_emit'))
    else:
        main()

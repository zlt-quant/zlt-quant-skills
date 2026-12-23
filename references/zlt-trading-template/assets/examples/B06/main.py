"""固定阈值条件卖出：只使用内存记录，本轮每股最多委托一次。"""
import json
import math
import re
from decimal import Decimal
from numbers import Real, Integral
from pathlib import Path
import zltquant as zlt

settings, state, demo_seeded = {}, {}, False


def _is_paused(value):
    """显式归一化停牌标志，避免字符串 '0' 按真假值误判。"""
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in ('0', '0.0', 'false'):
        return False
    if text in ('1', '1.0', 'true'):
        return True
    raise ValueError(f'停牌状态值无效：{value!r}')


def validate_settings(cfg):
    """校验页面参数；旧版默认成本基准和市价委托。"""
    if not isinstance(cfg, dict) or type(cfg.get('version')) is not int or cfg['version'] not in (1, 2, 3):
        raise ValueError('配置版本错误')
    cfg.setdefault('trigger_basis', 'cost')
    cfg.setdefault('order_type', 'market')
    cfg.setdefault('limit_prices', {})
    if type(cfg.get('check_interval_seconds')) is not int or cfg['check_interval_seconds'] not in (3, 5):
        raise ValueError('检查间隔须为3或5秒')
    if cfg['trigger_basis'] not in ('cost', 'previous_close') or cfg['order_type'] not in ('market', 'limit'):
        raise ValueError('触发基准或委托类型错误')
    scope = cfg.get('scope', {})
    if not isinstance(scope, dict) or scope.get('mode') not in ('all_positions', 'specified'):
        raise ValueError('请选择全部持仓或指定股票')
    codes = scope.get('symbols')
    if not isinstance(codes, list) or len(codes) > 50 or any(not isinstance(c, str) or not re.fullmatch(r'(sh|sz)[0-9]{6}', c) for c in codes):
        raise ValueError('股票清单或代码格式错误')
    if len(set(codes)) != len(codes) or scope['mode'] == 'specified' and not codes or scope['mode'] == 'all_positions' and codes:
        raise ValueError('指定清单不能为空或重复；全部持仓不填写清单')
    if any(type(cfg.get(k)) is not bool for k in ('stop_loss_enabled', 'take_profit_enabled')) or not (cfg['stop_loss_enabled'] or cfg['take_profit_enabled']):
        raise ValueError('至少开启一项卖出条件')
    for enabled, key, maximum in (('stop_loss_enabled', 'stop_loss_pct', 50), ('take_profit_enabled', 'take_profit_pct', 200)):
        value = cfg.get(key)
        if cfg[enabled] and (type(value) not in (int, float) or not math.isfinite(value) or not 0 < value <= maximum):
            raise ValueError('启用的止盈止损比例无效')
    prices = cfg['limit_prices']
    if not isinstance(prices, dict) or cfg['order_type'] == 'market' and prices:
        raise ValueError('市价单不填写限价')
    if cfg['order_type'] == 'limit':
        if scope['mode'] != 'specified' or set(prices) != set(codes):
            raise ValueError('限价卖出须指定股票，并逐只填写价格')
        if any(type(p) not in (int, float) or not math.isfinite(p) or p <= 0 or Decimal(str(p)).as_tuple().exponent < -2 for p in prices.values()):
            raise ValueError('股票限价须为正数，最多两位小数')
    if cfg['order_type'] == 'market' and any(c.startswith(('sh688', 'sh689')) for c in codes):
        raise ValueError('科创板市价单需保护价，请使用指定股票限价单')
    sim = cfg.setdefault('simulation', {'initial_cash': 200000, 'positions': []})
    if not isinstance(sim, dict) or type(sim.get('initial_cash')) not in (int, float) or not math.isfinite(sim['initial_cash']) or sim['initial_cash'] <= 0:
        raise ValueError('模拟资金须为有限正数')
    positions = sim.get('positions')
    if not isinstance(positions, list) or len(positions) > 50:
        raise ValueError('模拟仓位清单错误')
    seen = set()
    for row in positions:
        if not isinstance(row, dict) or not isinstance(row.get('symbol'), str) or not re.fullmatch(r'(sh|sz)[0-9]{6}', row['symbol']) or row['symbol'] in seen or type(row.get('quantity')) is not int or row['quantity'] <= 0:
            raise ValueError('模拟仓位代码或数量错误')
        seen.add(row['symbol'])
    return cfg


def initialize(context):
    """读取配置并登记秒级检查；重启不恢复执行状态。"""
    global settings, state, demo_seeded
    settings = validate_settings(json.loads(Path(__file__).with_name('settings.json').read_text('utf-8-sig')))
    state, demo_seeded = {'account': None, 'symbols': {}}, False
    interval = settings['check_interval_seconds']
    zlt.run_interval(check_risk, seconds=interval)
    print(f'条件卖出已登记秒级检查：每{interval}秒')


def check_risk(context):
    """先逐股对账，再判断实际持仓的卖出条件。"""
    accounts = list(context.portfolios)
    if len(accounts) != 1 or accounts[0].pindex != 0 or accounts[0].type_code != 1:
        raise ValueError('仅支持一个普通股票账户')
    account = accounts[0]
    if not account.account_id or state['account'] not in (None, account.account_id):
        raise ValueError('账户身份缺失或发生变化')
    state['account'] = account.account_id
    orders = zlt.get_orders()
    known_ids = {t['id'] for item in state['symbols'].values() for t in item['tasks'].values() if t['id']}
    for code, item in state['symbols'].items():
        for task in item['tasks'].values():
            if task['finished'] or not task['id']:
                continue
            order = orders.get(task['id'])
            if order is None:
                continue
            status, filled = getattr(order, 'status', None), getattr(order, 'filled', None)
            if getattr(order, 'security', None) != code or getattr(order, 'action', None) != 'close' or getattr(order, 'pIndex', None) != 0 or not isinstance(filled, Integral) or isinstance(filled, bool) or not 0 <= filled <= task['quantity'] or not isinstance(status, Integral) or isinstance(status, bool) or status not in range(1, 10):
                print(f'{code}委托身份或状态未知，等待核对，不重试')
                continue
            if status in (3, 7, 8, 9):
                task.update(finished=True, filled=int(filled))
                print(f'{code}委托结束，成交{filled}股，不自动补单')
    clock = context.current_dt.strftime('%H:%M:%S')
    if not ('09:30:00' <= clock < '11:30:00' or '13:00:00' <= clock < '14:57:00'):
        return
    quotes, day = zlt.get_current_data(), context.current_dt.date().isoformat()
    daily = settings['trigger_basis'] == 'previous_close'
    for code, position in account.positions.items():
        if settings['scope']['mode'] == 'specified' and code not in settings['scope']['symbols']:
            continue
        total, available = position.total_amount, position.closeable_amount
        if any(not isinstance(v, Real) or isinstance(v, bool) or not math.isfinite(v) for v in (total, available)) or not 0 <= available <= total or int(available) != available or total <= 0:
            continue
        try:
            quote = quotes[code]
            price, basis = quote.last_price, quote.pre_close if daily else position.avg_cost
            if _is_paused(quote.paused) or any(not isinstance(v, Real) or isinstance(v, bool) or not math.isfinite(v) or v <= 0 for v in (price, basis)):
                continue
        except (KeyError, AttributeError, TypeError, ValueError):
            continue
        item = state['symbols'].setdefault(code, {'trigger': None, 'tasks': {}})
        if daily and not item['tasks'] and item.get('day') != day:
            item.update(trigger=None, day=day)
        if item['trigger'] is None:
            p, b = Decimal(str(price)), Decimal(str(basis))
            reason = None
            if settings['stop_loss_enabled'] and p <= b * (1 - Decimal(str(settings['stop_loss_pct'])) / 100):
                reason = '当日下跌' if daily else '止损'
            elif settings['take_profit_enabled'] and p >= b * (1 + Decimal(str(settings['take_profit_pct'])) / 100):
                reason = '当日上涨' if daily else '止盈'
            if reason:
                item['trigger'] = {'reason': reason, 'cost': float(basis), 'price': float(price)}
                print(f'{code}条件触发：{reason}，基准{basis:.4f}，最新{price:.4f}，变化{(price / basis - 1) * 100:.4f}%')
        if item['trigger'] is None or item['tasks'] or available <= 0:
            continue
        if settings['order_type'] == 'market' and code.startswith(('sh688', 'sh689')):
            if not item.get('warned_protection'):
                print(f'{code}市价卖出需保护价，本模板跳过，请配置指定股票限价单')
                item['warned_protection'] = True
            continue
        if any(o.security == code and o.status in (1, 2, 5, 6) for o in orders.values()):
            continue
        quantity = int(available)
        task = {'id': None, 'day': day, 'quantity': quantity, 'finished': False, 'filled': 0}
        item['tasks']['exit'] = task
        try:
            style = zlt.MarketOrderStyle(0) if settings['order_type'] == 'market' else zlt.LimitOrderStyle(settings['limit_prices'][code])
            oid = zlt.order(code, -quantity, style=style, pindex=0, remark='固定阈值条件卖出')
            if not isinstance(oid, str) or not oid.strip() or oid in orders or oid in known_ids:
                raise RuntimeError('未获得可靠委托号')
            task['id'] = oid
            known_ids.add(oid)
            label = '市价单' if settings['order_type'] == 'market' else f"限价单{settings['limit_prices'][code]}元"
            print(f'{code}已提交卖出{quantity}股，{label}，委托号{oid}')
        except Exception as exc:
            print(f'{code}提交结果未知：{exc}；本轮禁止重试，其他股票独立处理')


def handle_data(context, data):
    """仅历史演示按配置真实买入准备初仓，受资金、撮合和T+1约束。"""
    global demo_seeded
    # 演示初仓只在历史撮合中生成；仿真和实盘使用账户实际持仓。
    if context.run_params.type != 'simple_backtest':
        return
    if demo_seeded:
        return
    demo_seeded = True
    for item in settings['simulation']['positions']:
        code = item['symbol']
        position = context.portfolios[0].positions.get(code)
        if position and position.total_amount > 0:
            continue
        try:
            quote = zlt.get_current_data()[code]
            price = quote.high_limit
            if _is_paused(quote.paused) or not isinstance(price, Real) or isinstance(price, bool) or not math.isfinite(price) or price <= 0:
                raise ValueError('初仓行情无效')
            oid = zlt.order(code, item['quantity'], style=zlt.LimitOrderStyle(float(price)), pindex=0, remark='仅历史演示初仓')
            if not isinstance(oid, str) or not oid.strip():
                raise RuntimeError('模拟初仓未取得可靠委托号')
            print(f"演示初仓已提交：{code}，{item['quantity']}股，委托号{oid}")
        except Exception as exc:
            print(f'{code}演示初仓结果未知：{exc}；不重试')


if __name__ == '__main__':
    zlt.run_main()

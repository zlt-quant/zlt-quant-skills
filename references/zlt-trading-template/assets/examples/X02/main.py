"""定时交易历史演示：在提交窗口内每交易日每股只提交一次。"""
import json
import math
import re
from pathlib import Path
from numbers import Real, Integral
from decimal import Decimal
from datetime import date, time
import zltquant as zlt

settings, tasks, demo_seeded = {}, {}, False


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
    """严格验证页面输出参数，拒绝重复股票和隐式数值转换。"""
    if not isinstance(cfg, dict):
        raise ValueError('配置须为对象')
    if type(cfg.get('version')) is not int or cfg['version'] != 2:
        raise ValueError('请使用版本2的定时设置页重新配置')
    direction, scope, order_type = cfg.get('direction'), cfg.get('scope'), cfg.get('order_type')
    if direction not in ('buy', 'sell') or scope not in ('specified', 'all_positions') or order_type not in ('market', 'limit'):
        raise ValueError('交易方向、股票范围或委托类型无效')
    if scope == 'all_positions' and (direction != 'sell' or order_type != 'market'):
        raise ValueError('全部持仓仅支持市价卖出')
    if type(cfg.get('check_interval_seconds')) is not int or cfg['check_interval_seconds'] not in (3, 5):
        raise ValueError('检查间隔须为3或5秒')
    rows = cfg.get('orders')
    if not isinstance(rows, list) or (scope == 'specified' and not 1 <= len(rows) <= 50) or (scope == 'all_positions' and rows):
        raise ValueError('指定股票须填写1至50项；全部持仓不填写清单')
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError('交易清单行须为对象')
        code = row.get('symbol')
        if not isinstance(code, str) or not re.fullmatch(r'(sh|sz)[0-9]{6}', code) or code in seen:
            raise ValueError('股票代码格式错误或重复')
        seen.add(code)
        quantity = row.get('quantity')
        if 'side' in row:
            raise ValueError('买卖方向统一在清单上方设置')
        if type(quantity) is not int or not 0 <= quantity <= 2147483647 or (direction == 'buy' and quantity == 0):
            raise ValueError('买入股数须为正整数，卖出股数须为非负整数')
        if order_type == 'limit':
            price = row.get('price')
            if type(price) not in (int, float) or not math.isfinite(price) or price <= 0 or Decimal(str(price)).as_tuple().exponent < -2:
                raise ValueError('股票限价须为正数，最多两位小数，不自动改变委托价格')
        elif 'price' in row:
            raise ValueError('市价单不填写委托价格')
        if order_type == 'market' and code.startswith(('sh688', 'sh689')):
            raise ValueError('科创板市价单需要保护价，当前页面请使用限价单')
    simulation = cfg.get('simulation', {})
    if not isinstance(simulation, dict):
        raise ValueError('模拟设置须为对象')
    cash = simulation.get('initial_cash')
    if type(cash) not in (int, float) or not math.isfinite(cash) or cash <= 0:
        raise ValueError('模拟资金须为有限正数')
    positions = simulation.get('positions')
    if not isinstance(positions, list) or len(positions) > 50:
        raise ValueError('模拟仓位最多50只')
    seen = set()
    for row in positions:
        if not isinstance(row, dict):
            raise ValueError('模拟仓位行须为对象')
        code, quantity = row.get('symbol'), row.get('quantity')
        if not isinstance(code, str) or not re.fullmatch(r'(sh|sz)[0-9]{6}', code) or code in seen:
            raise ValueError('模拟仓位代码错误或重复')
        seen.add(code)
        if type(quantity) is not int or quantity <= 0:
            raise ValueError('模拟仓位股数须为正整数')
    schedule = cfg.get('schedule')
    if not isinstance(schedule, dict) or schedule.get('mode') not in ('once', 'daily'):
        raise ValueError('请选择单次执行或每个交易日执行')
    try:
        start, end = schedule['time'], schedule['deadline']
        if not all(isinstance(x, str) and re.fullmatch(r'[0-9]{2}:[0-9]{2}:[0-9]{2}', x) for x in (start, end)):
            raise ValueError('时间须为时分秒格式')
        time.fromisoformat(start)
        time.fromisoformat(end)
        if start >= end:
            raise ValueError('截止时间须晚于开始时间，不支持跨日窗口')
        if schedule['mode'] == 'once':
            day = schedule['date']
            if not isinstance(day, str) or date.fromisoformat(day).isoformat() != day:
                raise ValueError('执行日期格式错误')
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError('执行日期或提交窗口无效') from exc
    return cfg


def initialize(context):
    """登记秒级回调；每次人工启动清空本轮内存记录。"""
    global settings, tasks, demo_seeded
    settings = validate_settings(json.loads(Path(__file__).with_name('settings.json').read_text(encoding='utf-8-sig')))
    tasks, demo_seeded = {}, False
    interval = settings['check_interval_seconds']
    zlt.run_interval(check_orders, seconds=interval)
    print(f'定时演示已登记秒级检查：每{interval}秒')


def check_orders(context):
    """先独立查询全部已发委托，再对未提交股票尝试一次。"""
    accounts = list(context.portfolios)
    if len(accounts) != 1 or accounts[0].pindex != 0 or accounts[0].type_code != 1 or not accounts[0].account_id:
        raise ValueError('仅支持一个身份完整的普通股票账户')
    account = accounts[0]
    orders = zlt.get_orders()
    day = context.current_dt.date().isoformat()
    for task in tasks.values():
        if task['account'] != account.account_id:
            raise ValueError('账户身份发生变化')
        if task['finished'] or not task['id']:
            continue
        order = orders.get(task['id'])
        if order is None:
            continue
        status, pindex = getattr(order, 'status', None), getattr(order, 'pIndex', None)
        if (getattr(order, 'security', None) != task['symbol']
                or not isinstance(status, Integral) or isinstance(status, bool) or status not in range(1, 10)
                or not isinstance(pindex, Integral) or isinstance(pindex, bool) or pindex != 0
                or getattr(order, 'action', None) != task['action']):
            task['result'] = 'unknown'
            print(f"{task['symbol']}委托身份或状态未知，等待人工核对")
            continue
        filled = getattr(order, 'filled', None)
        if not isinstance(filled, Integral) or isinstance(filled, bool) or not 0 <= filled <= task['quantity']:
            task['result'] = 'unknown'
            print(f"{task['symbol']}成交数量异常，等待人工核对")
            continue
        task['filled'] = filled
        if order.status in (3, 7, 8, 9):
            task.update(finished=True, result='terminal', status=order.status)
            print(f"{task['symbol']}委托结束，状态{order.status}，成交{filled}股，不自动补单")
    clock = context.current_dt.strftime('%H:%M:%S')
    if not ('09:30:00' <= clock < '11:30:00' or '13:00:00' <= clock < '14:57:00'):
        return
    # 先对账再判断窗口；前日未决委托不盲目创建次日新任务。
    if any(not task['finished'] and task['day'] != day for task in tasks.values()):
        return
    schedule = settings['schedule']
    if schedule['mode'] == 'once' and day != schedule['date']:
        return
    if not schedule['time'] <= clock < schedule['deadline']:
        return
    quotes = zlt.get_current_data()
    rows = settings['orders']
    if settings['scope'] == 'all_positions':
        rows = [{'symbol': code, 'quantity': 0} for code in account.positions]
    direction = settings['direction']
    for row in rows:
        code = row['symbol']
        task_key = day + ':' + code
        if task_key in tasks or any(o.security == code and o.status in (1, 2, 5, 6) for o in orders.values()):
            continue
        try:
            quote = quotes[code]
            price = quote.last_price
            if _is_paused(quote.paused) or not isinstance(price, Real) or isinstance(price, bool) or not math.isfinite(price) or price <= 0:
                continue
            quantity = row['quantity']
            if settings['order_type'] == 'market' and code.startswith(('sh688', 'sh689')):
                raise ValueError('科创板市价单缺少保护价，本模板不自动提交')
            if direction == 'sell':
                position = account.positions.get(code)
                available = position.closeable_amount if position else 0
                if not isinstance(available, Real) or isinstance(available, bool) or not math.isfinite(available) or available < 0 or int(available) != available:
                    raise ValueError('可卖股数无效')
                quantity = int(available) if quantity == 0 else min(quantity, int(available))
            if quantity <= 0:
                continue
        except Exception as exc:
            print(f'{code}暂不能提交：{exc}')
            continue
        task = {'symbol': code, 'id': None, 'day': day, 'account': account.account_id,
                'quantity': quantity, 'action': 'open' if direction == 'buy' else 'close', 'finished': False, 'filled': 0, 'result': 'unknown'}
        tasks[task_key] = task
        try:
            style = zlt.MarketOrderStyle(0) if settings['order_type'] == 'market' else zlt.LimitOrderStyle(row['price'])
            oid = zlt.order(code, quantity if direction == 'buy' else -quantity, style=style, pindex=0, remark='定时交易演示')
            if not isinstance(oid, str) or not oid.strip() or oid in orders or any(t is not task and t['id'] == oid for t in tasks.values()):
                raise RuntimeError('未获得可靠委托号')
            task.update(id=oid, result='pending')
            label = '市价单' if settings['order_type'] == 'market' else f"限价单{row['price']}元"
            print(f'{code}已提交{"买入" if direction == "buy" else "卖出"}，{quantity}股，{label}，委托号{oid}')
        except Exception as exc:
            print(f'{code}提交结果未知：{exc}；本轮禁止重试，请人工核对')


def handle_data(context, data):
    """仅历史演示按配置真实买入准备初仓，已有持仓跳过。"""
    global demo_seeded
    # 演示初仓只在历史撮合中生成；仿真和实盘使用账户实际持仓。
    if context.run_params.type != 'simple_backtest':
        return
    if demo_seeded:
        return
    demo_seeded = True
    for row in settings['simulation']['positions']:
        code = row['symbol']
        position = context.portfolios[0].positions.get(code)
        if position and position.total_amount > 0:
            continue
        try:
            quote = zlt.get_current_data()[code]
            price = quote.high_limit
            if _is_paused(quote.paused) or not isinstance(price, Real) or isinstance(price, bool) or not math.isfinite(price) or price <= 0:
                raise ValueError('初仓行情无效或停牌')
            oid = zlt.order(code, row['quantity'], style=zlt.LimitOrderStyle(price), pindex=0, remark='仅历史演示初仓')
            if not isinstance(oid, str) or not oid.strip():
                raise RuntimeError('初仓未取得可靠委托号')
            print(f'{code}演示初仓已提交，{row["quantity"]}股，委托号{oid}')
        except Exception as exc:
            print(f'{code}演示初仓准备失败或结果未知：{exc}；不重试')


if __name__ == '__main__':
    zlt.run_main()

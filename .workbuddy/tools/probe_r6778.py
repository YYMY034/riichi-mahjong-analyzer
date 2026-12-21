import importlib.util
import io
import os
import sys
import tempfile
import time
import types

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', write_through=True)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, '.workbuddy', 'tools'))

import lag_reader as LR

FAILS = []


def chk(name, cond, detail=''):
    print('  [%s] %s%s' % ('PASS' if cond else 'FAIL', name,
                           ('  → ' + str(detail)) if detail else ''))
    if not cond:
        FAILS.append(name)


def load_main():
    spec = importlib.util.spec_from_file_location(
        'main_r6778', os.path.join(ROOT, '日麻记牌器增强版.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def delay_probe(mod):
    G = mod.CompleteMahjongRecordEnhancedGUI
    g = object.__new__(G)
    old_env = os.environ.get('ZSMJ_HUMAN_DELAY')
    os.environ.pop('ZSMJ_HUMAN_DELAY', None)
    mod.HUMAN_DELAY_ENABLED = True

    def samples(fn, n=200):
        return [fn() for _ in range(n)]

    def inrange(vals, lo, hi):
        return all(lo <= v <= hi for v in vals)

    fast = samples(lambda: g._compute_human_delay_ms('play', q_gap=2.0))
    chk('D1 明牌快切 550–1150ms', inrange(fast, 550, 1150), (min(fast), max(fast)))
    reg = samples(lambda: g._compute_human_delay_ms('play', q_gap=0.6))
    chk('D2 常规 950–1850ms', inrange(reg, 950, 1850), (min(reg), max(reg)))
    none_reg = samples(lambda: g._compute_human_delay_ms('play', q_gap=None))
    chk('D3 无Q差 950–1850ms', inrange(none_reg, 950, 1850), (min(none_reg), max(none_reg)))
    crit = samples(lambda: g._compute_human_delay_ms('play', q_gap=0.1))
    chk('D4 临界 1800–3200ms', inrange(crit, 1800, 3200), (min(crit), max(crit)))
    crit_ri = samples(lambda: g._compute_human_delay_ms(
        'play', q_gap=0.5, opp_riichi=True))
    chk('D5 对手立直 q_gap=0.5 ⇒ 1800–3200ms',
        inrange(crit_ri, 1800, 3200), (min(crit_ri), max(crit_ri)))
    reg_ri = samples(lambda: g._compute_human_delay_ms(
        'play', q_gap=1.0, opp_riichi=True))
    chk('D6 对手立直 q_gap=1.0 ⇒ 950–1850ms',
        inrange(reg_ri, 950, 1850), (min(reg_ri), max(reg_ri)))
    fast_ri = samples(lambda: g._compute_human_delay_ms(
        'play', q_gap=2.0, opp_riichi=True))
    chk('D7 对手立直压制明牌快切 ⇒ 仍走常规 950–1850ms',
        inrange(fast_ri, 950, 1850), (min(fast_ri), max(fast_ri)))
    post = samples(lambda: g._compute_human_delay_ms(
        'play', post_replay=True, q_gap=0.1))
    chk('D8 post_replay 强制 400–650ms', inrange(post, 400, 650), (min(post), max(post)))
    tsumo = samples(lambda: g._compute_human_delay_ms('riichi_tsumogiri'))
    chk('D9 立直摸切 420–850ms', inrange(tsumo, 420, 850), (min(tsumo), max(tsumo)))
    meld = samples(lambda: g._compute_human_delay_ms('meld'))
    chk('D10 副露 650–1350ms', inrange(meld, 650, 1350), (min(meld), max(meld)))
    riichi = samples(lambda: g._compute_human_delay_ms('riichi'))
    chk('D11 立直 1000–2100ms', inrange(riichi, 1000, 2100), (min(riichi), max(riichi)))
    chk('D12 hora 不拖延', g._compute_human_delay_ms('hora') == 0)

    g._human_long_think_used_ms = 6000
    capped = samples(lambda: g._compute_human_delay_ms('play', q_gap=0.1))
    chk('D13 思考池透支保护 ⇒ 临界回落 950–1850ms',
        inrange(capped, 950, 1850), (min(capped), max(capped)))
    g._human_long_think_used_ms = 0
    all_vals = fast + reg + crit + post + tsumo + meld + riichi
    chk('D14 单手硬上限 <= 3400ms', max(all_vals) <= 3400, max(all_vals))

    mod.HUMAN_DELAY_ENABLED = False
    vals = [g._compute_human_delay_ms('play', q_gap=0.1) for _ in range(5)]
    chk('D15 HUMAN_DELAY=0 精确回退 1000ms',
        vals == [mod._AUTO_DELAY_MS] * 5, vals)
    mod.HUMAN_DELAY_ENABLED = True
    os.environ['ZSMJ_HUMAN_DELAY'] = '0'
    vals2 = [g._compute_human_delay_ms('play', q_gap=0.1) for _ in range(5)]
    chk('D16 env HUMAN_DELAY=0 精确回退 1000ms',
        vals2 == [mod._AUTO_DELAY_MS] * 5, vals2)
    os.environ.pop('ZSMJ_HUMAN_DELAY', None)

    g._human_long_think_used_ms = 0
    g._human_long_think_count = 0
    g._record_human_delay(2000)
    g._record_human_delay(1000)
    chk('D17 长思考计数/预算只累计 >=1800ms',
        g._human_long_think_count == 1 and g._human_long_think_used_ms == 2000,
        (g._human_long_think_count, g._human_long_think_used_ms))
    chk('D18 q_gap 提取',
        g._ako_q_gap([{'score': 1.0}, {'score': 0.4}]) == 0.6
        and g._ako_q_gap([{'score': 1.0}]) is None
        and g._ako_q_gap(None) is None)
    g2 = object.__new__(G)
    g2._ako_on = True
    g2._ako_pending = True
    g2._ako_kan_verdict = 'unset'
    g2._ako_timeout_n = 0
    g2._ako_answer = None
    g2._ako_ask = lambda ranked=False: {
        'pai': '1m', 'reach': False,
        'ranked': [{'score': 0.5}, {'score': 0.4}]}
    g2._ako_kill_pipe = lambda: None
    old_live = mod.AKOCHAN_LIVE
    mod.AKOCHAN_LIVE = True
    cn = g2._ako_take_answer()
    chk('D19 _ako_take_answer 写入 q_gap',
        cn == '1万' and abs(float(g2._ako_answer.get('q_gap')) - 0.1) < 1e-9,
        (cn, g2._ako_answer))
    mod.AKOCHAN_LIVE = old_live
    if old_env is not None:
        os.environ['ZSMJ_HUMAN_DELAY'] = old_env
    mod.HUMAN_DELAY_ENABLED = True


class FakeIC:
    def __init__(self, seq=123):
        self.seq = seq
        self.calls = []

    def reload_page_for_resync(self, min_interval=20.0):
        self.calls.append(min_interval)
        return self.seq


class FakeGS:
    current_hand = []


def mk_gui(mod, ic):
    G = mod.CompleteMahjongRecordEnhancedGUI
    g = object.__new__(G)
    now = time.time()
    g._auto_match_enabled = True
    g._in_game = False
    g._game_end_ts = now - 30
    g._last_page_load_ts = now - 43 * 60
    g._last_preempt_reload_ts = 0.0
    g._page_refresh_pending_ts = 0.0
    g.majsoul_interceptor = ic
    g.majsoul_game_state = FakeGS()
    g._logs = []
    g._auto_diag_throttle = lambda *a, **k: None
    g._update_work_log = lambda m: g._logs.append(m)
    return g


def preempt_probe(mod):
    os.environ.pop('ZSMJ_PREEMPT_RELOAD_MIN', None)
    mod.PREEMPT_RELOAD_MIN = 42.0
    G = mod.CompleteMahjongRecordEnhancedGUI
    g = mk_gui(mod, FakeIC())
    chk('R1 满42分钟且空闲 ⇒ 触发刷新并置 pending',
        g._maybe_preempt_reload() is True
        and len(g.majsoul_interceptor.calls) == 1
        and g._page_refresh_pending_ts > 0
        and any('预防性局间刷新' in m for m in g._logs),
        (g.majsoul_interceptor.calls, g._page_refresh_pending_ts, g._logs))
    ic = FakeIC()
    g = mk_gui(mod, ic)
    g._in_game = True
    chk('R2 局中绝不触发', g._maybe_preempt_reload() is False and not ic.calls)
    g = mk_gui(mod, FakeIC())
    g._game_end_ts = time.time() - 10
    chk('R3 game_end < 25s 不触发', g._maybe_preempt_reload() is False
        and not g.majsoul_interceptor.calls)
    g = mk_gui(mod, FakeIC())
    g._last_page_load_ts = time.time() - 10 * 60
    chk('R4 页面未满42分钟不触发', g._maybe_preempt_reload() is False)
    g = mk_gui(mod, FakeIC())
    g._last_preempt_reload_ts = time.time() - 300
    chk('R5 距上次主动刷新不足10分钟不触发', g._maybe_preempt_reload() is False)
    g = mk_gui(mod, FakeIC())
    g._auto_match_enabled = False
    chk('R6 自动匹配关不触发', g._maybe_preempt_reload() is False)
    g = mk_gui(mod, FakeIC())
    g.majsoul_game_state.current_hand = ['1m'] * 13
    chk('R7 仍有13张手牌不触发', g._maybe_preempt_reload() is False)
    os.environ['ZSMJ_PREEMPT_RELOAD_MIN'] = '0'
    g = mk_gui(mod, FakeIC())
    chk('R8 ZSMJ_PREEMPT_RELOAD_MIN=0 关闭', g._maybe_preempt_reload() is False)
    os.environ.pop('ZSMJ_PREEMPT_RELOAD_MIN', None)
    g = mk_gui(mod, FakeIC())
    called = []
    g._reconnect_heartbeat = lambda: None
    g._reconnect_watchdog = lambda: None
    g._maybe_preempt_reload = lambda: True
    g._maybe_auto_match = lambda: called.append('match')
    g._schedule_auto_match_tick = lambda: None
    g._auto_match_tick()
    chk('R9 tick 触发刷新后跳过本轮匹配', called == [], called)


def mk_reader(tmp):
    evs = []
    r = LR.LagReader(log_dir=tmp, notify=lambda rec, msg, show: evs.append((rec, msg, show)))
    return r, evs


def base_round(r, tiles, my_seat=0, doras=()):
    r.feed({'type': 'new_round', 'my_seat': my_seat, 'tiles': list(tiles),
            'doras': list(doras), 'bakaze': 'E', 'kyoku': 1, 'honba': 0,
            'left_tile_count': 70})


def lag_cycle(r, dseat, tile, dt, op_types=(), t0=None):
    t0 = time.time() if t0 is None else t0
    ns = (dseat + 1) % 4
    r.feed({'type': 'discard', 'seat': dseat, 'tile': tile, 'ws_ts': t0,
            'op_types': list(op_types), 'is_replay': False})
    return r.feed({'type': 'deal', 'seat': ns, 'tile': '', 'ws_ts': t0 + dt,
                   'left_tile_count': 60, 'is_replay': False})


def lag_probe():
    tmp = tempfile.mkdtemp(prefix='lag_r6778_')
    tiles = ['1m', '2m', '3m', '4p', '5p', '6p', '7s', '8s', '9s', 'E', 'E', 'E', 'P']
    r, evs = mk_reader(tmp)
    base_round(r, tiles)
    h = lag_cycle(r, 0, '1m', 2.2, op_types=[])
    chk('L1 自出牌 ⇒ 无 pending/无记录',
        h is None and len(evs) == 0 and r.pending is None, (h, evs, r.pending))
    r, evs = mk_reader(tmp)
    base_round(r, tiles, doras=['1m'])
    h = lag_cycle(r, 1, '1m', 2.6)
    chk('L2 2.5–3.5s ⇒ conf=low_conf 且不推浮窗',
        h is not None and h.get('conf') == 'low_conf'
        and h.get('low_conf') is True and len(evs) == 1 and evs[0][2] is False,
        (h, evs))
    r, evs = mk_reader(tmp)
    base_round(r, ['1m', '2m', '3m', '4p', '5p', '6p', '7s', '8s', '9s',
                   'E', 'S', 'P', 'N'])
    h = lag_cycle(r, 1, 'E', 2.2)
    chk('L3 seen==2 B1_pon ⇒ conf=low_conf 且不推浮窗/不进危险表',
        h is not None and h.get('kind') == 'B1_pon'
        and h.get('conf') == 'low_conf' and evs and evs[0][2] is False
        and 'E' not in r.assist_dangers(), (h, evs, r.assist_dangers()))
    r, evs = mk_reader(tmp)
    base_round(r, tiles, doras=['1m'])
    h = lag_cycle(r, 1, '1m', 2.2)
    chk('L4 A dt<2.5 ⇒ conf=high 且推浮窗',
        h is not None and h.get('conf') == 'high'
        and evs and evs[0][2] is True, (h, evs))
    r, evs = mk_reader(tmp)
    base_round(r, ['1m', '2m', '3m', '4p', '5p', '6p', '7s', '8s', '9s',
                   'E', 'S', 'P', 'N'])
    h = lag_cycle(r, 1, 'W', 2.2)
    chk('L5 seen==1 B1_or dt<2.5 ⇒ conf=high 且进危险表',
        h is not None and h.get('conf') == 'high'
        and 'W' in r.assist_dangers() and evs and evs[0][2] is True,
        (h, r.assist_dangers(), evs))
    r, evs = mk_reader(tmp)
    base_round(r, tiles, doras=['1m'])
    h = lag_cycle(r, 1, '1m', 3.6)
    chk('L6 dt>=3.5 ⇒ conf=high', h is not None and h.get('conf') == 'high', h)
    r, evs = mk_reader(tmp)
    base_round(r, ['1m', '2m', '3m', '4p', '5p', '6p', '7s', '8s', '9s',
                   'E', 'E', 'E', 'P'])
    h = lag_cycle(r, 1, 'E', 2.2)
    chk('L7 C 类 ⇒ conf=low_conf 且不推浮窗',
        h is not None and h.get('conf') == 'low_conf'
        and evs and evs[0][2] is False, (h, evs))
    r, evs = mk_reader(tmp)
    base_round(r, tiles)
    h = lag_cycle(r, 1, '5p', 2.2)
    chk('L8 D 类 ⇒ conf=none', h is not None and h.get('conf') == 'none', h)


def main():
    print('== A. 拟人思考延迟 ==')
    mod = load_main()
    delay_probe(mod)
    print('== B. 局间预防性刷新 ==')
    preempt_probe(mod)
    print('== C. lag_reader 置信分级 ==')
    lag_probe()
    print('\nPROBE_R6778:', 'ALL PASS' if not FAILS else
          '%d FAILED: %s' % (len(FAILS), FAILS))
    sys.exit(0 if not FAILS else 1)


if __name__ == '__main__':
    main()

"""【r56.82 诊断】吃/碰近路（_pot_near）为何在 R6 场景未置位

复现 R6（H_R5 吃 4m），逐项打印裁决链关键中间量：
  - before/after 的 routes / potential / shanten
  - 近路判据 _is_step1 的命中情况
  - 张数守门 (13-3n / 12-3n) 与实际 len(_rest) 的差距
  - 听牌校验 _locked_shanten_core 的返回值

用法：python dbg_r5682_pot_near.py [源码路径]
"""
import importlib.util
import os
import sys
import tkinter as tk

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = (sys.argv[1].strip() if len(sys.argv) > 1 and sys.argv[1].strip()
       else os.path.join(ROOT, '日麻记牌器增强版.py'))
sys.path.insert(0, os.path.dirname(os.path.abspath(SRC)))
spec = importlib.util.spec_from_file_location('mj_dbg_r5682', SRC)
CUR = importlib.util.module_from_spec(spec)
sys.modules['mj_dbg_r5682'] = CUR
spec.loader.exec_module(CUR)

CUR.auto_diag = lambda msg, tag='AUTO': None
MT = CUR.MahjongTile


class MockTM:
    wind_names = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}
    player_wind = '东'

    def get_my_position(self):
        return 'east'

    def get_relative_positions(self):
        return {'self': 'east', 'next': 'south',
                'opposite': 'west', 'prev': 'north'}


g = CUR.CompleteMahjongRecordEnhancedGUI.__new__(
    CUR.CompleteMahjongRecordEnhancedGUI)
g.root = tk.Tk()
g.root.withdraw()
g.turn_manager = MockTM()
g.round_wind_var = tk.StringVar(value='东')
g.player_wind_var = tk.StringVar(value='东')
g.is_dealer_var = tk.BooleanVar(value=False)
g.player_hands = {}
g.player_melds = {}
g.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
g.current_dora_indicators = []
g.tiles_left = 60


def mk(s, v):
    return MT(s, v)


H_R5 = [mk('man', 2), mk('man', 3), mk('man', 5), mk('man', 6),
        mk('pin', 7), mk('pin', 8), mk('sou', 2), mk('sou', 3),
        mk('sou', 4), mk('sou', 5), mk('sou', 5), mk('pin', 9),
        mk('honor', 1), mk('honor', 1)]

print('H_R5 张数 =', len(H_R5))

# ---- 吃 4m（用 3m+5m）后的模拟态 ----
sim_hand = list(H_R5)
for ct in (mk('man', 3), mk('man', 5)):
    sim_hand.remove(ct)
sim_melds = [{'tiles': [mk('man', 3), mk('man', 4), mk('man', 5)],
              'type': 'chi', 'is_ankan': False}]
print('sim_hand 张数 =', len(sim_hand), ' 副露数 =', len(sim_melds))
print('总张数 =', len(sim_hand) + 3 * len(sim_melds))

before = g._open_hand_yaku_routes(H_R5, [], known_used={})
after = g._open_hand_yaku_routes(sim_hand, sim_melds, known_used={})
print()
print('before.routes   =', before.get('routes'))
print('before.potential=', before.get('potential'))
print('before.shanten  =', before.get('shanten'))
print('after.routes    =', after.get('routes'))
print('after.potential =', after.get('potential'))
print('after.shanten   =', after.get('shanten'))

# ---- 手工复刻近路判据 ----
print()
print('=== 近路判据逐项复刻 ===')
for _n, _d in (after.get('potential') or []):
    _is_step1 = ('打掉即成' in _d) or ('差1张成刻' in _d)
    _is_step2 = (not _is_step1) and ('两巡内可成' in _d)
    print(f'  potential={_n!r} desc={_d!r} step1={_is_step1} step2={_is_step2}')
    if not (_is_step1 or _is_step2):
        print('    → 跳过（远景）')
        continue
    if '非幺九' in _d:
        _rm = [t for t in sim_hand
               if not (t.suit == 'honor' or t.value in (1, 2, 3, 7, 8, 9))]
    elif '另色' in _d:
        from collections import Counter
        _cnt_s = Counter(t.suit for t in sim_hand)
        _main_s = max(_cnt_s, key=lambda c: _cnt_s[c])
        _rm = [t for t in sim_hand if t.suit != _main_s]
    elif '差1张成刻' in _d:
        _rm = list(sim_hand)
    else:
        _rm = [t for t in sim_hand if t.is_yaochu()]
    if _is_step1:
        if '差1张成刻' in _d:
            _rm_one = list(_rm)
        else:
            if len(_rm) != 1:
                print(f'    → _rm 长度 {len(_rm)} ≠ 1，跳过')
                continue
            _rm_one = [_rm[0]]
    else:
        if len(_rm) != 2:
            print(f'    → _rm 长度 {len(_rm)} ≠ 2，跳过')
            continue
        _rm_one = list(_rm)

    _lk = [list(m.get('tiles', []))[:3] for m in sim_melds]
    _lk = [x for x in _lk if len(x) == 3]
    _n_m2 = len(_lk)
    print(f'    _rm_one 张数={len(_rm_one)}  _n_m2={_n_m2}')
    print(f'    张数守门允许值 = (13-3n, 12-3n) = '
          f'({13 - 3 * _n_m2}, {12 - 3 * _n_m2})')
    _ok_any = False
    for _pick in _rm_one:
        _rest = list(sim_hand)
        _rest.remove(_pick)
        _gate = (len(_rest) in (13 - 3 * _n_m2, 12 - 3 * _n_m2))
        if _lk:
            _sh = g._locked_shanten_core(g._hand_to_counts(_rest), _n_m2)
            _ok1 = _gate and _sh <= 0
        else:
            _sh = g._calculate_precise_shanten(_rest)
            _ok1 = _gate and _sh <= 0
        if not _gate:
            print(f'    丢弃 {_pick}: len(_rest)={len(_rest)} '
                  f'← 张数守门拦截（shanten={_sh}）')
            continue
        print(f'    丢弃 {_pick}: len(_rest)={len(_rest)} shanten={_sh} '
              f'ok1={_ok1}')
        if _ok1:
            _ok_any = True
            break
    print(f'    ⇒ _pot_near 命中 = {_ok_any}')

print()
print('=== 实际裁决 tips ===')
tips = g._meld_yaku_tips(H_R5, [], mk('man', 4), 'chi',
                         [mk('man', 3), mk('man', 5)])
for t in tips:
    print('   ', t)
print('verdict =', repr(g._meld_verdict(tips, 'chi')))


def _legal_case(tag, drop):
    """合法吃牌态:别家出牌时暗手 = 13 张(不是 14)。"""
    h13 = list(H_R5)
    h13.remove(drop)
    sim = list(h13)
    for ct in (mk('man', 3), mk('man', 5)):
        sim.remove(ct)
    melds = [{'tiles': [mk('man', 3), mk('man', 4), mk('man', 5)],
              'type': 'chi', 'is_ankan': False}]
    r = g._locked_shanten_core(g._hand_to_counts(sim), 1)
    print(f'--- {tag}: hand13={len(h13)} sim={len(sim)} '
          f'shanten(sim,1)={r}')
    tp = g._meld_yaku_tips(h13, [], mk('man', 4), 'chi',
                           [mk('man', 3), mk('man', 5)])
    print('    verdict =', repr(g._meld_verdict(tp, 'chi')))
    for t in tp:
        print('      ', t)


print()
print('=== 合法 13 张吃牌态对照 ===')
_legal_case('去掉 2m', mk('man', 2))
_legal_case('去掉 6m', mk('man', 6))

print()
print('=== S1b:门清多对子手 碰 3m 后的 routes/potential ===')
H_A = [mk('man', 3), mk('man', 3), mk('pin', 5), mk('pin', 5),
       mk('sou', 7), mk('sou', 7), mk('honor', 1), mk('honor', 1),
       mk('man', 2), mk('man', 4), mk('man', 6), mk('pin', 8), mk('pin', 9)]
_b = g._open_hand_yaku_routes(H_A, [])
print('before.dead=', _b['dead'], 'routes=', _b['routes'],
      'potential=', _b['potential'])
_sim = list(H_A)
_sim.remove(mk('man', 3))
_sim.remove(mk('man', 3))
_m = [{'tiles': [mk('man', 3), mk('man', 3), mk('man', 3)],
       'type': 'pon', 'is_ankan': False}]
_a = g._open_hand_yaku_routes(_sim, _m)
print('after.dead=', _a['dead'], 'routes=', _a['routes'],
      'potential=', _a['potential'])
print('after.yakuhai=', _a.get('yakuhai'), 'yahai_detail=',
      _a.get('yakuhai_detail'))
_kc_dbg = None
try:
    _kc_dbg = g._get_known_used_counter(g.turn_manager.get_my_position())
except Exception as _e:
    print('known_used 取用异常:', _e)
print('known_used 计数 =', dict(_kc_dbg) if _kc_dbg else _kc_dbg)
_tp = g._meld_yaku_tips(list(H_A), [], mk('man', 3), 'pon')
print('pon 3m verdict =', repr(g._meld_verdict(_tp, 'pon')))
for t in _tp:
    print('   ', t)

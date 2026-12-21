# -*- coding: utf-8 -*-
"""r64.00 探针：有效危险度只计“真威胁”对手（明显没听牌的不参与 max）。"""
import io
import os
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', write_through=True)
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
os.chdir(ROOT)
os.environ.setdefault('ZSMJ_NO_LOCK', '1')
FAILS = []


def chk(name, cond, detail=''):
    print('  [%s] %s%s' % ('PASS' if cond else 'FAIL', name,
                           ('  → ' + str(detail)) if detail else ''))
    if not cond:
        FAILS.append(name)


import bb_sim2                                            # noqa: E402
mod = bb_sim2.load_mod(None)
app = bb_sim2.BlackBox(mod, mod.CompleteMahjongRecordEnhancedGUI)
GUI = app.app
MT = mod.MahjongTile
G = mod.CompleteMahjongRecordEnhancedGUI
src = open(os.path.join(ROOT, '日麻记牌器增强版.py'), encoding='utf-8').read()

print('[S] 源码结构')
chk('S1 常量默认 85、回滚名', "ZSMJ_THREAT_OPP_MIN', '85'" in src
    and mod.THREAT_OPP_MIN == 85.0)
chk('S2 候选带 threat_opp_danger 字段', "'threat_opp_danger': dict(threat_opp_danger)" in src)
chk('S3 有效危险度优先过滤集', "_src = r.get('threat_opp_danger')" in src
    and "if _src is None:" in src)
chk('S4 缓存 helper 存在', 'def _threat_tp_of' in src)

T = lambda s, v: MT(s, v)                                # noqa: E731
D = G._danger_of_result

print('[U] _danger_of_result 单元')
c1 = {'danger_score': 2, 'opp_danger': {'east': 2, 'south': 8},
      'threat_opp_danger': {'east': 2, 'south': 8}}
chk('U1 全纳入（south 真威胁）= 8', D(c1, {'east'}) == 8)
c2 = {'danger_score': 2, 'opp_danger': {'east': 2, 'south': 8},
      'threat_opp_danger': {'east': 2}}
chk('U2 过滤掉没听牌的 south = 2（立直者 max 生效）', D(c2, {'east'}) == 2, D(c2, {'east'}))
c3 = {'danger_score': 2, 'opp_danger': {'east': 2, 'south': 8}}
chk('U3 无 threat_opp_danger ⇒ 回退旧口径 = 8', D(c3, {'east'}) == 8)
c4 = {'danger_score': 0, 'opp_danger': {'south': 8, 'west': 3},
      'threat_opp_danger': {'south': 8, 'west': 3}}
chk('U4 无人立直 ⇒ 仍取全场最大 = 8', D(c4, ()) == 8)
c5 = {'danger_score': 9, 'opp_danger': {'east': 9, 'south': 8},
      'threat_opp_danger': {'east': 9}}
chk('U5 立直者危险度以 danger_score 为准 = 9', D(c5, {'east'}) == 9)
c6 = {'danger_score': 2, 'opp_danger': {'east': 2, 'south': 8},
      'threat_opp_danger': {}}
chk('U6 过滤集为空 = 只算 danger_score = 2', D(c6, {'east'}) == 2)

print('[B] 真实评分路径：south 低听牌率 ⇒ 不进 threat 集；west 无信息 ⇒ 保守纳入')
for p in ('east', 'south', 'west', 'north'):
    GUI.public_discards[p] = []
    GUI.player_melds[p] = []
app._setup_seat('south', [T('man', 1), T('man', 2), T('man', 3),
                          T('pin', 4), T('pin', 5), T('pin', 6),
                          T('sou', 7), T('sou', 8), T('sou', 9),
                          T('man', 5), T('honor', 1), T('honor', 3),
                          T('pin', 2), T('pin', 8)],
                {p: [] for p in ('east', 'south', 'west', 'north')},
                {p: [] for p in ('east', 'south', 'west', 'north')}, None,
                ['east'], False)
GUI.riichi_players = {0}
GUI.current_dora_indicators = []
GUI.tiles_left = 40
GUI._last_candidates = []
_orig_tp = GUI._opponent_threat_tp
GUI._opponent_threat_tp = lambda pos: {'east': 100.0, 'north': 20.0, 'west': None}.get(pos)
GUI._threat_tp_cache = None
_orig_da = GUI._danger_against
GUI._danger_against = lambda tile, prof, known_ct=None, use_mc=True: {
    'east': 1, 'north': 7, 'west': 2}.get(prof.get('pos'), 1)
try:
    GUI._smart_discard_analysis_core()
finally:
    GUI._opponent_threat_tp = _orig_tp
    GUI._danger_against = _orig_da
cands = getattr(GUI, '_last_candidates', None) or []
chk('B1 候选都带 threat_opp_danger', bool(cands) and all('threat_opp_danger' in c for c in cands))
chk('B2 north(听牌率20%) 全部被过滤',
    all('north' not in (c.get('threat_opp_danger') or {}) for c in cands))
chk('B3 west(无信息) 仍然纳入', all('west' in (c.get('threat_opp_danger') or {}) for c in cands))
chk('B4 east(立直者) 纳入', all('east' in (c.get('threat_opp_danger') or {}) for c in cands))
chk('B5 有效危险度 <= 未过滤的 opp_danger 最大',
    all(D(c, {'east'}) <= max(int(v) for v in (c.get('opp_danger') or {1: 0}).values())
        for c in cands))
_oldsrc = mod.THREAT_OPP_MIN
try:
    mod.THREAT_OPP_MIN = 0.0
    GUI._opponent_threat_tp = lambda pos: {'east': 100.0, 'south': 20.0, 'west': None}.get(pos)
    GUI._threat_tp_cache = None
    GUI._danger_against = lambda tile, prof, known_ct=None, use_mc=True: {
        'east': 1, 'north': 7, 'west': 2}.get(prof.get('pos'), 1)
    GUI._last_candidates = []
    GUI._analysis_hand_snapshot = None
    GUI._last_hand_snapshot = None
    GUI._smart_discard_analysis_core()
    c0 = getattr(GUI, '_last_candidates', None) or []
    chk('B6 回滚(MAX=0) ⇒ north 重新纳入', bool(c0)
        and all('north' in (c.get('threat_opp_danger') or {}) for c in c0))
finally:
    mod.THREAT_OPP_MIN = _oldsrc
    GUI._opponent_threat_tp = _orig_tp
    GUI._danger_against = _orig_da

print()
if FAILS:
    print('FAILED %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('ALL PASS')

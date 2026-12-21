# -*- coding: utf-8 -*-
"""r58.99 探针：有人立直时，立直家待牌估计按「他牌河里同花色已切几张」重新分配花色权重。

  S   源码结构（默认开 / 系数表形状 / 挂载点在 _kanchan_fill 之后）
  U   _mc_flow_scale 纯函数：花色系数、总质量守恒、字牌不动、立直前口径、空表
  B   _mc_get_tables 行为：关 = 与改动前逐位一致（独立复算基准）；
      开 = 立直家各花色等比缩放、非立直家表不变、现物仍为 0、三麻不生效
  E   端到端：真实局面（12-05 11:29:42 牌型）开/关对照、[FINAL] 一致性、
      与 r58.98 同开时其契约仍成立
  P   回滚臂：开关关 = 无任何留痕、与基准同表

用法：ZSMJ_NO_LOCK=1 python -X utf8 .workbuddy/tools/probe_r5899_mc_flow.py
"""
import io
import os
import sys
import zlib
import random
from collections import Counter

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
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
GUI._MC_BUDGET_S = 600.0
MT = mod.MahjongTile
SEATS = ('east', 'south', 'west', 'north')


def T(s, v):
    return MT(s, v)


def tl(spec):
    out = []
    for x in spec.split():
        if x in '东南西北白发中':
            out.append(T('honor', '东南西北白发中'.index(x) + 1))
        else:
            out.append(T({'万': 'man', '筒': 'pin', '条': 'sou'}[x[-1]], int(x[0])))
    return out


def key(t):
    return (t.suit, t.value)


def set_on(v):
    mod.MC_FLOW_ON = bool(v)


def board(hand, rivers, riichi, marked=None, wall=30, dora=None, sanma=False):
    for p in SEATS:
        GUI.public_discards[p] = list(rivers.get(p, []))
        GUI.player_melds[p] = []
    app._setup_seat('south', list(hand),
                    {p: list(rivers.get(p, [])) for p in SEATS},
                    {p: [] for p in SEATS}, None, list(riichi), False)
    GUI.current_dora_indicators = list(dora or [])
    GUI.tiles_left = wall
    GUI.is_sanma = bool(sanma)
    GUI._riichi_turn = {}
    for p in riichi:
        GUI._riichi_turn[p] = len(rivers[p]) - 1 if marked is None else marked
    GUI._mc_cache = None
    GUI._mc_deb_reset()
    assert set(GUI._opp_riichi_pos_set()) == set(riichi)


def build(flow):
    set_on(flow)
    GUI._mc_cache = None
    GUI._mc_deb_reset()
    return (GUI._mc_get_tables(force=True) or {}).get('tables') or {}


def ref_table(pos):
    my_pos = GUI.turn_manager.get_my_position()
    pool = {}
    for k in GUI._all_tile_kinds():
        pool[key(k)] = 4
    for t, c in GUI._get_known_used_counter(my_pos).items():
        pool[key(t)] = pool.get(key(t), 4) - c
    for t in (GUI.player_hands.get(my_pos, []) or []):
        pool[key(t)] = pool.get(key(t), 4) - 1
    base_seed = zlib.crc32(repr(GUI._mc_state_key()).encode('utf-8')) & 0xffffffff
    prof = GUI._read_opponent_profile(pos)
    disc_kinds = {key(t) for t in prof.get('discards', [])}
    pseed = (base_seed ^ (zlib.crc32(str(pos).encode('utf-8')) & 0xffffffff)) or 1
    rng = random.Random(pseed)
    tenpai_n = 0
    hit = Counter()
    work_base = {k: c for k, c in pool.items() if c > 0}
    for _ in range(GUI._MC_N_PER_OPP):
        concealed = GUI._mc_construct_tenpai_hand(work_base, 0, rng)
        if concealed is None:
            continue
        full = [MT(s, v) for s, v in concealed]
        waits = GUI._find_winning_tiles(full)
        wait_kinds = {(w.suit, w.value) for w in waits}
        if wait_kinds & disc_kinds:
            continue
        tenpai_n += 1
        for wk in wait_kinds:
            hit[wk] += 1
    p = {}
    if tenpai_n:
        inv = 1.0 / tenpai_n
        p = {k: min(0.98, c * inv) for k, c in hit.items()}
    GUI._kanchan_fill(p, disc_kinds)
    return p


RIVER_E = tl('1万 2万 9万 8万 7万 3筒 7筒 9筒 9条 中 南')
RIVER_W = tl('东 2筒 5筒 3条 4条 西 1筒 6条 9万 白')
RIVER_N = tl('发 4万 6条 2条 8筒 北 5万 1条 7万 2万')
HAND = [T('man', 4), T('man', 6), T('man', 6), T('sou', 2), T('sou', 4),
        T('sou', 5), T('sou', 6), T('sou', 7), T('sou', 8), T('pin', 2),
        T('pin', 5), T('pin', 8), T('honor', 1), T('pin', 5)]
RIVERS = {'east': RIVER_E, 'west': RIVER_W, 'north': RIVER_N}

print('=' * 72)
print('[S] 源码结构')
print('=' * 72)
src = open(os.path.join(ROOT, '日麻记牌器增强版.py'), encoding='utf-8').read()
_m = src.find("ZSMJ_MC_FLOW', '")
chk('S1 常量 MC_FLOW_ON 存在且默认开', _m >= 0 and "ZSMJ_MC_FLOW', '1'" in src[_m:_m + 24],
    src[_m:_m + 22])
F = tuple(mod.MC_FLOW_F)
chk('S2 系数表：6 档、单调不增、2-3 张档为 1.0、首档 > 1 > 末档',
    len(F) == 6 and all(F[i] >= F[i + 1] for i in range(5))
    and F[2] == 1.0 and F[3] == 1.0 and F[0] > 1.0 and F[5] < 1.0, F)
_i_kf = src.index('self._kanchan_fill(p_ron, disc_kinds)\n            if (MC_FLOW_ON')
_i_tab = src.index("tables[pos] = {'p_ron': p_ron", _i_kf)
chk('S3 挂载点：坎张补全之后、写表之前，且仅限立直家',
    0 <= _i_kf < _i_tab and 'MC_FLOW_ON and is_riichi and p_ron' in src[_i_kf:_i_kf + 200]
    and "getattr(self, 'is_sanma', False)" in src[_i_kf:_i_kf + 260])
chk('S4 立直家之外不调用（全文件只有这一处调用）',
    src.count('self._mc_flow_scale(p_ron, prof)') == 1)
chk('S5 默认开：模块载入后常量为 True', mod.MC_FLOW_ON is True)

print('=' * 72)
print('[U] _mc_flow_scale 纯函数')
print('=' * 72)
kind = lambda s, v: (s, v)                                  # noqa: E731
base = {}
for s in ('man', 'pin', 'sou'):
    for v in range(1, 10):
        base[(s, v)] = 0.10
for v in range(1, 8):
    base[('honor', v)] = 0.05
prof_u = {'discards': RIVER_E, 'riichi_after': 1}
p0 = dict(base)
p1 = GUI._mc_flow_scale(dict(base), prof_u)
tot0 = sum(p0.values())
tot1 = sum(p1.values())
chk('U1 总质量守恒', abs(tot1 - tot0) < 1e-9, '%.6f vs %.6f' % (tot1, tot0))
g = tot0 / sum(v * {'man': F[5], 'pin': F[3], 'sou': F[1]}.get(k[0], 1.0) for k, v in p0.items())
chk('U2 万子(已切5张) 全部等比 F[5]·g', all(
    abs(p1[('man', v)] - 0.10 * F[5] * g) < 1e-9 for v in range(1, 10)),
    '%.5f' % p1[('man', 4)])
chk('U3 筒子(已切3张) 全部等比 F[3]·g = g', all(
    abs(p1[('pin', v)] - 0.10 * g) < 1e-9 for v in range(1, 10)))
chk('U4 条子(已切1张) 全部等比 F[1]·g', all(
    abs(p1[('sou', v)] - 0.10 * F[1] * g) < 1e-9 for v in range(1, 10)))
chk('U5 字牌 全部等比 g（字牌不参与读花色）', all(
    abs(p1[('honor', v)] - 0.05 * g) < 1e-9 for v in range(1, 8)))
chk('U6 花色间排序翻转：条子 > 筒子 > 万子',
    p1[('sou', 4)] > p1[('pin', 4)] > p1[('man', 4)])
river_mixed = tl('1万 2万 9万 8万 3筒 7万 9条 1万 9条 9条')
def f_of(discards, after):
    pre = discards if after < 0 else discards[:len(discards) - after + 1]
    cnt = Counter(t.suit for t in pre)
    return {s_: F[min(cnt[s_], 5)] for s_ in ('man', 'pin', 'sou')}


def gg(tab, ff):
    return sum(tab.values()) / sum(v * ff.get(k[0], 1.0) for k, v in tab.items())


g_pre = gg(base, f_of(river_mixed, 4))
g_all = gg(base, f_of(river_mixed, -1))
p_pre = GUI._mc_flow_scale(dict(base), {'discards': river_mixed, 'riichi_after': 4})
chk('U7 立直后摸切不计入：riichi_after=4 ⇒ 只数前 7 张（万5/筒1/条1）',
    abs(p_pre[('man', 4)] - 0.10 * F[5] * g_pre) < 1e-9
    and abs(p_pre[('sou', 4)] - 0.10 * F[1] * g_pre) < 1e-9
    and abs(p_pre[('pin', 4)] - 0.10 * F[1] * g_pre) < 1e-9,
    '万 %.5f 条 %.5f 筒 %.5f' % (p_pre[('man', 4)], p_pre[('sou', 4)], p_pre[('pin', 4)]))
p_all = GUI._mc_flow_scale(dict(base), {'discards': river_mixed, 'riichi_after': -1})
chk('U8 不知立直巡目 ⇒ 全河计入（万6→顶格5/筒1/条3）',
    abs(p_all[('sou', 4)] - 0.10 * g_all) < 1e-9 and abs(p_all[('pin', 4)] - 0.10 * F[1] * g_all) < 1e-9
    and abs(p_all[('man', 4)] - 0.10 * F[5] * g_all) < 1e-9)
empty = {}
chk('U9 空表原样返回', GUI._mc_flow_scale(empty, prof_u) == {} and empty == {})
zero = {('man', 1): 0.0}
chk('U10 全零表不抛异常、仍为 0', GUI._mc_flow_scale(dict(zero), prof_u)[('man', 1)] == 0.0)
chk('U11 现物/0 概率牌缩放后仍为 0（不凭空造危险）',
    GUI._mc_flow_scale({('sou', 9): 0.0, ('man', 4): 0.1}, prof_u)[('sou', 9)] == 0.0)
x_u = dict(base)
y_u = GUI._mc_flow_scale(x_u, prof_u)
chk('U12 原地改写并返回同一对象（调用方不接返回值也生效）',
    y_u is x_u and abs(x_u[('man', 4)] - p1[('man', 4)]) < 1e-12
    and abs(base[('man', 4)] - 0.10) < 1e-12)
p_cap = GUI._mc_flow_scale({('sou', 4): 0.97, ('man', 4): 0.01}, prof_u)
chk('U13 上限 0.98 不被突破', all(v <= 0.98 for v in p_cap.values()), p_cap)

print('=' * 72)
print('[B] _mc_get_tables 行为')
print('=' * 72)
board(HAND, RIVERS, ['east'], marked=9, wall=22)
off = build(False)
calls = []
_orig_scale = GUI._mc_flow_scale
GUI._mc_flow_scale = staticmethod(lambda p_ron, prof: (calls.append(1), _orig_scale(p_ron, prof))[1])
off2 = build(False)
chk('B1 关：_mc_flow_scale 零调用', not calls)
GUI._mc_flow_scale = staticmethod(_orig_scale)
chk('B2 关：三家表都在', set(off) == {'east', 'west', 'north'}, sorted(off))
same_ref = True
detail_ref = []
for pos in ('east', 'west', 'north'):
    ref = ref_table(pos)
    got = off[pos]['p_ron']
    if set(ref) != set(got) or any(abs(ref[k] - got[k]) > 1e-12 for k in ref):
        same_ref = False
        detail_ref.append(pos)
chk('B3 关：立直家表 = 独立复算的改动前基准（逐张相同）', same_ref, detail_ref)
chk('B4 关：非立直家表 = 基准（逐张相同）',
    same_ref and len(detail_ref) == 0)
chk('B5 关：两次计算结果一致（确定性）',
    all(off[p]['p_ron'] == off2[p]['p_ron'] for p in off))
on = build(True)
pe_off = off['east']['p_ron']
pe_on = on['east']['p_ron']
chk('B6 开：立直家表的牌种集合不变（只重分配、不增删）',
    set(pe_off) == set(pe_on))
g_e = gg(pe_off, f_of(RIVER_E, 1))
ok_ratio = True
worst = 0.0
for k in pe_off:
    exp = {'man': F[5], 'pin': F[3], 'sou': F[1], 'honor': 1.0}[k[0]] * g_e
    got = pe_on[k] / pe_off[k] if pe_off[k] else (1.0 if pe_on[k] == 0 else 99)
    worst = max(worst, abs(got - exp))
    if abs(min(0.98, pe_off[k] * exp) - pe_on[k]) > 1e-9:
        ok_ratio = False
chk('B7 开：每张牌 = 关表 × 该花色系数 × g（g=%.4f）' % g_e, ok_ratio, '最大偏差 %.2e' % worst)
chk('B8 开：立直家总质量守恒',
    abs(sum(pe_on.values()) - sum(pe_off.values())) < 1e-9)
chk('B9 开：牌河里的牌（现物）仍不在待牌表里',
    all(k not in pe_on for k in {(t.suit, t.value) for t in RIVER_E}))
chk('B10 开：非立直家的表逐位不变',
    all(on[p]['p_ron'] == off[p]['p_ron'] for p in ('west', 'north')))
chk('B11 开：非立直家的其余表字段不变',
    all({k: v for k, v in on[p].items() if k != 'p_ron'}
        == {k: v for k, v in off[p].items() if k != 'p_ron'} for p in ('west', 'north')))
prof_e = GUI._read_opponent_profile('east')
prof_w = GUI._read_opponent_profile('west')
m_dan = {}
for tag, tab in (('off', off), ('on', on)):
    GUI._mc_cache = {'key': GUI._mc_state_key(), 'tables': tab}
    m_dan[tag] = {k: GUI._danger_against(MT(*k), prof_e, use_mc=True)
                  for k in (('man', 4), ('man', 6), ('sou', 4), ('sou', 6), ('sou', 9))}
    m_dan[tag + '_w'] = {k: GUI._danger_against(MT(*k), prof_w, use_mc=True)
                         for k in (('man', 4), ('sou', 4))}
chk('B12 开：对立直家 万子危险度全部不升、条子危险度全部不降',
    all(m_dan['on'][k] <= m_dan['off'][k] for k in (('man', 4), ('man', 6)))
    and all(m_dan['on'][k] >= m_dan['off'][k] for k in (('sou', 4), ('sou', 6), ('sou', 9))),
    '万 %s→%s 条 %s→%s' % ([m_dan['off'][('man', 4)], m_dan['off'][('man', 6)]],
                          [m_dan['on'][('man', 4)], m_dan['on'][('man', 6)]],
                          [m_dan['off'][('sou', 4)], m_dan['off'][('sou', 6)], m_dan['off'][('sou', 9)]],
                          [m_dan['on'][('sou', 4)], m_dan['on'][('sou', 6)], m_dan['on'][('sou', 9)]]))
chk('B13 开：条子至少一张抬 ≥2 档、万子至少一张降 ≥2 档',
    max(m_dan['on'][k] - m_dan['off'][k] for k in (('sou', 4), ('sou', 6), ('sou', 9))) >= 2
    and max(m_dan['off'][k] - m_dan['on'][k] for k in (('man', 4), ('man', 6))) >= 2)
chk('B14 开：对非立直家危险度不变',
    m_dan['on_w'] == m_dan['off_w'], '%s vs %s' % (m_dan['off_w'], m_dan['on_w']))
GUI.is_sanma = True
GUI._riichi_pos_set = lambda: {'east'}
san_off = build(False)
san_on = build(True)
chk('B15 三麻不生效：开 = 关（立直家仍被认成立直）',
    all(san_on[q]['p_ron'] == san_off[q]['p_ron'] for q in san_off)
    and bool(GUI._read_opponent_profile('east').get('is_riichi')))
del GUI._riichi_pos_set
GUI.is_sanma = False
board(HAND, RIVERS, [], marked=None, wall=22)
chk('B14b 三麻标记已复位', GUI.is_sanma is False)
nr_on = build(True)
nr_off = build(False)
chk('B16 无人立直：开 = 关（三家表全部相同）',
    all(nr_on[p]['p_ron'] == nr_off[p]['p_ron'] for p in nr_off))
board(HAND, RIVERS, ['east', 'north'], marked=None, wall=22)
two_off = build(False)
two_on = build(True)
gt = gg(two_off['north']['p_ron'], f_of(RIVER_N, 1))
ge2 = gg(two_off['east']['p_ron'], f_of(RIVER_E, 1))
ok17 = True
for k, v in two_off['north']['p_ron'].items():
    exp = {'man': F[4], 'pin': F[1], 'sou': F[3], 'honor': 1.0}[k[0]] * gt
    if abs(min(0.98, v * exp) - two_on['north']['p_ron'][k]) > 1e-9:
        ok17 = False
chk('B17 两家立直：北家按自己的牌河缩放（万4张·条3张·筒1张），东家仍按自己的',
    ok17 and all(
        abs(min(0.98, v * {'man': F[5], 'pin': F[3], 'sou': F[1], 'honor': 1.0}[k[0]] * ge2) - two_on['east']['p_ron'][k]) < 1e-9
        for k, v in two_off['east']['p_ron'].items()),
    '东家 %.3f 北家 %.3f' % (two_on['east']['p_ron'].get(('sou', 4), 0), two_off['east']['p_ron'].get(('sou', 4), 0)))
chk('B18 两家立直：两家表都完整有限',
    all(0 <= v <= 0.98 for q in ('east', 'north') for v in two_on[q]['p_ron'].values()))

print('=' * 72)
print('[E] 端到端（12-05 11:29:42 牌型）')
print('=' * 72)
HAND_R = tl('4万 5筒 4万 9条 8筒 5条 8筒 8筒 7条 5条 5万 4条 4条 6万')
RIVERS_R = {'east': tl('中 2万 5万 9万 2万 6筒 4筒 南 1万 1条 9筒'),
            'north': tl('1筒 中 发 西 9筒 发 2筒 1筒 4条 1条 4筒'),
            'west': tl('3条 7筒 6条 9筒 东 中 西 1条 3条 发 西 9万')}
DORA_R = [T('sou', 8), T('pin', 6)]


def analyze(flow, extra=None):
    board(HAND_R, RIVERS_R, ['east'], marked=9, wall=22, dora=DORA_R)
    tab = build(flow)
    old = {}
    for k, v in (extra or {}).items():
        old[k] = getattr(mod, k)
        setattr(mod, k, v)
    app.diag = []
    GUI._last_candidates = []
    try:
        GUI._smart_discard_analysis_core()
    finally:
        for k, v in old.items():
            setattr(mod, k, v)
    cands = getattr(GUI, '_last_candidates', None) or []
    by = {key(c['tile']): c for c in cands}
    final = [m for m in app.diag if '[FINAL] 最终出牌' in m]
    return by, final, tab['east']['p_ron'], cands


by_off, fin_off, p_off, c_off = analyze(False)
by_on, fin_on, p_on, c_on = analyze(True)
chk('E1 两种口径都走到 [FINAL]', bool(fin_off) and bool(fin_on))
for nm, by in (('关', by_off), ('开', by_on)):
    print('    %s: %s' % (nm, (fin_off if nm == '关' else fin_on)[0][:150]))
    print('       对立直家危险度 ' + ' '.join(
        '%d%s=%d' % (c['tile'].value, {'man': '万', 'pin': '筒', 'sou': '条', 'honor': '字'}[c['tile'].suit],
                     int((c.get('opp_danger') or {}).get('east', 0))) for c in (c_off if nm == '关' else c_on)))
dan = lambda by, k: int((by.get(k, {}) or {}).get('opp_danger', {}).get('east', 0))   # noqa: E731
chk('E2 开：万子候选(4万/5万/6万)对立直家危险度全部下降',
    all(dan(by_on, k) <= dan(by_off, k) for k in (('man', 4), ('man', 5), ('man', 6)))
    and any(dan(by_on, k) < dan(by_off, k) for k in (('man', 4), ('man', 5), ('man', 6))),
    '%s → %s' % ([dan(by_off, k) for k in (('man', 4), ('man', 5), ('man', 6))],
                 [dan(by_on, k) for k in (('man', 4), ('man', 5), ('man', 6))]))
chk('E3 开：条子候选对立直家危险度全部不降',
    all(dan(by_on, k) >= dan(by_off, k) for k in (('sou', 9), ('sou', 7), ('sou', 5), ('sou', 4))))
chk('E4 开：危险度最高的花色从万子/筒子翻到条子',
    max(dan(by_on, k) for k in (('sou', 9), ('sou', 7), ('sou', 5), ('sou', 4)))
    > max(dan(by_on, k) for k in (('man', 4), ('man', 5), ('man', 6))))
chk('E5 候选池完整（两种口径同一批牌、无重复）',
    len(by_on) == len(by_off) == len(c_on) == len(c_off)
    and len({id(c) for c in c_on}) == len(c_on))
def name_of(t):
    if t.suit == 'honor':
        return {1: '东', 2: '南', 3: '西', 4: '北', 5: '白', 6: '发', 7: '中'}[t.value]
    return '%d%s' % (t.value, {'man': '万', 'pin': '筒', 'sou': '条'}[t.suit])


def final_name(fin):
    return fin[0].split('最终出牌 ')[1].split('｜')[0].strip() if fin else ''


names_on = [name_of(c['tile']) for c in c_on]
names_off = [name_of(c['tile']) for c in c_off]
chk('E6 开：[FINAL] 的牌在候选池里', final_name(fin_on) in names_on, final_name(fin_on))
chk('E7 关：[FINAL] 的牌在候选池里', final_name(fin_off) in names_off, final_name(fin_off))
by_m, fin_m, _p, c_m = analyze(True, {'RIICHI_SAFE_FIRST': True})
chk('E8 与 r58.98 同开：走到 [FINAL]', bool(fin_m))
eff_m = {key(c['tile']): int(GUI._danger_of_result(c, {'east'}) or 0) for c in c_m}
sha_m = {key(c['tile']): int(c.get('exact_shanten_after') if c.get('exact_shanten_after') is not None
                          else c.get('shanten_after') or 0) for c in c_m}
fin_key_m = [key(c['tile']) for c in c_m if name_of(c['tile']) == final_name(fin_m)]
top_eff = eff_m[fin_key_m[0]] if fin_key_m else -1
lo = [k for k, v in eff_m.items() if v <= 3 and sha_m[k] <= sha_m[fin_key_m[0]] + 1] if fin_key_m else []
print('    开+r58.98: %s | [FINAL] 有效危 %d | 危≤3 且至多退 1 向听的候选 %d 个' % (
    fin_m[0][:120] if fin_m else '—', top_eff, len(lo)))
chk('E9 与 r58.98 同开：r58.98 契约成立（[FINAL] 有效危<4，或不存在危≤3 的可换候选）',
    bool(fin_key_m) and (top_eff < 4 or not lo), '有效危 %d 可换 %d' % (top_eff, len(lo)))
chk('E10 与 r58.98 同开：候选池完整',
    len({id(c) for c in c_m}) == len(c_m) == len(by_m))
board(HAND_R, RIVERS_R, ['east'], marked=9, wall=22, dora=DORA_R)
off_r = build(False)
chk('E11 关：真实局面三家表 = 独立复算基准（逐张相同）',
    all({k: v for k, v in off_r[q]['p_ron'].items()}
        == ref_table(q) for q in ('east', 'west', 'north')))

print('=' * 72)
print('[P] 回滚臂')
print('=' * 72)
board(HAND, RIVERS, ['east'], marked=9, wall=22)
rb = build(False)
chk('P1 关：表与 [B] 段的关表逐位相同', all(rb[p]['p_ron'] == off[p]['p_ron'] for p in off))
board(HAND, RIVERS, ['east'], marked=9, wall=22)
rb_on = build(True)
chk('P2 开/关：表字段集合一致（无残留键）',
    all(set(rb_on[q]) == set(rb[q]) for q in rb))
set_on(False)

print()
if FAILS:
    print('FAILED %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('ALL PASS')

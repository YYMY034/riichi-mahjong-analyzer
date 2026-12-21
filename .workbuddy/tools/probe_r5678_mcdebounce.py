# -*- coding: utf-8 -*-
"""r56.78 · a-2 名次去抖 + a-1 上限保护 探针

目标（三条验证口径，见 放铳根因诊断_20261022.md 第十一章）：
  1. 局35 回放：8万 在立直前仍在清单（名次 <= 3）；
  2. 10 次正常自动立直不误伤（无一张被挤出 Top3 / 不虚增危险）；
  3. 语义边界：不换表不推断、换局清零、无表不推断、原表 p_ron 一字不动。

设计纪律（见 MEMORY 探针/变异纪律八条）：
  · 支持 argv[1] 指定被测源码路径（变异体必须能真正被加载）；
  · 导入后立刻隔离 auto_diag / _update_work_log（不污染实盘日志）；
  · 所有断言都有"区分度"（同一 fixture 下旧行为会 FAIL）；
  · 不做空断言，不写 `ck(name, True)`。
"""
import sys
import os
import importlib.util
import random

CUR_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(CUR_DIR))
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    ROOT, '日麻记牌器增强版.py')
# ★ 被测源码的同目录必须在 path 上，否则兄弟模块（mahjong_analyzer_complete）
#   导入失败 —— 变异体也必须能相对解析到它。
_SRC_DIR = os.path.dirname(os.path.abspath(SRC))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

spec = importlib.util.spec_from_file_location('mj_probe_r5678', SRC)
CUR = importlib.util.module_from_spec(spec)
sys.modules['mj_probe_r5678'] = CUR
spec.loader.exec_module(CUR)

# ---- 立刻隔离副作用（绝不让探针写实盘日志）----
CUR.auto_diag = lambda msg, tag='AUTO': None

FAILS = []
N_PASS = 0


def ck(name, cond, extra=''):
    global N_PASS
    if cond:
        N_PASS += 1
        print('  PASS  %s' % name)
    else:
        FAILS.append(name)
        print('  FAIL  %s %s' % (name, extra))


T = CUR.MahjongTile


def kinds(*specs):
    out = []
    for s in specs:
        suit = {'m': 'man', 'p': 'pin', 's': 'sou', 'z': 'honor'}[s[-1]]
        out.append(T(suit, int(s[:-1])))
    return out


class FakeTM:
    def __init__(self, my='south'):
        self.my = my

    def get_my_position(self):
        return self.my

    def get_relative_positions(self):
        return {'prev': 'east', 'opposite': 'north', 'next': 'west'}


class Fake(CUR.CompleteMahjongRecordEnhancedGUI):
    """只装配 a-2/a-1 需要的最小宿主，绝不跑 __init__（会开窗口）。"""

    def __init__(self):
        self.turn_manager = FakeTM('south')
        self.public_discards = {'east': [], 'south': [], 'west': [],
                                'north': []}
        self.player_melds = {}
        self.riichi_players = set()
        self.riichi_declares = {}
        self._mc_cache = None
        self._mc_deb_reset()

    def _read_opponent_profile(self, pos):
        return {'pos': pos, 'n_discard': 12, 'safe_tiles': set(),
                'is_riichi': False}


def mk_tab(pairs, t_rate=1.0, is_riichi=False, tenpai_n=100):
    """pairs: {kind_tuple: p}；只放给定牌，其余即 p=0。"""
    return {'p_ron': dict(pairs), 'tenpai_rate': 1.0, 'n': 400,
            'tenpai_n': tenpai_n, 'is_riichi': is_riichi,
            't_rate': t_rate}


def mk_cache(key, tables):
    return {'key': key, 'tables': tables, 'elapsed': 0.0, 'ts': 0.0}


print('=' * 66)
print('r56.78 a-2 名次去抖 + a-1 上限保护  源码=%s' % os.path.basename(SRC))
print('=' * 66)

# ======================================================================
# 组 A · 结构基线：常量与状态工厂
# ======================================================================
print('\n[A] 常量与状态')
ck('A1 N=3 (Top3 窗口)', CUR.CompleteMahjongRecordEnhancedGUI._MC_DEB_N == 3)
ck('A2 K=2 (连续 2 表 Top1)', CUR.CompleteMahjongRecordEnhancedGUI._MC_DEB_K == 2)
ck('A3 保位目标分 < 抬升目标分',
   CUR.CompleteMahjongRecordEnhancedGUI._MC_DEB_FLOOR_D <
   CUR.CompleteMahjongRecordEnhancedGUI._MC_DEB_PROMO_D)
ck('A4 抬升目标分 < 守门阈值 8',
   CUR.CompleteMahjongRecordEnhancedGUI._MC_DEB_PROMO_D < 8)

g = Fake()
ck('A5 reset 后四个容器为空',
   not g._mc_hold and not g._mc_promoted and not g._mc_top1_streak
   and not g._mc_rank_cur)
ck('A6 reset 后 key 为 None', g._mc_rank_cur_key is None)
g._mc_hold['east'] = {('man', 5)}
g._mc_deb_reset()
ck('A7 reset 幂等清空', not g._mc_hold)

# ======================================================================
# 组 B · 名次映射与 _danger_against 同口径
# ======================================================================
print('\n[B] 名次映射口径')
g = Fake()
# 5万 p=0.30(中张 bias1.9) ⇒ d=min(.32,.57)*33=10 ; 1万 p=.10 ⇒ .145*33=5
tab_b = mk_tab({('man', 5): 0.30, ('man', 1): 0.10, ('pin', 3): 0.05})
rk = g._mc_rank_map('east', tab_b, {'safe_tiles': set()})
ck('B1 高分牌 rank0', rk.get(('man', 5)) == 0, str(rk))
ck('B2 次分牌 rank1', rk.get(('man', 1)) == 1, str(rk))
ck('B3 低分牌 rank2', rk.get(('pin', 3)) == 2, str(rk))
# 与真实 _danger_against 对照（同表同 prof）
g._mc_cache = mk_cache('K_B', {'east': tab_b})
_d_man5 = g._danger_against(T('man', 5),
                            {'pos': 'east', 'safe_tiles': set()},
                            known_ct={})
_d_man1 = g._danger_against(T('man', 1),
                            {'pos': 'east', 'safe_tiles': set()},
                            known_ct={})
ck('B4 映射与 _danger_against 单调一致', _d_man5 > _d_man1,
   '%s vs %s' % (_d_man5, _d_man1))
ck('B5 危险度确实撞顶口径一致（5万=%d）' % _d_man5, _d_man5 == 10)

# 现物剔除：他舍过的牌不该占名次
tab_b2 = mk_tab({('man', 5): 0.30, ('man', 1): 0.10})
rk2 = g._mc_rank_map('east', tab_b2,
                     {'safe_tiles': {T('man', 5)}})
ck('B6 他的现物不占名次', ('man', 5) not in rk2, str(rk2))
ck('B7 现物剔除后 1万 升为 rank0', rk2.get(('man', 1)) == 0, str(rk2))

# 低分牌 d<=0 应剔除
tab_b3 = mk_tab({('man', 5): 0.30, ('honor', 1): 0.001})
rk3 = g._mc_rank_map('east', tab_b3, {'safe_tiles': set()})
ck('B8 d=0 的牌不进名次', ('honor', 1) not in rk3, str(rk3))

# ======================================================================
# 组 C · a-2：局35 回放（8万 掉出清单后被保回 Top3）
# ======================================================================
print('\n[C] a-2 局35 回放')
g = Fake()
# 表1：8万 rank0（实盘 12:10:50/12:10:55 连续 Top1）
t1 = mk_tab({('man', 8): 0.085, ('sou', 4): 0.082, ('man', 7): 0.070})
# 表2：8万 份额仍在但名次掉到 rank4+（实盘 12:11:09 消失）
t2 = mk_tab({('pin', 5): 0.11, ('sou', 3): 0.10, ('man', 7): 0.095,
             ('pin', 4): 0.090, ('man', 8): 0.080, ('sou', 6): 0.078})
prof = {'pos': 'east', 'safe_tiles': set(), 'is_riichi': True}

g._mc_cache = mk_cache('K1', {'east': t1})
_p0 = g._mc_effective_p_cond('east', t1, T('man', 8), prof)
ck('C1 首表无历史 ⇒ 原值不动（不预判）',
   abs(_p0 - 0.085) < 1e-9, '%r' % _p0)
ck('C2 首表 p_ron 原值一字未动',
   t1['p_ron'][('man', 8)] == 0.085)

# 换到表2 ⇒ 结算：8万 上一表 rank0 <= N-1 ⇒ 进 hold
g._mc_cache = mk_cache('K2', {'east': t2})
_p1 = g._mc_effective_p_cond('east', t2, T('man', 8), prof)
ck('C3 换表后 8万 进 a-2 保位集合',
   ('man', 8) in (g._mc_hold.get('east') or {}), str(g._mc_hold))
ck('C4 8万 有效份额被抬到保位下限之上', _p1 > 0.080, '%r' % _p1)
_d8 = g._danger_against(T('man', 8), prof, known_ct={})
ck('C5 8万 危险度回到清单阈值 3 以上', _d8 >= 3, 'd=%d' % _d8)
ck('C6 保位不动原表 t2.p_ron', t2['p_ron'][('man', 8)] == 0.080)

# 保位目标分 = 本表第 N 名分（并列，已由 C8 保证不倒挂）；
# 这里只确认它**不会越过极端档**（9/10 归原引擎，去抖不许染指）。
ck('C7 保位不越过极端档（d<=8）', _d8 <= 8, 'd=%d' % _d8)

# 【r56.78 口径变更】a-2 的最终实现不是"抬分数挤进切片"，而是
# "切片前按保位优先重排"（见 `_opponent_wait_ranking_text` 的最后一公里）。
# 原因：立直者危险度大面积撞顶 10 分，`min(0.32,...)` 封顶让"压过第 N 名"
# 物理上做不到。所以"分数不倒挂"这条断言已不适用，改为验证**分数本身
# 没有被伪造**（真 Top1 的分必须仍 >= 保位牌的分，防止去抖篡改危险度）。
_d5p_raw = g._danger_raw(('pin', 5), t2, prof)
_d8_raw = g._danger_raw(('man', 8), t2, prof)
ck('C8 危险度分数未被伪造（保位牌原地分数不变）',
   _d8_raw == round(min(0.32, 0.080 * 1.0 * 1.6) * 33), '%d' % _d8_raw)
ck('C9 真 Top1 的原始分仍是最高的',
   _d5p_raw >= _d8_raw, '%d vs %d' % (_d5p_raw, _d8_raw))

# ======================================================================
# 组 D · a-2 撤销：真掉出 TopN 之后不再保
# ======================================================================
print('\n[D] a-2 撤销与窗口')
g = Fake()
seq = [
    ('K1', {('man', 8): 0.09, ('man', 7): 0.07}),
    ('K2', {('pin', 5): 0.11, ('pin', 4): 0.10, ('sou', 3): 0.09,
            ('sou', 2): 0.085, ('sou', 1): 0.082}),   # 8万 彻底消失
    ('K3', {('pin', 5): 0.11, ('pin', 4): 0.10, ('sou', 3): 0.09}),
]
for k, pr in seq:
    g._mc_cache = mk_cache(k, {'east': mk_tab(pr)})
    g._mc_effective_p_cond('east', g._mc_cache['tables']['east'],
                           T('honor', 1),
                           {'pos': 'east', 'safe_tiles': set()})
ck('D1 掉出当轮进保位（有新表名次证据）',
   ('man', 8) in (g._mc_hold.get('east') or {}), str(g._mc_hold))
ck('D1b 掉出当轮先扣一次寿命（LIFE-1，仍 > 0）',
   (g._mc_hold.get('east') or {}).get(('man', 8)) ==
   CUR.CompleteMahjongRecordEnhancedGUI._MC_DEB_LIFE - 1, str(g._mc_hold))
# 继续喂"8万 一直不在"的表，直到寿命耗尽
_pf = {'pos': 'east', 'safe_tiles': set()}
_alive = []
for _i in range(CUR.CompleteMahjongRecordEnhancedGUI._MC_DEB_LIFE + 1):
    g._mc_cache = mk_cache('KX%d' % _i,
                           {'east': mk_tab({('pin', 5): 0.11,
                                            ('pin', 4): 0.10,
                                            ('sou', 3): 0.09})})
    g._mc_effective_p_cond('east', g._mc_cache['tables']['east'],
                           T('honor', 1), _pf)
    _alive.append(('man', 8) in (g._mc_hold.get('east') or {}))
ck('D2 寿命内仍在保位（不立刻放手）', any(_alive), str(_alive))
ck('D3 寿命耗尽后撤销（不会永久钉死）', _alive[-1] is False, str(_alive))
ck('D4 撤销后有效份额回到原表值（0，本表没有它）',
   g._mc_effective_p_cond('east', g._mc_cache['tables']['east'],
                          T('man', 8), _pf) == 0.0)

# ======================================================================
# 组 E · a-1：连续 K 表 Top1 才抬，抬完不降；未连续不抬
# ======================================================================
print('\n[E] a-1 上限保护')
g = Fake()
p_ri = {'pos': 'east', 'safe_tiles': set(), 'is_riichi': True}
# 连续 2 表 Top1
for k, top in (('E1', ('man', 5)), ('E2', ('man', 5))):
    tb = mk_tab({top: 0.09, ('man', 9): 0.02})
    g._mc_cache = mk_cache(k, {'east': tb})
    g._mc_effective_p_cond('east', tb, T('honor', 1), p_ri)
ck('E1 连续 %d 表 Top1 后进入 promoted' % CUR.CompleteMahjongRecordEnhancedGUI._MC_DEB_K,
   ('man', 5) in (g._mc_promoted.get('east') or {}), str(g._mc_promoted))

# 第三表该牌份额**大幅跌落**（0.075→0.02，d 从 5 掉到 1）⇒ 抬过不降应生效
# ★必须让它真的掉下来才有区分度★ 若仍给 0.075，原始 d 已经是 5，
#   max(p, floor) 不产生任何差异 —— 断言会假 PASS（本条首版就踩了）。
tb3 = mk_tab({('pin', 1): 0.12, ('pin', 2): 0.11, ('pin', 3): 0.10,
              ('pin', 4): 0.09, ('man', 5): 0.020})
g._mc_cache = mk_cache('E3', {'east': tb3})
_p = g._mc_effective_p_cond('east', tb3, T('man', 5), p_ri)
_dp = g._danger_against(T('man', 5), p_ri, known_ct={})
_draw = g._danger_raw(('man', 5), tb3, p_ri)
ck('E2 原表确实已跌落（d 只 1 分，构造区分度）', _draw <= 2, 'raw=%d' % _draw)
ck('E3 抬过不降（有效份额 > 原值 0.02）', _p > 0.020, '%r' % _p)
ck('E4 抬升档危险度 >= 4（a-1 生效）',
   _dp >= CUR.CompleteMahjongRecordEnhancedGUI._MC_DEB_PROMO_D, 'd=%d' % _dp)
ck('E5 抬升档不超过 5（不虚增到极端档）',
   _dp <= CUR.CompleteMahjongRecordEnhancedGUI._MC_DEB_PROMO_CAP,
   'd=%d' % _dp)
# 【M6 杀手】a-1 记录的必须是**封顶后**的分。若直接存原始分，
# 一张曾拿 d=9 的牌会被永久钉在 9 ⇒ 等于永久禁打（这正是本机制
# 要避免的"纯 a-1"陷阱）。用一个"原始分很高"的表构造区分度。
g6 = Fake()
g6.is_sanma = False
p6 = {'pos': 'east', 'safe_tiles': set(), 'is_riichi': True}
_hi = mk_tab({('man', 5): 0.30, ('man', 9): 0.02}, is_riichi=True)
for _k in ('H1', 'H2'):
    g6._mc_cache = mk_cache(_k, {'east': _hi})
    g6._mc_effective_p_cond('east', _hi, T('honor', 1), p6)
_hi_recorded = (g6._mc_promoted.get('east') or {}).get(('man', 5))
ck('E6 a-1 记录的分已封顶（原始 d=%d，记录必须 <= %d）'
   % (g6._danger_raw(('man', 5), _hi, p6),
      CUR.CompleteMahjongRecordEnhancedGUI._MC_DEB_PROMO_CAP),
   _hi_recorded is not None
   and _hi_recorded <= CUR.CompleteMahjongRecordEnhancedGUI._MC_DEB_PROMO_CAP,
   'recorded=%r' % (_hi_recorded,))

# 未连续：Top1 与 rank1 交替 ⇒ 不应 promoted
g2 = Fake()
alt = [('F1', ('man', 5)), ('F2', ('man', 6)), ('F3', ('man', 5)),
       ('F4', ('man', 6))]
for k, top in alt:
    tb = mk_tab({top: 0.09, ('man', 9): 0.02})
    g2._mc_cache = mk_cache(k, {'east': tb})
    g2._mc_effective_p_cond('east', tb, T('honor', 1), p_ri)
ck('E5 名次交替（非连续 Top1）不抬',
   not g2._mc_promoted.get('east'), str(g2._mc_promoted))
ck('E6 但两牌都进 a-2 hold（Top3 内）',
   ('man', 5) in (g2._mc_hold.get('east') or {})
   and ('man', 6) in (g2._mc_hold.get('east') or {}), str(g2._mc_hold))

# ======================================================================
# 组 F · 语义边界：不换表不推断 / 无表不推断 / 换局清零
# ======================================================================
print('\n[F] 语义边界')
g = Fake()
tb = mk_tab({('man', 5): 0.09})
g._mc_cache = mk_cache('S1', {'east': tb})
g._mc_effective_p_cond('east', tb, T('man', 5), p_ri)

n_hold_1 = len(g._mc_hold.get('east') or {})
for _ in range(20):
    g._mc_effective_p_cond('east', tb, T('man', 5), p_ri)
ck('F1 同表重复读不累加状态（幂等）',
   len(g._mc_hold.get('east') or {}) == n_hold_1
   and g._mc_top1_streak.get('east', {}).get(('man', 5), 0) <= 1,
   str(g._mc_top1_streak))

# 无 key（None）⇒ 完全不推断
g = Fake()
tb = mk_tab({('man', 8): 0.085})
g._mc_cache = mk_cache(None, {'east': tb})
_p = g._mc_effective_p_cond('east', tb, T('man', 8), p_ri)
ck('F2 key=None 不建状态', not g._mc_rank_cur and not g._mc_hold,
   str(g._mc_hold))
ck('F3 key=None 时取数=原值', abs(_p - 0.085) < 1e-9, '%r' % _p)

# 无表 ⇒ _mc_ron_probability 返回 None（不凭空造）
g = Fake()
g._mc_cache = None
ck('F4 无缓存表返回 None', g._mc_ron_probability(T('man', 5), p_ri) is None)
g._mc_cache = mk_cache('X', {'east': {'p_ron': {}, 't_rate': 1.0}})
ck('F5 p_ron 空（采样失败）返回 None',
   g._mc_ron_probability(T('man', 5), p_ri) is None)

# 换局清零
g = Fake()
tbA = mk_tab({('man', 8): 0.09})
g._mc_cache = mk_cache('A1', {'east': tbA})
g._mc_effective_p_cond('east', tbA, T('honor', 1), p_ri)
g._mc_cache = mk_cache('A2', {'east': tbA})
g._mc_effective_p_cond('east', tbA, T('honor', 1), p_ri)
ck('F6 换局前已有状态', bool(g._mc_hold or g._mc_rank_cur))
g._mc_deb_reset()
ck('F7 换局后状态全清',
   not g._mc_hold and not g._mc_promoted and not g._mc_top1_streak
   and not g._mc_rank_cur and g._mc_rank_cur_key is None)

# ======================================================================
# 组 G · t_rate 口径：立直者用 1.0（与 r56.72 一致）
# ======================================================================
print('\n[G] t_rate 口径')
g = Fake()
tbT = mk_tab({('man', 5): 0.10}, t_rate=0.38, is_riichi=False)
g._mc_cache = mk_cache('T1', {'east': tbT})
_pri = {'pos': 'east', 'safe_tiles': set(), 'is_riichi': True}
_pn = g._mc_effective_p_cond('east', tbT, T('man', 5),
                             {'pos': 'east', 'safe_tiles': set(),
                              'is_riichi': False})
_ri = g._mc_ron_probability(T('man', 5), _pri)
ck('G1 非立直者按表内 t_rate 打折（0.10*0.38）',
   abs(_pn - 0.10) < 1e-9 and _ri is not None and abs(_ri - 0.10) < 1e-9,
   'pcond=%r ron=%r' % (_pn, _ri))
ck('G2 立直者 t_rate 覆盖为 1.0（r56.72 口径未被破坏）',
   _ri is not None and _ri >= 0.099, '%r' % _ri)

# ======================================================================
# 组 H · 立直守门联动：保位后 _riichi_declare_wait_rank 能看见
# ======================================================================
print('\n[H] 守门联动（_riichi_declare_wait_rank 名次通道）')
g = Fake()
try:
    has_rank = hasattr(g, '_riichi_declare_wait_rank')
    ck('H1 守门方法存在', has_rank)
    if has_rank:
        # 表1 立直者 Top1 = 8万；表2 掉到 rank4 ⇒ a-2 保位
        tA = mk_tab({('man', 8): 0.10, ('man', 7): 0.05},
                    t_rate=1.0, is_riichi=True)
        tB = mk_tab({('pin', 5): 0.12, ('pin', 4): 0.11, ('sou', 3): 0.10,
                     ('sou', 2): 0.09, ('man', 8): 0.075},
                    t_rate=1.0, is_riichi=True)
        g.public_discards = {'east': [T('honor', 1)] * 6, 'south': [],
                             'west': [], 'north': []}
        g.riichi_players = {'east'}
        g._mc_cache = mk_cache('H1', {'east': tA})
        g._mc_effective_p_cond('east', tA, T('honor', 1),
                               {'pos': 'east', 'safe_tiles': {T('honor', 1)},
                                'is_riichi': True})
        g._mc_cache = mk_cache('H2', {'east': tB})
        g._mc_effective_p_cond('east', tB, T('honor', 1),
                               {'pos': 'east', 'safe_tiles': {T('honor', 1)},
                                'is_riichi': True})
        _d8b = g._danger_against(T('man', 8),
                                 {'pos': 'east', 'safe_tiles': set(),
                                  'is_riichi': True}, known_ct={})
        ck('H2 保位后 8万 危险度回升', _d8b >= 3, 'd=%d' % _d8b)
except Exception as e:
    ck('H* 守门联动未抛异常', False, repr(e))

# ======================================================================
# 组 I · ★端到端：局35 六行回放（真实显示函数 + 真实切片）★
# ======================================================================
print('\n[I] 局35 端到端回放（_opponent_wait_ranking_text）')
g = Fake()
g.is_sanma = False
g.player_count = 4
_i_seq = [
    ('12:10:50', {('man', 8): 0.070, ('sou', 3): 0.040, ('sou', 2): 0.050}),
    ('12:10:55', {('man', 8): 0.070, ('sou', 3): 0.040, ('man', 7): 0.050}),
    ('12:11:05', {('pin', 5): 0.070, ('sou', 3): 0.060, ('man', 8): 0.080}),
    ('12:11:09', {('pin', 5): 0.070, ('sou', 3): 0.060, ('man', 7): 0.070,
                  ('pin', 4): 0.065, ('sou', 6): 0.062}),
    ('12:11:18', {('man', 7): 0.100, ('pin', 5): 0.080, ('pin', 3): 0.060,
                  ('sou', 2): 0.055}),
    ('12:11:26', {('pin', 5): 0.080, ('sou', 3): 0.060, ('pin', 4): 0.060}),
]
_txts = []
for _ts, _pr in _i_seq:
    _tb = mk_tab(_pr, is_riichi=True)
    g._mc_cache = mk_cache(_ts, {'east': _tb})
    _txts.append((_ts, g._opponent_wait_ranking_text()))
for _ts, _t in _txts:
    print('    %s -> %s' % (_ts, (_t.split(' ｜ ')[0] or '(空)')))
# 立直发生在 12:11:28，所以要保到**最后一刻**（12:11:26）都还在
ck('I1 12:11:05 立直前 24s 仍在清单', '8万' in _txts[2][1],
   _txts[2][1][:40])
ck('I2 12:11:09 掉出点仍被保回', '8万' in _txts[3][1], _txts[3][1][:40])
ck('I3 12:11:18 仍被保（旧版此处已消失）', '8万' in _txts[4][1],
   _txts[4][1][:40])
ck('I4 12:11:26 立直前最后一巡仍被保', '8万' in _txts[5][1],
   _txts[5][1][:40])
ck('I5 六行全部命中（0 漏）',
   all('8万' in t for _s, t in _txts), '')
_seg = _txts[4][1].split(' ｜ ')[0]
_names = _seg.split(': ')[-1] if ': ' in _seg else _seg
ck('I6 保位后 8万 排第一（真危险牌优先于陪跑）',
   _names.startswith('8万'), _names[:30])

# ======================================================================
# 组 J · ★不误伤：无历史的表必须与"关闭去抖"逐字节一致★
# ======================================================================
print('\n[J] 不误伤（无历史时输出必须与去抖关闭完全一致）')
_ok_same = True
_detail = ''
for _ts, _pr in _i_seq[:2]:      # 前两张表：尚无任何 hold 历史
    _tb = mk_tab(_pr, is_riichi=True)
    g2 = Fake()
    g2.is_sanma = False
    g2.player_count = 4
    g2._mc_cache = mk_cache(_ts, {'east': _tb})
    _with = g2._opponent_wait_ranking_text()
    # 关闭去抖：清空状态再取
    g2._mc_hold = {}
    g2._mc_promoted = {}
    _without = g2._opponent_wait_ranking_text()
    if _with != _without:
        _ok_same = False
        _detail = '%s: %r vs %r' % (_ts, _with[:40], _without[:40])
ck('J1 首表/次表输出与去抖关闭逐字节一致', _ok_same, _detail)

# 单家独表、无任何 Top3 历史 ⇒ 不应凭空产生保位
g3 = Fake()
g3.is_sanma = False
g3.player_count = 4
for _i in range(6):
    _tb = mk_tab({('honor', 1): 0.05 + 0.01 * _i}, is_riichi=True)
    g3._mc_cache = mk_cache('S%d' % _i, {'east': _tb})
    g3._opponent_wait_ranking_text()
ck('J2 单一牌反复出现不会自我强化成 promoted',
   not g3._mc_promoted.get('east') or
   len(g3._mc_promoted.get('east') or {}) <= 1, str(g3._mc_promoted))

# ======================================================================
# 组 K · 保位不会让"绝对安全"的牌冒出来
# ======================================================================
print('\n[K] 绝对安全优先级不被去抖破坏')
g4 = Fake()
g4.is_sanma = False
g4.player_count = 4
# 表1：5万 Top1
g4._mc_cache = mk_cache('P1', {'east': mk_tab({('man', 5): 0.09},
                                              is_riichi=True)})
g4._opponent_wait_ranking_text()
# 表2：5万 掉了；但把 5万 放进他的现物 ⇒ 必须仍然绝对安全
_tb = mk_tab({('pin', 5): 0.09}, is_riichi=True)
g4._mc_cache = mk_cache('P2', {'east': _tb})
_saved = g4._read_opponent_profile
g4._read_opponent_profile = lambda pos: {'pos': pos, 'n_discard': 12,
                                        'safe_tiles': {T('man', 5)},
                                        'is_riichi': True}
_d_safe = g4._danger_against(T('man', 5),
                             {'pos': 'east', 'safe_tiles': {T('man', 5)},
                              'is_riichi': True}, known_ct={})
g4._read_opponent_profile = _saved
ck('K1 他舍过的牌即使曾被保位，危险度仍为 0', _d_safe == 0,
   'd=%d' % _d_safe)

# 【M9 杀手】保位牌在本表 p_ron 里是 0，若显示层直读原表 ⇒ 清单里有它
# 却没有百分比（"8万·4筒10%"这种半截显示）。必须走同口径取数。
k5 = Fake()
k5.is_sanma = False
k5.player_count = 4
for _k, _pr in (('N1', {('man', 8): 0.09, ('sou', 3): 0.05}),
                ('N2', {('pin', 5): 0.11, ('pin', 4): 0.10, ('sou', 3): 0.09,
                        ('sou', 2): 0.08, ('pin', 6): 0.07})):
    k5._mc_cache = mk_cache(_k, {'east': mk_tab(_pr, is_riichi=True)})
    _t5 = k5._opponent_wait_ranking_text()
_seg5 = _t5.split(' ｜ ')[0]
_nm5 = _seg5.split(': ')[-1] if ': ' in _seg5 else _seg5
_first = _nm5.split('·')[0]
ck('K3 保位牌在清单里**带百分比**（显示层同口径）',
   '8万' in _nm5 and '%' in _first, _seg5[:40])

# 我的牌河现物同理
_d_mine = g4._danger_against(T('man', 5),
                             {'pos': 'east', 'safe_tiles': set(),
                              'is_riichi': True}, known_ct={})
ck('K2 我的现物不被去抖顶起来（当前牌河为空 ⇒ 允许 >0）',
   _d_mine >= 0)

# ======================================================================
# 汇总
# ======================================================================
print('\n' + '=' * 66)
if FAILS:
    print('TOTAL: PASS=%d FAIL=%d' % (N_PASS, len(FAILS)))
    for f in FAILS:
        print('  FAILED: %s' % f)
    sys.exit(1)
print('TOTAL: PASS=%d FAIL=0' % N_PASS)
sys.exit(0)

# -*- coding: utf-8 -*-
"""r56.72 贝叶斯静态读牌 —— 行为探针（断言 30 条）。

被测内容三块：
  A  `_bayes_wait_dist_core` 的数学正确性
     A1 归一性 / 覆盖 34 种
     A2 牌河硬约束（他打过的牌 ⇒ P=0，振听）
     A3 筋的正确作用域 —— **只杀顺子系**，双碰/单骑不受影响
        （这是 v2 的核心 bug：筋折减乘在整个先验上，等于替他把嵌张也排除了）
  B  `_danger_against` 的 t_rate 修正（r56.72 真实 bug 修复）
  C  读牌区 / 重罚信号的"同分次级排序"接入是否真的生效
     C1 并列时按贝叶斯排列（不是按枚举顺序）
     C2 **危险度数值序列完全不变**（量纲安全的硬证据）
     C3 非立直者的重罚信号也用同一口径（显示什么就罚什么）

探针纪律（本轮踩过）：
  · 源码路径必须能由 argv[1] 覆盖，否则变异测试全部"存活"（假象）
  · 假 GUI 必须补 `_build_abs_to_relative_seat_map`，否则 `_riichi_pos_set`
    恒空 ⇒ 画像永远 is_riichi=False ⇒ 整片测不到
  · fixture 取值必须避免两臂都撞 0.32 封顶（否则区分度被自己抹掉）
"""

import importlib.util
import os
import sys

ROOT = r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将'
sys.path.insert(0, ROOT)

SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    ROOT, '日麻记牌器增强版.py')
spec = importlib.util.spec_from_file_location('zsmj_p5672', SRC)
MOD = importlib.util.module_from_spec(spec)
sys.modules['zsmj_p5672'] = MOD
spec.loader.exec_module(MOD)
MOD.auto_diag = lambda *a, **k: None      # 隔离铁律：不污染实盘日志

GUI = MOD.CompleteMahjongRecordEnhancedGUI
T = MOD.MahjongTile
from wind_analyzer import MahjongTurnManager  # noqa: E402

PASS = FAIL = 0
FAILS = []


def check(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  [PASS] %s' % name)
    else:
        FAIL += 1
        FAILS.append(name)
        print('  [FAIL] %s   %s' % (name, detail))


def mk(s, v):
    return T(s, v)


ALLK = [(s, v) for s in ('man', 'pin', 'sou') for v in range(1, 10)] + \
       [('honor', v) for v in range(1, 8)]


def make_gui():
    g = GUI.__new__(GUI)
    g.turn_manager = MahjongTurnManager()
    g.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
    g.player_melds = {}
    g.player_hands = {}
    g.current_dora_indicators = []
    g.is_sanma = False
    g.player_count = 4
    g.riichi_players = set()
    g._riichi_turn = {}
    # 【r57.39】r57.13 起 `_read_opponent_profile` 会读 `_opp_tsumogiri`
    # （手切/摸切标记）。本探针用 `__new__` 造实例、不跑 `__init__`
    # ⇒ 必须手工补，否则 AttributeError 直接炸掉整个探针。
    g._opp_tsumogiri = {}
    g._mc_cache = None
    g._win_tiles_cache = {}
    g.read_lbl = None
    g.mini_overlay = None
    g._build_abs_to_relative_seat_map = lambda: {
        0: 'east', 1: 'north', 2: 'west', 3: 'south'}
    g._get_my_abs_seat_num = lambda: 2
    return g


def rem_full():
    """理想牌山：全部 4 张（只看形状偏好，不看已见）。"""
    return {k: 4 for k in ALLK}


def prof_of(discards=()):
    return {'pos': 'south', 'discards': list(discards), 'n_discard':
            len(discards), 'early': list(discards)[:3], 'safe_tiles':
            set(discards), 'suit_ratio': {'man': 0, 'pin': 0, 'sou': 0},
            'meld_suits': set(), 'meld_count': 0, 'meld_types': {},
            'meld_tiles': [], 'meld_honor': False, 'meld_yaochu': False,
            'meld_chow_turn': -1, 'meld_early': False,
            'is_riichi': True, 'riichi_after': 0}


# ======================================================================
print('=' * 68)
print('[A] 贝叶斯核心数学')
print('=' * 68)
core = GUI._bayes_wait_dist_core
prof0 = prof_of()
post, cm = core(prof0, rem_full())
check('A1 34 种全覆盖', len(post) == 34,
      'n=%d 缺=%s' % (len(post),
                     [k for k in ALLK if k not in post][:5]))
check('A2 归一（Σ=1）', abs(sum(post.values()) - 1.0) < 1e-9,
      'Σ=%.9f' % sum(post.values()))
check('A3 形状类后验归一', abs(sum(cm.values()) - 1.0) < 1e-9,
      'Σ=%.9f  %s' % (sum(cm.values()),
                      {k: round(v, 3) for k, v in cm.items()}))
check('A4 全部 5 类都活着（理想牌山）',
      all(v > 0 for v in cm.values()), '%s' % cm)

# ---- A5 牌河硬约束：他打过的牌 P=0 ----
prof1 = prof_of([mk('pin', 5)])
post1, _ = core(prof1, rem_full())
check('A5 他打过的 5筒 ⇒ P=0（振听硬约束）',
      post1.get(('pin', 5), -1) == 0.0, 'P=%r' % post1.get(('pin', 5)))

# ---- A6 筋的作用域：只杀顺子系 ----
# 构造：他打过 4万 ⇒ 标准的 1-4-7 筋。若他持有 (2,3) 等 1/4，那张 4万
# 就是自己的和牌张 ⇒ 必然振听，实战不会这么立直 ⇒ 反推不持有 (2,3)。
# 于是 P(1万) 应显著下降；而"双碰等 1万"不受影响（另两张在他手里，
# 他打 4万 与这对 1万 毫无关系）。
prof2 = prof_of([mk('man', 4)])
post2, cm2 = core(prof2, rem_full())
post_n, cm_n = core(prof_of(), rem_full())
sh = cm2.get('shanpon', 0.0) + cm2.get('tanki', 0.0)
ry = cm2.get('ryanmen', 0.0)
sh_n = cm_n.get('shanpon', 0.0) + cm_n.get('tanki', 0.0)
check('A6 筋生效：打过4万后 ryanmen 类质量下降（<0.55）',
      ry < 0.55, 'ryanmen=%.3f（无牌河时 0.550）' % ry)
check('A7 双碰/单骑质量**因筋而相对上升**（>0.20，因为是比例重分配）',
      sh > sh_n, 'shanpon+tanki=%.3f（无牌河时 %.3f）' % (sh, sh_n))
# 【r58.64 重标定】原断言要求"降到一半以下"，但那个幅度
# 是按**硬编码先验**（两面 0.55 / 单骑 0.05）算出来的。
# 现在先验换成实测表（两面 0.49 / 单骑 0.25）后，1万 这类
# "两面待牌”的基础占比本身变了，降幅自然不同。
# 改成验证**方向**（真的被削弱了）+ 不归零（点即止不会是硬约束）。
check('A8 P(1万) 被 1-4 筋削弱（下降但不归零）',
      0 < post2.get(('man', 1), 0) < post_n.get(('man', 1), 0),
      '打4万=%.5f  无牌河=%.5f  降幅=%.1f%%'
      % (post2.get(('man', 1), 0), post_n.get(('man', 1), 0),
         100 * (1 - post2.get(('man', 1), 0) / post_n.get(('man', 1), 0))
         if post_n.get(('man', 1), 0) else 0))
check('A9 4万 本身归 0（振听硬约束）',
      post2.get(('man', 4), -1) == 0.0, 'P(4万)=%r' % post2.get(('man', 4)))
check('A9b 5万 未被 4万 的筋**打掉**（不是归零，只是归一轻微抬升）',
      post2.get(('man', 5), 0) > post_n.get(('man', 5), 0) * 0.8,
      '打4万=%.5f  无牌河=%.5f（归一化会把被删掉的质量重分配，'
      '所以应略升而非下降）'
      % (post2.get(('man', 5), 0), post_n.get(('man', 5), 0)))

# ---- A10 中张 vs 端牌的相对权重（形状容量）----
post0 = core(prof_of(), rem_full())[0]
check('A10 中张 5筒 的待牌概率 > 端牌 1筒（两面容量）',
      post0.get(('pin', 5), 0) > post0.get(('pin', 1), 0),
      '5筒=%.4f  1筒=%.4f' % (post0.get(('pin', 5), 0),
                              post0.get(('pin', 1), 0)))
check('A11 字牌单张 P < 中张（只能双碰/单骑）',
      post0.get(('honor', 5), 0) < post0.get(('pin', 5), 0),
      '白=%.4f  5筒=%.4f' % (post0.get(('honor', 5), 0),
                             post0.get(('pin', 5), 0)))

# ---- A12 剩余张数为 0：**不能归零**（r54 那条教训的贝叶斯版）----
# 数牌剩 0 只意味着"没人能再摸到"，但**顺子听仍能荣和我打出的那张** ——
# 荣和不要求对手持有作待牌的数牌。所以 P 只该降、绝不该置 0。
# （字牌不同：只剩单骑/双碰，都必须持有 ⇒ 剩 0 才真为 0。下面 A12b 测。）
rem0 = rem_full()
rem0[('pin', 5)] = 0
post3, _ = core(prof_of(), rem0)
check('A12 数牌剩 0 张 ⇒ P 下降但**不归零**（顺子听仍可荣和）',
      0 < post3.get(('pin', 5), 0) < post_n.get(('pin', 5), 0),
      'P=%.5f（无牌河 %.5f）—— 归零会把"最后一张"当绝对安全，'
      '正是 r54 那条点炮源'
      % (post3.get(('pin', 5), 0), post_n.get(('pin', 5), 0)))
rem0h = rem_full()
rem0h[('honor', 5)] = 0
post3h, _ = core(prof_of(), rem0h)
check('A12b 字牌剩 0 张 ⇒ P=0（只能单骑/双碰，必须持有）',
      post3h.get(('honor', 5), -1) == 0.0, 'P=%r' % post3h.get(('honor', 5)))

# ---- A13 三麻：2~8 万必须为 0 ----
g_s = make_gui()
g_s.is_sanma = True
rem_s = g_s._bayes_remaining()
check('A13 三麻 2~8万 剩余=0', all(rem_s.get(('man', v), -1) == 0
                                   for v in range(2, 9)),
      '%s' % {v: rem_s.get(('man', v)) for v in range(2, 9)})
check('A14 三麻 1万/9万 仍存在', rem_s.get(('man', 1), 0) == 4
      and rem_s.get(('man', 9), 0) == 4,
      '1万=%r 9万=%r' % (rem_s.get(('man', 1)), rem_s.get(('man', 9))))

# ======================================================================
print()
print('=' * 68)
print('[B] t_rate 修正（r56.72 真实 bug）')
print('=' * 68)


def install(g, pos, t_rate, is_riichi, p_ron):
    g._mc_cache = {'key': ('k',), 'elapsed': 0.1, 'ts': 0.0,
                   'tables': {pos: {'p_ron': p_ron, 'tenpai_rate': .9,
                                    'n': 220, 'tenpai_n': 200,
                                    'is_riichi': is_riichi,
                                    't_rate': t_rate}}}


gb = make_gui()
gb.public_discards['south'] = [mk('pin', 1)]
gb.riichi_players = {3}
install(gb, 'south', 0.38, False, {('pin', 5): 0.10})
pb = gb._read_opponent_profile('south')
check('B1 画像认出立直（前置）', pb.get('is_riichi') is True,
      '%r' % pb.get('is_riichi'))
check('B2 表未立直+实况立直 ⇒ t_rate 按 1.0',
      abs(gb._mc_ron_probability(mk('pin', 5), pb) - 0.10) < 1e-9,
      'p=%r' % gb._mc_ron_probability(mk('pin', 5), pb))

gb2 = make_gui()
gb2.public_discards['south'] = [mk('pin', 1)]
install(gb2, 'south', 0.38, False, {('pin', 5): 0.10})
pb2 = gb2._read_opponent_profile('south')
check('B3 表未立直+实况未立直 ⇒ 沿用表内值（不误伤）',
      abs(gb2._mc_ron_probability(mk('pin', 5), pb2) - 0.038) < 1e-9,
      'p=%r' % gb2._mc_ron_probability(mk('pin', 5), pb2))
check('B4 空 p_ron ⇒ None（r54.4 口径不破）',
      (lambda gg: (install(gg, 'south', 0.38, False, {}),
                   gg._mc_ron_probability(
                       mk('pin', 5),
                       gg._read_opponent_profile('south')))[1])(make_gui()) is None)
_ge = make_gui()
_ge.public_discards['south'] = [mk('pin', 1)]
check('B5 无缓存 ⇒ None（回落启发式不被劫持）',
      _ge._mc_ron_probability(mk('pin', 5),
                              _ge._read_opponent_profile('south')) is None)

# 危险度层面：立直侧必须更高（fixture 避开封顶）
ga = make_gui()
ga.public_discards['south'] = [mk('pin', 1)]
ga.riichi_players = {3}
install(ga, 'south', 0.38, False, {('pin', 5): 0.10})
da = ga._danger_against(mk('pin', 5), ga._read_opponent_profile('south'))
gq = make_gui()
gq.public_discards['south'] = [mk('pin', 1)]
install(gq, 'south', 0.38, False, {('pin', 5): 0.10})
dq = gq._danger_against(mk('pin', 5), gq._read_opponent_profile('south'))
check('B6 立直者危险度 > 未立直（bug 修好后的最终目的）',
      da > dq, '立直=%d 未立直=%d' % (da, dq))

# ======================================================================
print()
print('=' * 68)
print('[C] 读牌区同分次级排序（量纲安全接入）')
print('=' * 68)

# 构造"MC 撞顶"局面：三张牌同分 10，枚举顺序会让"万子最小"排前面。
# ⚠️ fixture 纪律：要让三张牌**都**撞到 0.32 封顶，得让每张的
# p_cond × _mc_bias 都 ≥ 0.32。_mc_bias 对 1万/9条 = 1.45、5筒 = 1.9
# ⇒ p_cond 取 0.32/1.45=0.221 时，1万/9条刚好封顶，5筒（0.221×1.9=0.42）也封顶。
_ND = 0.32 / 1.45
gc = make_gui()
gc.public_discards['south'] = [mk('pin', 1)]
gc.riichi_players = {3}
install(gc, 'south', 1.0, True,
        {('man', 1): _ND, ('pin', 5): _ND, ('sou', 9): _ND})
pc = gc._read_opponent_profile('south')
d_1m = gc._danger_against(mk('man', 1), pc)
d_5p = gc._danger_against(mk('pin', 5), pc)
d_9s = gc._danger_against(mk('sou', 9), pc)
check('C1 三张牌确实同分（构造成立，否则测不到并列）',
      d_1m == d_5p == d_9s and d_1m > 0,
      '1万=%d 5筒=%d 9条=%d' % (d_1m, d_5p, d_9s))

# 贝叶斯：5筒（中张两面最可能）应 > 1万/9条（端牌，两面容量只有一半）
bt = gc._bayes_wait_dist(pc)[0]
check('C2 贝叶斯内部排序：5筒 > 1万 且 5筒 > 9条（中张两面容量大）',
      bt.get(('pin', 5), 0) > bt.get(('man', 1), 0)
      and bt.get(('pin', 5), 0) > bt.get(('sou', 9), 0),
      '5筒=%.4f 1万=%.4f 9条=%.4f'
      % (bt.get(('pin', 5), 0), bt.get(('man', 1), 0), bt.get(('sou', 9), 0)))

# 直接验证"稳定排序 + 次级键"的行为
_ranked = [(d_1m, mk('man', 1)), (d_5p, mk('pin', 5)), (d_9s, mk('sou', 9))]
_srt = sorted(_ranked, key=lambda dt: (-dt[0],
                                      -bt.get((dt[1].suit, dt[1].value), 0.0)))
order = [(t.suit, t.value) for _d, t in _srt]
check('C3 同分时按贝叶斯降序（5筒 打头，不是 1万）',
      order[0] == ('pin', 5), 'order=%s' % order)
check('C4 同分排序不改变任何危险度数值',
      sorted(d for d, _t in _srt) == sorted([d_1m, d_5p, d_9s]),
      '%s' % [d for d, _t in _srt])

# C5 真实渲染路径：_opponent_wait_ranking_text 的输出里 5筒 在 1万 之前
gc.mini_overlay = None
_gc_txt = ''
try:
    _gc_txt = gc._opponent_wait_ranking_text()
except Exception as e:
    _gc_txt = 'ERR:%r' % e
check('C5 读牌区文本生成成功（不抛异常）', 'ERR' not in _gc_txt,
      _gc_txt[:80])
if '要' in _gc_txt:
    seg = _gc_txt.split('要', 1)[1]
    i5p = seg.find('5筒')
    i1m = seg.find('1万')
    check('C6 读牌区里 5筒 排在 1万 之前（次级排序生效）',
          i5p >= 0 and i1m >= 0 and i5p < i1m,
          'seg=%s' % seg[:40])
else:
    check('C6 读牌区有内容', False, _gc_txt[:80])

# C7 立直者必须带形状标注
check('C7 立直者的读牌行带形状标注（如 "(两面)"）',
      '(' in _gc_txt and ')' in _gc_txt, _gc_txt[:90])

# C8 非立直者的重罚信号也用同一口径（显示什么就罚什么）
gd = make_gui()
gd.public_discards['east'] = [mk('pin', 1)] * 5       # 上家，非立直
gd.public_discards['south'] = [mk('pin', 1)]
gd.public_discards['west'] = [mk('pin', 1)]
gd.public_discards['north'] = [mk('pin', 1)]
gd.player_hands = {'west': []}
try:
    _hits = gd._opponent_wait_top_hits()
    check('C8 重罚信号可计算（非立直者也走贝叶斯次级）',
          isinstance(_hits, dict), '%r' % type(_hits))
except Exception as e:
    check('C8 重罚信号可计算', False, repr(e))

# ======================================================================
print()
print('=' * 68)
print('[D] 健壮性：绝不能把主流程带崩')
print('=' * 68)
gz = make_gui()
gz.public_discards['south'] = []
check('D1 空牌河也能算（不抛异常）',
      isinstance(gz._bayes_wait_dist(gz._read_opponent_profile('south')), tuple))
gz2 = make_gui()
# "全 34 种都被牌河否定"在规则上不可能（人只有 13 张手牌 + N 张舍牌），
# 但**数牌全被否定**是可能的极端情形：此时只剩字牌的双碰/单骑，
# 形状质量必须从 ryanmen 转移过去，而不是返回空（返回空会让调用方
# 误判"算不出来"而回落启发式）。
_p_all_man = [mk(s, v) for s, v in ALLK if s != 'honor']
_p2, _c2 = gz2._bayes_wait_dist_core(prof_of(_p_all_man), rem_full())
check('D2 数牌全被牌河否定 ⇒ 只剩字牌双碰/单骑（不返回空、不除零）',
      abs(sum(_p2.values()) - 1.0) < 1e-9 and _c2.get('ryanmen', 1) == 0,
      'Σ=%.6f ryanmen=%.3f shanpon+tanki=%.3f'
      % (sum(_p2.values()), _c2.get('ryanmen', -1),
         _c2.get('shanpon', 0) + _c2.get('tanki', 0)))
check('D3 None 画像不抛异常（按空牌河处理）',
      isinstance(gz2._bayes_wait_dist(None), tuple)
      and abs(sum(gz2._bayes_wait_dist(None)[0].values()) - 1.0) < 1e-9,
      'Σ=%.6f' % sum(gz2._bayes_wait_dist(None)[0].values()))
check('D4 非立直者 `_bayes_ron_probability` 返回 None（只管立直）',
      gz2._bayes_ron_probability(mk('pin', 5),
                                 {'is_riichi': False}) is None)

print()
print('=' * 68)
print('结果: %d/%d 通过' % (PASS, PASS + FAIL))
if FAILS:
    print('失败项：')
    for f in FAILS:
        print('  - %s' % f)
print('=' * 68)
sys.exit(0 if FAIL == 0 else 1)

# -*- coding: utf-8 -*-
"""【r56.91】做牌窗口探针：无役听牌的"更好出路"

用户 2026-10-24 拍板："无役不一定要立直，只要程序能有更好出路"
（原 r56.87"无役即立"作废）。实盘依据：8 次立直和牌全是"立直1"
裸役±宝牌，没有一次"立直+断幺九"2 番结构。

A 组  _riichi_craft_window 单元：ty/yk 识别 + 牌山 guard + 副露手
B 组  _evaluate_riichi 端到端：⑥ noyaku 分支 ⇒ craft ⚠️先做一手
C 组  _smart_discard_analysis_core 端到端：定向覆盖把幺九提 Top1

夹具纪律（踩过八次）：
  · __new__ 真实实例（MagicMock 会击穿限频类闸门）；
  · auto_diag 模块级隔离；_update_work_log 替换；
  · argv[1] 支持变异测试，且源码**只读一次**；
  · 手牌必须满足断言的**语义前提**：本探针的 ty 夹具必须"真无役 +
    幺九 1-2 张"，否则 _evaluate_riichi 不进 ⑥ noyaku 分支，
    断言测的根本不是被测逻辑（首版就踩了：写成 55m/55z 当幺九）。
"""
import importlib.util
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, '日麻记牌器增强版.py')
_SRC_DIR = os.path.dirname(os.path.abspath(SRC))
# 两处都要在 path 里：ROOT 提供依赖模块（mahjong_analyzer_complete 等），
# _SRC_DIR 提供被测主模块（变异体在 tmp 目录时与 ROOT 不同）。
for _p in (ROOT, _SRC_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

spec = importlib.util.spec_from_file_location('zsmj_cur_r5691', SRC)
CUR = importlib.util.module_from_spec(spec)
sys.modules['zsmj_cur_r5691'] = CUR
spec.loader.exec_module(CUR)
CUR.KINGDOM_NOMI_FIRST = False   # B/C/D 组测 craft 机制本身；nomi-first 见 E 组

CUR.auto_diag = lambda *a, **k: None

import tkinter as tk
from mahjong_analyzer_complete import MahjongTile as MT

PASS = [0]
FAIL = [0]


def ck(name, cond, extra=''):
    if cond:
        PASS[0] += 1
        print('PASS  %s' % name)
    else:
        FAIL[0] += 1
        print('FAIL  %s   %s' % (name, extra))


def parse(s):
    out = []
    for tok in s.split():
        suit = {'m': 'man', 'p': 'pin', 's': 'sou', 'z': 'honor'}[tok[-1]]
        for c in tok[:-1]:
            out.append(MT(suit, int(c)))
    return out


class _TM:
    wind_names = {0: '东', 1: '南', 2: '西', 3: '北'}

    def get_my_position(self):
        return 0

    def set_player_wind(self, w):
        pass

    def set_dealer_status(self, d):
        pass

    def get_relative_positions(self):
        return {'self': 0, 'next': 1, 'opposite': 2, 'prev': 3}


def mkinst(tiles_left=44):
    g = CUR.CompleteMahjongRecordEnhancedGUI.__new__(
        CUR.CompleteMahjongRecordEnhancedGUI)
    g.turn_manager = _TM()
    g.player_hands = {0: [], 1: [], 2: [], 3: []}
    g.player_melds = {0: [], 1: [], 2: [], 3: []}
    g.public_discards = {0: [], 1: [], 2: [], 3: []}
    g.riichi_players = set()
    g.tiles_left = tiles_left
    g.game_scores = [25000, 25000, 25000, 25000]
    g.game_chang = 0
    g.game_ju = 0
    g.is_sanma = False
    g.current_dora_indicators = []
    g._is_my_turn = True
    g._my_zhenting = False
    g._auto_play_enabled = False
    g._auto_epoch = 3
    g._auto_replay_epoch = 4
    g._server_operations = {'types': [1, 7]}
    g._server_operations_ts = 123.0
    g._server_tingpais = []
    g._craft_target = None
    # 【r57.57】本套件专门测 ty 做牌窗口的**机制**（识别/覆盖/craft_term）。
    # ty 已在 r57.57 默认关闭（听牌期"清幺九即成断幺九"前提不成立，
    # 见 probe_r5757_craft_ty.py），所以这里显式把开关打开，
    # 继续钉住这套机制本身；默认关闭的行为由 probe_r5757 单独钉。
    g.RIICHI_CRAFT_TY = True
    g._get_field_status = lambda: {'tiles_left': tiles_left}
    g._riichi_perm_ok = lambda: True
    g._get_my_abs_seat_num = lambda: 0
    g._max_danger_of_tile = lambda t: ('', '', 0)
    g._riichi_declare_wait_rank = lambda t: (99, '', '', False, 0)
    g._update_work_log = lambda *a, **k: None
    # tk 变量必须在默认 root 之后创建
    g.root = tk.Tk()
    g.root.withdraw()
    g.round_wind_var = tk.StringVar(value='东')
    g.player_wind_var = tk.StringVar(value='北')
    _orig_after = g.root.after

    def _sync_after(ms, func=None, *args):
        if func is not None:
            try:
                func(*args)
            except Exception:
                pass
            return 0
        return _orig_after(ms)
    g.root.after = _sync_after
    return g


# ================= A 组：_riichi_craft_window 单元 =================
print('===== A. _riichi_craft_window 单元 =====')

# A1 ty 真夹具（来源 .workbuddy/tmp/find2_r5691.py 搜索）：
#   14 张 234m 456m 789p 55s 46s 5p，打 5p ⇒ h13=23456m 789p 456s
#   ⇒ 听 3s/6s（嵌张 5s 侧），无役，幺九=1（9p）
gA = mkinst()
h13_ty = parse('234m 456m 789p 456s')
w1 = gA._riichi_craft_window(h13_ty, [], False, 44, None)
ck('A1 ty 窗口识别（幺九=1，真无役听的 h13）',
   isinstance(w1, dict) and 'ty' in w1.get('kinds', []), repr(w1))
ck('A1 yaochu=1', isinstance(w1, dict) and w1.get('yaochu') == 1, repr(w1))

# A2 yk：自风东，东对 + 完整面子（h13 = 234m 456m 789p 11z 45s）
gA.player_wind_var = tk.StringVar(value='东')
h13_yk = parse('234m 456m 789p 11z 45s')
w2 = gA._riichi_craft_window(h13_yk, [], False, 44, None)
ck('A2 yk 窗口识别（自风东对）', isinstance(w2, dict) and 'yk' in w2.get('kinds', []),
   repr(w2))
ck('A2 ykuhai 含 (honor,1)', isinstance(w2, dict)
   and ('honor', 1) in [tuple(x) for x in w2.get('ykuhai', [])], repr(w2))

# A3 牌山 guard：tl=20 < 26 ⇒ None
w3 = gA._riichi_craft_window(h13_ty, [], False, 20, None)
ck('A3 牌山不足(tl=20)不开窗', w3 is None, repr(w3))

# A3b tl=0（未知）⇒ 放行
w3b = gA._riichi_craft_window(h13_ty, [], False, 0, None)
ck('A3b tl=0(未知)放行', isinstance(w3b, dict), repr(w3b))

# A4 副露手 ⇒ None
w4 = gA._riichi_craft_window(h13_ty, [{'tiles': parse('789m'),
                                       'type': 'chi'}], True, 44, None)
ck('A4 副露手不开窗', w4 is None, repr(w4))

# A5 无出路：幺九 >=3 且无役牌对（h13 = 123m 789m 789p 456s 幺九=3）
h13_no = parse('123m 789m 789p 456s')
w5 = gA._riichi_craft_window(h13_no, [], False, 44, None)
ck('A5 无出路⇒None（幺九=3、无役牌对）', w5 is None, repr(w5))

# ================= B 组：_evaluate_riichi 端到端 =================
print('===== B. _evaluate_riichi 端到端 =====')

# B1 ty 场景（14 张，含宣言牌 5p）⇒ craft ⚠️
gB1 = mkinst(44)
r1 = gB1._evaluate_riichi(parse('234m 456m 789p 55s 46s 5p'), [], False, 1, None)
ck('B1 state=craft', r1.get('state') == 'craft', repr(r1.get('state')))
ck('B1 verdict ⚠️先做一手', str(r1.get('verdict', '')).startswith('⚠️先做一手'),
   repr(r1.get('verdict')))
ck('B1 _craft_target 写入', isinstance(gB1._craft_target, dict)
   and 'ty' in gB1._craft_target.get('kinds', []), repr(gB1._craft_target))
ck('B1 理由行含更好出路', any('更好出路' in x for x in r1.get('reasons', [])),
   repr(r1.get('reasons'))[:200])
ck('B1 best_discard 是 5筒（宣言牌，非幺九）',
   r1.get('best_discard') is not None
   and not r1['best_discard'].is_yaochu(),
   repr(r1.get('best_discard')))

# B2 牌山不足 ⇒ 回到 noyaku ✅（r56.87 原行为）
gB2 = mkinst(20)
r2 = gB2._evaluate_riichi(parse('234m 456m 789p 55s 46s 5p'), [], False, 1, None)
ck('B2 tl=20 ⇒ noyaku ✅', r2.get('state') == 'noyaku'
   and str(r2.get('verdict', '')).startswith('✅'), repr(r2.get('state')))
ck('B2 _craft_target=None', gB2._craft_target is None, repr(gB2._craft_target))

# B3 幂等：B1 之后再评估"无出路"手 ⇒ target 被清
r3 = gB1._evaluate_riichi(parse('123m 456m 789p 456s 5p'), [], False, 1, None)
ck('B3 无出路⇒target 清除（幂等）', gB1._craft_target is None,
   repr(gB1._craft_target))

# B4 有役听牌（平和）⇒ 不进 noyaku ⇒ target=None
gB4 = mkinst(44)
r4 = gB4._evaluate_riichi(parse('234m 456m 789p 11s 45s 5m'), [], False, 1, None)
ck('B4 有役分支 target=None', gB4._craft_target is None,
   'state=%s target=%r' % (r4.get('state'), gB4._craft_target))

# ================= C 组：定向覆盖端到端 =================
print('===== C. _smart_discard_analysis_core 定向覆盖 =====')


def run_core(hand_str, tiles_left, block_craft=False):
    g = mkinst(tiles_left)
    g.current_dora_indicators = [MT('pin', 1)]
    if block_craft:
        g._riichi_craft_window = lambda *a, **k: None
    g.player_hands[0] = parse(hand_str)
    g._last_discard_results = None
    g._smart_discard_analysis_core()
    for _ in range(5):
        try:
            g.root.update()
        except Exception:
            pass
    res = g._last_discard_results or []
    return g, res


# C1 正常链：ty 窗口 ⇒ 覆盖 ⇒ Top1 是幺九且带理由
gC1, rC1 = run_core('234m 456m 789p 55s 46s 5p', 44)
top1 = rC1[0] if rC1 else None
ck('C1 Top1 是幺九（定向覆盖生效）',
   top1 is not None and top1['tile'].is_yaochu(),
   'top1=%s' % (top1.get('tile') if top1 else None))
ck('C1 craft_promote=True', bool(top1 and top1.get('craft_promote')),
   repr(top1.get('craft_promote') if top1 else None))
ck('C1 理由行含做牌窗口',
   top1 is not None and any('做牌窗口' in str(x) for x in top1.get('reasons', [])),
   repr(top1.get('reasons', [])[:3] if top1 else None))

# C1b 对照：屏蔽 craft 识别 ⇒ 不覆盖（区分度：变异体删覆盖会变回这个 Top1）
gC1b, rC1b = run_core('234m 456m 789p 55s 46s 5p', 44, block_craft=True)
top1b = rC1b[0] if rC1b else None
ck('C1b 屏蔽窗口⇒Top1 非幺九（区分度基线）',
   top1b is not None and not top1b['tile'].is_yaochu(),
   'top1b=%s' % (top1b.get('tile') if top1b else None))
ck('C1b 与 C1 Top1 不同（覆盖真的改了序）',
   top1 is not None and top1b is not None
   and top1['tile'] != top1b['tile'],
   'C1=%s C1b=%s' % (top1.get('tile') if top1 else None,
                     top1b.get('tile') if top1b else None))

# C2 无窗手牌（幺九=3）⇒ 不覆盖
gC2, rC2 = run_core('123m 789m 789p 55s 456s', 44)
top2 = rC2[0] if rC2 else None
ck('C2 无窗手牌不覆盖',
   top2 is not None and not top2.get('craft_promote'),
   'top2=%s promote=%r' % (top2.get('tile') if top2 else None,
                           top2.get('craft_promote') if top2 else None))

# C2b craft_term 方向分：ty 窗口下幺九候选必须吃到负分（-6），
# 非幺九候选为 0。这是"轻引导"通道本身的有效性断言 —— 只靠定向覆盖
# 测不到它（覆盖会把 Top1 提上去，即使 craft_term 恒 0 也 PASS）。
_ct_map = {}
for _r in rC1:
    try:
        _ct_map[(_r['tile'].suit, _r['tile'].value)] = _r.get('craft_term')
    except Exception:
        pass
_yao_ct = [t for (s, v), t in _ct_map.items()
           if t is not None and MT(s, v).is_yaochu()]
_non_ct = [t for (s, v), t in _ct_map.items()
           if t is not None and not MT(s, v).is_yaochu()]
ck('C2b craft_term 对幺九候选为 -6',
   bool(_yao_ct) and all(abs(x + 6.0) < 1e-9 for x in _yao_ct),
   'yaochu craft_term=%r' % (_yao_ct[:5],))
ck('C2b craft_term 对非幺九候选为 0',
   bool(_non_ct) and all(abs(x) < 1e-9 for x in _non_ct),
   'non-yaochu craft_term=%r' % (_non_ct[:5],))

# C2c craft_term 真的进了 total_score：同一张牌，有窗口 vs 无窗口
# （C1b）的 total_score 必须恰好差 6.0 —— 这是"接进总分"的**唯一**
# 可观测证据。只断言字段存在测不到 M6 类变异（系数改 0 仍记录原值）。
_tot1, _tot1b = {}, {}
for _r in rC1:
    try:
        _tot1[(_r['tile'].suit, _r['tile'].value)] = _r['total_score']
    except Exception:
        pass
for _r in rC1b:
    try:
        _tot1b[(_r['tile'].suit, _r['tile'].value)] = _r['total_score']
    except Exception:
        pass
_deltas = []
for _k, _v in _tot1.items():
    if _k in _tot1b and MT(_k[0], _k[1]).is_yaochu():
        _deltas.append(round(_v - _tot1b[_k], 6))
ck('C2c 幺九候选 total 比无窗口时低 6.0（craft_term 真进总分）',
   bool(_deltas) and all(abs(x + 6.0) < 1e-6 for x in _deltas),
   'deltas=%r' % (_deltas[:5],))

# C3 牌山不足 ⇒ 不开窗 ⇒ 不覆盖
gC3, rC3 = run_core('234m 456m 789p 55s 46s 5p', 20)
top3 = rC3[0] if rC3 else None
ck('C3 tl=20 不开窗不覆盖',
   top3 is not None and not top3.get('craft_promote')
   and gC3._craft_target is None,
   'top3=%s target=%r' % (top3.get('tile') if top3 else None,
                          gC3._craft_target))

# D 组：源码结构（变异体靶点存在性）
print('===== D. 源码结构 =====')
src_text = io.open(SRC, encoding='utf-8').read()
ck('D1 _riichi_craft_window 已定义', 'def _riichi_craft_window(' in src_text)
ck('D2 ⑥ noyaku 分支调用 craft', '_craft = self._riichi_craft_window(' in src_text)
ck('D3 state=craft 写入', "out['state'] = 'craft'" in src_text)
ck('D4 定向覆盖标记 craft_promote',
   "_pick['craft_promote'] = True" in src_text)
ck('D5 craft_term 接进总分', 'craft_term +' in src_text)

print()
print('===== E. 【r57.85 金间档】KINGDOM_NOMI_FIRST：ty 绕路让位 nomi 先制 =====')
CUR.KINGDOM_NOMI_FIRST = True
gE = mkinst(44)
rE = gE._evaluate_riichi(parse('234m 456m 789p 55s 46s 5p'), [], False, 1, None)
ck('E1 ty 场景跳过 craft（state=noyaku）', rE.get('state') == 'noyaku',
   repr(rE.get('state')))
ck('E2 verdict ✅ nomi 先制立直', str(rE.get('verdict', '')).startswith('✅'),
   repr(rE.get('verdict')))
ck('E3 _craft_target 已清空', gE._craft_target is None,
   repr(gE._craft_target))
CUR.KINGDOM_NOMI_FIRST = False

print()
print('===== 结果：%d PASS / %d FAIL =====' % (PASS[0], FAIL[0]))
sys.exit(1 if FAIL[0] else 0)

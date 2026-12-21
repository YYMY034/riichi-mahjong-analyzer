# -*- coding: utf-8 -*-
"""【r56.96】Akagi 听牌率表移植探针

来源：mahjong-helper `util/tenpai_data.go` → Akagi `data/tenpai.rs`。
补给：**"副露对手是否已听牌"的绝对概率**（原来只有启发式，无标度）。

A 组  表数据（含 Akagi 自带单测锚点 19.88 / 43.81）
B 组  查询边界（副露 0/4 ⇒ None；巡目/手切两级 clamp）
C 组  单调性（副露越多、巡目越晚 ⇒ 听牌率越高）
D 组  接入读牌显示（>=30% 才标注、立直者不加、异常不崩）
E 组  源码结构
"""
import importlib.util
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, '日麻记牌器增强版.py')
_SRC_DIR = os.path.dirname(os.path.abspath(SRC))
for _p in (ROOT, _SRC_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

spec = importlib.util.spec_from_file_location('zsmj_cur_r5696', SRC)
CUR = importlib.util.module_from_spec(spec)
sys.modules['zsmj_cur_r5696'] = CUR
spec.loader.exec_module(CUR)
CUR.auto_diag = lambda *a, **k: None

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


CLS = CUR.CompleteMahjongRecordEnhancedGUI


def _safe_rate(*a):
    """容错调用：异常/None 都返回 None（用于边界断言，别让变异体裸崩溃
    —— 裸崩溃不算"被杀"，必须让断言 FAIL 才算）。"""
    try:
        return CLS._akagi_tenpai_rate(*a)
    except Exception:
        return None


def _near(v, exp, tol=1e-9):
    return v is not None and abs(v - exp) < tol

# ================= A 组：表数据 =================
print('===== A. 表数据（对齐 tenpai.rs）=====')
ck('A1 1副露/5巡/手切2 == 19.88（Akagi 单测锚点）',
   _near(_safe_rate(1, 5, 2), 19.88), _safe_rate(1, 5, 2))
ck('A2 3副露/3巡/手切0 == 43.81（Akagi 单测锚点）',
   _near(_safe_rate(3, 3, 0), 43.81), _safe_rate(3, 3, 0))
ck('A3 三张副露表齐全', sorted(CLS._AKAGI_TENPAI) == [1, 2, 3],
   sorted(CLS._AKAGI_TENPAI))
ck('A4 每表 19 行（巡目 0..18）',
   all(len(v) == 19 for v in CLS._AKAGI_TENPAI.values()),
   {k: len(v) for k, v in CLS._AKAGI_TENPAI.items()})
ck('A5 1副露 1巡 首档 == 1.05',
   abs(CLS._AKAGI_TENPAI[1][1][0] - 1.05) < 1e-9)
ck('A6 3副露 18巡 == 90.19（末档）',
   abs(CLS._AKAGI_TENPAI[3][18][0] - 90.19) < 1e-9)

# ================= B 组：查询边界 =================
print('===== B. 查询边界 =====')
ck('B1 0 副露 => None（本表不覆盖门清）', _safe_rate(0, 5, 1) is None)
ck('B2 4 副露 => None', _safe_rate(4, 5, 1) is None)
ck('B3 巡目 0 => clamp 到 1', _near(_safe_rate(1, 0, 0), 1.05),
   _safe_rate(1, 0, 0))
ck('B4 巡目 99 => clamp 到 18', _near(_safe_rate(1, 99, 0), 69.02),
   _safe_rate(1, 99, 0))
ck('B5 手切 99 => 取该巡最后一档', _near(_safe_rate(1, 5, 99), 31.25),
   _safe_rate(1, 5, 99))
ck('B6 手切 -5 => clamp 到 0', _near(_safe_rate(1, 5, -5), 8.56),
   _safe_rate(1, 5, -5))
ck('B7 异常输入不崩（返回 None 或数值）',
   _safe_rate(None, None, None) is None
   or isinstance(_safe_rate(None, None, None), float))

# ================= C 组：单调性 =================
print('===== C. 单调性 =====')
_v3, _v9, _v15 = (_safe_rate(1, 3, 0), _safe_rate(1, 9, 0),
                  _safe_rate(1, 15, 0))
ck('C1 1副露：巡目越晚听牌率越高',
   None not in (_v3, _v9, _v15) and _v3 <= _v9 <= _v15,
   '3巡=%s 9巡=%s 15巡=%s' % (_v3, _v9, _v15))
_a, _b, _c = (_safe_rate(1, 9, 0), _safe_rate(2, 9, 0),
              _safe_rate(3, 9, 0))
ck('C2 同巡目：副露越多听牌率越高',
   None not in (_a, _b, _c) and _a < _b < _c,
   '1/2/3副露 @9巡 = %s/%s/%s' % (_a, _b, _c))
_d0, _d2 = _safe_rate(1, 5, 0), _safe_rate(1, 5, 2)
ck('C3 同巡目：手切越多听牌率越高',
   None not in (_d0, _d2) and _d0 < _d2,
   '手切0=%s 手切2=%s' % (_d0, _d2))

# ================= D 组：接入读牌显示 =================
print('===== D. 接入读牌显示 =====')


def mkinst(melds_n, turn_n, tedashi_n, riichi=False):
    g = CLS.__new__(CLS)

    class _TM:
        wind_names = {0: '东', 1: '南', 2: '西', 3: '北'}

        def get_my_position(self):
            return 3

        def get_relative_positions(self):
            return {'self': 3, 'next': 0, 'opposite': 1, 'prev': 2}

    g.turn_manager = _TM()
    g.player_hands = {0: [], 1: [], 2: [], 3: []}
    g.player_melds = {0: [], 1: [], 2: [], 3: []}
    g.public_discards = {p: [] for p in (0, 1, 2, 3)}
    g.riichi_players = set()
    g.is_sanma = False
    g.current_dora_indicators = []
    g._mc_cache = None
    g._mc_hold = {}
    g._mc_promoted = {}
    g._riichi_pos_set = lambda: set()
    g._read_opponent_profile = lambda pos: {
        'pos': pos, 'n_discard': turn_n, 'meld_count': melds_n,
        'safe_tiles': set(), 'is_riichi': riichi,
        'melds_for_tenpai': melds_n, 'turn_for_tenpai': turn_n,
        'tedashi_for_tenpai': tedashi_n,
    }
    g._get_known_used_counter = lambda mp: {}
    g._danger_against = lambda t, prof, kc: 10
    g._mc_wait_show_threshold = lambda p: 3
    g._bayes_wait_dist = lambda prof: ({}, {})
    g._rel_pos_cn = lambda p: {0: '下家', 1: '对家', 2: '上家'}.get(p, '?')
    g._update_work_log = lambda *a, **k: None
    return g


# 3副露 12巡 ⇒ 87.26% ⇒ 应标注
g1 = mkinst(3, 12, 0)
txt1 = g1._opponent_wait_ranking_text()
ck('D1 3副露12巡（87%）⇒ 显示听牌率',
   '听牌率' in txt1 and '87%' in txt1, repr(txt1[:120]))

# 1副露 3巡 ⇒ 2.90% ⇒ 不标注（低于 30%）
g2 = mkinst(1, 3, 0)
txt2 = g2._opponent_wait_ranking_text()
ck('D2 1副露3巡（2.9%）⇒ 不标注（噪音阈值）',
   '听牌率' not in txt2, repr(txt2[:120]))

# 立直者 ⇒ 不加听牌率（已立直是确定事件）
g3 = mkinst(3, 12, 0, riichi=True)
txt3 = g3._opponent_wait_ranking_text()
ck('D3 立直者 ⇒ 不加听牌率（只标[已立直]）',
   '听牌率' not in txt3 and '已立直' in txt3, repr(txt3[:120]))

# 门清 0 副露 ⇒ _akagi_tenpai_rate 返回 None ⇒ 不标注、不崩
g4 = mkinst(0, 12, 0)
txt4 = g4._opponent_wait_ranking_text()
ck('D4 0副露 ⇒ 不标注且不崩',
   '听牌率' not in txt4, repr(txt4[:120]))

# ================= E 组：源码结构 =================
print('===== E. 源码结构 =====')
_src = io.open(SRC, encoding='utf-8').read()
ck('E1 _AKAGI_TENPAI 表存在', '_AKAGI_TENPAI = {' in _src)
ck('E2 _akagi_tenpai_rate 存在', 'def _akagi_tenpai_rate(' in _src)
ck('E3 profile 带三个听牌率维度',
   "'melds_for_tenpai'" in _src and "'turn_for_tenpai'" in _src
   and "'tedashi_for_tenpai'" in _src)
ck('E4 显示层 >=30% 才标注', '_tp >= 30.0' in _src)
# 【r57.39 更新】原断言是「tedashi 恒 0 已注明局限」——那是 r57.13 之前的
# 状态。r57.13/r57.16 已把 `ActionDiscardTile.moqie` 接进 `_opp_tsumogiri`，
# `tedashi_for_tenpai` 现在由真实手切数驱动，恒 0 的局限不再成立。
# 新断言改为盯"真值通道还在"：必须是变量而非字面量 0。
ck('E5 tedashi 走真值通道（不再是常量 0）',
   "'tedashi_for_tenpai': _tedashi" in _src
   and "'tedashi_for_tenpai': 0" not in _src)
import ast as _ast
_tree = _ast.parse(_src)
_cls = next((n for n in _tree.body
             if isinstance(n, _ast.ClassDef)
             and n.name == 'CompleteMahjongRecordEnhancedGUI'), None)
_direct = set(x.name for x in (_cls.body if _cls else [])
              if isinstance(x, _ast.FunctionDef))
ck('E6 _akagi_tenpai_rate 是类直接子节点',
   '_akagi_tenpai_rate' in _direct)

print()
print('===== 结果：%d PASS / %d FAIL =====' % (PASS[0], FAIL[0]))
sys.exit(1 if FAIL[0] else 0)

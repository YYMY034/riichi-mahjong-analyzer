# -*- coding: utf-8 -*-
"""r57.50 回归探针 —— 「已听牌不许被抬回否决拆掉」。

背景（2026-10-28 22:22:10 实盘，用户原话「这听牌后的行为太奇怪」）：
  副露 2 组，22:21:52 已听牌 `6万/9万【现物】`（有役：役牌·东）。
  下一巡候选：4万 危险 9、8万 危险 0（8万 会退向听）。
  r57.47 的 `_danger_lift_veto(9, 0, 8)` 命中 ⇒ "否决向听优先，保持安全牌打头"
  ⇒ 打 8万 ⇒ **向听 0→1，自己把听牌拆了**。
  22:22:39 候选表自证已经是向听 1（`3筒 向听会从 1 退到 2`），
  最后靠 22:22:51 吃 1筒 才听回来，且听的是全振听的 3筒/6筒。

修法：`_lift_veto_min_danger(base_shanten, thr)` —— 已听牌时门槛抬到档10。
  实测放铳率（130 份回放 / 21100 手）：
    档9  7.9%(n=139) ⇒ 打它保听牌 EV ≈ +315 ⇒ 该打
    档10 40.0%(n=10) ⇒ 打它保听牌 EV ≈ −840 ⇒ 可拆

跑法：
  C:/Users/YYMY/AppData/Local/Programs/Python/Python314/python.exe \
      .workbuddy/tools/probe_r5750_tenpai_no_split.py
退出码：0 = 全 PASS；1 = 有 FAIL
"""
import importlib.util
import os
import sys
import tkinter as tk

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = (sys.argv[1].strip() if len(sys.argv) > 1 and sys.argv[1].strip()
       else os.path.join(ROOT, '日麻记牌器增强版.py'))
sys.path.insert(0, os.path.dirname(os.path.abspath(SRC)))
spec = importlib.util.spec_from_file_location('mj_probe_r5750', SRC)
CUR = importlib.util.module_from_spec(spec)
sys.modules['mj_probe_r5750'] = CUR
spec.loader.exec_module(CUR)

CUR.auto_diag = lambda msg, tag='AUTO': None
MT = CUR.MahjongTile
GUI = CUR.CompleteMahjongRecordEnhancedGUI

FAILS = []
NPASS = [0]


def ck(name, cond, extra=''):
    if cond:
        NPASS[0] += 1
        print('[PASS] %s' % name)
    else:
        FAILS.append(name)
        print('[FAIL] %s %s' % (name, extra))


class MockTM:
    def __init__(self):
        self.wind_names = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}
        self.player_wind = '东'

    def get_my_position(self):
        return 'east'

    def get_relative_positions(self):
        return {}

    def get_current_player(self):
        return 'east'


g = GUI.__new__(GUI)
g.root = tk.Tk()
g.root.withdraw()
g.turn_manager = MockTM()
g.round_wind_var = tk.StringVar(value='东')
g.player_wind_var = tk.StringVar(value='东')
g.is_dealer_var = tk.BooleanVar(value=False)
g.player_hands = {}
g.player_melds = {}
g.public_discards = []
g.current_dora_indicators = []
g.tiles_left = 40


# ══════════════════════════════════════════════════════════════════════
print('=' * 72)
print(' T1  _lift_veto_min_danger 分档（已听牌 vs 未听牌）')
print('=' * 72)
ck('T1.1 已听牌(0) + 阈值8 ⇒ 门槛 10（档9 不够格）',
   GUI._lift_veto_min_danger(0, 8) == 10,
   'got=%r' % (GUI._lift_veto_min_danger(0, 8),))
ck('T1.2 已听牌(0) + 阈值6 ⇒ 门槛 10（不被 thr+1 压低）',
   GUI._lift_veto_min_danger(0, 6) == 10,
   'got=%r' % (GUI._lift_veto_min_danger(0, 6),))
ck('T1.3 一向听(1) + 阈值8 ⇒ 门槛 9（维持原口径）',
   GUI._lift_veto_min_danger(1, 8) == 9,
   'got=%r' % (GUI._lift_veto_min_danger(1, 8),))
ck('T1.4 二向听(2) + 阈值6 ⇒ 门槛 7（维持原口径）',
   GUI._lift_veto_min_danger(2, 6) == 7,
   'got=%r' % (GUI._lift_veto_min_danger(2, 6),))
ck('T1.5 守门未生效(阈值0) ⇒ None（谈不上否决）',
   GUI._lift_veto_min_danger(0, 0) is None,
   'got=%r' % (GUI._lift_veto_min_danger(0, 0),))
ck('T1.6 异常输入 ⇒ None 不抛',
   GUI._lift_veto_min_danger(None, 8) is None
   and GUI._lift_veto_min_danger(0, 'x') is None,
   '%r / %r' % (GUI._lift_veto_min_danger(None, 8),
                GUI._lift_veto_min_danger(0, 'x')))

# ══════════════════════════════════════════════════════════════════════
print('=' * 72)
print(' T2  22:22:10 现场复现（听牌 6万/9万，4万 危险9，8万 危险0）')
print('=' * 72)
D_KEEP, D_DROP, THR = 9, 0, 8
ck('T2.0 旧判据本身仍然命中（_danger_lift_veto 行为不变）',
   GUI._danger_lift_veto(D_KEEP, D_DROP, THR) is True,
   'got=%r' % (GUI._danger_lift_veto(D_KEEP, D_DROP, THR),))

# 已听牌：旧逻辑会否决抬回 ⇒ 拆听牌；新逻辑不该否决
_min_0 = GUI._lift_veto_min_danger(0, THR)
_final_0 = bool(GUI._danger_lift_veto(D_KEEP, D_DROP, THR)
                and D_KEEP >= _min_0)
ck('T2.1 已听牌(0) ⇒ 最终不否决（保住听牌，打 4万 不退向听）',
   _final_0 is False, 'final=%r (min_keep=%r)' % (_final_0, _min_0))

# 一向听：新逻辑必须与原行为完全一致
_min_1 = GUI._lift_veto_min_danger(1, THR)
_final_1 = bool(GUI._danger_lift_veto(D_KEEP, D_DROP, THR)
                and D_KEEP >= _min_1)
ck('T2.2 一向听(1) ⇒ 仍否决（原行为零变化）',
   _final_1 is True, 'final=%r (min_keep=%r)' % (_final_1, _min_1))

# 已听牌 + 档10 ⇒ 仍可否决（真的"必点"级才允许拆听牌）
_min_10 = GUI._lift_veto_min_danger(0, THR)
_final_10 = bool(GUI._danger_lift_veto(10, D_DROP, THR)
                 and 10 >= _min_10)
ck('T2.3 已听牌 + 保向听那张档10 ⇒ 仍否决（40% 放铳才够格）',
   _final_10 is True, 'final=%r' % (_final_10,))

# 已听牌 + 退向听里没有安全牌 ⇒ 本来就不该否决
_final_nosafe = bool(GUI._danger_lift_veto(9, 7, THR))
ck('T2.4 退向听里没有安全牌(危险7) ⇒ 不否决（与听牌无关）',
   _final_nosafe is False, 'final=%r' % (_final_nosafe,))

# 全组合矩阵：确认"已听牌"只影响 d_keep ∈ {9}，其它一格不变
print('  ---- 全组合矩阵（行=向听, 列=d_keep, thr=8, d_drop=0）----')
_diff = []
for _sh in (0, 1, 2):
    row = []
    for _dk in range(0, 11):
        _old = GUI._danger_lift_veto(_dk, 0, THR)
        _mk = GUI._lift_veto_min_danger(_sh, THR)
        _new = bool(_old and _mk is not None and _dk >= _mk)
        row.append('%d:%s%s' % (_dk, 'Y' if _new else '-',
                                '' if _new == _old else '←变化'))
        if _new != _old:
            _diff.append((_sh, _dk, _old, _new))
    print('   向听%d  %s' % (_sh, ' '.join(row)))
ck('T2.5 只有「已听牌 + d_keep=9」这一格从 Y 变 -（收窄到最小）',
   _diff == [(0, 9, True, False)], 'diff=%r' % (_diff,))

# ══════════════════════════════════════════════════════════════════════
print('=' * 72)
print(' T3  源码在位（防"改了函数没接上"）')
print('=' * 72)
with open(SRC, 'r', encoding='utf-8') as f:
    _src = f.read()
ck('T3.1 调用点用了 _lift_veto_min_danger', '_lift_veto_min_danger(' in _src)
ck('T3.2 调用点把结果并进 _veto_lift',
   '_veto_lift = bool(_d_keep >= _min_keep)' in _src)
ck('T3.3 传的是 base_shanten 而不是常数',
   'self._lift_veto_min_danger(\n                            base_shanten, _apply)' in _src)
ck('T3.4 已听牌门槛引用 _EXTREME_VETO',
   'max(_t + cls._LIFT_VETO_OVER, cls._EXTREME_VETO)' in _src)
ck('T3.5 原 _danger_lift_veto 签名未改（既有探针兼容）',
   'def _danger_lift_veto(cls, d_keep, d_drop, thr):' in _src)

# ══════════════════════════════════════════════════════════════════════
print()
print('=' * 72)
print(' 合计：PASS %d / %d' % (NPASS[0], NPASS[0] + len(FAILS)))
if FAILS:
    print(' FAIL %d 项：' % len(FAILS))
    for _f in FAILS:
        print('   - %s' % _f)
print('=' * 72)
try:
    g.root.destroy()
except Exception:
    pass
sys.exit(1 if FAILS else 0)

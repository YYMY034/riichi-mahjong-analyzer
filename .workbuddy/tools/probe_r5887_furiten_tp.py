# -*- coding: utf-8 -*-
"""r58.87 探针：振听听牌收紧 —— 听牌但全部待牌不能荣和 ⇒ 守门阈值 -2。

## 实锤（2026-11-11 17:41 局4，-11,600）
  手听 7条（自己打过 = 振听，只能自摸活4），无立直中盘守门阈值 8
  ⇒ 连摸连打 7筒(危7)/8筒(危7) 全被放行，8筒 被荣。

## 返回值契约
  _apply_danger_guard 返回"实际使用的阈值"；没有候选超线时返回 0
  （无分区意义）。⇒ 用一个 危7 候选做行为差分：
    收紧生效（阈值 7）⇒ 危7 被垫后 ⇒ 返回 7
    未收紧（阈值 8）⇒ 危7 安全通过 ⇒ 返回 0

用法：ZSMJ_NO_LOCK=1 python -X utf8 probe_r5887_furiten_tp.py
"""
import io
import os
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

FAILS = []


def chk(name, cond, detail=''):
    print('  [%s] %s%s' % ('PASS' if cond else 'FAIL', name,
                           ('  → %s' % str(detail)) if detail else ''))
    if not cond:
        FAILS.append(name)


import importlib.util                                  # noqa: E402

_spec = importlib.util.spec_from_file_location('gui_mod', SRC)
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)
G = mod.CompleteMahjongRecordEnhancedGUI

_old_diag = mod.auto_diag
mod.auto_diag = lambda m, tag='DEFENSE': None

R = [{'tile': '7p', 'total_score': 10, 'danger_score': 7},
     {'tile': '1z', 'total_score': 20, 'danger_score': 3}]


def thr(riichi, shanten, furiten, wall=20, opp=None, discount=None,
        endmin=None):
    _od, _oe = mod.FURITEN_TP_DISCOUNT, mod.ENDGAME_DANGER_MIN
    if discount is not None:
        mod.FURITEN_TP_DISCOUNT = discount
    if endmin is not None:
        mod.ENDGAME_DANGER_MIN = endmin
    try:
        return G._apply_danger_guard(
            [dict(x) for x in R], riichi, False, shanten,
            tiles_left=wall, opp_tenpai=opp, wait_furiten=furiten)
    finally:
        mod.FURITEN_TP_DISCOUNT, mod.ENDGAME_DANGER_MIN = _od, _oe


print('[A] 有立直+听牌+振听 ⇒ 危7 被垫后（返回 7）')
_a = thr(True, 0, True)
chk('A1 返回 7', _a == 7, _a)

print('[B] 无立直+中盘+振听 ⇒ 危7 被垫后（返回 7）')
_b = thr(False, 0, True, wall=20)
chk('B1 返回 7', _b == 7, _b)

print('[C] 振听但一向听 ⇒ 不收紧，危7 仍安全（返回 0）')
_c = thr(False, 1, True, wall=20)
chk('C1 返回 0', _c == 0, _c)

print('[D] 振听=False ⇒ 不收紧，危7 仍安全（返回 0）')
_d = thr(False, 0, False, wall=20)
chk('D1 返回 0', _d == 0, _d)

print('[E] 终盘(墙10) ⇒ 本来就 7，振听与否都垫后')
_e1 = thr(False, 0, True, wall=10)
_e2 = thr(False, 0, False, wall=10)
chk('E1 两者都=7', _e1 == 7 and _e2 == 7, (_e1, _e2))

print('[F] 回滚开关=0 ⇒ 不收紧（返回 0）')
_f = thr(False, 0, True, wall=20, discount=0)
chk('F1 返回 0', _f == 0, _f)

print('[G] 金间档（ENDGAME_DANGER_MIN=6）⇒ 收紧到 6（返回 6）')
_g = thr(True, 0, True, endmin=6)
chk('G1 返回 6', _g == 6, _g)

print('[H] 源码')
src = open(SRC, encoding='utf-8').read()
chk('H1 常量默认 2', "ZSMJ_FURITEN_TP_DISCOUNT', '2'" in src)
chk('H2 签名带 wait_furiten', 'wait_furiten=False' in src)
chk('H3 调用点传 _my_zhenting',
    "wait_furiten=bool(getattr(self, '_my_zhenting', False))" in src)
_k = src.find('【r58.87】振听听牌收紧')
chk('H4 判据块存在且唯一', _k > 0 and src.count('振听听牌(全部待牌不能荣和)') == 1)

mod.auto_diag = _old_diag
print()
if FAILS:
    print('FAILED %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('ALL PASS')

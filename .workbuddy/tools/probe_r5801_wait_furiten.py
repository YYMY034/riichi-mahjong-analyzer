# -*- coding: utf-8 -*-
"""r58.1 探针：振听待牌不许按「能荣和」算和率

用户 2026-11-01 23:47 原话：
    "然后知道别人是要7筒的，然后怎么还打出了，就是碰了太多了，然后只剩
     两张牌，这个时候就要危险度介入吧，别家都立直了也计算出他要7筒了"

实盘（`工作日志_20261101_233316.txt` L15695~15765 + `auto_debug`）：
    23:28:15  我自己打出 2条            ← 关键：2条 进了自家河
    23:31:56  玩家2出牌 6筒 → 自动碰
    23:31:58  副露 666p ⇒ 手牌只剩 **7筒 2条** 两张（4 副露）
    23:31:58  [DEFENSE] 全候选都危险 ⇒ 已按危险度升序择优（2条 在前）
    23:31:58  [WAIT] 待牌和率重排：7筒（和率 51%）顶替 2条（37%）
    23:31:58  [GUARD] 守门漏：阈值6 但 Top1 危险 8（最安全候选 7）
                      ⇒ 全候选都超线(无安全牌，合理)      ← 放行
    23:32:00  打 7筒 ⇒ 服务器："你现在是**振听**状态"
    23:32:01  🎉 玩家2荣和（和牌 7p）

根因不是"危险度没介入"，而是**和率算错了**：
  · 打 7筒 ⇒ 待牌 **2条**，2条 在我河里 ⇒ **振听** ⇒ 只能自摸
  · 打 2条 ⇒ 待牌 **7筒**，7筒 不在我河里 ⇒ 可以荣和
但 `_akagi_agari_rate` 调用时**没传 `is_furiten`**（默认 False）⇒ 振听那侧
按活待算成 51%，活待那侧只有 37% ⇒ 排序反了。

断言：
  A 和率：振听待牌必须显著低于同牌活待（is_furiten 真的生效）
  B 实盘那一手：修复后 Top1 = 2条（打 2条，待 7筒，不振听）
  C 开关关 ⇒ 复现旧行为（Top1 = 7筒）
  D 非振听手：开关开/关**结果完全相同**（零影响）
  E 全部候选都振听：不崩、仍能排序
  F 开关默认必须是开的
"""
import io
import os
import sys
import importlib.util

if hasattr(sys.stdout, 'buffer'):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                                  write_through=True)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, ROOT)
GUI_FILE = os.environ.get('ZSMJ_GUI_FILE') or os.path.join(
    ROOT, '日麻记牌器增强版.py')


def load(name):
    spec = importlib.util.spec_from_file_location(name, GUI_FILE)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


mod = load('zsmj_r5801')
T = mod.MahjongTile
G = mod.CompleteMahjongRecordEnhancedGUI

FAILS = []


def ck(name, cond, detail=''):
    if cond:
        print(f'  [OK] {name}')
    else:
        print(f'  [FAIL] {name}  {detail}')
        FAILS.append(name)


def tile(suit, v):
    return T(suit, v)


def make_obj(m):
    """不走 __init__（会起 Tk），只借用方法"""
    o = m.CompleteMahjongRecordEnhancedGUI.__new__(
        m.CompleteMahjongRecordEnhancedGUI)
    o.public_discards = {0: [], 1: [], 2: [], 3: []}
    return o


# ══════════════════════════════════════════════════════════
# 实盘夹具：4 副露 + 手牌只剩 7筒 / 2条
#   副露 = 白(555z) 碰、4筒(444p) 碰、4-5-6条 吃(046s)、6筒(666p) 碰
#   自家河含 2条（23:28:15 打的），不含 7筒
# ══════════════════════════════════════════════════════════
MELDS = [
    {'tiles': [tile('honor', 5)] * 3},
    {'tiles': [tile('pin', 4)] * 3},
    {'tiles': [tile('sou', 4), tile('sou', 5), tile('sou', 6)]},
    {'tiles': [tile('pin', 6)] * 3},
]
HAND = [tile('pin', 7), tile('sou', 2)]
RIVER = [tile('man', 1), tile('honor', 7), tile('man', 9), tile('honor', 1),
         tile('sou', 2), tile('man', 1), tile('man', 9), tile('sou', 9),
         tile('pin', 5), tile('honor', 4), tile('man', 6), tile('sou', 7),
         tile('sou', 7), tile('honor', 7), tile('sou', 5), tile('man', 6),
         tile('sou', 9)]


def run_fixture(m, hand, melds, river, order, flag_env):
    """跑一次重排，返回 (返回值, 排完的 tile 名列表)"""
    o = make_obj(m)
    o.public_discards = {0: list(river), 1: [], 2: [], 3: []}
    results = [{'tile': t, 'yaku_reach_after': 0} for t in order]
    rc = o._apply_wait_quality_rerank(
        results, list(hand), 0, melds, known_ct={}, danger_thr=0,
        riichi_now=False)
    return rc, [str(r['tile']) for r in results]


print('=== A 和率：振听 vs 活待 ===')
o = make_obj(mod)
_r_live = o._akagi_agari_rate([tile('sou', 2)], known_ct={},
                              my_river=[], is_furiten=False)
_r_furi = o._akagi_agari_rate([tile('sou', 2)], known_ct={},
                              my_river=[tile('sou', 2)], is_furiten=True)
print(f'  2条 待牌：活待 {_r_live:.1f}% ｜ 振听 {_r_furi:.1f}%')
ck('A1 is_furiten 真的降和率', _r_furi < _r_live - 5,
   f'活待={_r_live:.1f} 振听={_r_furi:.1f}')
ck('A2 振听和率不该高于 25%（自摸口径）', _r_furi <= 25.0,
   f'实际={_r_furi:.1f}')

print('=== B 实盘那一手（修复后） ===')
_rc, _order = run_fixture(mod, HAND, MELDS, RIVER,
                          [tile('sou', 2), tile('pin', 7)], '1')
print(f'  返回={_rc}  排完={_order}')
ck('B1 Top1 必须是 2条（打 2条 ⇒ 待 7筒，不振听）',
   _order[0] == '2条', f'实际={_order}')
ck('B2 这一手不该被重排改动（2条 本来就是第一）', _rc == 0,
   f'返回={_rc}')

print('=== C 开关关 ⇒ 复现旧行为 ===')
os.environ['ZSMJ_WAIT_FURITEN'] = '0'
mod_off = load('zsmj_r5801_off')
_rc2, _order2 = run_fixture(mod_off, HAND, MELDS, RIVER,
                            [tile('sou', 2), tile('pin', 7)], '0')
print(f'  返回={_rc2}  排完={_order2}')
ck('C1 旧口径下 7筒 顶到 Top1（复现实盘）',
   _order2[0] == '7筒', f'实际={_order2}')
ck('C2 旧口径确实改了顺序', _rc2 == 1, f'返回={_rc2}')
del os.environ['ZSMJ_WAIT_FURITEN']

print('=== D 非振听手：零影响 ===')
# 手牌 7筒 2条，但河里**没有** 2条 ⇒ 两侧都不振听
RIVER_CLEAN = [t for t in RIVER if not (t.suit == 'sou' and t.value == 2)]
_rc3, _order3 = run_fixture(mod, HAND, MELDS, RIVER_CLEAN,
                            [tile('sou', 2), tile('pin', 7)], '1')
_rc4, _order4 = run_fixture(mod_off, HAND, MELDS, RIVER_CLEAN,
                            [tile('sou', 2), tile('pin', 7)], '0')
print(f'  开={_rc3}/{_order3}   关={_rc4}/{_order4}')
ck('D1 非振听手 开/关结果完全相同',
   (_rc3, _order3) == (_rc4, _order4),
   f'开={_rc3}/{_order3} 关={_rc4}/{_order4}')

print('=== E 两侧都振听：不崩 ===')
# 河里同时有 2条 与 7筒 ⇒ 两个待牌都振听
RIVER_BOTH = list(RIVER) + [tile('pin', 7)]
try:
    _rc5, _order5 = run_fixture(mod, HAND, MELDS, RIVER_BOTH,
                                [tile('sou', 2), tile('pin', 7)], '1')
    ck('E1 两侧都振听不崩且有结果', len(_order5) == 2,
       f'实际={_order5}')
except Exception as e:
    ck('E1 两侧都振听不崩且有结果', False, f'异常={e!r}')

print('=== F 开关默认开 ===')
# 常量在**类体**里（与 WAIT_RERANK_ON 同处），不是模块级
ck('F1 WAIT_RERANK_FURITEN 默认 True',
   G.WAIT_RERANK_FURITEN is True, f'实际={G.WAIT_RERANK_FURITEN!r}')
ck('F2 关掉时是 False',
   mod_off.CompleteMahjongRecordEnhancedGUI.WAIT_RERANK_FURITEN is False,
   f'实际={mod_off.CompleteMahjongRecordEnhancedGUI.WAIT_RERANK_FURITEN!r}')
src = open(GUI_FILE, encoding='utf-8').read()
ck('F3 调用点真的传了 is_furiten',
   'is_furiten=_furi) or 0.0)' in src)
ck('F4 振听状态写进留痕', "_r['_wait_furi'] = bool(_furi)" in src)

print()
if FAILS:
    print(f'❌ {len(FAILS)} 项失败：' + ', '.join(FAILS))
    sys.exit(1)
print('✅ 全部通过')

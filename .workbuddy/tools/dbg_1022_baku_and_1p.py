"""【r56.81 诊断】23:08 局两个用户报障的离线复现

场景1（用户："有3个白，算法还是给白出了"）：
  暗手 12345s 555z（3 白）+ 副露 123m / 456m
  → 引擎推荐打白，理由"可做三色同顺"
  疑点 B1: 主程序把"三元牌对子"当役（真引擎只认刻子）
  疑点 B2: _evaluate_big_yaku_strength 里 complete_suits>=2 就报"三色同顺"

场景2（用户："手里三个一筒没役啊，也不出"）：
  暗手 111234p 6688s + 杠 2222s（23:25:12 那手）

纪律：源码路径支持 argv[1]；导入后立刻隔离 auto_diag / _update_work_log。
"""

import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, '日麻记牌器增强版.py')

_SRC_DIR = os.path.dirname(os.path.abspath(SRC))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

spec = importlib.util.spec_from_file_location('mj_dbg_r5681', SRC)
CUR = importlib.util.module_from_spec(spec)
sys.modules['mj_dbg_r5681'] = CUR
spec.loader.exec_module(CUR)

CUR.auto_diag = lambda msg, tag='AUTO': None
if hasattr(CUR.CompleteMahjongRecordEnhancedGUI, '_update_work_log'):
    CUR.CompleteMahjongRecordEnhancedGUI._update_work_log = lambda *a, **k: None

from mahjong_analyzer_complete import MahjongTile as MT

G = CUR.CompleteMahjongRecordEnhancedGUI
g = G.__new__(G)


def T(s, v):
    return MT(s, v)


_SUIT = {'m': 'man', 'p': 'pin', 's': 'sou', 'z': 'honor'}


def parse(s):
    out = []
    for tok in s.split():
        out += [MT(_SUIT[tok[-1]], int(c)) for c in tok[:-1]]
    return out


print('=' * 70)
print(' 场景1-A: 役牌口径（主程序 vs 真引擎）')
print('=' * 70)

for label, tiles in [
    ('白对子 2 张', [T('honor', 5)] * 2),
    ('白刻子 3 张', [T('honor', 5)] * 3),
]:
    r = g._open_hand_yaku_routes(tiles, [])
    print(f'  主程序 {label}: routes={r["routes"]}  dead={r["dead"]}')

print()
print('=' * 70)
print(' 场景1-B: 21:59 场景 —— 12345s 555z（3 白）+ 副露 123m/456m')
print('=' * 70)

hand_s1 = parse('12345s') + [T('honor', 5)] * 3
melds_s1 = [{'tiles': parse('123m'), 'type': 'chi', 'is_ankan': False},
            {'tiles': parse('456m'), 'type': 'chi', 'is_ankan': False}]
r1 = g._open_hand_yaku_routes(hand_s1, melds_s1)
print(f'  routes={r1["routes"]}')
print(f'  potential={r1.get("potential")}')
print(f'  dead={r1["dead"]}  shanten={r1.get("shanten")}')

# 打出 1 张白后
hand_after = parse('12345s') + [T('honor', 5)] * 2
r2 = g._open_hand_yaku_routes(hand_after, melds_s1)
print(f'  >>> 打出 1 张白后: routes={r2["routes"]}  dead={r2["dead"]}')
print('      （真引擎口径：55z 白对子不成立役 ⇒ 应无役牌）')

print()
print('=' * 70)
print(' 场景1-C: 大番路线（_evaluate_big_yaku_strength）')
print('=' * 70)
all_tiles_s1 = hand_s1 + parse('123m') + parse('456m')
score, routes = g._evaluate_big_yaku_strength(all_tiles_s1, True, known_used=None)
print(f'  等效手牌 14 张 = 12345s 555z 123m 456m')
print(f'  big_yaku_score={score}  routes={routes}')
print('  >>> 数牌只有 万/条 两种花色，"三色同顺"不可能成立')

print()
print('=' * 70)
print(' 场景2: 111234p 6688s + 杠 2222s（1筒 3 张）')
print('=' * 70)

hand_s2 = parse('111234p') + parse('6688s')
melds_s2 = [{'tiles': parse('2222s'), 'type': 'kan', 'is_ankan': False}]
r3 = g._open_hand_yaku_routes(hand_s2, melds_s2)
print(f'  routes={r3["routes"]}')
print(f'  potential={r3.get("potential")}')
print(f'  dead={r3["dead"]}  shanten={r3.get("shanten")}')

all_tiles_s2 = hand_s2 + parse('2222s')
score2, routes2 = g._evaluate_big_yaku_strength(all_tiles_s2, True, known_used=None)
print(f'  big_yaku_score={score2}  routes={routes2}')

print()
print('  --- 1筒 单独评估 ---')
for desc, tiles in [('111p（3 张 1 筒）', parse('111p')),
                    ('1p 单张', parse('1p'))]:
    rr = g._open_hand_yaku_routes(tiles, [])
    print(f'  {desc}: routes={rr["routes"]} potential={rr.get("potential")} dead={rr["dead"]}')

print()
print('  --- 全手 111234p 6688s 去掉 1 张 1p 后 ---')
hand_s2b = parse('11234p') + parse('6688s')
r4 = g._open_hand_yaku_routes(hand_s2b, melds_s2)
print(f'  routes={r4["routes"]}  dead={r4["dead"]}  shanten={r4.get("shanten")}')

# -*- coding: utf-8 -*-
"""【r57.36】否决级危险档闸门 —— 沉底只许在同一向听档内。

## 实盘锤死（2026-10-27 16:25:28）

    手牌 `367m 34588p 034s` + 碰发(666z)  —— **已经听牌**
    打 3万 = 唯一保持听牌的切法（听 5万/8万）；其余每一张都退回 1 向听
    读牌榜：各家要 6万/7万/8万/5万/4筒/7条 —— **没有 3万**
    但 3万 danger=10 ⇒ 旧闸门跨档沉底 ⇒ 改打 7万(档9)

日志原文：
    17889 [DEFENSE] 保向听组全是危险牌(3万)但牌山还剩 15 张 ⇒ 维持向听优先
    17906 [DEFENSE] 否决级危险档(3万/6万/5条, 危险度>=10)…沉到队尾 ⇒ 改打 7万
    17908 [PLAY] 排程检查：推荐=7万
⇒ 两条规则互相打架，后执行的跨档闸门赢 ⇒ **听牌被亲手拆掉**，
   之后 4 巡再没听回来；而"高危"的 7万/4筒/1筒/9筒 打出去一张都没铳。

## 判据
"要不要牺牲向听保命"是**场况判断**（弃和 / `_fold_sort`）的职责 ——
弃和模式下调用方本来就不进本闸门（`if not _fold_sort`）。
本闸门只该回答"**同样向听档内**先打哪张"。

## 断言
A. 档0 只剩否决级、档1 有安全牌 ⇒ **不许跨档**，档0 那张仍是 Top1
B. 档0 内既有否决级又有安全牌 ⇒ 档内照旧沉底（旧能力不退化）
C. 整档全是否决级 ⇒ 档内原样（无处可沉）
D. 无否决级 ⇒ 完全不改序
E. 返回值为"被沉底的张数"，且只数档内实际移动的

用法：python probe_r5736_veto_tier.py [源码路径]
"""

import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = (sys.argv[1].strip() if len(sys.argv) > 1 and sys.argv[1].strip()
       else os.path.join(ROOT, '日麻记牌器增强版.py'))
if os.path.dirname(os.path.abspath(SRC)) not in sys.path:
    sys.path.insert(0, os.path.dirname(os.path.abspath(SRC)))

spec = importlib.util.spec_from_file_location('mj_veto36', SRC)
MOD = importlib.util.module_from_spec(spec)
sys.modules['mj_veto36'] = MOD
spec.loader.exec_module(MOD)
MOD.auto_diag = lambda *a, **k: None

G = MOD.CompleteMahjongRecordEnhancedGUI

P = F = 0
FAILS = []


def chk(name, cond, extra=''):
    global P, F
    if cond:
        P += 1
        print('  [PASS] %s' % name)
    else:
        F += 1
        FAILS.append(name)
        print('  [FAIL] %s   %s' % (name, extra))


def cand(tile, danger, sc):
    return {'tile': tile, 'danger_score': danger, 'shanten_change': sc,
            'total_score': 0.0, 'opp_danger': {}}


def names(rs):
    return [r['tile'] for r in rs]


print('=' * 74)
print(' r57.36 否决级闸门 · 沉底只许同档内')
print('=' * 74)
print(' 阈值 _EXTREME_VETO = %d' % G._EXTREME_VETO)

# ---------- A: 跨档沉底必须被禁止 ----------
print('\n[A] 档0 只剩否决级(3万,10)，档1 有安全牌(7筒,3)')
rs = [cand('3万', 10, 0), cand('7筒', 3, 1)]
n = G._apply_veto_guard(rs, ())
print('    结果: %s   沉底数=%d' % (names(rs), n))
chk('A1 保听牌的 3万 仍是 Top1（不许被退向听的牌挤下去）',
    names(rs)[0] == '3万', '实际 %s' % names(rs))
chk('A2 跨档未移动 ⇒ 沉底数=0', n == 0, '实际 %d' % n)
chk('A3 整体顺序完全不变', names(rs) == ['3万', '7筒'], '实际 %s' % names(rs))

# ---------- B: 档内沉底能力不退化 ----------
print('\n[B] 档0 内：3万(10) + 5筒(2)；档1：7筒(1)')
rs = [cand('3万', 10, 0), cand('5筒', 2, 0), cand('7筒', 1, 1)]
n = G._apply_veto_guard(rs, ())
print('    结果: %s   沉底数=%d' % (names(rs), n))
chk('B1 档内把 3万 沉到同档的 5筒 之后', names(rs) == ['5筒', '3万', '7筒'],
    '实际 %s' % names(rs))
chk('B2 档1 的 7筒 没被提到 3万 前面（不跨档）',
    names(rs).index('7筒') > names(rs).index('3万'), '实际 %s' % names(rs))
chk('B3 沉底数=1', n == 1, '实际 %d' % n)

# ---------- C: 整档全否决 ----------
print('\n[C] 档0 内 3万(10) + 6万(10) 全否决；档1 有 7筒(3)')
rs = [cand('3万', 10, 0), cand('6万', 10, 0), cand('7筒', 3, 1)]
n = G._apply_veto_guard(rs, ())
print('    结果: %s   沉底数=%d' % (names(rs), n))
chk('C1 整档全否决 ⇒ 档内原样（无处可沉），档0 仍在前',
    names(rs) == ['3万', '6万', '7筒'], '实际 %s' % names(rs))
chk('C2 沉底数=0', n == 0, '实际 %d' % n)

# ---------- D: 无否决级 ----------
print('\n[D] 全部 < 阈值')
rs = [cand('3万', 8, 0), cand('7筒', 9, 1)]
n = G._apply_veto_guard(rs, ())
print('    结果: %s   沉底数=%d' % (names(rs), n))
chk('D1 无否决级 ⇒ 顺序完全不变', names(rs) == ['3万', '7筒'],
    '实际 %s' % names(rs))
chk('D2 沉底数=0', n == 0, '实际 %d' % n)

# ---------- E: opp_danger 生效口径（非立直对手）----------
print('\n[E] opp_danger 也算否决级（r56.43 口径不能丢）')
r1 = cand('3万', 2, 0)
r1['opp_danger'] = {'south': 10}
r2 = cand('5筒', 3, 0)
rs = [r1, r2]
n = G._apply_veto_guard(rs, ())
print('    结果: %s   沉底数=%d' % (names(rs), n))
chk('E1 opp_danger=10 触发档内沉底', names(rs) == ['5筒', '3万'],
    '实际 %s' % names(rs))
# E2 用**真实口径**验，不留占位断言：south 是立直者时 opp_danger 不参与
# （立直者的危险度已由 danger_score 计入，重复计会把牌虚抬成否决级）
r1 = cand('3万', 2, 0)
r1['opp_danger'] = {'south': 10}
rs = [r1, cand('5筒', 3, 0)]
n = G._apply_veto_guard(rs, ('south',))
print('    立直者(south)场景: %s   沉底数=%d' % (names(rs), n))
chk('E2 立直者的 opp_danger 不重复计入 ⇒ 不沉底',
    names(rs) == ['3万', '5筒'] and n == 0, '实际 %s n=%d' % (names(rs), n))

print('\n' + '=' * 74)
print(' 合计 %d PASS / %d FAIL' % (P, F))
if FAILS:
    for x in FAILS:
        print('   FAIL: %s' % x)
print('=' * 74)
sys.exit(0 if F == 0 else 1)

# -*- coding: utf-8 -*-
"""r57.60 探针：`役可达性` 被 `向听硬约束` 推翻（"打成无役死牌"的第二条通路）。

实盘证据（`logs/auto_debug_20261029.log`，102 个 TOPT RACE 决策点）
------------------------------------------------------------------
回退次数排行：

| 回退层 | 次数 |
|---|---|
| 守门重分区 | 6 |
| **向听硬约束** | **5** |
| 待牌和率重排 | 4（r57.59 已修） |
| 危险守门 | 2 |

那 5 条的原文形态完全一致：

```
排序 2筒 → 役可达性 9万 → 向听硬约束 2筒   ↩回退:向听硬约束
```

解码：`役可达性`（L9828）已经把「打后即成立役」的 9万 提到 Top1，
紧接其后的 `向听硬约束`（L9863，**只看向听数**）又把它按回去。

代码违反自己的契约
------------------
`_reach_class` 第 ① 档注释原文：「打后即成立役（**任何巡目都最高优先**）」，
而下一个 30 行就推翻了它。

为什么此时该让役赢
------------------
该层只在 `_reach_before > 0`（打前无役）时跑，注释写明「门清 reach 恒 0
⇒ 跳过」，命中的必然是**副露手**；副露手不能立直 ⇒ 无役 = 死手，
"保住向听"毫无价值（听也白听）。

断言分组
--------
  T1 复现冲突（修复前应该重排成"2筒在前"，修复后"9万在前"）
  T2 触发条件和边界（reach_before = 0 / None / 远景档 / 开关关）
  T3 零回归（无冲突时返回 None，让调用方走原逻辑）
  T4 分段完整性（不重不漏、顺序稳定）
  T5 源码在位（常量、方法、调用点、trace 标记）
"""
import importlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, ROOT)

FAILS = []
PASSES = []
SRC = sys.argv[1] if len(sys.argv) > 1 else '日麻记牌器增强版.py'


def ok(name, cond, detail=''):
    if cond:
        PASSES.append(name)
        print('  PASS %s %s' % (name, detail))
    else:
        FAILS.append(name + ('  ' + detail if detail else ''))
        print('  FAIL %s %s' % (name, detail))


def C(tile, sc, ra):
    """造一个候选：tile 只是标签，sc=shanten_change，ra=yaku_reach_after"""
    return {'tile': tile, 'shanten_change': sc, 'yaku_reach_after': ra}


def main():
    os.chdir(ROOT)
    modname = os.path.basename(SRC)
    if modname.endswith('.py'):
        modname = modname[:-3]
    mod = importlib.import_module(modname)
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    split = GUI._yaku_over_shanten_split

    print('=' * 76)
    print('r57.60 役可达性 vs 向听硬约束   源: %s' % SRC)
    print('=' * 76)

    # ---------------- T1 复现 12:20 那类冲突 ----------------
    print('\n=== T1 复现冲突 ===')
    # 2筒：保向听（sc=0）但打后仍无役（ra=9）
    # 9万：退向听（sc=+1）但打后即成立役（ra=0）
    cands = [C('2筒', 0, 9), C('9万', 1, 0), C('西', 0, 9)]
    r = split(cands, 9, on=True)
    ok('T1a 参数齐全时返回非 None（识别到冲突）', r is not None, '→ %r' % (r,))
    if r:
        t1, t2, t3, n_bad = r
        ok('T1b 9万 进 t1（打后即成立役）',
           [x['tile'] for x in t1] == ['9万'], '→ %r' % ([x['tile'] for x in t1],))
        ok('T1c 2筒/西 进 t2（保向听但无役）',
           [x['tile'] for x in t2] == ['2筒', '西'],
           '→ %r' % ([x['tile'] for x in t2],))
        ok('T1d t3 为空', t3 == [], '→ %r' % (t3,))
        ok('T1e 退向听计数 n_bad == 1', n_bad == 1, '→ %r' % (n_bad,))
        _order = [x['tile'] for x in (t1 + t2 + t3)]
        ok('T1f ★重排后 9万 在 2筒 之前（旧逻辑是 2筒 在前）★',
           _order.index('9万') < _order.index('2筒'), '→ %r' % (_order,))
        ok('T1g 不重不漏（3 进 3 出）', len(_order) == 3, '→ %d' % len(_order))

    # 对照：旧行为（开关关）
    ok('T1h 开关关 ⇒ 返回 None（走原向听硬约束）',
       split(cands, 9, on=False) is None)

    # ---------------- T2 边界 ----------------
    print('\n=== T2 触发条件与边界 ===')
    ok('T2a reach_before=0（已有役）⇒ 不介入',
       split(cands, 0, on=True) is None)
    ok('T2b reach_before=None（未知）⇒ 不介入',
       split(cands, None, on=True) is None)

    # 只有远景档（ra=2/3/9）退向听 ⇒ 不该压
    _remote = [C('5万', 0, 9), C('1筒', 1, 2)]
    ok('T2c 远景档(ra=2)退向听 ⇒ 不压（只有 ra==0 才算质变）',
       split(_remote, 9, on=True) is None, '→ %r' % (split(_remote, 9, on=True),))

    # 两个都打成无役 ⇒ 无冲突
    _all_no = [C('2筒', 0, 9), C('西', 1, 9)]
    ok('T2d 没有"打后即成役"候选 ⇒ 不介入',
       split(_all_no, 9, on=True) is None)

    # 全部打成有役 ⇒ 无冲突（人人 t1，重排等于不变）
    _all_y = [C('2筒', 0, 0), C('9万', 0, 0)]
    ok('T2e 全是"打后即成役" ⇒ 不介入（避免无意义 trace）',
       split(_all_y, 9, on=True) is None)

    # 有役候选不退向听 ⇒ 也没有"退向听"那一半，不介入
    _no_drop = [C('2筒', 0, 9), C('9万', 0, 0)]
    ok('T2f 成役候选不退向听（sc<=0）⇒ 不介入',
       split(_no_drop, 9, on=True) is None, '→ %r' % (split(_no_drop, 9, on=True),))

    ok('T2g 空列表 ⇒ None（不炸）', split([], 9, on=True) is None)

    # ★这条专为变异 M3 而写★：有"退向听成役"候选，但**没有**"保向听且无役"
    # 的候选 ⇒ 重排只会是无意义的 trace，必须返回 None。
    # 只检查 `not _bad` 的版本会在这里误触发。
    _only_yaku = [C('9万', 1, 0), C('5万', 0, 0)]
    ok('T2i 有退向听成役、但没有"保向听且无役" ⇒ 不介入',
       split(_only_yaku, 9, on=True) is None,
       '→ %r' % (split(_only_yaku, 9, on=True),))

    # 脏数据：ra 是字符串 / 浮点
    _dirty = [C('2筒', 0, 9), C('9万', 1, 0.0)]
    ok('T2h ra 为 0.0（浮点）也能识别', split(_dirty, 9, on=True) is not None)

    # ---------------- T3 零回归 ----------------
    print('\n=== T3 零回归 ===')
    # reach_before>0 但没有任何成役候选，且存在保/退向听 → 调用方原逻辑
    _plain = [C('2筒', 0, 9), C('西', 1, 9), C('白', 1, 9)]
    ok('T3a 无成役候选 ⇒ None（原向听硬约束照常生效）',
       split(_plain, 9, on=True) is None)

    # 已有役手（reach_before==0）任何组合都不该被本层改序
    ok('T3b 已有役手 + 有退向听候选 ⇒ 仍 None',
       split([C('2筒', 0, 0), C('西', 1, 0)], 0, on=True) is None)

    # ---------------- T4 分段完整性（多候选压测） ----------------
    print('\n=== T4 分段完整性 ===')
    big = ([C('a%d' % i, 0, 9) for i in range(5)]
           + [C('b%d' % i, 1, 0) for i in range(3)]
           + [C('c%d' % i, 2, 9) for i in range(4)]
           + [C('d%d' % i, 0, 0) for i in range(2)])
    r = split(big, 9, on=True)
    ok('T4a 14 候选触发重排', r is not None)
    if r:
        t1, t2, t3, n_bad = r
        tot = len(t1) + len(t2) + len(t3)
        ok('T4b 不重不漏（14 进 14 出）', tot == 14, '→ %d' % tot)
        ok('T4c t1 恰为 5 个（b0-b2 退向听成役 + d0-d1 不退向听成役）',
           len(t1) == 5, '→ %d' % len(t1))
        ok('T4d n_bad == 3（退向听的成役候选）', n_bad == 3, '→ %d' % n_bad)
        _all = [x['tile'] for x in t1 + t2 + t3]
        ok('T4e 无重复 tile', len(set(_all)) == 14, '→ %d' % len(set(_all)))
        ok('T4f t2 全部 sc<=0 且非成役',
           all(x['shanten_change'] <= 0 and int(x['yaku_reach_after']) != 0
               for x in t2), '→ %d' % len(t2))
        ok('T4g t3 全部 sc>0 且非成役',
           all(x['shanten_change'] > 0 and int(x['yaku_reach_after']) != 0
               for x in t3), '→ %d' % len(t3))
        # 稳定性：t2/t3 内部相对次序与入参一致
        _in_order = [x['tile'] for x in big]
        _t2_in = [x['tile'] for x in t2]
        _exp_t2 = [t for t in _in_order
                   if t.startswith('a') or t.startswith('c')]
        ok('T4h t2 内部保持入参相对次序（稳定分区）',
           _t2_in == [t for t in _exp_t2 if t in _t2_in], '→ %r' % (_t2_in,))

    # ---------------- T5 源码在位 ----------------
    print('\n=== T5 源码在位 ===')
    src = open(os.path.join(ROOT, SRC), 'r', encoding='utf-8').read()
    ok('T5a 常量 YAKU_OVER_SHANTEN 存在且默认开',
       "YAKU_OVER_SHANTEN = os.environ.get('ZSMJ_YAKU_OVER_SHANTEN', '1')"
       in src)
    ok('T5b 方法 _yaku_over_shanten_split 存在',
       'def _yaku_over_shanten_split' in src)
    ok('T5c 调用点在向听硬约束之前',
       src.index('_yaku_over_shanten_split(results, _reach_before)')
       < src.index("_trace_mark('向听硬约束')"))
    ok("T5d 新 trace 标记 '役压向听' 存在", "_trace_mark('役压向听')" in src)
    ok("T5e 保留原 '向听硬约束' 分支（零回归路径）",
       "_trace_mark('向听硬约束')" in src)
    ok('T5f 有 YAKU 标签的 auto_diag 留痕',
       "tag='YAKU'" in src)

    print('\n' + '=' * 76)
    print(' 汇总: %d 通过, %d 失败' % (len(PASSES), len(FAILS)))
    if FAILS:
        print(' FAIL LIST: %r' % (FAILS,))
    print('=' * 76)
    return 0 if not FAILS else 1


if __name__ == '__main__':
    sys.exit(main())

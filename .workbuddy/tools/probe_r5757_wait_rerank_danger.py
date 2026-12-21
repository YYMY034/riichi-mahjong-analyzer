# -*- coding: utf-8 -*-
"""r57.57 探针：待牌和率重排不许用「危险牌」换掉「安全牌」

背景（2026-10-29 11:14:57，当日最大单笔放铳 16,000 点）：
  [11:14:57] DEFENSE 无立直高危牌垫后（阈值8）：危险牌 3 张被压到 5 张安全牌之后
  [11:14:57] WAIT    待牌和率重排：5条（和率 50%）顶替 1万（31%），差值 15.9pp
  [11:14:58] 注入出牌 5条
  [11:14:59] 听牌 1万【现物】      ← 打完 5条 听的正是零风险现物
  [11:15:13] 放铳 16,000 点

  守门刚把危险牌压后，重排又因和率高把它顶回 Top1 ⇒ 拿危险牌换掉现物。

修复：排序 key 从 `(-和率)` 改为 `(是否达守门阈值, -和率)`。
本探针用 stub 精确复现该手牌，验证排序结果。

用法: python .workbuddy/tools/probe_r5757_wait_rerank_danger.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

import 日麻记牌器增强版 as M

PASS = 0
FAIL = 0
FAILS = []


def ck(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✅ {name}")
    else:
        FAIL += 1
        FAILS.append(f"{name}  {detail}")
        print(f"  ❌ {name}  {detail}")


def sec(t):
    print(f"\n{'=' * 68}\n{t}\n{'=' * 68}")


class Tile:
    """最小牌对象（代码只用 .suit / .value）"""
    def __init__(self, suit, value, label=None):
        self.suit = suit
        self.value = value
        self.label = label or f'{value}{suit}'

    def __repr__(self):
        return self.label


def make_stub(rate_after, danger_of, gap=5.0):
    """构造 stub：按「打出哪张牌」给出和率与危险度。

    rate_after : {被打出的牌 label: 和率}
    danger_of  : {候选牌 label: 危险度}
    """
    class Stub:
        # 借用真实实现（unbound function ⇒ 调用时 self 就是 Stub 实例）
        _apply_wait_quality_rerank = \
            M.CompleteMahjongRecordEnhancedGUI._apply_wait_quality_rerank

        WAIT_RERANK_ON = True
        WAIT_SUIT_COLD_CLAMP = (0.85, 1.15)
        WAIT_SUIT_COLD_ALPHA = 0.5
        WAIT_RERANK_MIN_GAP = gap
        public_discards = {0: []}

        def __init__(self):
            self._last_eq = []
            self.hand_ref = None

        def _wait_suit_cold(self, p):
            return {}

        def _find_winning_tiles(self, eq, locked_groups=None):
            self._last_eq = list(eq)
            return ['W']

        def _akagi_agari_rate(self, w, known_ct=None, my_river=None):
            # 找出 hand 里哪张牌不在 _last_eq 中 ⇒ 就是本候选打出的那张
            for t in self.hand_ref:
                if t not in self._last_eq:
                    return float(rate_after.get(t.label, 0.0))
            return 0.0

        def _danger_of_result(self, r, riichi_now):
            t = r.get('tile')
            return int(danger_of.get(t.label, 0))

    return Stub()


def build_hand(extra):
    """14 张手牌：extra 是两张候选牌，其余用固定填充"""
    filler = [Tile('m', 9, '9万'), Tile('m', 9, '9万2'), Tile('p', 1, '1筒'),
              Tile('p', 1, '1筒2'), Tile('p', 2, '2筒'), Tile('p', 2, '2筒2'),
              Tile('s', 1, '1条'), Tile('s', 1, '1条2'), Tile('s', 2, '2条'),
              Tile('s', 2, '2条2'), Tile('z', 5, '白'), Tile('z', 5, '白2')]
    return list(extra) + filler


# ---------------------------------------------------------------- T1
def t1():
    sec("T1 零回归：danger_thr=0（不启用分档）时仍按纯和率排")
    a = Tile('m', 1, '1万')
    b = Tile('s', 5, '5条')
    hand = build_hand([a, b])
    stub = make_stub({'1万': 31.0, '5条': 50.0}, {'1万': 0, '5条': 9})
    stub.hand_ref = hand

    results = [{'tile': a}, {'tile': b}]
    moved = stub._apply_wait_quality_rerank(results, hand, 0, [])
    ck("T1.1 发生重排", moved == 1, f'moved={moved}')
    ck("T1.2 纯和率口径下 5条 顶到 Top1（复现修复前行为）",
       results[0]['tile'].label == '5条', results[0]['tile'].label)


# ---------------------------------------------------------------- T2
def t2():
    sec("T2 启用分档（danger_thr=8）：安全牌不许被危险牌顶掉")
    a = Tile('m', 1, '1万')
    b = Tile('s', 5, '5条')
    hand = build_hand([a, b])
    stub = make_stub({'1万': 31.0, '5条': 50.0}, {'1万': 0, '5条': 9})
    stub.hand_ref = hand

    results = [{'tile': a}, {'tile': b}]
    moved = stub._apply_wait_quality_rerank(
        results, hand, 0, [], danger_thr=8, riichi_now=set())
    ck("T2.1 未发生重排（5条 危险 9 >= 8 被挡）", moved == 0, f'moved={moved}')
    ck("T2.2 Top1 仍是 1万（现物）",
       results[0]['tile'].label == '1万', results[0]['tile'].label)
    ck("T2.3 危险度已记录到候选上",
       results[1].get('_wait_danger') == 9 or results[0].get('_wait_danger') is not None,
       f"{results[0].get('_wait_danger')} / {results[1].get('_wait_danger')}")


# ---------------------------------------------------------------- T3
def t3():
    sec("T3 两张都安全 ⇒ 仍按和率优化（r57.54 收益不丢）")
    a = Tile('m', 1, '1万')
    b = Tile('s', 5, '5条')
    hand = build_hand([a, b])
    stub = make_stub({'1万': 31.0, '5条': 50.0}, {'1万': 2, '5条': 3})
    stub.hand_ref = hand

    results = [{'tile': a}, {'tile': b}]
    moved = stub._apply_wait_quality_rerank(
        results, hand, 0, [], danger_thr=8, riichi_now=set())
    ck("T3.1 发生重排", moved == 1, f'moved={moved}')
    ck("T3.2 5条 顶到 Top1（都安全，按和率）",
       results[0]['tile'].label == '5条', results[0]['tile'].label)


# ---------------------------------------------------------------- T4
def t4():
    sec("T4 两张都危险 ⇒ 同档内仍按和率（没得选）")
    a = Tile('m', 1, '1万')
    b = Tile('s', 5, '5条')
    hand = build_hand([a, b])
    stub = make_stub({'1万': 31.0, '5条': 50.0}, {'1万': 8, '5条': 10})
    stub.hand_ref = hand

    results = [{'tile': a}, {'tile': b}]
    moved = stub._apply_wait_quality_rerank(
        results, hand, 0, [], danger_thr=8, riichi_now=set())
    ck("T4.1 发生重排", moved == 1, f'moved={moved}')
    ck("T4.2 5条 顶到 Top1（都危险，仍按和率）",
       results[0]['tile'].label == '5条', results[0]['tile'].label)


# ---------------------------------------------------------------- T5
def t5():
    sec("T5 边界：危险度正好等于阈值 ⇒ 算危险")
    a = Tile('m', 1, '1万')
    b = Tile('s', 5, '5条')
    hand = build_hand([a, b])
    stub = make_stub({'1万': 31.0, '5条': 50.0}, {'1万': 0, '5条': 8})
    stub.hand_ref = hand
    results = [{'tile': a}, {'tile': b}]
    moved = stub._apply_wait_quality_rerank(
        results, hand, 0, [], danger_thr=8, riichi_now=set())
    ck("T5.1 d==thr(8) 判危险 ⇒ 不重排", moved == 0, f'moved={moved}')
    ck("T5.2 Top1 仍是 1万", results[0]['tile'].label == '1万', results[0]['tile'].label)

    # d == thr-1 ⇒ 算安全，允许重排
    stub2 = make_stub({'1万': 31.0, '5条': 50.0}, {'1万': 0, '5条': 7})
    stub2.hand_ref = hand
    results2 = [{'tile': a}, {'tile': b}]
    moved2 = stub2._apply_wait_quality_rerank(
        results2, hand, 0, [], danger_thr=8, riichi_now=set())
    ck("T5.3 d==thr-1(7) 判安全 ⇒ 允许重排", moved2 == 1, f'moved={moved2}')
    ck("T5.4 5条 顶到 Top1", results2[0]['tile'].label == '5条',
       results2[0]['tile'].label)


# ---------------------------------------------------------------- T6
def t6():
    sec("T6 源码在位")
    with open(os.path.join(ROOT, '日麻记牌器增强版.py'), encoding='utf-8') as f:
        src = f.read()
    ck("T6.1 签名含 danger_thr", 'known_ct=None, danger_thr=0,' in src)
    ck("T6.2 签名含 riichi_now", 'riichi_now=False):' in src)
    ck("T6.3 有分档排序 key", 'key=lambda x: (x[5], -x[4], x[0])' in src)
    ck("T6.4 有 _wait_danger 记录", "'_wait_danger'" in src)
    ck("T6.5 调用点传了 danger_thr",
       'danger_thr=_apply, riichi_now=riichi_now)' in src)
    ck("T6.6 保留纯和率分支", 'key=lambda x: (-x[4], x[0])' in src)


def main():
    print("r57.57 探针：待牌和率重排的危险度分档")
    print(f"Python {sys.version.split()[0]}")
    t1()
    t2()
    t3()
    t4()
    t5()
    t6()
    print(f"\n{'=' * 68}")
    print(f"结果: {PASS} 通过 / {FAIL} 失败")
    if FAILS:
        print("失败项:")
        for x in FAILS:
            print(f"  - {x}")
    print('=' * 68)
    return 0 if FAIL == 0 else 1


if __name__ == '__main__':
    sys.exit(main())

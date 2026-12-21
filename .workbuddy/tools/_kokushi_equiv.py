# -*- coding: utf-8 -*-
"""r57.99 影响面等价性测试：随机手牌上「国士口径开/关」到底差多少

为什么要有这个：用户 2026-11-01 23:26 原话「刚刚这个我启动1打的很不错的，
不能改太多」。探针只能证明**几个指定手牌**的行为，回答不了"整体改了多少"。
本脚本随机抽 N 手 14 张，逐张候选比 (向听, 进张)，把差异**全部列出来**。

判据：
  · 每一手都要判定它是不是「国士平手手」（国士向听 == min(标准形,七对子)）
  · 期望：**所有差异都只出现在国士平手手上**；普通手必须逐项相同
  · 另外统计：国士平手手里，有多少张候选的进张真的变了、变多少

用法: python _kokushi_equiv.py [手数=300]
"""
import importlib.util
import os
import random
import sys
from collections import Counter

sys.stdout.reconfigure(encoding='utf-8')
HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(os.path.dirname(HERE))
SRC = os.path.join(PROJ, '日麻记牌器增强版.py')
sys.path.insert(0, PROJ)
os.environ.setdefault('ZSMJ_NO_LOCK', '1')

SUIT = ['man'] * 9 + ['pin'] * 9 + ['sou'] * 9 + ['honor'] * 7
VAL = [v for v in range(1, 10)] * 3 + list(range(1, 8))


def load(name, env):
    if env is None:
        os.environ.pop('ZSMJ_KOKUSHI_UKEIRE', None)
    else:
        os.environ['ZSMJ_KOKUSHI_UKEIRE'] = str(env)
    spec = importlib.util.spec_from_file_location(name, SRC)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    cls = [getattr(m, n) for n in dir(m)
           if isinstance(getattr(m, n), type)
           and hasattr(getattr(m, n), '_count_ukeire')][0]
    return m, cls.__new__(cls)


def tkey(t):
    return '%d%s' % (t.value, {'man': 'm', 'pin': 'p',
                               'sou': 's', 'honor': 'z'}[t.suit])


def table(inst, h14):
    out = {}
    seen = set()
    for i, d in enumerate(h14):
        k = tkey(d)
        if k in seen:
            continue
        seen.add(k)
        h13 = list(h14)
        h13.pop(i)
        out[k] = (inst._calculate_shanten_exact(list(h13)),
                  inst._count_ukeire(list(h13)))
    return out


def main():
    n_hands = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    mA, iA = load('m_off', 0)
    mB, iB = load('m_on', None)
    random.seed(20261101)

    deck = []
    for _ in range(4):
        for s, v in zip(SUIT, VAL):
            deck.append((s, v))

    tot = 0
    tie_hands = 0
    tie_cells = 0
    diff_hands = 0
    diff_on_tie = 0
    diff_on_plain = 0
    changed_cells = 0
    total_cells = 0
    deltas = Counter()
    samples = []
    while tot < n_hands:
        pick = random.sample(deck, 14)
        hA = [mA.MahjongTile(s, v) for s, v in pick]
        hB = [mB.MahjongTile(s, v) for s, v in pick]
        tot += 1
        ta = table(iA, hA)
        tb = table(iB, hB)
        keys = sorted(set(ta) | set(tb))
        total_cells += len(keys)
        hd = 0
        for k in keys:
            # ★按「打完这张后的 13 张」判定，不是按 14 张★
            h13 = [t for t in hB]
            for t in list(h13):
                if tkey(t) == k:
                    h13.remove(t)
                    break
            c13 = iB._hand_to_counts(h13)
            kok = iB._calc_kokushi_shanten(c13, len(h13))
            base = iB._calculate_shanten_exact(list(h13))
            chi13 = 6 - sum(1 for x in c13 if x >= 2) + max(
                0, 7 - sum(1 for x in c13 if x >= 1))
            std13 = iB._calc_standard_shanten_exact(c13)
            tie13 = (kok == base) and (kok <= min(std13, chi13))
            if tie13:
                tie_cells += 1
            if ta.get(k) != tb.get(k):
                hd += 1
                changed_cells += 1
                a = ta.get(k, (None, None))[1]
                b = tb.get(k, (None, None))[1]
                if a is not None and b is not None:
                    deltas[b - a] += 1
                if tie13:
                    diff_on_tie += 1
                else:
                    diff_on_plain += 1
                    if len(samples) < 6:
                        samples.append((pick, k, ta.get(k), tb.get(k),
                                        kok, std13, chi13))
        if hd:
            diff_hands += 1
    print('=' * 74)
    print('r57.99 影响面：随机 %d 手 14 张' % tot)
    print('=' * 74)
    print('  国士平手候选（按"打完这张后的 13 张"判）：%d / %d (%.1f%%)'
          % (tie_cells, total_cells,
             100.0 * tie_cells / max(total_cells, 1)))
    print('  **有任何候选差异**的手：%d (%.2f%%)'
          % (diff_hands, 100.0 * diff_hands / tot))
    print('    差异格落在「国士平手」上：%d  ← 设计如此' % diff_on_tie)
    print('    差异格落在「普通候选」上：%d  ← 必须是 0' % diff_on_plain)
    print('  候选格差异：%d / %d (%.2f%%)'
          % (changed_cells, total_cells,
             100.0 * changed_cells / max(total_cells, 1)))
    if deltas:
        print('  进张变化量分布（新 − 旧）：%s'
              % dict(sorted(deltas.items())))
    if samples:
        print('\n  ❌ 非国士平手的候选也变了 —— 前几例：')
        for pick, k, a, b, kok, std, chi in samples:
            print('     打%-3s 旧%s → 新%s  (国士%d/标准%d/七对%d)'
                  % (k, a, b, kok, std, chi))
    else:
        print('\n  ✅ 普通手**零差异** —— 改动只落在国士平手的手上')
    return 0 if diff_on_plain == 0 else 1


if __name__ == '__main__':
    sys.exit(main())

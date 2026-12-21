# -*- coding: utf-8 -*-
"""离线复算：把实盘死区局的手牌喂给引擎自己的向听函数，验证它报得对不对。
用正则抄一份标准向听算法做**独立对照**（不引用引擎代码）。"""
import sys
sys.stdout.reconfigure(encoding='utf-8')

SUIT_IDX = {'m': 0, 'p': 9, 's': 18, 'z': 27}


def parse(s):
    """'3m 237p 045667999s' → [0,2,3, 9,10,12,...]（0=赤5按5算）"""
    out = []
    for tok in s.split():
        suit = tok[-1]
        base = SUIT_IDX[suit]
        for ch in tok[:-1]:
            v = int(ch)
            if v == 0:
                v = 5
            out.append(base + v - 1)
    return sorted(out)


def shanten_standard(ids):
    """标准型向听（4面子1雀头）。ids: 0..33 的列表。"""
    cnt = [0] * 34
    for i in ids:
        cnt[i] += 1

    best = [8]

    def dfs(i, mentsu, taatsu, pair):
        if i >= 34:
            # 面子 + 搭子，超出部分按面子算
            t = taatsu
            need = 4 - mentsu
            if t > need:
                t = need
            total = mentsu + t
            st = 8 - 2 * total - (1 if pair else 0)
            if total > 4:  # 防御
                st = 8 - 2 * 4 - (1 if pair else 0)
            if st < best[0]:
                best[0] = st
            return
        if cnt[i] == 0:
            dfs(i + 1, mentsu, taatsu, pair)
            return

        suit = i // 9 if i < 27 else 3
        # 1) 刻子
        if cnt[i] >= 3:
            cnt[i] -= 3
            dfs(i, mentsu + 1, taatsu, pair)
            cnt[i] += 3
        # 2) 顺子
        if suit < 3 and (i % 9) <= 6 and cnt[i + 1] > 0 and cnt[i + 2] > 0:
            cnt[i] -= 1; cnt[i + 1] -= 1; cnt[i + 2] -= 1
            dfs(i, mentsu + 1, taatsu, pair)
            cnt[i] += 1; cnt[i + 1] += 1; cnt[i + 2] += 1
        # 3) 雀头
        if cnt[i] >= 2 and not pair:
            cnt[i] -= 2
            dfs(i, mentsu, taatsu, True)
            cnt[i] += 2
        # 4) 对子当搭子
        if cnt[i] >= 2:
            cnt[i] -= 2
            dfs(i, mentsu, taatsu + 1, pair)
            cnt[i] += 2
        # 5) 两面/嵌张搭子
        if suit < 3 and (i % 9) <= 7 and cnt[i + 1] > 0:
            cnt[i] -= 1; cnt[i + 1] -= 1
            dfs(i, mentsu, taatsu + 1, pair)
            cnt[i] += 1; cnt[i + 1] += 1
        if suit < 3 and (i % 9) <= 6 and cnt[i + 2] > 0:
            cnt[i] -= 1; cnt[i + 2] -= 1
            dfs(i, mentsu, taatsu + 1, pair)
            cnt[i] += 1; cnt[i + 2] += 1
        # 6) 孤张
        cnt[i] -= 1
        dfs(i, mentsu, taatsu, pair)
        cnt[i] += 1

    dfs(0, 0, 0, False)
    return best[0]


def shanten_chiitoi(ids):
    cnt = [0] * 34
    for i in ids:
        cnt[i] += 1
    pairs = sum(1 for c in cnt if c >= 2)
    kinds = sum(1 for c in cnt if c >= 1)
    return 6 - pairs + max(0, 7 - kinds)


def shanten_kokushi(ids):
    cnt = [0] * 34
    for i in ids:
        cnt[i] += 1
    yaochu = [0, 8, 9, 17, 18, 26] + list(range(27, 34))
    kinds = sum(1 for i in yaochu if cnt[i] > 0)
    pair = 1 if any(cnt[i] >= 2 for i in yaochu) else 0
    return 13 - kinds - pair


def best_shanten(s, is_menzen=True):
    ids = parse(s)
    n = len(ids)
    st = shanten_standard(ids)
    if is_menzen and n >= 13:
        st = min(st, shanten_chiitoi(ids), shanten_kokushi(ids))
    return st, n


CASES = [
    ('3m 237p 045667999s', '死区局终盘（未摸牌 13 张）'),
    ('39m 38p 024579s 256z', '该局起手'),
]
print('=' * 78)
print('独立向听复算（不引用引擎代码）')
print('=' * 78)
for s, note in CASES:
    st, n = best_shanten(s)
    print('  %-26s %2d张  向听 %s   ← %s' % (s, n, st, note))

print()
print('补充：把那手终盘牌逐张换一张，看向听能否推进（摸牌前进验证）')
base = '3m 237p 045667999s'
st0, _ = best_shanten(base)
better = []
for suit, rng in (('m', range(1, 10)), ('p', range(1, 10)), ('s', range(1, 10))):
    for v in rng:
        tile = '%d%s' % (v, suit)
        ids = parse(base) + parse(tile)
        # 14 张：摸进后打掉一张，看向听最好的结果
        bb = 9
        for drop in set((i // 9, i % 9 + 1) if i < 27 else (3, i - 26) for i in ids):
            ds = '%d%s' % (drop[1], 'mpsz'[drop[0]] if drop[0] < 3 else 'z')
            lst = list(ids)
            did = SUIT_IDX[ds[-1]] + int(ds[:-1]) - 1
            if did in lst:
                lst.remove(did)
            if len(lst) != 13:
                continue
            c = [0] * 34
            for i in lst:
                c[i] += 1
            st = min(shanten_standard(lst), shanten_chiitoi(lst), shanten_kokushi(lst))
            if st < bb:
                bb = st
        if bb < st0:
            better.append((tile, bb))
print('  当前向听 %d；能推进到更好的进张 %d 种' % (st0, len(better)))
for t, b in better[:20]:
    print('    摸 %-3s ⇒ 向听 %d' % (t, b))

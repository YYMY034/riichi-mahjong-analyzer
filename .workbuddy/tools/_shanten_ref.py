# -*- coding: utf-8 -*-
"""独立向听参考实现（不引用引擎代码），带自测。

公式：向听 = 8 - 2*面子 - 搭子 - 雀头，约束 面子+搭子 <= 4。
（上一版误写成 8 - 2*(面子+搭子) - 雀头，把 1 向听算成 -1，已修。）
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')

SUIT_IDX = {'m': 0, 'p': 9, 's': 18, 'z': 27}


def parse(s):
    out = []
    for tok in s.split():
        base = SUIT_IDX[tok[-1]]
        for ch in tok[:-1]:
            v = int(ch) or 5
            out.append(base + v - 1)
    return sorted(out)


def _std(cnt):
    best = [8]

    def dfs(i, m, t, pair):
        if i >= 34:
            tt = min(t, 4 - m)
            st = 8 - 2 * m - tt - (1 if pair else 0)
            if st < best[0]:
                best[0] = st
            return
        if cnt[i] == 0:
            dfs(i + 1, m, t, pair)
            return
        suit = i // 9 if i < 27 else 3
        # 刻子
        if cnt[i] >= 3:
            cnt[i] -= 3; dfs(i, m + 1, t, pair); cnt[i] += 3
        # 顺子
        if suit < 3 and i % 9 <= 6 and cnt[i+1] and cnt[i+2]:
            cnt[i] -= 1; cnt[i+1] -= 1; cnt[i+2] -= 1
            dfs(i, m + 1, t, pair)
            cnt[i] += 1; cnt[i+1] += 1; cnt[i+2] += 1
        # 雀头
        if cnt[i] >= 2 and not pair:
            cnt[i] -= 2; dfs(i, m, t, True); cnt[i] += 2
        # 对子当搭子
        if cnt[i] >= 2:
            cnt[i] -= 2; dfs(i, m, t + 1, pair); cnt[i] += 2
        # 两面/嵌张
        if suit < 3 and i % 9 <= 7 and cnt[i+1]:
            cnt[i] -= 1; cnt[i+1] -= 1; dfs(i, m, t + 1, pair)
            cnt[i] += 1; cnt[i+1] += 1
        if suit < 3 and i % 9 <= 6 and cnt[i+2]:
            cnt[i] -= 1; cnt[i+2] -= 1; dfs(i, m, t + 1, pair)
            cnt[i] += 1; cnt[i+2] += 1
        # 孤张
        cnt[i] -= 1; dfs(i, m, t, pair); cnt[i] += 1

    dfs(0, 0, 0, False)
    return best[0]


def _chiitoi(cnt, n):
    if n < 13:
        return 9
    pairs = sum(1 for c in cnt if c >= 2)
    kinds = sum(1 for c in cnt if c)
    return 6 - pairs + max(0, 7 - kinds)


def _kokushi(cnt, n):
    if n < 13:
        return 9
    y = [0, 8, 9, 17, 18, 26] + list(range(27, 34))
    kinds = sum(1 for i in y if cnt[i])
    pair = 1 if any(cnt[i] >= 2 for i in y) else 0
    return 13 - kinds - pair


def shanten(s, menzen=True):
    ids = parse(s)
    cnt = [0] * 34
    for i in ids:
        cnt[i] += 1
    st = _std(cnt)
    if menzen and len(ids) >= 13:
        st = min(st, _chiitoi(cnt, len(ids)), _kokushi(cnt, len(ids)))
    return st


SELFTEST = [
    # (手牌, 期望向听, 说明)  —— 张数必须 13 或 14，否则用例本身无效
    ('123m 456m 789m 123p 55s', -1, '14 张和了'),
    ('123m 456m 789m 123p 5s', 0, '13 张听牌（单骑5s）'),
    ('123m 456m 789m 12p 55s 3z', 0, '13 张听牌（12p 边张）'),
    ('123m 456m 789m 123p 5s 9s', 0, '14 张：打掉一张即听'),
    ('3m 237p 045667999s', 1, '实盘死区局终盘：3面子+23p搭子+2孤张'),
    ('39m 38p 024579s 256z', 5, '实盘死区局起手：7 张孤张，确实很远'),
    ('19m 19p 19s 1234567z', 0, '国士 13 种全齐、无对子 ⇒ 听牌'),
    ('1122334455667m', 0, '七对子 6 对 + 1 单 ⇒ 听牌'),
]

if __name__ == '__main__':
    print('=' * 76)
    print('向听参考实现 自测')
    print('=' * 76)
    ok = 0
    for s, want, note in SELFTEST:
        got = shanten(s)
        flag = '✅' if got == want else '❌'
        if got == want:
            ok += 1
        print('  %s %-28s 得 %2d 期望 %2d  %s' % (flag, s, got, want, note))
    print('  → %d/%d' % (ok, len(SELFTEST)))

# -*- coding: utf-8 -*-
"""审计：国士無双 向听污染「进张」的程度（2026-11-01 23:12 用户实锤引出）

背景
----
23:12:24 手牌 `东 南南 西 白 发 中中 1万2万4万 1筒5筒5条`，引擎连打 5条、2条，
把两张条子全扔了，留 8 张字牌。用户：「为什么这么多字牌不出，要把条都出了」。

定量（引擎自己的函数，同一手牌）：

    国士参与（现状）      国士屏蔽（反事实）
    打2万/4万/5筒/5条 47    全部 27
    打东/西/白/发     27    全部 27

⇒ 打数字牌的 +20 张优势 **100% 来自国士**（缺的 5 种幺九各 4 枚）。

机制
----
`_calculate_shanten_exact` 取 min(标准形, 七对子, 国士)，而 `_count_ukeire`
对「摸完向听下降」的牌累加剩余枚数。手里 8 种幺九 ⇒ 国士 4 向听，于是
**每摸到一种缺的幺九都算进张**。但国士要的是 13 种**各一张**，第 9 种的边际
价值和普通搭子完全不可比 —— 混在同一个计数器里，字牌就被系统性高估。

本脚本用 `_shanten_ref.py`（独立实现，不引用引擎）扫描实盘日志里所有
`[HAND] 进张护栏手牌` 决策，统计：
  · 国士向听 <= min(标准形, 七对子) 的手有多少（国士是绑定约束）
  · 这些手里，护栏实际打出去的是数字牌还是字牌

用法: python _kokushi_ukeire_audit.py [天数=3]
"""
import importlib.util
import os
import re
import sys
from collections import Counter

sys.stdout.reconfigure(encoding='utf-8')
HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(os.path.dirname(HERE))
LOGDIR = os.path.join(PROJ, 'logs')

_spec = importlib.util.spec_from_file_location(
    '_shanten_ref', os.path.join(HERE, '_shanten_ref.py'))
SR = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(SR)

SUIT = {'万': 'm', '筒': 'p', '条': 's'}
HONOR = {'东': '1z', '南': '2z', '西': '3z', '北': '4z',
         '白': '5z', '发': '6z', '中': '7z'}


def tile_token(s):
    """'1万' -> '1m'；'东' -> '1z'"""
    if s in HONOR:
        return HONOR[s]
    if len(s) >= 2 and s[-1] in SUIT:
        v = int(s[0]) or 5
        return '%d%s' % (v, SUIT[s[-1]])
    return None


RE_HAND = re.compile(r'\[HAND\]\s*进张护栏手牌：(.+)')
RE_PLAY = re.compile(r'\[PLAY\]\s*注入出牌\s*(\S+)')
RE_UK = re.compile(r'\[UKEIRE\]\s*进张护栏：Top1\s*(\S+)\s*→\s*(\S+)'
                   r'（进张\s*(\d+)\s*→\s*(\d+)')


def shanten_forms(tokens):
    s = ' '.join(tokens)
    cnt = [0] * 34
    for i in SR.parse(s):
        cnt[i] += 1
    std = SR._std(list(cnt))
    chi = SR._chiitoi(cnt, len(tokens))
    kok = SR._kokushi(cnt, len(tokens))
    return std, chi, kok


def main():
    days = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    files = sorted(f for f in os.listdir(LOGDIR)
                   if re.match(r'auto_debug_2026\d{4}\.log$', f))[-days:]
    tot = 0
    kok_bind = 0          # 国士 <= min(标准形,七对子)
    kok_bind_num = 0      # 其中打了数字牌
    kok_gap = []          # 国士与正常路线差几档
    rows = []
    for f in files:
        day = f[11:19]
        L = open(os.path.join(LOGDIR, f), encoding='utf-8',
                 errors='replace').read().splitlines()
        for i, ln in enumerate(L):
            m = RE_HAND.search(ln)
            if not m:
                continue
            toks = [tile_token(x) for x in m.group(1).split()]
            if not toks or any(t is None for t in toks):
                continue
            if len(toks) != 14:
                continue
            tot += 1
            # 下一行找实际打出的牌
            played = None
            for j in range(i, min(i + 8, len(L))):
                pm = RE_PLAY.search(L[j])
                if pm:
                    played = pm.group(1)
                    break
            std, chi, kok = shanten_forms(toks)
            normal = min(std, chi)
            is_kok = kok <= normal
            if is_kok:
                kok_bind += 1
                kok_gap.append(normal - kok)
                if played and played[0].isdigit():
                    kok_bind_num += 1
            rows.append((day, L[i][1:9], toks, std, chi, kok, played))
    print('=' * 74)
    print('国士無双 污染进张 —— 实盘审计（%d 天）' % days)
    print('=' * 74)
    print('带 14 张手牌的护栏决策 %d 个' % tot)
    print('  国士向听 <= min(标准形,七对子) 的：%d (%.1f%%)'
          % (kok_bind, 100.0 * kok_bind / max(tot, 1)))
    print('  其中护栏最终打的是**数字牌**（=扔掉牌效去喂国士）：%d'
          % kok_bind_num)
    if kok_gap:
        print('  国士比正常路线快几档：%s'
              % dict(sorted(Counter(kok_gap).items())))
    print()
    print('明细（只列国士是绑定约束的）：')
    for day, ts, toks, std, chi, kok, played in rows:
        if kok <= min(std, chi):
            print('  %s %s 打%-4s 标准%d 七对%d **国士%d**  %s'
                  % (day, ts, played, std, chi, kok,
                     ' '.join(toks)))


if __name__ == '__main__':
    main()

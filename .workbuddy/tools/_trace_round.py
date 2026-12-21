# -*- coding: utf-8 -*-
"""把某一局的手牌序列 + 每次打牌还原成「向听曲线」，用独立实现算。

这是回答「为什么 53% 的局进不了听牌」的核心证据：
手牌一路打下来，向听到底有没有推进，还是中途被拉回去了。
"""
import json
import re
import sys

sys.path.insert(0, '.workbuddy/tools')
from _shanten_ref import parse, shanten  # noqa: E402

sys.stdout.reconfigure(encoding='utf-8')


def hand_str(s):
    """'3m 237p 045667999s' → 13 张的标准写法"""
    return s.strip()


def main(path, want_idx):
    d = json.load(open(path, encoding='utf-8'))
    ev = d['events']
    groups, cur = [], None
    for e in ev:
        m = (e.get('details') or {}).get('message') or ''
        if '对局初始化' in m:
            cur = []
            groups.append(cur)
            continue
        if cur is not None:
            cur.append(m)
    g = groups[want_idx]
    print('=' * 92)
    print('第 %d 局  (%s)' % (want_idx + 1, groups[want_idx][0].split('我的座位=')[-1][:12]))
    print('=' * 92)
    seq = []
    for m in g:
        mm = re.search(r'手牌更新: (\d+)张 (.*?) \(回合=(True|False)\)', m)
        if mm:
            n = int(mm.group(1))
            hs = mm.group(2)
            if n == 13:
                seq.append(hs)
        if '我已立直' in m:
            seq.append('【立直】')
        if re.search(r'🤖 自动(吃|碰|大明杠|暗杠)', m):
            seq.append('【副露】')
        if re.search(r'🎉 我', m):
            seq.append('【我和了】')
        if re.search(r'🎉 玩家', m):
            seq.append('【他家和】')
    prev = None
    last13 = None
    for s in seq:
        if s.startswith('【'):
            print('   %s' % s)
            continue
        if s == last13:
            continue
        last13 = s
        st = shanten(s)
        mark = ''
        if prev is not None:
            if st < prev:
                mark = ' ↓推进'
            elif st > prev:
                mark = ' ↑★退回'
        print('   向听 %2d  %-34s%s' % (st, s, mark))
        prev = st


if __name__ == '__main__':
    p = sys.argv[1] if len(sys.argv) > 1 else 'logs/replay_20261031_201837_game_end.json'
    idx = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    main(p, idx)

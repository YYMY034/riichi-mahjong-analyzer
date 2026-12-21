# -*- coding: utf-8 -*-
"""在今天的 mjai 对局里定位用户点名的两个场景（r57.75 修正版）。
① 手里有白+两个南，摸进 7 万后打 7 万，随后又打 6 万，白一直不丢；
② 吃 2 万组 123 万（顺子里带 1 万）的每一次，含前后手牌上下文。
"""
import glob
import json
import sys

sys.stdout.reconfigure(encoding='utf-8')
MJAI = r'C:/Users/YYMY/Documents/Catpaw/Catpaw实际麻将/logs/mjai'


def load(path):
    with open(path, encoding='utf-8') as f:
        return [json.loads(x) for x in f if x.strip()]


def main():
    files = sorted(glob.glob(MJAI + '/mjai_20261029_*.mjson'))
    hits1, hits2 = [], []
    for fp in files:
        evs = load(fp)
        name = fp.replace('\\', '/').split('/')[-1].replace('.mjson', '')
        hand = []
        for i, e in enumerate(evs):
            t = e.get('type')
            act = e.get('actor')
            if act != 0:
                continue
            if t == 'tsumo':
                hand.append(e['pai'])
            elif t == 'dahai':
                if e['pai'] in hand:
                    hand.remove(e['pai'])
            elif t in ('chi', 'pon', 'daiminkan', 'ankan', 'kakan'):
                for c in e.get('consumed', []):
                    if c in hand:
                        hand.remove(c)

            # ① 本巡摸牌后：手牌含 白 且 南>=2，摸的是 7m
            if (t == 'tsumo' and e.get('pai') == '7m'
                    and hand.count('P') >= 1 and hand.count('S') >= 2):
                nxt = None
                for e2 in evs[i + 1:i + 6]:
                    if e2.get('actor') == 0 and e2.get('type') == 'dahai':
                        nxt = e2
                        break
                if nxt is not None and nxt['pai'] == '7m':
                    # 往后看：是否又打 6m，且白还在手
                    h2 = list(hand)
                    h2.remove('7m')
                    saw6 = False
                    for e3 in evs[i + 1:i + 60]:
                        a3, t3 = e3.get('actor'), e3.get('type')
                        if a3 != 0:
                            continue
                        if t3 == 'tsumo':
                            h2.append(e3['pai'])
                        elif t3 == 'dahai':
                            pp = e3['pai']
                            if pp in h2:
                                h2.remove(pp)
                            if pp == '6m':
                                saw6 = True
                        elif t3 in ('chi', 'pon', 'daiminkan', 'ankan', 'kakan'):
                            for c in e3.get('consumed', []):
                                if c in h2:
                                    h2.remove(c)
                        if 'P' not in h2:
                            break
                    if saw6 and 'P' in h2:
                        hits1.append((name, i, sorted(hand)))

            # ② 吃 2m consumed=[1m,3m]
            if t == 'chi' and e.get('pai') == '2m':
                cons = sorted(e.get('consumed', []))
                if cons == ['1m', '3m']:
                    hits2.append((name, i, list(hand), cons))
    print('今日局数 %d' % len(files))
    print('=' * 74)
    print('场景① 白+南南在手、摸7m打7m、随后又打6m 且白一直留着：')
    for h in hits1:
        print('  %s @ev%d 手牌=%s' % h)
    if not hits1:
        print('  （未命中）')
    print('场景② 吃 2m 组 123万：')
    for h in hits2:
        print('  %s @ev%d 手牌=%s consumed=%s' % h)
    if not hits2:
        print('  （未命中）')


if __name__ == '__main__':
    main()

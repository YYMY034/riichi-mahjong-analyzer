# -*- coding: utf-8 -*-
"""死区分析：既没立直也没副露的局，副露机会有多少、为什么不鸣。"""
import collections
import glob
import json
import re
import sys

sys.stdout.reconfigure(encoding='utf-8')

DAYS = sys.argv[1:] or ['20261030', '20261031']
RE_RI = re.compile(r'我已立直')
RE_MELD = re.compile(r'🤖 自动(吃|碰|大明杠|暗杠)')
RE_ME = re.compile(r'🎉 我(荣和|自摸)')
RE_CHANCE = re.compile(r'碰杠吃机会\[(.+?)\]')
RE_TP = re.compile(r'🎧 听牌|仍是听牌')
RE_RIJUDGE = re.compile(r'立直判断 \[(.+?)\]')


def build(DAY):
    best = {}
    for p in sorted(glob.glob('logs/replay_%s_*_game_end.json' % DAY)):
        try:
            d = json.load(open(p, encoding='utf-8'))
        except Exception:
            continue
        if d.get('final_rank') is None:
            continue
        k = (d.get('session_start') or '')[:19]
        if k not in best or d.get('total_events', 0) > best[k][1].get('total_events', 0):
            best[k] = (p, d)
    R = []
    for k in best:
        cur = None
        for e in best[k][1]['events']:
            m = (e.get('details') or {}).get('message') or ''
            if '对局初始化' in m:
                cur = dict(ri=0, meld=0, me=0, chance=0, rec=0, reasons=[],
                           tp=0, rijudge=[], nmsg=0)
                R.append(cur)
                continue
            if cur is None:
                continue
            cur['nmsg'] += 1
            if RE_RI.search(m):
                cur['ri'] += 1
            if RE_MELD.search(m):
                cur['meld'] += 1
            if RE_ME.search(m):
                cur['me'] = 1
            if RE_TP.search(m):
                cur['tp'] += 1
            mm = RE_CHANCE.search(m)
            if mm:
                cur['chance'] += 1
                if '✅推荐' in mm.group(1):
                    cur['rec'] += 1
                for kw in ('副露后无役', '吃后立直没了', '不改变向听', '拆掉',
                           '只剩【役牌】', '振听', '危险'):
                    if kw in m:
                        cur['reasons'].append(kw)
            mm2 = RE_RIJUDGE.search(m)
            if mm2:
                cur['rijudge'].append(mm2.group(1))
    return R


for DAY in DAYS:
    R = build(DAY)
    n = len(R)
    dead = [r for r in R if r['ri'] == 0 and r['meld'] == 0]
    print('=' * 88)
    print('%s  总 %d 局，死区（无立直无副露）%d 局（%.0f%%）'
          % (DAY, n, len(dead), 100.0 * len(dead) / n))
    print('=' * 88)
    if not dead:
        continue
    m = len(dead)
    print('  和率 %.0f%%（%d/%d）' % (100.0 * sum(r['me'] for r in dead) / m,
                                     sum(r['me'] for r in dead), m))
    print()
    print('  副露机会：均 %.2f 次/局；其中 ✅推荐 均 %.2f 次/局'
          % (sum(r['chance'] for r in dead) / m,
             sum(r['rec'] for r in dead) / m))
    print('  有 ✅推荐却一局都没鸣的：%d 局（%.0f%%）'
          % (sum(1 for r in dead if r['rec'] > 0),
             100.0 * sum(1 for r in dead if r['rec'] > 0) / m))
    c = collections.Counter(x for r in dead for x in r['reasons'])
    print('  否决理由：%s' % ' | '.join('%s=%d' % (a, b) for a, b in c.most_common(6)))
    print()
    print('  听牌信号：有过 🎧/仍是听牌 的 %d 局（%.0f%%），一场都没出现 %d 局（%.0f%%）'
          % (sum(1 for r in dead if r['tp'] > 0),
             100.0 * sum(1 for r in dead if r['tp'] > 0) / m,
             sum(1 for r in dead if r['tp'] == 0),
             100.0 * sum(1 for r in dead if r['tp'] == 0) / m))
    c2 = collections.Counter(x for r in dead for x in r['rijudge'])
    print('  立直判断出现：%s' % (' | '.join('%s=%d' % (a, b) for a, b in c2.most_common(4))
                                or '（一次都没有）'))
    print('  零立直判断的局：%d 局（%.0f%%）'
          % (sum(1 for r in dead if not r['rijudge']),
             100.0 * sum(1 for r in dead if not r['rijudge']) / m))
    print()

# -*- coding: utf-8 -*-
"""局级交叉表 v4 —— **完全用 events 单源**，不做任何跨来源配对。

★为什么不用 score_history 配对★
`score_history` 的局数 ≠ events 的「对局初始化」条数（10-31 18:12 那次
38 vs 37），且 honba 会连续出现不带结果的 new_round。按顺序配对会整体
错位、按时间戳配对又要引入容差 —— 两种都试过，结论在 20~60% 之间乱跳。
⇒ **凡是要「按局」的交叉，一律只用 events 单源**，它内部自洽
（实测：一局内出现两次和牌消息的局数 = 0）。

★跨天限制★
「🎧 听牌」「仍是听牌」是 r57.8x 才加的文案（10-31 才有），
所以「到过听牌」这个维度**不能跨天比较**。跨天只用三条硬信号：
    立直  📌 [雀魂] 我已立直
    副露  🤖 自动吃/碰/大明杠/暗杠
    结果  🎉 我荣和/我自摸 · 🎉 玩家N荣和 · 🎉 玩家N自摸
"""
import collections
import glob
import json
import re
import sys

sys.stdout.reconfigure(encoding='utf-8')

DAYS = sys.argv[1:] or ['20261026', '20261027', '20261028',
                        '20261029', '20261030', '20261031']

RE_INIT = '对局初始化'
RE_RI = re.compile(r'我已立直')
RE_MELD = re.compile(r'🤖 自动(吃|碰|大明杠|暗杠)')
RE_ME = re.compile(r'🎉 我(荣和|自摸)')
RE_RON = re.compile(r'🎉 玩家\d荣和')
RE_TSU = re.compile(r'🎉 玩家\d自摸')
RE_TP = re.compile(r'🎧 听牌')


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
    rounds = []
    for k in best:
        cur = None
        for e in best[k][1]['events']:
            m = (e.get('details') or {}).get('message') or ''
            if RE_INIT in m:
                cur = dict(ri=0, meld=0, tp=0, me=0, ron=0, tsu=0)
                rounds.append(cur)
                continue
            if cur is None:
                continue
            if RE_RI.search(m):
                cur['ri'] += 1
            if RE_MELD.search(m):
                cur['meld'] += 1
            if RE_TP.search(m):
                cur['tp'] += 1
            if RE_ME.search(m):
                cur['me'] += 1
            if RE_RON.search(m):
                cur['ron'] += 1
            if RE_TSU.search(m):
                cur['tsu'] += 1
    return rounds


def res(r):
    if r['me']:
        return '和'
    if r['ron']:
        return '被荣'
    if r['tsu']:
        return '被摸'
    return '无'


print('%-10s %5s | %s' % ('日期', '局', '立直局/和率  副露局/和率  听牌局/和率'))
print('-' * 84)
G = collections.Counter()
ALL = []
for DAY in DAYS:
    R = build(DAY)
    if not R:
        continue
    n = len(R)
    cells = []
    for key, name in (('ri', '立直'), ('meld', '副露'), ('tp', '听牌')):
        g = [r for r in R if r[key] > 0]
        w = sum(1 for r in g if r['me'])
        cells.append('%s %3d /%3.0f%%' % (name, len(g), 100.0 * w / max(1, len(g))))
        G[key] += len(g)
        G[key + 'w'] += w
    print('%-10s %5d | %s' % (DAY, n, '  '.join(cells)))
    G['n'] += n
    G['w'] += sum(1 for r in R if r['me'])
    ALL.extend(R)

print('-' * 84)
cells = []
for key, name in (('ri', '立直'), ('meld', '副露'), ('tp', '听牌')):
    cells.append('%s %3d /%3.0f%%'
                 % (name, G[key], 100.0 * G[key + 'w'] / max(1, G[key])))
print('%-10s %5d | %s' % ('合计', G['n'], '  '.join(cells)))
print('  总局和率 %.1f%%（%d/%d）'
      % (100.0 * G['w'] / max(1, G['n']), G['w'], G['n']))

print()
print('=' * 88)
print('四格：立直 × 副露（events 单源，跨天合计）')
print('=' * 88)
print('%-22s %6s %7s %7s %7s %7s' % ('格子', '局数', '我和', '被荣和', '被自摸', '无结果'))
for label, pred in (
        ('立直 + 没副露', lambda r: r['ri'] > 0 and r['meld'] == 0),
        ('立直 + 有副露', lambda r: r['ri'] > 0 and r['meld'] > 0),
        ('没立直 + 有副露', lambda r: r['ri'] == 0 and r['meld'] > 0),
        ('没立直 + 没副露', lambda r: r['ri'] == 0 and r['meld'] == 0)):
    g = [r for r in ALL if pred(r)]
    m = len(g)
    if not m:
        continue
    c = collections.Counter(res(r) for r in g)
    print('%-22s %6d %6.0f%% %6.0f%% %6.0f%% %6.0f%%' % (
        label, m, 100.0 * c['和'] / m, 100.0 * c['被荣'] / m,
        100.0 * c['被摸'] / m, 100.0 * c['无'] / m))

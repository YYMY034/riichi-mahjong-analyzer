# -*- coding: utf-8 -*-
"""为什么"感觉"变频繁了 —— 把主观感受拆成可量化指标

假设清单（逐个检验）：
  H1 对手和牌更频繁（我方几乎不和 ⇒ 纯挨打感）
  H2 点的是大炮（番数/点数更高 ⇒ 同样次数，痛感更强）
  H3 放铳在局内集中（一局连点 2~3 炮）
  H4 顺位更差
  H5 对局更长（同样放铳次数被压缩在更短时间内）
"""
import json, sys, glob, re, os
from collections import defaultdict
sys.stdout.reconfigure(encoding='utf-8')

DAYS = ['20261021', '20261022', '20261023', '20261024',
        '20261025', '20261026', '20261027']

RE_DISCARD = re.compile(r'🃏 \[雀魂\] 玩家(\d)出牌: (.+)')
RE_LAND = re.compile(r'落地确认：(\S+) 已生效')
RE_HORA = re.compile(r'🎉 (.+?)(?:(\d+)番(\d+)符)?[：:]?(.*?)(?:（(\d+)点）)?$')
RE_PTS = re.compile(r'（(\d+)点）')
RE_HAN = re.compile(r'(\d+)番(\d+)符')

CN2SUIT = {'万': 'm', '筒': 'p', '条': 's'}
HONOR = {'东': 'E', '南': 'S', '西': 'W', '北': 'N', '白': 'P', '发': 'F', '中': 'C'}


def cn2mj(s):
    s = str(s).strip()
    if s in HONOR:
        return HONOR[s]
    if len(s) == 2 and s[1] in CN2SUIT:
        return s[0] + CN2SUIT[s[1]]
    return s


def parse_debug(path):
    out = []
    if not os.path.exists(path):
        return out
    for line in open(path, encoding='utf-8', errors='ignore'):
        m = re.match(r'\[(\d\d):(\d\d):(\d\d)\.\d+\] (.*)', line)
        if m:
            h, mi, s, body = m.groups()
            out.append((int(h) * 3600 + int(mi) * 60 + int(s),
                        '%s:%s:%s' % (h, mi, s), body.rstrip()))
    return out


def sessions_of(day):
    ses = {}
    for fp in sorted(glob.glob('logs/replay_%s_*_game_end.json' % day)):
        try:
            d = json.load(open(fp, encoding='utf-8'))
        except Exception:
            continue
        ss = d.get('session_start') or fp
        evs = d.get('events') or []
        if ss not in ses or len(evs) > len(ses[ss][1]):
            ses[ss] = (d, evs)
    return ses


print('=' * 96)
print('逐日和了归属：我方 vs 对手（H1 检验）')
print('=' * 96)
print('%-9s %5s %7s %7s %8s %8s %8s'
      % ('日期', '对局', '我荣和', '我自摸', '我合计', '对手合计', '我和了占比'))
print('-' * 96)

detail = {}
for day in DAYS:
    ses = sessions_of(day)
    my_ron = my_tsumo = op_all = 0
    for ss, (d, evs) in ses.items():
        for e in evs:
            msg = str((e.get('details') or {}).get('message') or '')
            if not msg.startswith('🎉'):
                continue
            if '我荣和' in msg:
                my_ron += 1
            elif '我自摸' in msg:
                my_tsumo += 1
            elif '荣和' in msg or '自摸' in msg:
                op_all += 1
    mine = my_ron + my_tsumo
    tot = mine + op_all
    pct = 100.0 * mine / tot if tot else 0
    detail[day] = dict(games=len(ses), my_ron=my_ron, my_tsumo=my_tsumo,
                       op=op_all, mine=mine, tot=tot)
    print('%-9s %5d %7d %7d %8d %8d %7.1f%%'
          % (day, len(ses), my_ron, my_tsumo, mine, op_all, pct))

print()
print('=' * 96)
print('放铳"痛感"：每次放铳的番数与点数（H2 检验）')
print('=' * 96)
print('%-9s %6s %8s %10s %12s'
      % ('日期', '放铳数', '平均番数', '平均点数', '最大单次点数'))
print('-' * 96)

for day in DAYS:
    ses = sessions_of(day)
    dbg = parse_debug('logs/auto_debug_%s.log' % day)
    lands = [(sec, RE_LAND.search(b).group(1))
             for sec, ts, b in dbg if RE_LAND.search(b)]

    hans, ptss = [], []
    seen = set()
    for ss, (d, evs) in ses.items():
        for e in evs:
            msg = str((e.get('details') or {}).get('message') or '')
            if not msg.startswith('🎉') or '荣和' not in msg:
                continue
            ts = e.get('timestamp') or ''
            if len(ts) < 19:
                continue
            T = int(ts[11:13]) * 3600 + int(ts[14:16]) * 60 + int(ts[17:19])
            mm = re.search(r'和牌\s+([1-9][mps]|[ESWNPFC])', msg)
            pai = mm.group(1) if mm else None
            # 判断是否我放铳
            is_mine = False
            for sec, tile in lands:
                if abs(T - sec) <= 3 and pai and cn2mj(tile) == pai:
                    is_mine = True
                    break
            if not is_mine:
                continue
            k = (T, pai)
            if k in seen:
                continue
            seen.add(k)
            mh = RE_HAN.search(msg)
            mp = RE_PTS.search(msg)
            hans.append(int(mh.group(1)) if mh else 0)
            ptss.append(int(mp.group(1)) if mp else 0)

    n = len(hans)
    ah = sum(hans) / n if n else 0
    ap = sum(ptss) / n if n else 0
    mx = max(ptss) if ptss else 0
    print('%-9s %6d %8.1f %10.0f %12d' % (day, n, ah, ap, mx))

print()
print('=' * 96)
print('放铳在局内的集中度（H3 检验）：每局放铳次数分布')
print('=' * 96)
for day in ['20261024', '20261026', '20261027']:
    ses = sessions_of(day)
    dbg = parse_debug('logs/auto_debug_%s.log' % day)
    lands = [(sec, RE_LAND.search(b).group(1))
             for sec, ts, b in dbg if RE_LAND.search(b)]
    per = []
    for ss, (d, evs) in ses.items():
        n = 0
        seen = set()
        for e in evs:
            msg = str((e.get('details') or {}).get('message') or '')
            if not msg.startswith('🎉') or '荣和' not in msg:
                continue
            ts = e.get('timestamp') or ''
            if len(ts) < 19:
                continue
            T = int(ts[11:13]) * 3600 + int(ts[14:16]) * 60 + int(ts[17:19])
            mm = re.search(r'和牌\s+([1-9][mps]|[ESWNPFC])', msg)
            pai = mm.group(1) if mm else None
            k = (T, pai)
            if k in seen:
                continue
            seen.add(k)
            for sec, tile in lands:
                if abs(T - sec) <= 3 and pai and cn2mj(tile) == pai:
                    n += 1
                    break
        per.append(n)
    print('%s  每局放铳: %s  (局数=%d, 合计=%d)' % (day, per, len(per), sum(per)))

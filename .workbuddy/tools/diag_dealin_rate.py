# -*- coding: utf-8 -*-
"""量化：'维持向听优先' 分支 vs 整体的放铳率对比

口径：
  分母 = 我方「落地确认」的次数（= 实际打出去的每一手）
  分子 = 我方放铳次数（replay 里 荣和 且 上一张是我打的）
"""
import json, sys, glob, re, os
sys.stdout.reconfigure(encoding='utf-8')

RE_DISCARD = re.compile(r'🃏 \[雀魂\] 玩家(\d)出牌: (.+)')
RE_LAND = re.compile(r'落地确认：(\S+) 已生效')

CN2SUIT = {'万': 'm', '筒': 'p', '条': 's'}


def collect_dealin(day):
    seen, out = set(), []
    for fp in sorted(glob.glob('logs/replay_%s_*_game_end.json' % day)):
        d = json.load(open(fp, encoding='utf-8'))
        my = d.get('my_seat_no')
        last = None
        for e in (d.get('events') or []):
            msg = str((e.get('details') or {}).get('message') or '')
            ts = e.get('timestamp') or ''
            m = RE_DISCARD.search(msg)
            if m:
                last = (int(m.group(1)), m.group(2).strip())
                continue
            if '荣和' in msg and last and last[0] == my:
                key = (ts[:19], last[1])
                if key not in seen:
                    seen.add(key)
                    out.append((ts, last[1]))
                last = None
    return out


def parse_log(path):
    out = []
    for line in open(path, encoding='utf-8', errors='ignore'):
        m = re.match(r'\[(\d\d):(\d\d):(\d\d)\.\d+\] (.*)', line)
        if not m:
            continue
        h, mi, s, body = m.groups()
        out.append((int(h) * 3600 + int(mi) * 60 + int(s),
                    '%s:%s:%s' % (h, mi, s), body.rstrip()))
    return out


for day, lp in [('20261026', 'logs/auto_debug_20261026.log'),
                ('20261027', 'logs/auto_debug_20261027.log')]:
    if not os.path.exists(lp):
        continue
    logs = parse_log(lp)
    dealin = collect_dealin(day)

    # 每手：从「排程检查」到「落地确认」是一个决策；用落地时刻做锚
    hands = []          # (t_land, played_tile, [防御行], is_riichi, rec)
    cur = None
    for sec, ts, body in logs:
        if '排程检查：推荐=' in body:
            m = re.search(r'推荐=(\S+?)\s', body + ' ')
            cur = {'rec': m.group(1) if m else None,
                   'riichi': '立直=True' in body, 'def': [], 'inj': None,
                   't0': sec, 'ts': ts}
            continue
        if cur is None:
            continue
        if '[DEFENSE]' in body:
            cur['def'].append(body)
            continue
        m = re.search(r'注入出牌 (\S+) →', body)
        if m:
            cur['inj'] = m.group(1)
            continue
        m = RE_LAND.search(body)
        if m:
            hands.append((sec, m.group(1), cur))
            cur = None

    # 放铳时刻集合
    dtimes = []
    for ts, tile in dealin:
        dtimes.append((int(ts[11:13]) * 3600 + int(ts[14:16]) * 60
                       + int(ts[17:19]), tile))

    def is_dealin(sec, tile):
        for t, tl in dtimes:
            if 0 <= t - sec <= 3:
                return True
        return False

    total = len(hands)
    hit_all = sum(1 for sec, tile, cur in hands if is_dealin(sec, tile))

    # 分支：保向听全危险
    keep_all = [(s, t, c) for s, t, c in hands
                if '维持向听优先' in '\n'.join(c['def'])]
    hit_keep = sum(1 for s, t, c in keep_all if is_dealin(s, t))

    # 分支：有守门记录但不是保向听分支
    guard = [(s, t, c) for s, t, c in hands
             if c['def'] and '维持向听优先' not in '\n'.join(c['def'])]
    hit_g = sum(1 for s, t, c in guard if is_dealin(s, t))

    # 分支：无任何防守记录
    plain = [(s, t, c) for s, t, c in hands if not c['def']]
    hit_p = sum(1 for s, t, c in plain if is_dealin(s, t))

    print('=' * 76)
    print('%s  我方出牌 %d 手，放铳 %d 次，整体放铳率 %.2f%%'
          % (day, total, hit_all, 100.0 * hit_all / max(1, total)))
    print('=' * 76)
    print('%-34s %6s %6s %8s' % ('分支', '手数', '放铳', '放铳率'))
    print('-' * 76)
    print('%-34s %6d %6d %7.2f%%' % ('【A】保向听全危险→维持向听优先',
                                     len(keep_all), hit_keep,
                                     100.0 * hit_keep / max(1, len(keep_all))))
    print('%-34s %6d %6d %7.2f%%' % ('【B】有防守记录(其他分支)',
                                     len(guard), hit_g,
                                     100.0 * hit_g / max(1, len(guard))))
    print('%-34s %6d %6d %7.2f%%' % ('【C】无任何防守记录',
                                     len(plain), hit_p,
                                     100.0 * hit_p / max(1, len(plain))))
    print('-' * 76)
    if keep_all:
        base = 100.0 * hit_all / max(1, total)
        a = 100.0 * hit_keep / max(1, len(keep_all))
        print('A 分支放铳率是整体的 %.1f 倍' % (a / base if base else 0))
        print('A 分支贡献了全部放铳的 %.0f%% （%d/%d）'
              % (100.0 * hit_keep / max(1, hit_all), hit_keep, hit_all))

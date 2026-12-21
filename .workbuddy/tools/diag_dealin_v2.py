# -*- coding: utf-8 -*-
"""放铳精确归因 v2

★关键改动 vs v1★
  v1 用"放铳前 45s 内有没有 DEFENSE 行"当判据 ⇒ 一个时间窗里可能塞了 3~4 手，
  会把 A 手的防守记录算到 B 手的放铳上。
  v2 改成**按手对齐**：从最后一次 `注入出牌 X → Y` 反查那一手区间
  （上一条 `排程检查` 到该 `落地确认`），只在这个区间里找 DEFENSE。
"""
import json, sys, glob, re, os
from collections import defaultdict
sys.stdout.reconfigure(encoding='utf-8')

RE_DISCARD = re.compile(r'🃏 \[雀魂\] 玩家(\d)出牌: (.+)')
RE_PLAN = re.compile(r'排程检查：推荐=(\S+?)\s+op=(\S*)\s+epoch=(\d+)')
RE_INJECT = re.compile(r'注入出牌 (\S+) → (\S+?)(?:（|$)')
RE_LAND = re.compile(r'落地确认：(\S+) 已生效')

CN2SUIT = {'万': 'm', '筒': 'p', '条': 's'}
HONOR = {'东': 'E', '南': 'S', '西': 'W', '北': 'N', '白': 'P', '发': 'F', '中': 'C'}


def cn2mj(s):
    """'5条' → '5s'、'东' → 'E'；已是 mjai 形式则原样"""
    s = str(s).strip()
    if s in HONOR:
        return HONOR[s]
    if len(s) == 2 and s[1] in CN2SUIT:
        return s[0] + CN2SUIT[s[1]]
    return s


def parse_log(path):
    """把 auto_debug 解析成 [(sec, ts_str, tag, text)]"""
    out = []
    for line in open(path, encoding='utf-8', errors='ignore'):
        m = re.match(r'\[(\d\d):(\d\d):(\d\d)\.\d+\] (.*)', line)
        if not m:
            continue
        h, mi, s, body = m.groups()
        out.append((int(h) * 3600 + int(mi) * 60 + int(s),
                    '%s:%s:%s' % (h, mi, s), body.rstrip()))
    return out


# ---------- 1) 今日放铳点 ----------
def collect_dealin(day):
    files = sorted(glob.glob('logs/replay_%s_*_game_end.json' % day))
    seen, out = set(), []
    for fp in files:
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
    out.sort()
    return out


def analyze(day, logpath):
    dealin = collect_dealin(day)
    if not os.path.exists(logpath):
        return None
    logs = parse_log(logpath)

    # 索引所有"手掌"：从 排程检查 → 注入 → 落地确认
    hands = []           # {'t0','t1','rec','tile','epoch','op','riichi','defense':[]}
    cur = None
    for sec, ts, body in logs:
        m = RE_PLAN.search(body)
        if m:
            if cur and cur.get('tile'):
                hands.append(cur)
            cur = {'t0': sec, 't1': sec, 'rec': m.group(1), 'op': m.group(2),
                   'epoch': int(m.group(3)), 'tile': None, 'ts': ts,
                   'riichi': '立直=True' in body, 'defense': [], 'other': []}
            continue
        if cur is None:
            continue
        if '[DEFENSE]' in body:
            cur['defense'].append(body)
            cur['t1'] = sec
            continue
        if '[TACTICS]' in body or '弃和' in body:
            cur['other'].append(body)
            cur['t1'] = sec
            continue
        mi2 = RE_INJECT.search(body)
        if mi2:
            cur['tile'] = mi2.group(1)
            cur['mjai'] = mi2.group(2)
            cur['t1'] = sec
            continue
        m3 = RE_LAND.search(body)
        if m3 and cur.get('tile'):
            cur['t1'] = sec
    if cur and cur.get('tile'):
        hands.append(cur)

    # 归因
    buckets = defaultdict(list)
    for ts, tile in dealin:
        h, mi, s = ts[11:13], ts[14:16], ts[17:19]
        t0 = int(h) * 3600 + int(mi) * 60 + int(s)
        # 找该时刻前最后一手（t1 <= t0+1，且 t0 - t0 <= 25s）
        cand = [x for x in hands if x['t1'] <= t0 + 1 and t0 - x['t1'] <= 25]
        if not cand:
            buckets['Z_找不到对应手'].append((ts, tile, None))
            continue
        hd = cand[-1]
        same = (cn2mj(hd['tile']) == cn2mj(tile))
        tag = None
        dtx = '\n'.join(hd['defense'])
        if not same:
            tag = 'X_打出牌与推荐不符'
        elif hd['riichi']:
            tag = 'B_立直态(摸切)'
        elif '维持向听优先' in dtx:
            tag = 'A_维持向听优先'
        elif '极端危险档' in dtx or '否决级危险档' in dtx:
            tag = 'D_守门已垫后但仍打该牌'
        elif hd['defense']:
            tag = 'E_有防守但未判危险'
        else:
            tag = 'C_无任何防守记录'
        buckets[tag].append((ts, tile, hd))

    return dealin, buckets


DAYS = [('20261026', 'logs/auto_debug_20261026.log'),
        ('20261027', 'logs/auto_debug_20261027.log')]

for day, lp in DAYS:
    r = analyze(day, lp)
    if not r:
        print('%s: 无日志' % day)
        continue
    dealin, buckets = r
    print()
    print('=' * 86)
    print('%s  我方放铳 %d 次' % (day, len(dealin)))
    print('=' * 86)
    for k in sorted(buckets, key=lambda x: -len(buckets[x])):
        v = buckets[k]
        print()
        print('【%s】%d 次 (%.0f%%)' % (k, len(v), 100.0 * len(v) / max(1, len(dealin))))
        for ts, tile, hd in v[:12]:
            if hd:
                print('   %s 打%-4s | 推荐=%-5s 立直=%s | 防守记录%d条' % (
                    ts[11:19], tile, hd['rec'], hd['riichi'], len(hd['defense'])))
            else:
                print('   %s 打%-4s | (无对齐)' % (ts[11:19], tile))

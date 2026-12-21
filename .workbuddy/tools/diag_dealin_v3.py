# -*- coding: utf-8 -*-
"""放铳精确归因 v3

★修正 v2 的解析错误★
  v2 假设「DFENSE 行出现在 排程检查 之后」，实际代码里分析与日志顺序是：
      [DEFENSE]...（分析过程中，_apply_danger_guard 打印）
      [PLAY] 排程检查：推荐=X
      [PLAY] 注入出牌 X → Y
      [PLAY] 落地确认：X 已生效
  ⇒ 正确切段：以「落地确认」为边界，一段 = 上一次确认之后 ~ 本次确认。
"""
import json, sys, glob, re, os
from collections import defaultdict
sys.stdout.reconfigure(encoding='utf-8')

RE_DISCARD = re.compile(r'🃏 \[雀魂\] 玩家(\d)出牌: (.+)')
RE_PLAN = re.compile(r'排程检查：推荐=(\S+?)\s+op=(\S*)\s+epoch=(\d+)')
RE_INJECT = re.compile(r'注入出牌 (\S+) → (\S+?)(?:（|$)')
RE_LAND = re.compile(r'落地确认：(\S+) 已生效')
RE_WAIT = re.compile(r'\[WAIT\] (.*)')

CN2SUIT = {'万': 'm', '筒': 'p', '条': 's'}
HONOR = {'东': 'E', '南': 'S', '西': 'W', '北': 'N', '白': 'P', '发': 'F', '中': 'C'}


def cn2mj(s):
    s = str(s).strip()
    if s in HONOR:
        return HONOR[s]
    if len(s) == 2 and s[1] in CN2SUIT:
        return s[0] + CN2SUIT[s[1]]
    return s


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


def build_hands(logs):
    """按「落地确认」切段，每段一个出牌动作；段内收集 DEFENSE / WAIT / 排程"""
    hands = []
    seg = []
    for sec, ts, body in logs:
        seg.append((sec, ts, body))
        if RE_LAND.search(body):
            hands.append(_summarize(seg))
            seg = []
    return [h for h in hands if h]


def _summarize(seg):
    h = {'t_last': seg[-1][0], 'ts': seg[-1][1], 'rec': None, 'tile': None,
         'riichi': False, 'defense': [], 'wait': [], 'tactics': [],
         'played': None}
    m = RE_LAND.search(seg[-1][2])
    if m:
        h['played'] = m.group(1)
    for sec, ts, body in seg:
        if '[DEFENSE]' in body:
            h['defense'].append(body)
        elif '[TACTICS]' in body:
            h['tactics'].append(body)
        elif '[WAIT]' in body:
            h['wait'].append(body)
        mp = RE_PLAN.search(body)
        if mp:
            h['rec'] = mp.group(1)
            h['riichi'] = '立直=True' in body
            h['t0'] = sec
        mi = RE_INJECT.search(body)
        if mi:
            h['tile'] = mi.group(1)
    return h if (h['played'] or h['rec']) else None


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
        return dealin, None
    hands = build_hands(parse_log(logpath))
    buckets = defaultdict(list)

    for ts, tile in dealin:
        t0 = int(ts[11:13]) * 3600 + int(ts[14:16]) * 60 + int(ts[17:19])
        cand = [x for x in hands if x['t_last'] <= t0 + 1 and t0 - x['t_last'] <= 30]
        if not cand:
            buckets['Z_找不到对应手'].append((ts, tile, None))
            continue
        hd = cand[-1]
        same = (cn2mj(hd.get('played') or '') == cn2mj(tile))
        dtx = '\n'.join(hd['defense'])
        wtx = ' '.join(hd['wait'])

        if not same:
            tag = 'X_打出牌≠当手推荐(立直/副露/手动等旁路)'
        elif not hd['defense'] and not hd['wait']:
            tag = 'C_引擎完全没给防守信号'
        elif '维持向听优先' in dtx:
            tag = 'A_明知全危险仍保向听'
        elif '极端危险档' in dtx or '否决级危险档' in dtx:
            tag = 'D_守门已把该牌垫后但仍打'
        elif hd['riichi']:
            tag = 'B_立直态摸切'
        elif hd['defense'] or hd['wait']:
            tag = 'E_有信号但没判到该牌'
        else:
            tag = 'F_其他'
        buckets[tag].append((ts, tile, hd, wtx))
    return dealin, buckets


TOTAL = defaultdict(int)
for day, lp in [('20261026', 'logs/auto_debug_20261026.log'),
                ('20261027', 'logs/auto_debug_20261027.log')]:
    dealin, buckets = analyze(day, lp)
    print()
    print('=' * 88)
    print('%s  我方放铳 %d 次' % (day, len(dealin)))
    print('=' * 88)
    if buckets is None:
        print('无日志')
        continue
    for k in sorted(buckets, key=lambda x: -len(buckets[x])):
        v = buckets[k]
        TOTAL[k] += len(v)
        print()
        print('【%s】%d 次 (%.0f%%)' % (k, len(v), 100.0 * len(v) / max(1, len(dealin))))
        for ts, tile, hd, wtx in v[:14]:
            if hd:
                wa = ''
                if wtx:
                    wa = ' | 读牌:' + wtx.split(']')[-1][:60]
                print('   %s 打%-4s 推荐=%-5s → 实打=%-5s 立直=%s%s' % (
                    ts[11:19], tile, hd['rec'], hd['played'], hd['riichi'], wa))
            else:
                print('   %s 打%-4s (无对齐)' % (ts[11:19], tile))

print()
print('=' * 88)
print('两日汇总')
print('=' * 88)
tot = sum(TOTAL.values())
for k in sorted(TOTAL, key=lambda x: -TOTAL[x]):
    print('  %-38s %3d 次  %4.0f%%' % (k, TOTAL[k], 100.0 * TOTAL[k] / tot))
print('  %-38s %3d 次' % ('合计', tot))

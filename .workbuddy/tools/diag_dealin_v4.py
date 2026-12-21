# -*- coding: utf-8 -*-
"""放铳归因 v4 —— 以「落地确认：X 已生效」为唯一锚点

v3 的错误：按「排程检查」切段，而 DEFENSE 行在分析阶段就先打印了
（顺序是 DEFENSE → 排程检查 → 注入 → 落地确认），于是 DEFENSE 被算到上一手。
v4 改成：对每个放铳点（时刻 T、牌 X），反查**最近一条 `落地确认：X 已生效`**，
再取它前面 40 行原始日志当该手的完整上下文。不做任何切段推断。
"""
import json, sys, glob, re, os
from collections import defaultdict
sys.stdout.reconfigure(encoding='utf-8')

RE_DISCARD = re.compile(r'🃏 \[雀魂\] 玩家(\d)出牌: (.+)')
RE_LAND = re.compile(r'落地确认：(\S+) 已生效')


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


def load_log(path):
    rows = []
    for i, line in enumerate(open(path, encoding='utf-8', errors='ignore')):
        m = re.match(r'\[(\d\d):(\d\d):(\d\d)\.\d+\] (.*)', line)
        if not m:
            rows.append(None)
            continue
        h, mi, s, body = m.groups()
        rows.append({'i': i, 'sec': int(h) * 3600 + int(mi) * 60 + int(s),
                     'ts': '%s:%s:%s' % (h, mi, s), 'body': body.rstrip()})
    return rows


def analyze(day, lp):
    dealin = collect_dealin(day)
    rows = load_log(lp)
    idx = [r for r in rows if r]

    out = []
    for ts, tile in dealin:
        T = int(ts[11:13]) * 3600 + int(ts[14:16]) * 60 + int(ts[17:19])
        # 该牌最近一条 落地确认（T 之前 6 秒内）
        anchor = None
        for r in idx:
            if r['sec'] > T + 1:
                break
            m = RE_LAND.search(r['body'])
            if m and m.group(1) == tile and T - r['sec'] <= 6:
                anchor = r
        if anchor is None:
            out.append((ts, tile, None, 'Z_找不到该牌的落地确认'))
            continue
        # 往前 40 行 = 该手的完整上下文
        st = max(0, anchor['i'] - 40)
        ctx = [r['body'] for r in idx if st <= r['i'] <= anchor['i']]
        ctx_txt = '\n'.join(ctx)

        rec = None
        mr = re.findall(r'排程检查：推荐=(\S+?)\s', ctx_txt + ' ')
        if mr:
            rec = mr[-1]
        is_riichi = '立直=True' in ctx_txt
        has_def = '[DEFENSE]' in ctx_txt
        has_wait = '[WAIT]' in ctx_txt
        keep_sh = '维持向听优先' in ctx_txt
        all_dead = '全候选都危险' in ctx_txt
        ext = '极端危险档' in ctx_txt
        veto = '否决级危险档' in ctx_txt
        # 该手是否走立直链（op 为空）
        op_empty = bool(re.search(r'排程检查：推荐=\S+\s+op=\s+epoch', ctx_txt))

        if op_empty and is_riichi:
            tag = 'B_立直态自动摸切'
        elif keep_sh:
            tag = 'A_明知保向听组全危险仍维持向听'
        elif all_dead:
            tag = 'A2_全候选都危险(无安全替代)'
        elif veto or ext:
            tag = 'D_极端危险档但该牌仍打头'
        elif not has_def and not has_wait:
            tag = 'C_引擎完全无信号(DEFENSE/WAIT 都没有)'
        elif not has_def:
            tag = 'C2_只有读牌百分比、无守门判据'
        else:
            tag = 'E_有守门但未拦该牌'
        out.append((ts, tile, (rec, is_riichi, ctx), tag))
    return dealin, out


ALL = defaultdict(int)
for day, lp in [('20261026', 'logs/auto_debug_20261026.log'),
                ('20261027', 'logs/auto_debug_20261027.log')]:
    if not os.path.exists(lp):
        continue
    dealin, out = analyze(day, lp)
    print()
    print('=' * 90)
    print('%s  我方放铳 %d 次' % (day, len(dealin)))
    print('=' * 90)
    g = defaultdict(list)
    for ts, tile, ctx, tag in out:
        g[tag].append((ts, tile, ctx))
    for k in sorted(g, key=lambda x: -len(g[x])):
        v = g[k]
        ALL[k] += len(v)
        print()
        print('【%s】%d 次 (%.0f%%)'
              % (k, len(v), 100.0 * len(v) / max(1, len(dealin))))
        for ts, tile, ctx in v:
            if ctx:
                rec, ri, _ = ctx
                print('   %s 打%-4s 推荐=%-5s 立直=%s' % (ts[11:19], tile, rec, ri))
            else:
                print('   %s 打%-4s (无上下文)' % (ts[11:19], tile))

print()
print('=' * 90)
print('两日汇总')
print('=' * 90)
tot = sum(ALL.values())
for k in sorted(ALL, key=lambda x: -ALL[x]):
    print('  %-40s %3d 次 %5.0f%%'
          % (k, ALL[k], 100.0 * ALL[k] / max(1, tot)))
print('  %-40s %3d 次' % ('合计', tot))

# -*- coding: utf-8 -*-
"""放铳归因统计：把每个放铳点归到引擎的哪条分支上

关键假设待验：
  A. 「保向听组全是危险牌…维持向听优先」分支 —— 明知危险仍抬 Top1
  B. 立直态（立直后摸切，危险度是否还有效）
  C. 危险度判 0（读牌没识别）
"""
import json, sys, glob, re, os
sys.stdout.reconfigure(encoding='utf-8')

RE_DISCARD = re.compile(r'🃏 \[雀魂\] 玩家(\d)出牌: (.+)')

# ---------- 1) 收集今日全部我方放铳点（时间 + 牌） ----------
files = sorted(glob.glob('logs/replay_20261027_*_game_end.json'))
files += sorted(glob.glob('logs/replay_20261026_*_game_end.json'))
seen = set()
dealin = []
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
        if ('荣和' in msg) and last and last[0] == my:
            key = (ts[:19], last[1])
            if key not in seen:
                seen.add(key)
                dealin.append((ts, last[1]))
            last = None
dealin.sort()

# ---------- 2) 读 auto_debug ----------
dbg = []
for fp in sorted(glob.glob('logs/auto_debug_2026102[67].log')):
    for line in open(fp, encoding='utf-8', errors='ignore'):
        m = re.match(r'\[(\d\d):(\d\d):(\d\d)\.\d+\] (.*)', line)
        if m:
            dbg.append((m.group(1), m.group(2), m.group(3), m.group(4).rstrip()))

def S(h, m, s): return int(h) * 3600 + int(m) * 60 + int(s)

# ---------- 3) 逐点归因 ----------
BUCKETS = {
    'A_维持向听优先': [],        # 明知全危险仍保向听
    'B_立直态摸切': [],          # 立直 + 该手 op 为空（立直后自动摸切）
    'C_无任何防守记录': [],      # 前后 40s 无 DEFENSE 行 ⇒ 引擎没看到威胁
    'D_守门已垫后仍放铳': [],    # 有守门记录且 Top1 非该牌 ⇒ 牌是别的原因打的
    'E_其他': [],
}

for ts, tile in dealin:
    h, mi, s = ts[11:13], ts[14:16], ts[17:19]
    t0 = S(h, mi, s)
    ctx = [r for r in dbg if t0 - 45 <= S(*r[:3]) <= t0 + 2]
    ctx_txt = '\n'.join(r[3] for r in ctx)

    is_riichi = '立直=True' in ctx_txt
    has_keep_shanten = '维持向听优先' in ctx_txt
    has_defense = '[DEFENSE]' in ctx_txt
    # 该手推荐是什么
    recs = re.findall(r'排程检查：推荐=(\S+?)\s', ctx_txt + ' ')
    last_rec = recs[-1] if recs else None
    rec_is_tile = (last_rec == tile)

    tag = None
    if has_keep_shanten and rec_is_tile:
        tag = 'A_维持向听优先'
    elif is_riichi and rec_is_tile:
        tag = 'B_立直态摸切'
    elif not has_defense:
        tag = 'C_无任何防守记录'
    elif has_defense and not rec_is_tile:
        tag = 'D_守门已垫后仍放铳'
    else:
        tag = 'E_其他'
    BUCKETS[tag].append((ts, tile, last_rec, is_riichi))

print('=' * 84)
print('放铳归因（%d 个放铳点，2026-10-26 ~ 10-27）' % len(dealin))
print('=' * 84)
for k in ['A_维持向听优先', 'B_立直态摸切', 'C_无任何防守记录',
          'D_守门已垫后仍放铳', 'E_其他']:
    v = BUCKETS[k]
    pct = 100.0 * len(v) / max(1, len(dealin))
    print()
    print('【%s】%d 次 (%.0f%%)' % (k, len(v), pct))
    for ts, tile, rec, ri in v[:20]:
        print('   %s  打 %-4s 推荐=%-6s 立直=%s' % (ts[11:19], tile, rec, ri))

# ---------- 4) 「维持向听优先」分支的整体触发/放铳比 ----------
print()
print('=' * 84)
print('「保向听组全是危险牌 ⇒ 维持向听优先」分支的总体统计')
print('=' * 84)
trig = [r for r in dbg if '维持向听优先' in r[3]]
print('触发次数: %d' % len(trig))
# 每次触发后打出什么牌、有没有放铳
trig_dt = set()
for r in trig:
    trig_dt.add(r[0] + ':' + r[1])
hit = 0
for ts, tile in dealin:
    h, mi, s = ts[11:13], ts[14:16], ts[17:19]
    t0 = S(h, mi, s)
    for r in trig:
        if t0 - 5 <= S(*r[:3]) <= t0:
            hit += 1
            break
print('其中导致放铳: %d 次 → 该分支放铳率 %.0f%%' % (
    hit, 100.0 * hit / max(1, len(trig))))

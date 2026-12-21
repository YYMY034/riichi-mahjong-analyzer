# -*- coding: utf-8 -*-
"""核对每个「立直=True」的回合是不是真的立直了。

真立直的三条证据（任一即可）：
  ① 之前 60 秒内出现过 `立直判断 [✅推荐立直]` 或 `本巡走自动立直` 或 `自动立直已注入`
  ② 之前 60 秒内出现过 `落地确认` 且紧随 `📌我已立直`（由 WAIT 行体现）
  ③ 该局内 `riichi_players` 里有我 —— 不可直接读，用 ① 代

反证（说明是误判）：
  ★ 同一时刻 `副露幻觉` 说我有副露 ⇒ 门清才有立直，有副露不可能立直
  ★ 之前 60 秒内出现过「别家立直」的宣告（上家/对家/下家 [已立直] 首次出现）
"""
import re
import sys
import io

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

LOG = r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\logs\auto_debug_20261102.log'
START = sys.argv[1] if len(sys.argv) > 1 else '10:00:00'
END = sys.argv[2] if len(sys.argv) > 2 else '23:59:59'

RE_LINE = re.compile(r'^\[(\d\d):(\d\d):(\d\d)\.(\d\d\d)\]\s+\[(\w+)\]\s+(.*)$')

rows = []
for raw in open(LOG, encoding='utf-8', errors='replace'):
    m = RE_LINE.match(raw.strip())
    if not m:
        continue
    h, mi, s, ms, tag, msg = m.groups()
    t = '%s:%s:%s.%s' % (h, mi, s, ms)
    if not (START <= t <= END):
        continue
    sec = int(h) * 3600 + int(mi) * 60 + int(s) + int(ms) / 1000.0
    rows.append((sec, t, tag, msg))

turns = [(sec, t, msg) for sec, t, tag, msg in rows
         if '排程检查' in msg and '立直=True' in msg]
print('立直=True 的回合：%d 个（%s~%s）' % (len(turns), START, END))
print()

for sec, t, msg in turns:
    tile = re.search(r'推荐=(\S+)', msg)
    tile = tile.group(1) if tile else '?'
    ev = []
    # 回看 60 秒
    for s2, t2, tag2, m2 in rows:
        if not (sec - 60 <= s2 <= sec):
            continue
        if '✅推荐立直' in m2 or '本巡走自动立直' in m2 or '自动立直已注入' in m2:
            ev.append('立直宣告@' + t2[:8])
        if '副露幻觉' in m2:
            ev.append('★有副露@' + t2[:8])
    uniq = sorted(set(ev))
    verdict = '误判？' if any('★有副露' in x for x in uniq) else 'OK'
    if not any('立直宣告' in x for x in uniq):
        verdict = '★无宣告记录'
    print('[%s] 推荐=%-4s %-8s %s' % (t, tile, verdict, ' '.join(uniq)[:110]))

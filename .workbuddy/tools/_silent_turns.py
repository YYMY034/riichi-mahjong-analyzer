# -*- coding: utf-8 -*-
"""找「游戏在动，但程序没排程」的窗口。

判据：两次 `排程检查` 之间
  · 窗口内 LAYOUT 条数 >= 6（说明至少有两家舍牌 ⇒ 轮次确实推进过）
  · 窗口时长 >= 20 秒
  · 窗口内没有「立直=True」的排程检查（立直后不代打是设计）
  · 窗口内没有结算/退避/新局
⇒ 这种窗口里「轮到我了但程序没吭声」，才是真·不自动出。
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

chk = [(sec, t) for sec, t, tag, msg in rows if '排程检查' in msg]
print('排程检查 %d 次（%s~%s）' % (len(chk), START, END))
print()

hits = []
for k in range(len(chk) - 1):
    s0, t0 = chk[k]
    s1, t1 = chk[k + 1]
    d = s1 - s0
    if d < 20:
        continue
    lay = sum(1 for sec, t, tag, msg in rows
              if s0 < sec < s1 and tag == 'LAYOUT' and '空画像' not in msg)
    if lay < 6:
        continue
    inner = [(sec, t, tag, msg) for sec, t, tag, msg in rows if s0 < sec < s1]
    bad = any(('立直=True' in m) or re.search(r'结算|退避|匹配|对局初始化|空画像', m)
              for _s, _t, _g, m in inner)
    inj = sum(1 for _s, _t, _g, m in inner if '注入出牌' in m)
    if bad or inj:
        continue
    hits.append((d, t0, t1, lay, inner))

print('== 游戏在动但程序一声不吭的窗口：%d 处 ==' % len(hits))
for d, t0, t1, lay, inner in hits:
    print('-' * 70)
    print('%.1f 秒  %s → %s   （窗口内舍牌事件 %d 条）' % (d, t0, t1, lay))
    for _s, _t, _g, m in inner:
        if _g in ('PLAY', 'AUTO', 'NOSCHED', 'MATCH', 'STATE', 'UKEIRE'):
            print('    [%s] [%s] %s' % (_t, _g, m[:130]))

# -*- coding: utf-8 -*-
"""空档归因：每个「注入出牌」空档里到底发生了什么。

对每个空档统计窗口内的关键事件，给一行摘要：
  riichi=立直跳过次数  check=排程检查次数  newround=对局初始化次数
  settle=结算/退避  meld=副露动作  其他=有排程检查但没注入的次数
"""
import re
import sys
import io

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

LOG = r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\logs\auto_debug_20261102.log'
MIN_GAP = float(sys.argv[1]) if len(sys.argv) > 1 else 40.0
START = sys.argv[2] if len(sys.argv) > 2 else '00:00:00'
END = sys.argv[3] if len(sys.argv) > 3 else '23:59:59'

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

inj = [(sec, t) for sec, t, tag, msg in rows if '注入出牌' in msg]
print('注入出牌 %d 次；下面列空档 >= %.0f 秒' % (len(inj), MIN_GAP))
print()
print('%-8s %-13s %-13s %s' % ('空档', '起', '止', '窗口内事件摘要'))
print('-' * 110)

for k in range(len(inj) - 1):
    d = inj[k + 1][0] - inj[k][0]
    if d < MIN_GAP:
        continue
    s0, s1 = inj[k][0], inj[k + 1][0]
    n_riichi = n_check = n_new = n_settle = n_meld = n_other = 0
    others = []
    for sec, t, tag, msg in rows:
        if not (s0 < sec < s1):
            continue
        if '立直=True' in msg:
            n_riichi += 1
        elif '排程检查' in msg:
            n_check += 1
            others.append((t, msg))
        elif '对局初始化' in msg:
            n_new += 1
        elif re.search(r'结算|退避|匹配|冷却', msg):
            n_settle += 1
        elif re.search(r'排程自动|副露|暗杠|加杠|碰|吃', msg):
            n_meld += 1
        elif '不是我出牌回合' in msg or '不出牌' in msg:
            n_other += 1
    bits = []
    if n_riichi:
        bits.append('立直跳过%d' % n_riichi)
    if n_check:
        bits.append('排程检查%d' % n_check)
    if n_other:
        bits.append('非我回合/不出牌%d' % n_other)
    if n_meld:
        bits.append('副露相关%d' % n_meld)
    if n_new:
        bits.append('★新局%d' % n_new)
    if n_settle:
        bits.append('结算/退避%d' % n_settle)
    if not bits:
        bits.append('（什么都没有）')
    print('%-8.1f %-13s %-13s %s' % (d, inj[k][1], inj[k + 1][1],
                                     '  '.join(bits)))
    # 非立直、非结算、非新局的"干空档"单独把排程检查打出来
    if n_check and not n_riichi and not n_settle and not n_new:
        for t, msg in others[:6]:
            print('            %s %s' % (t, msg[:120]))

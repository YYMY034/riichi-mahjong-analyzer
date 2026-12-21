# -*- coding: utf-8 -*-
"""A/B 第一层：r57.18 场况弃和的影响面与效果

无法直接 A/B 重跑（离线重放链路不可靠），改用**反事实可测量**：

  1) 影响面：79 次弃和覆盖多少手？占全天决策多少？
  2) 阈值敏感性：按 85% 阈值重算，会触发多少次？
  3) 分局效果：按"该局是否出现弃和"分组，比较净点数/和牌/放铳
     ⇒ 若弃和局显著更差，说明这条闸门在拖后腿
  4) 弃和时机：弃和发生在第几巡？早期弃和伤最重（还有未来）
"""
import json, sys, glob, re
from collections import defaultdict
sys.stdout.reconfigure(encoding='utf-8')

DAY = '20261027'


def sessions_of(day):
    ses = {}
    for fp in sorted(glob.glob('logs/replay_%s_*_game_end.json' % day)):
        try:
            d = json.load(open(fp, encoding='utf-8'))
        except Exception:
            continue
        ss = d.get('session_start') or fp
        evs = d.get('events') or []
        sh = d.get('score_history') or []
        prev = ses.get(ss)
        if prev is None or len(evs) > len(prev[1]):
            ses[ss] = (d, evs, sh)
    return ses


def parse_debug(path):
    out = []
    for line in open(path, encoding='utf-8', errors='ignore'):
        m = re.match(r'\[(\d\d):(\d\d):(\d\d)\.\d+\] (.*)', line)
        if m:
            h, mi, s, body = m.groups()
            out.append((int(h) * 3600 + int(mi) * 60 + int(s),
                        '%s:%s:%s' % (h, mi, s), body.rstrip()))
    return out


dbg = parse_debug('logs/auto_debug_%s.log' % DAY)

# ---------- 1) 弃和明细 ----------
RE_FOLD = re.compile(r'场况弃和：无立直但最高听牌率 (\d+)% 且向听(\d)')
folds = []
for sec, ts, b in dbg:
    m = RE_FOLD.search(b)
    if m:
        folds.append({'sec': sec, 'ts': ts,
                      'tp': int(m.group(1)), 'sh': int(m.group(2))})

n_land = sum(1 for _, _, b in dbg if '落地确认' in b)
print('=' * 84)
print('1) 影响面')
print('=' * 84)
print('全天出牌手数（落地确认）  : %d' % n_land)
print('场况弃和触发次数          : %d' % len(folds))
print('触发/出牌比               : %.1f%%  ← 有这么多巡被强制转守'
      % (100.0 * len(folds) / max(1, n_land)))
print()

# 按阈值重算
print('=' * 84)
print('2) 阈值敏感性（r57.18=60% → r57.20=85%）')
print('=' * 84)
print('%-14s %10s %10s %10s' % ('阈值', '触发次数', '占比', 'vs 85%'))
print('-' * 84)
base = None
for thr in [60, 70, 75, 80, 85, 90, 95, 100]:
    n = sum(1 for f in folds if f['tp'] >= thr)
    if thr == 85:
        base = n
    print('%-14s %10d %9.1f%% %10s'
          % ('>=%d%%' % thr, n, 100.0 * n / max(1, n_land), ''))
print()
n85 = sum(1 for f in folds if f['tp'] >= 85)
n60 = sum(1 for f in folds if f['tp'] >= 60)
print('⇒ r57.20 上调后，`>=85%%` 仍触发 %d 次（初版 `>=60%%` 是 %d 次，'
      '减少 %d 次）' % (n85, n60, n60 - n85))
print('⇒ 也就是说**即使按现行 85%% 口径，这条闸门仍在 %d 手上接管了决策**' % n85)

# ---------- 3) 分局效果 ----------
print()
print('=' * 84)
print('3) 分局效果：弃和局 vs 非弃和局')
print('=' * 84)
ses = sessions_of(DAY)

# 把弃和按时间归到局（用 replay 的 session_start/时间范围）
# 简化：用每个 session 的事件时间范围
ranges = []
for ss, (d, evs, sh) in ses.items():
    tss = [e.get('timestamp') or '' for e in evs if e.get('timestamp')]
    if not tss:
        continue
    t0 = tss[0][11:19]
    t1 = tss[-1][11:19]
    ranges.append((t0, t1, ss, d, sh))

def to_sec(hms):
    return int(hms[0:2]) * 3600 + int(hms[3:5]) * 60 + int(hms[6:8])

print('%-10s %8s %10s %8s %8s %8s %10s'
      % ('局', '弃和次数', '净变化', '和牌', '放铳', '顺位', '最终点'))
print('-' * 84)
for t0, t1, ss, d, sh in sorted(ranges, key=lambda x: x[0]):
    s0, s1 = to_sec(t0), to_sec(t1)
    nf = sum(1 for f in folds if s0 <= f['sec'] <= s1)
    my = d.get('my_seat_no')
    if my is None:
        continue
    # 归因
    win = lose = 0
    net = 0
    for x in sh:
        delta = x.get('delta')
        if not isinstance(delta, list) or len(delta) != 4:
            continue
        if x.get('tag') not in ('hule', 'ryukyoku'):
            continue
        dm = delta[my]
        net += dm
        hules = x.get('hules') or []
        seats = [h.get('seat') for h in hules if h.get('seat') is not None]
        if my in seats:
            win += 1
        elif dm < 0:
            neg = [i for i in range(4) if delta[i] < 0]
            if len(neg) == 1 and neg[0] == my:
                lose += 1
    print('%-10s %8d %+10d %8d %8d %8s %10s'
          % (str(ss)[-6:], nf, net, win, lose,
             d.get('final_rank'), d.get('final_point')))

# ---------- 4) 弃和时机 ----------
print()
print('=' * 84)
print('4) 弃和发生时的向听分布（向听越小伤势越重）')
print('=' * 84)
cnt = defaultdict(int)
for f in folds:
    cnt[f['sh']] += 1
for k in sorted(cnt):
    print('  %d 向听时弃和: %d 次' % (k, cnt[k]))
print()
print('说明：弃和判据本身要求 向听>=2，所以只有 2/3 向听会进来。')
print('      2 向听弃和 = 手里还有做牌空间时被叫停。')

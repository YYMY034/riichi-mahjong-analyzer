import re
import sys

sys.stdout.reconfigure(encoding='utf-8')

SRC = sys.argv[1] if len(sys.argv) > 1 else 'logs/auto_debug_20261212.log'
SINCE = ''
for a in sys.argv[2:]:
    if a.startswith('since='):
        SINCE = a.split('=', 1)[1]

HONOR = {'东': 'E', '南': 'S', '西': 'W', '北': 'N',
         '白': 'P', '发': 'F', '中': 'C'}
SUIT = {'万': 'm', '筒': 'p', '条': 's'}


def cn_to_mjai(t):
    t = str(t or '')
    if t in HONOR:
        return HONOR[t]
    if len(t) == 2 and t[1] in SUIT and t[0] in '123456789':
        return t[0] + SUIT[t[1]]
    return None


def norm(t):
    t = str(t or '')
    if len(t) == 2 and t[0] == '0':
        return '5' + t[1:]
    return t


def dec(s):
    if any(k in s for k in ('锛', '鍒', '鈥', '馃', '鍓', '涓',
                            '鎵', '鏉', '鍚', '鐨', '涔', '绫',
                            '绋', '璁')):
        try:
            return s.encode('gbk', errors='ignore').decode('utf-8', 'ignore')
        except Exception:
            return s
    return s


def tsec(t):
    h, m, s = t.split(':')
    return int(h) * 3600 + int(m) * 60 + float(s)


EVENTS = []
last_inj = None
lines = open(SRC, encoding='utf-8', errors='ignore').read().splitlines()
for raw in lines:
    m = re.match(r'\[(\d\d:\d\d:\d\d\.\d+)\] (.*)', raw)
    if not m:
        continue
    ts, body = m.group(1), dec(m.group(2))
    if SINCE and ts[:8] < SINCE:
        continue
    mi = re.search(r'注入出牌 (\S+) → (\S+)（', body)
    if mi:
        last_inj = (ts, norm(mi.group(2)))
        continue
    ev = None
    mt = re.search(r'尾闸否决：akochan (\S+)\(危(\d+)\) vs 本地 (\S+)\(危(\d+)\)', body)
    if mt:
        ev = ('尾闸', mt.group(1), int(mt.group(2)), mt.group(3), int(mt.group(4)))
    ms = re.search(r'安全牌保护：有立直，akochan (\S+)\(危(\d+)\) vs 本地 (\S+)\(危(\d+)\)', body)
    if ms:
        ev = ('安全牌', ms.group(1), int(ms.group(2)), ms.group(3), int(ms.group(4)))
    md = re.search(r'副露硬否决：本地判「无役死手」⇒ akochan 的 (\w+) 不采纳', body)
    if md:
        ev = ('死手副露', md.group(1), None, None, None)
    mr = re.search(r'立直接管否决：宣言牌 (\S+) 危险 (\d+)', body)
    if mr:
        ev = ('立直宣言', mr.group(1), int(mr.group(2)), None, None)
    if ev:
        EVENTS.append((ts, ev))
        continue

# attach the next HULE (within 300 s) to each event
hules = []
_lj = None
for raw in lines:
    m = re.match(r'\[(\d\d:\d\d:\d\d\.\d+)\] (.*)', raw)
    if not m:
        continue
    ts, body = m.group(1), dec(m.group(2))
    mi = re.search(r'注入出牌 (\S+) → (\S+)（', body)
    if mi:
        _lj = (ts, norm(mi.group(2)))
        continue
    mh = re.search(r'\[HULE\] 和牌：(\S+) (荣和|自摸) ｜胡牌 (\w+)', body)
    if mh:
        hules.append((ts, mh.group(1), mh.group(2), norm(mh.group(3)), _lj))

rows = []
for ts, ev in EVENTS:
    nxt = None
    for h in hules:
        if tsec(h[0]) >= tsec(ts) and tsec(h[0]) - tsec(ts) <= 300:
            nxt = h
            break
    if nxt is None:
        rows.append((ts, ev, '无和牌/超时', None))
        continue
    who, kind, tile = nxt[1], nxt[2], nxt[3]
    lj = nxt[4]
    dealt = '我点炮' if (lj and lj[1] == tile
                         and 0 <= tsec(nxt[0]) - tsec(lj[0]) <= 30) else None
    if dealt is None:
        dealt = '我和' if who == '我' else '别家'
    at = cn_to_mjai(ev[1]) if ev[1] else None
    lt = cn_to_mjai(ev[3]) if ev[3] else None
    hit = ''
    if at and norm(tile) == norm(at):
        hit = '和牌=ako牌'
    elif lt and norm(tile) == norm(lt):
        hit = '和牌=本地牌'
    rows.append((ts, ev, dealt, hit))

print('日志:', SRC, '| since:', SINCE or '全天', '| 否决事件:', len(rows))
by = {}
for ts, ev, dealt, hit in rows:
    d = by.setdefault(ev[0], {'n': 0, '我点炮': 0, '我和': 0,
                              '别家': 0, '无和牌/超时': 0,
                              '和牌=ako牌': 0, '和牌=本地牌': 0})
    d['n'] += 1
    d[dealt] = d.get(dealt, 0) + 1
    if hit:
        d[hit] += 1
for k, d in by.items():
    print('%-8s n=%-3d 我点炮=%-3d 我和=%-3d 别家=%-3d 无和/超时=%-3d '
          '和牌=ako牌=%d 和牌=本地牌=%d'
          % (k, d['n'], d['我点炮'], d['我和'], d['别家'],
             d['无和牌/超时'], d['和牌=ako牌'], d['和牌=本地牌']))
vt = {}
for ts, ev, dealt, hit in rows:
    if ev[0] == '死手副露':
        vt[ev[1]] = vt.get(ev[1], 0) + 1
if vt:
    print('死手副露的 ako 裁决分布:', vt,
          '（none=ako 本来也过，pon/chi=daiminkan 才是被本地硬拦的）')
print()
print('明细（前 30 条）:')
for ts, ev, dealt, hit in rows[:30]:
    print(ts, ev, '|', dealt, '|', hit or '-')
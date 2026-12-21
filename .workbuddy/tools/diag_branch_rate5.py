# -*- coding: utf-8 -*-
"""分支放铳率 v5 —— 以「落地确认：X 已生效」逐手归因

每一手 = 从「落地确认」往前回溯到上一个「落地确认」之间的日志。
这是最不容易错位的切分：LAND 是每手的**终点**，天然充当分隔符。
"""
import json, sys, glob, re, os
from collections import defaultdict
sys.stdout.reconfigure(encoding='utf-8')

RE_LAND = re.compile(r'落地确认：(\S+) 已生效')
RE_PLAN = re.compile(r'排程检查：推荐=(\S+?)\s')

CN2SUIT = {'万': 'm', '筒': 'p', '条': 's'}
HONOR = {'东': 'E', '南': 'S', '西': 'W', '北': 'N', '白': 'P', '发': 'F', '中': 'C'}


def cn2mj(s):
    s = str(s).strip()
    if s in HONOR:
        return HONOR[s]
    if len(s) == 2 and s[1] in CN2SUIT:
        return s[0] + CN2SUIT[s[1]]
    return s


def parse_debug(path):
    out = []
    if not os.path.exists(path):
        return out
    for line in open(path, encoding='utf-8', errors='ignore'):
        m = re.match(r'\[(\d\d):(\d\d):(\d\d)\.\d+\] (.*)', line)
        if m:
            h, mi, s, body = m.groups()
            out.append((int(h) * 3600 + int(mi) * 60 + int(s),
                        '%s:%s:%s' % (h, mi, s), body.rstrip()))
    return out


def collect_ron(day):
    """→ [(T, pai)]  去重"""
    sessions = {}
    for fp in sorted(glob.glob('logs/replay_%s_*_game_end.json' % day)):
        try:
            d = json.load(open(fp, encoding='utf-8'))
        except Exception:
            continue
        ss = d.get('session_start') or fp
        evs = d.get('events') or []
        if ss not in sessions or len(evs) > len(sessions[ss]):
            sessions[ss] = evs
    seen, out = set(), []
    for ss, evs in sessions.items():
        for e in evs:
            msg = str((e.get('details') or {}).get('message') or '')
            if not msg.startswith('🎉') or '荣和' not in msg:
                continue
            ts = e.get('timestamp') or ''
            if len(ts) < 19:
                continue
            T = int(ts[11:13]) * 3600 + int(ts[14:16]) * 60 + int(ts[17:19])
            mm = re.search(r'和牌\s+([1-9][mps]|[ESWNPFC])', msg)
            pai = mm.group(1) if mm else None
            k = (T, pai)
            if k in seen:
                continue
            seen.add(k)
            out.append((T, pai, msg))
    return out


def build_hands(dbg):
    """以 LAND 为终点切手：每手 = (上一个 LAND, 本 LAND] 区间"""
    hands = []
    buf = []
    for sec, ts, body in dbg:
        buf.append((sec, ts, body))
        if RE_LAND.search(body):
            m = RE_LAND.search(body)
            hands.append({
                't': sec, 'ts': ts, 'played': m.group(1),
                'def': [b for _, _, b in buf if '[DEFENSE]' in b],
                'wait': [b for _, _, b in buf if '[WAIT]' in b],
                'plan': [b for _, _, b in buf if '排程检查' in b],
                'nosched': [b for _, _, b in buf if '[NOSCHED]' in b],
            })
            buf = []
    return hands


TOT = defaultdict(lambda: [0, 0])   # 分支 → [手数, 放铳数]

for day in ['20261026', '20261027']:
    dbg = parse_debug('logs/auto_debug_%s.log' % day)
    hands = build_hands(dbg)
    rons = collect_ron(day)

    # 每只手是否放铳：荣和时刻 ±3s 且牌面对得上
    def hit(h):
        for T, pai, msg in rons:
            if abs(T - h['t']) <= 3 and pai and cn2mj(h['played']) == pai:
                return True
        return False

    buckets = defaultdict(lambda: [0, 0])
    for h in hands:
        dtx = '\n'.join(h['def'])
        plan_txt = ' '.join(h['plan'])
        op_empty = bool(re.search(r'op=\s+epoch', plan_txt))
        riichi = '立直=True' in plan_txt

        if op_empty and riichi:
            tag = 'B_立直态自动摸切'
        elif '维持向听优先' in dtx:
            tag = 'A_保向听全危险→维持向听'
        elif '全候选都危险' in dtx:
            tag = 'A2_全候选危险(择优)'
        elif '否决级危险档' in dtx or '极端危险档' in dtx:
            tag = 'D_极端/否决档已垫后'
        elif h['def']:
            tag = 'E_有守门记录'
        elif h['wait']:
            tag = 'C2_只有读牌%无守门'
        else:
            tag = 'C_完全无信号'

        buckets[tag][0] += 1
        TOT[tag][0] += 1
        if hit(h):
            buckets[tag][1] += 1
            TOT[tag][1] += 1

    print()
    print('=' * 78)
    print('%s  共 %d 手' % (day, len(hands)))
    print('=' * 78)
    print('%-30s %7s %6s %9s' % ('分支', '手数', '放铳', '放铳率'))
    print('-' * 78)
    allh = sum(v[0] for v in buckets.values())
    allr = sum(v[1] for v in buckets.values())
    for k in sorted(buckets, key=lambda x: -buckets[x][1]):
        n, r = buckets[k]
        print('%-30s %7d %6d %8.2f%%' % (k, n, r, 100.0 * r / max(1, n)))
    print('-' * 78)
    print('%-30s %7d %6d %8.2f%%' % ('整体', allh, allr,
                                      100.0 * allr / max(1, allh)))

print()
print('=' * 78)
print('两日合并')
print('=' * 78)
print('%-30s %7s %6s %9s' % ('分支', '手数', '放铳', '放铳率'))
print('-' * 78)
th = sum(v[0] for v in TOT.values())
tr = sum(v[1] for v in TOT.values())
for k in sorted(TOT, key=lambda x: -TOT[x][1]):
    n, r = TOT[k]
    print('%-30s %7d %6d %8.2f%%' % (k, n, r, 100.0 * r / max(1, n)))
print('-' * 78)
print('%-30s %7d %6d %8.2f%%' % ('合计', th, tr, 100.0 * tr / max(1, th)))

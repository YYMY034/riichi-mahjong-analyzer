# -*- coding: utf-8 -*-
"""A/B 第二层：弃和巡 vs 非弃和巡 的**下一手结果**

真实因果链要回答的问题：
  弃和（全弃模式）之后紧接着打出的那张牌，放铳率是多少？
  不弃和时打出的牌，放铳率是多少？

若「弃和后放铳率」并没有优势 ⇒ 这条闸门没起到防守作用，
却付出了"不进攻、不自摸"的代价 ⇒ 应该收紧或删除。

实现：
  · 以「落地确认：X」为每手锚点
  · 该手前面最近一次 `场况弃和` 距它 <= 该手耗时 ⇒ 标记为"弃和手"
  · 用 replay 的荣和事件（时刻 ±3s + 牌面）判定该手是否放铳
"""
import json, sys, glob, re
from collections import defaultdict
sys.stdout.reconfigure(encoding='utf-8')

RE_LAND = re.compile(r'落地确认：(\S+) 已生效')
RE_FOLD = re.compile(r'场况弃和：无立直但最高听牌率 (\d+)% 且向听(\d)')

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
    for line in open(path, encoding='utf-8', errors='ignore'):
        m = re.match(r'\[(\d\d):(\d\d):(\d\d)\.\d+\] (.*)', line)
        if m:
            h, mi, s, body = m.groups()
            out.append((int(h) * 3600 + int(mi) * 60 + int(s),
                        '%s:%s:%s' % (h, mi, s), body.rstrip()))
    return out


def collect_ron(day):
    ses = {}
    for fp in sorted(glob.glob('logs/replay_%s_*_game_end.json' % day)):
        try:
            d = json.load(open(fp, encoding='utf-8'))
        except Exception:
            continue
        ss = d.get('session_start') or fp
        evs = d.get('events') or []
        if ss not in ses or len(evs) > len(ses[ss]):
            ses[ss] = evs
    seen, out = set(), []
    for ss, evs in ses.items():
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
            out.append((T, pai))
    return out


for day in ['20261026', '20261027']:
    dbg = parse_debug('logs/auto_debug_%s.log' % day)
    rons = collect_ron(day)

    # 逐手构建
    fold_times = [sec for sec, ts, b in dbg if RE_FOLD.search(b)]
    hands = []
    buf_start = None
    for sec, ts, b in dbg:
        if RE_LAND.search(b):
            tile = RE_LAND.search(b).group(1)
            # 该手区间内（上次落地~本次落地）是否有弃和
            f_here = [f for f in fold_times if buf_start is not None
                      and buf_start <= f <= sec]
            hands.append({'sec': sec, 'tile': tile,
                          'fold': bool(f_here),
                          'tp': max([int(RE_FOLD.search(x).group(1))
                                     for x in [] ] or [0])})
            buf_start = sec

    def is_dealin(h):
        for T, pai in rons:
            if abs(T - h['sec']) <= 3 and pai and cn2mj(h['tile']) == pai:
                return True
        return False

    f_hands = [h for h in hands if h['fold']]
    nf_hands = [h for h in hands if not h['fold']]
    f_hit = sum(1 for h in f_hands if is_dealin(h))
    nf_hit = sum(1 for h in nf_hands if is_dealin(h))

    print()
    print('=' * 80)
    print('%s  A/B：弃和巡 vs 非弃和巡 的放铳率' % day)
    print('=' * 80)
    print('%-22s %8s %8s %10s' % ('分组', '手数', '放铳', '放铳率'))
    print('-' * 80)
    print('%-22s %8d %8d %9.2f%%'
          % ('【A】弃和巡（全弃）', len(f_hands), f_hit,
             100.0 * f_hit / max(1, len(f_hands))))
    print('%-22s %8d %8d %9.2f%%'
          % ('【B】非弃和巡', len(nf_hands), nf_hit,
             100.0 * nf_hit / max(1, len(nf_hands))))
    print('-' * 80)
    if f_hands and nf_hands:
        a = 100.0 * f_hit / max(1, len(f_hands))
        b = 100.0 * nf_hit / max(1, len(nf_hands))
        if b > 0:
            print('弃和巡放铳率 / 非弃和巡 = %.2f 倍' % (a / b))
        print()
        if a >= b:
            print('⚠️ 弃和巡的放铳率**没有更低**（%.2f%% vs %.2f%%）'
                  % (a, b))
            print('   ⇒ 这条闸门没起到防守作用，却付出了不进攻的代价')
        else:
            print('✅ 弃和巡的放铳率更低（%.2f%% vs %.2f%%）⇒ 闸门有效'
                  % (a, b))

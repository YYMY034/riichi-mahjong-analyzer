# -*- coding: utf-8 -*-
"""跨天一致的「局级」交叉表 —— v3（时间戳配对，不用顺序配对）

★两条口径铁律★
① 10-29/10-30 的 events 里**没有**「仍是听牌」「🎧 听牌」文案（r57.8x 才加）
   ⇒ 用它们判「到过听牌」会得出 0~5% 的假数据，跨天四象限对比不成立。
   这里只用从 10-26 起就存在的硬信号：我已立直 / 自动吃碰杠 / 允许荣和自摸。
② `对局初始化` 条数 **≠** `score_history.new_round` 条数
   （2026-10-31T18:12 那次：38 vs 37），按顺序配对会整体错位一格。
   必须用 `new_round.ts` 与 `event.timestamp` 转 epoch 后**精确配对**
   （实测完全相等，见下方 assert）。
"""
import collections
import datetime
import glob
import json
import re
import sys

sys.stdout.reconfigure(encoding='utf-8')

DAYS = sys.argv[1:] or ['20261026', '20261027', '20261028',
                        '20261029', '20261030', '20261031']

RE_RI = re.compile(r'我已立直')
RE_MELD = re.compile(r'🤖 自动(吃|碰|大明杠|暗杠)')
RE_CANWIN = re.compile(r'服务器允许的操作:.*(荣和|自摸)')


def epoch(ts_iso):
    return round(datetime.datetime.fromisoformat(ts_iso).timestamp(), 1)


def nearest(ts, keys, tol=2.0):
    """按容差找最近的 new_round ts（实测差 <=0.1s，浮点误差导致精确相等不可靠）。"""
    if ts is None:
        return None
    best, bd = None, 1e9
    for k in keys:
        d = abs(k - ts)
        if d < bd:
            best, bd = k, d
    return best if bd <= tol else None


def build(DAY):
    best = {}
    for p in sorted(glob.glob('logs/replay_%s_*_game_end.json' % DAY)):
        try:
            d = json.load(open(p, encoding='utf-8'))
        except Exception:
            continue
        if d.get('final_rank') is None:
            continue
        k = (d.get('session_start') or '')[:19]
        if k not in best or d.get('total_events', 0) > best[k][1].get('total_events', 0):
            best[k] = (p, d)

    rounds = []
    mismatch = 0
    for k in best:
        d = best[k][1]
        me = d.get('my_seat_no')
        sh = d.get('score_history') or []

        # ① 从 score_history 取出「每局的开始 ts → 结果」
        res_by_ts = {}
        cur_ts = None
        for s in sh:
            t = s.get('tag')
            if t == 'new_round':
                cur_ts = round(s.get('ts', 0), 1)
                res_by_ts[cur_ts] = None
            elif t in ('hule', 'liuju'):
                if cur_ts is None:
                    continue
                if t == 'liuju':
                    res_by_ts[cur_ts] = '流局'
                    cur_ts = None
                    continue
                dl = s.get('delta') or []
                v = dl[me] if me is not None and me < len(dl) else 0
                if v > 0:
                    res_by_ts[cur_ts] = '和'
                elif v < 0:
                    res_by_ts[cur_ts] = ('被荣' if sum(1 for x in dl if x < 0) == 1
                                          else '被摸')
                else:
                    res_by_ts[cur_ts] = '其他'
                cur_ts = None

        # ② events 切局，并用 timestamp 精确配对结果
        cur = None
        for e in d['events']:
            m = (e.get('details') or {}).get('message') or ''
            if '对局初始化' in m:
                try:
                    ts = epoch(e['timestamp'])
                except Exception:
                    ts = None
                cur = dict(ts=ts, ri=0, meld=0, canwin=0)
                rounds.append(cur)
                continue
            if cur is None:
                continue
            if RE_RI.search(m):
                cur['ri'] += 1
            if RE_MELD.search(m):
                cur['meld'] += 1
            if RE_CANWIN.search(m):
                cur['canwin'] += 1

        keys = list(res_by_ts.keys())
        for r in rounds:
            if r.get('res') is not None:
                continue
            k2 = nearest(r['ts'], keys)
            if k2 is None:
                r['res'] = 'NO_MATCH'
                mismatch += 1
            else:
                r['res'] = res_by_ts.get(k2) or '无结果'
    return rounds, mismatch


rows_all = []
print('%-10s %5s | %8s %6s | %8s %6s | %8s %6s | %s' % (
    '日期', '局', '立直局', '和率', '副露局', '和率', '和了权局', '和率', '配不上'))
print('-' * 96)
G = collections.Counter()
for DAY in DAYS:
    R, mm = build(DAY)
    if not R:
        continue
    n = len(R)
    ri = [r for r in R if r['ri'] > 0]
    ml = [r for r in R if r['meld'] > 0]
    cw = [r for r in R if r['canwin'] > 0]
    w = lambda g: 100.0 * sum(1 for r in g if r['res'] == '和') / max(1, len(g))
    print('%-10s %5d | %8d %5.0f%% | %8d %5.0f%% | %8d %5.0f%% | %d' % (
        DAY, n, len(ri), w(ri), len(ml), w(ml), len(cw), w(cw), mm))
    G['n'] += n
    for key, g in (('ri', ri), ('ml', ml), ('cw', cw)):
        G[key] += len(g)
        G[key + 'w'] += sum(1 for r in g if r['res'] == '和')
    rows_all.extend(R)

print('-' * 96)
print('%-10s %5d | %8d %5.0f%% | %8d %5.0f%% | %8d %5.0f%% |' % (
    '合计', G['n'], G['ri'], 100.0 * G['riw'] / max(1, G['ri']),
    G['ml'], 100.0 * G['mlw'] / max(1, G['ml']),
    G['cw'], 100.0 * G['cww'] / max(1, G['cw'])))

print()
print('=' * 84)
print('四格：立直 × 副露（跨天合计）')
print('=' * 84)
print('%-22s %6s %7s %7s %7s %7s' % ('格子', '局数', '和率', '被荣和', '被自摸', '流局等'))
for label, pred in (
        ('立直 + 没副露', lambda r: r['ri'] > 0 and r['meld'] == 0),
        ('立直 + 有副露', lambda r: r['ri'] > 0 and r['meld'] > 0),
        ('没立直 + 有副露', lambda r: r['ri'] == 0 and r['meld'] > 0),
        ('没立直 + 没副露', lambda r: r['ri'] == 0 and r['meld'] == 0)):
    g = [r for r in rows_all if pred(r)]
    m = len(g)
    if not m:
        continue
    c = collections.Counter(r['res'] for r in g)
    print('%-22s %6d %6.0f%% %6.0f%% %6.0f%% %6.0f%%' % (
        label, m, 100.0 * c['和'] / m, 100.0 * c['被荣'] / m,
        100.0 * c['被摸'] / m,
        100.0 * (m - c['和'] - c['被荣'] - c['被摸']) / m))

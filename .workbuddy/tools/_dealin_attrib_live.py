# -*- coding: utf-8 -*-
"""放铳归因：每次放铳前那一手，引擎"知道"多少？

回答 `audit_fold_safety.py` 提的 A/B 问题，但用**实盘日志**（不需要离线 probe）：
  A. **知道危险还打** —— Top1 危险度 >= 守门阈值，或有明显更安全的候选没选
     ⇒ 排序/权重问题
  B. **以为安全** —— Top1 危险度低却放铳
     ⇒ 危险度公式盲区
  C. **没进弃和** —— 向听>=2 但弃和机制没触发
     ⇒ 弃和闸门问题

口径（MEMORY 铁律）：
  · 放铳 = `🎉 玩家N荣和` 前最后一张 `🃏 玩家M出牌`，M == my_seat
  · 座位取 `摸牌诊断: ... my_seat=N`
  · 从 auto_debug 日志取**同一时刻前最近一次** `排程检查：推荐=X`
  · 危险度取同一决策的 `候选危险度全表` / `无立直高危牌垫后` 那几行

用法： python .workbuddy/tools/_dealin_attrib_live.py 20261101
"""
import glob
import json
import os
import re
import sys

sys.stdout.reconfigure(encoding='utf-8')

BASE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LOGDIR = os.path.join(BASE, 'logs')

RE_SEAT = re.compile(r'my_seat=(\d)')
RE_NEWROUND = re.compile(r'新局开始')
RE_DISC = re.compile(r'🃏\s*\[雀魂\]\s*玩家(\d)出牌')
RE_RON = re.compile(r'🎉\s*玩家(\d)荣和')
RE_TSUMO = re.compile(r'🎉\s*玩家(\d)自摸')
RE_MERON = re.compile(r'🎉\s*我荣和')
RE_METSUMO = re.compile(r'🎉\s*我自摸')

# auto_debug 侧
RE_REC = re.compile(r'\[(?P<t>[\d:\.]+)\]\s*\[PLAY\]\s*排程检查：推荐=(?P<rec>\S+)')
RE_TABLE = re.compile(r'\[(?P<t>[\d:\.]+)\]\s*\[DEFENSE\]\s*候选危险度全表'
                      r'\(阈值(?P<thr>\d+)[^)]*\)：(?P<body>.+)')
RE_FOLD = re.compile(r'\[(?P<t>[\d:\.]+)\]\s*\[DEFENSE\]\s*(?P<body>.+)')
RE_AN = re.compile(r'\[(?P<t>[\d:\.]+)\]\s*\[AUTO\]\s*🎧\s*听牌')


def load_events(day):
    evs = []
    for fp in sorted(glob.glob(os.path.join(LOGDIR, 'mahjong_session_%s_*_on_close.json' % day))):
        try:
            d = json.load(open(fp, encoding='utf-8'))
        except Exception:
            continue
        for e in d.get('events') or []:
            msg = ((e.get('details') or {}).get('message') or '')
            ts = e.get('timestamp') or ''
            if msg:
                evs.append((ts, msg))
    evs.sort(key=lambda x: x[0])
    return evs


def dealins(evs):
    """返回 [(hhmmss, tile, winner)]，只算我放铳。"""
    out = []
    seg_start = 0
    seat = None
    last_disc = None
    last_tile = None
    for idx, (ts, msg) in enumerate(evs):
        if RE_NEWROUND.search(msg):
            seg_start = idx
            seat = None
            last_disc = None
            last_tile = None
            continue
        m = RE_SEAT.search(msg)
        if m and seat is None:
            seat = int(m.group(1))
            continue
        m = RE_DISC.search(msg)
        if m:
            last_disc = int(m.group(1))
            mt = re.search(r'出牌[:：]\s*(\S+)', msg)
            last_tile = mt.group(1) if mt else '?'
            continue
        if RE_MERON.search(msg) or RE_METSUMO.search(msg):
            last_disc = None
            continue
        m = RE_RON.search(msg)
        if m and seat is not None and last_disc == seat:
            out.append((ts[11:19], last_tile, int(m.group(1))))
            last_disc = None
    return out


def parse_debug(path):
    """解析 auto_debug，返回按时间排序的决策记录。"""
    recs = []
    cur = None
    with open(path, 'r', encoding='utf-8', errors='replace') as f:
        for ln in f:
            m = RE_TABLE.search(ln)
            if m:
                cur = {'t': m.group('t'), 'thr': int(m.group('thr')),
                       'table': {}, 'fold': '', 'rec': None, 'listen': False}
                for part in m.group('body').split():
                    mm = re.match(r'^(\S+?):(\d+)', part)
                    if mm:
                        cur['table'][mm.group(1)] = int(mm.group(2))
                recs.append(cur)
                continue
            m = RE_FOLD.search(ln)
            if m and cur is not None:
                body = m.group('body')
                if ('弃和' in body or '全弃' in body or '保向听组' in body
                        or '垫后' in body):
                    cur['fold'] += body[:90] + ' ‖ '
                continue
            m = RE_AN.search(ln)
            if m and cur is not None:
                cur['listen'] = True
                continue
            m = RE_REC.search(ln)
            if m and cur is not None:
                cur['rec'] = m.group('rec')
                cur = None
    return recs


def nearest(recs, hhmmss):
    """找 hhmmss 之前最近的一条决策。"""
    best = None
    for r in recs:
        t = r['t'][:8]
        if t <= hhmmss:
            best = r
        else:
            break
    return best


def main():
    day = sys.argv[1] if len(sys.argv) > 1 else '20261101'
    dbg = os.path.join(LOGDIR, 'auto_debug_%s.log' % day)
    if not os.path.exists(dbg):
        print('没有日志：%s' % dbg)
        return
    evs = load_events(day)
    dis = dealins(evs)
    recs = parse_debug(dbg)
    print('=' * 96)
    print('放铳归因 %s —— 我放铳 %d 次 ／ 解析到 %d 个决策点' % (day, len(dis), len(recs)))
    print('=' * 96)
    if not dis:
        print('没有识别到放铳')
        return
    print('%-9s %-5s %-6s %-6s %-8s %s'
          % ('时间', '铳张', '危险', '阈值', '推荐', '判读'))
    cnt = {'A': 0, 'B': 0, 'C': 0, '?': 0}
    rows = []
    for t, tile, winner in dis:
        r = nearest(recs, t)
        if r is None:
            print('%-9s %-5s %-6s %-6s %-8s %s' % (t, tile, '?', '?', '?', '无决策记录'))
            cnt['?'] += 1
            continue
        d = r['table'].get(tile)
        thr = r['thr']
        rec = r['rec']
        if d is None:
            verdict = '铳张不在候选表里（可能是摸切/立直宣言牌）'
            cnt['?'] += 1
        elif d >= thr:
            verdict = 'A 知道危险还打（%d >= 阈值%d）' % (d, thr)
            cnt['A'] += 1
        else:
            # 表里有没有明显更安全的
            safer = [k for k, v in r['table'].items() if v + 2 <= d]
            verdict = ('B 以为安全（%d < 阈值%d，最安全 %s）'
                       % (d, thr, min(r['table'].values())))
            cnt['B'] += 1
        if '弃和' in r['fold'] or '全弃' in r['fold']:
            verdict += ' ｜已弃和'
        elif '保向听组全是危险牌' in r['fold']:
            verdict += ' ｜守门否决向听'
        print('%-9s %-5s %-6s %-6s %-8s %s'
              % (t, tile, str(d), str(thr), str(rec), verdict))
        rows.append((t, tile, d, thr, rec, r['table'], r['fold']))

    print('\n' + '-' * 96)
    n = len(dis)
    print('归因汇总（n=%d）：' % n)
    print('  A 知道危险还打   %2d  (%.0f%%)' % (cnt['A'], 100.0 * cnt['A'] / n))
    print('  B 以为安全       %2d  (%.0f%%)' % (cnt['B'], 100.0 * cnt['B'] / n))
    print('  ? 无法归因       %2d  (%.0f%%)' % (cnt['?'], 100.0 * cnt['?'] / n))
    print('\n  注：A 高 ⇒ 改排序/权重（"知道还打"）；')
    print('      B 高 ⇒ 改危险度公式（"以为安全"）。两者的修法完全不同。')


if __name__ == '__main__':
    main()

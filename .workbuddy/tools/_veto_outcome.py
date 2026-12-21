# -*- coding: utf-8 -*-
"""【r57.95 审计 2】「否决向听优先」拆掉听牌之后，那局到底怎么样了？

对每个 veto 事件（听牌档），定位它所在的**那一局**，然后看该局的结局：
  · 我胜（🎉 我荣和 / 我自摸）
  · 我放铳（🎉 玩家N荣和 前的最后一张 🃏 出牌是我）
  · 被自摸 / 别人互铳 / 流局

口径（MEMORY 铁律）：
  · 座位取 `摸牌诊断: ... my_seat=N`
  · 局边界取 `🧹 [雀魂] 新局开始`
  · 事件侧分类与账本有 ±4~6 例差 ⇒ 只用于看比例，不做精确断言
"""
import glob
import json
import os
import re
import sys

sys.stdout.reconfigure(encoding='utf-8')

BASE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LOGDIR = os.path.join(BASE, 'logs')

RE_VETO = re.compile(
    r'\[(?P<t>\d\d:\d\d:\d\d)[^\]]*\]\s*\[DEFENSE\]\s*'
    r'保向听组全是危险牌\((?P<keep>[^)]*)\)且明显超线'
    r'\(危险(?P<dk>\d+) >= 门槛(?P<thr>\d+)\)')
RE_REC = re.compile(r'\[(?P<t>\d\d:\d\d:\d\d)[^\]]*\]\s*\[PLAY\]\s*排程检查：推荐=(?P<rec>\S+)')
RE_SEAT = re.compile(r'my_seat=(\d)')
RE_NEWROUND = re.compile(r'新局开始')
RE_DISC = re.compile(r'🃏\s*\[雀魂\]\s*玩家(\d)出牌')
RE_RON = re.compile(r'🎉\s*玩家(\d)荣和')
RE_TSUMO = re.compile(r'🎉\s*玩家(\d)自摸')
RE_MERON = re.compile(r'🎉\s*我荣和')
RE_METSUMO = re.compile(r'🎉\s*我自摸')


def parse_vetos(path):
    with open(path, 'r', encoding='utf-8', errors='replace') as f:
        lines = f.readlines()
    out = []
    for i, ln in enumerate(lines):
        m = RE_VETO.search(ln)
        if not m:
            continue
        if int(m.group('thr')) < 9:
            continue                       # 只关心听牌档
        rec = None
        for j in range(i + 1, min(i + 12, len(lines))):
            mr = RE_REC.search(lines[j])
            if mr:
                rec = mr.group('rec')
                break
        keep = [x.strip() for x in m.group('keep').split('/') if x.strip()]
        out.append({
            'time': m.group('t'),
            'keep': keep,
            'thr': int(m.group('thr')),
            'rec': rec,
            'broken': (rec is not None and rec not in keep),
            'lineno': i + 1,
        })
    return out


def load_events(day):
    files = sorted(glob.glob(os.path.join(LOGDIR, 'mahjong_session_%s_*_on_close.json' % day)))
    evs = []
    for fp in files:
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


def round_of(evs, hhmmss, day):
    """返回 (round_events, my_seat) —— 该时刻所在的那一局。"""
    target = '%sT%s' % ('%s-%s-%s' % (day[:4], day[4:6], day[6:8]), hhmmss)
    # 找 target 之前最后一个「新局开始」
    start = None
    for idx, (ts, msg) in enumerate(evs):
        if ts <= target and RE_NEWROUND.search(msg):
            start = idx
    if start is None:
        return None, None
    seg = []
    for ts, msg in evs[start:]:
        if RE_NEWROUND.search(msg) and seg:
            break
        seg.append((ts, msg))
    seat = None
    for ts, msg in seg:
        m = RE_SEAT.search(msg)
        if m:
            seat = int(m.group(1))
            break
    return seg, seat


def outcome(seg, seat):
    if seat is None:
        return '座位未知', None
    last_disc = None
    for ts, msg in seg:
        m = RE_DISC.search(msg)
        if m:
            last_disc = int(m.group(1))
            continue
        if RE_MERON.search(msg) or RE_METSUMO.search(msg):
            return '我胜', None
        m = RE_RON.search(msg)
        if m:
            who = int(m.group(1))
            if last_disc == seat:
                return '我放铳→玩家%d' % who, None
            return '别人互铳(玩家%d荣和)' % who, None
        m = RE_TSUMO.search(msg)
        if m:
            who = int(m.group(1))
            if who == seat:
                return '我胜', None
            return '被自摸(玩家%d)' % who, None
    return '流局/未完', None


def main():
    days = sys.argv[1:] or ['20261029', '20261030', '20261031', '20261101']
    rows = []
    for day in days:
        logf = os.path.join(LOGDIR, 'auto_debug_%s.log' % day)
        if not os.path.exists(logf):
            continue
        vetos = parse_vetos(logf)
        if not vetos:
            continue
        evs = load_events(day)
        if not evs:
            print('[跳过] %s 没有 session on_close' % day)
            continue
        for v in vetos:
            seg, seat = round_of(evs, v['time'], day)
            res = outcome(seg, seat) if seg else ('局未定位', None)
            v['day'] = day
            v['outcome'] = res[0]
            rows.append(v)

    print('=' * 92)
    print('「否决向听优先」听牌档 —— 拆牌之后那局的结果')
    print('=' * 92)
    print('%-10s %-8s %-10s %-8s %-14s %s'
          % ('日期', '时间', '保向听组', '推荐', '结局', '听牌是否被拆'))
    for r in rows:
        print('%-10s %-8s %-10s %-8s %-14s %s'
              % (r['day'], r['time'], '/'.join(r['keep']), str(r['rec']),
                 r['outcome'], '**拆掉**' if r['broken'] else '保留'))

    print()
    print('-' * 92)
    brk = [r for r in rows if r['broken']]
    kpt = [r for r in rows if not r['broken']]
    print('拆掉听牌 %d 次 ｜ 保留听牌 %d 次' % (len(brk), len(kpt)))
    for label, grp in (('拆掉', brk), ('保留', kpt)):
        if not grp:
            continue
        from collections import Counter
        c = Counter(r['outcome'] for r in grp)
        deal = sum(v for k, v in c.items() if k.startswith('我放铳'))
        win = c.get('我胜', 0)
        n = len(grp)
        print('  [%s] n=%d  我胜 %d (%.0f%%)  我放铳 %d (%.0f%%)  被自摸 %d  别人互铳 %d  流局 %d'
              % (label, n, win, 100.0 * win / n, deal, 100.0 * deal / n,
                 sum(v for k, v in c.items() if k.startswith('被自摸')),
                 sum(v for k, v in c.items() if k.startswith('别人互铳')),
                 sum(v for k, v in c.items() if k.startswith('流局'))))


if __name__ == '__main__':
    main()

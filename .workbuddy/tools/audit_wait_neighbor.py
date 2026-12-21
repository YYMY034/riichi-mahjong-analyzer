# -*- coding: utf-8 -*-
"""要牌预测审计 · 扩展版（不改 tools/audit_opp_want_accuracy.py）。

在原 181 手 Top3 覆盖率账之上补四个维度：
  E1  [已立直] 行修复：原工具正则漏掉「对家[已立直]要(两面): …」格式
      ⇒ 立直者（最难也最重要）的预测从没进过样本。本版解析之并分组。
  E2  邻居洞检验：和牌张不在榜、但邻张（同花色±1）在榜的比例
      —— 检验"坎张/中张盲区"假说（3/5 条在榜、4 条=0 的 4s 被飞型）。
  E3  放铳危险度对账：我方注入出牌 == 对手和牌张（≤30s 内）⇒
      用当时 [DECIDE] FINAL 行的 危险 N 分桶 —— 决策层认为多危险的牌杀了我们。
  E4  WAITFULL 危险度全表 Top8 覆盖（r58.42 起才有日志）：
      和牌张是否在 _danger_against 排序的前 8 —— 区分"模型没看见"vs"截断"。

用法: python -X utf8 -I .workbuddy/tmp/_wait_audit2.py 20261101 ... 20261105
"""
import bisect
import collections
import glob
import io
import json
import os
import re
import sys

if getattr(sys.stdout, '_mj_wrap', False) is not True:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                                  write_through=True)
    sys.stdout._mj_wrap = True

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
LOGDIR = os.path.join(ROOT, 'logs')

_SUIT = {'m': '万', 'p': '筒', 's': '条'}
_HON = {'E': '东', 'S': '南', 'W': '西', 'N': '北',
        'P': '白', 'F': '发', 'C': '中'}
_NUM2 = {'万': ('m', 0), '筒': ('p', 0), '条': ('s', 0)}

RE_RON_PAI = re.compile(r'🎉\s*玩家(\d+)\S*\s*\([^)]*?和牌\s*(\S+?)\)')
RE_RON_PAI2 = re.compile(r'和牌\s*([0-9][mps]|[ESWN PFC])')
# E1: 兼容 [已立直]、听牌率NN%、(两面) 三种修饰
RE_WAIT_ITEM = re.compile(
    r'(上家|对家|下家)(\[已立直\])?(?:听牌率(\d+)%)?要(?:\([^)]*\))?[:：]\s*([^｜｜]+)')
RE_WAIT_TILE = re.compile(r'(\d[万筒条]|[东南西北白发中])\s*(\d+)%')
RE_FINAL = re.compile(r'\[DECIDE\] \[FINAL\] 最终出牌 (\S+)｜危险 (\d+)')
RE_DTABLE = re.compile(r'候选危险度全表\(阈值\d+, 共\d+张\)：(.+)')
RE_DT_ITEM = re.compile(r'(\d[万筒条]|[东南西北白发中]):(\d+)')
RE_INJECT = re.compile(r'\[PLAY\] 注入出牌 (\S+) →')
RE_WFULL = re.compile(
    r'\[WAITFULL\] (上家|对家|下家) 全表(\d+)张 前\d+: (.+)')
RE_WFULL_ITEM = re.compile(r'(\d[万筒条]|[东南西北白发中])(\d+)')


def pai_cn(p):
    if not p:
        return ''
    if p in _HON:
        return _HON[p]
    m = re.match(r'^(\d)([mps])$', p)
    if m:
        return m.group(1) + _SUIT[m.group(2)]
    return p


def is_honor_cn(t):
    return t in ('东', '南', '西', '北', '白', '发', '中')


def adjacent_cn(a, b):
    """同花色数值±1；字牌不算邻。"""
    if is_honor_cn(a) or is_honor_cn(b):
        return False
    if a[-1] != b[-1]:
        return False
    try:
        return abs(int(a[0]) - int(b[0])) == 1
    except ValueError:
        return False


def load_day(day):
    """返回 (wait_rows, wf_rows, inj_rows, seat_ts)。

    wait_rows: [(ts, {rel: (riichi, trate, [(tile,pct)])})]
    wf_rows:   [(ts, rel, width, [tile..8])]
    inj_rows:  [(ts, tile, danger)]   danger 来自同刻 FINAL 行
    seat_ts:   [(ts, my_seat)]
    """
    path = os.path.join(LOGDIR, 'auto_debug_%s.log' % day)
    if not os.path.exists(path):
        return [], [], [], []
    waits, wfs, inj, seat_ts = [], [], [], []
    tsec, prev = 0, None
    my_seat = None
    last_final = None            # (tile, danger, ts)
    dtable = {}                  # tile -> danger（候选危险度全表行）
    for ln in open(path, encoding='utf-8', errors='replace'):
        m = re.match(r'^\[(\d\d):(\d\d):(\d\d)\.\d+\]\s?(.*)$', ln)
        if not m:
            continue
        h, mi, s, body = int(m.group(1)), int(m.group(2)), int(m.group(3)), m.group(4)
        t = h * 3600 + mi * 60 + s
        if prev is not None and t < prev - 3600:
            tsec += 86400
        prev = t
        ts = tsec + t
        ms = re.search(r'手牌\d+张，座位(\d)', body)
        if ms:
            my_seat = int(ms.group(1))
            seat_ts.append((ts, my_seat))
        if '[WAIT]' in body and '要' in body:
            items = {}
            for it in RE_WAIT_ITEM.finditer(body):
                rel, rii, trate, tiles = it.groups()
                lst = [(a, int(b)) for a, b in RE_WAIT_TILE.findall(tiles)]
                if lst:
                    items[rel] = (rii is not None,
                                  int(trate) if trate else None, lst)
            if items:
                waits.append((ts, items))
        mf = RE_FINAL.search(body)
        if mf:
            last_final = (mf.group(1), int(mf.group(2)), ts)
        md = RE_DTABLE.search(body)
        if md:
            dtable = {a: int(b) for a, b in RE_DT_ITEM.findall(md.group(1))}
        mi2 = RE_INJECT.search(body)
        if mi2:
            tl = mi2.group(1)
            dg = None
            if last_final and last_final[0] == tl and ts - last_final[2] < 10:
                dg = last_final[1]
            elif tl in dtable:
                dg = dtable[tl]
            inj.append((ts, tl, dg))
        mw = RE_WFULL.search(body)
        if mw:
            names = [a for a, _b in RE_WFULL_ITEM.findall(mw.group(3))]
            wfs.append((ts, mw.group(1), int(mw.group(2)), names))
    return waits, wfs, inj, seat_ts


def load_ron_events(day):
    out, seen = [], set()
    for p in sorted(glob.glob(os.path.join(
            LOGDIR, 'replay_%s_*_game_end.json' % day))):
        try:
            d = json.load(open(p, encoding='utf-8'))
        except Exception:
            continue
        for e in d.get('events', []):
            msg = str((e.get('details') or {}).get('message', ''))
            if '🎉' not in msg or ('荣和' not in msg and '自摸' not in msg):
                continue
            mm = re.match(r'^(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)',
                          str(e.get('timestamp', '')))
            if not mm:
                continue
            sec = (int(mm.group(4)) * 3600 + int(mm.group(5)) * 60
                   + int(mm.group(6)))
            mr = re.search(r'玩家(\d+)', msg)
            seat = int(mr.group(1)) if mr else None
            mt = RE_RON_PAI.search(msg) or RE_RON_PAI2.search(msg)
            if mt and mt.lastindex >= 2:
                tile = pai_cn(mt.group(2))
            elif mt:
                tile = pai_cn(mt.group(1))
            else:
                tile = ''
            key = (sec, seat, tile)
            if key in seen:
                continue
            seen.add(key)
            out.append((sec, seat, tile))
    return out


def main():
    days = sys.argv[1:] or ['20261105']
    tot = collections.Counter()
    rank_cnt = collections.Counter()
    grp = collections.defaultdict(lambda: [0, 0])       # riichi? => [hit, n]
    neigh = collections.Counter()                        # E2
    danger_buk = collections.Counter()                   # E3
    danger_ex = []
    wf_hit = [0, 0]                                      # E4 [hit, n]
    wf_width = []
    for day in days:
        waits, wfs, inj, seat_ts = load_day(day)
        rons = load_ron_events(day)
        if not waits or not rons:
            print('[%s] WAIT %d / 和牌 %d / WAITFULL %d —— 跳过'
                  % (day, len(waits), len(rons), len(wfs)))
            continue
        wts = [w[0] for w in waits]
        fts = [f[0] for f in wfs]
        its = [i[0] for i in inj]
        sts = [s[0] for s in seat_ts]

        def at(arr, t):
            i = bisect.bisect_right(arr, t) - 1
            return i if i >= 0 else None

        for sec, seat, tile in rons:
            if not tile:
                tot['no_tile'] += 1
                continue
            si = at(sts, sec)
            if si is None:
                tot['no_seat'] += 1
                continue
            ms = seat_ts[si][1]
            who = ms if seat is None else seat
            if who == ms:
                tot['self'] += 1
                continue
            d4 = (who - ms) % 4
            rel = {1: '下家', 2: '对家', 3: '上家'}.get(d4)
            if not rel:
                tot['bad_rel'] += 1
                continue
            # E3: 放铳对账（先于 Top3 统计，二者独立）
            ii = at(its, sec)
            if ii is not None:
                its_ts, its_tl, its_dg = inj[ii]
                if its_tl == tile and 0 <= sec - its_ts <= 30:
                    tot['dealin'] += 1
                    b = ('危%d' % its_dg) if its_dg is not None else '无记录'
                    danger_buk[b] += 1
                    if len(danger_ex) < 15:
                        # 抓当时该对手的听牌率/立直标志
                        wi = at(wts, sec)
                        tr = None
                        rii = None
                        if wi is not None:
                            row = waits[wi][1].get(rel)
                            if row:
                                rii, tr = row[0], row[1]
                        danger_ex.append((day, sec, tile, its_dg, rel,
                                          tr, rii))
            wi = at(wts, sec)
            if wi is None:
                tot['no_table_before'] += 1
                continue
            _ts, items = waits[wi]
            if rel not in items:
                tot['no_row'] += 1
                continue
            rii, tr, lst = items[rel]
            names = [a for a, _p in lst]
            tot['n'] += 1
            grp[rii][1] += 1
            if tile in names:
                tot['hit'] += 1
                grp[rii][0] += 1
                rank_cnt[names.index(tile) + 1] += 1
            else:
                tot['miss'] += 1
                if any(adjacent_cn(a, tile) for a in names):
                    neigh['neigh_in_top3'] += 1
                else:
                    neigh['no_neigh'] += 1
            # E4: WAITFULL Top8 覆盖
            fi = at(fts, sec)
            if fi is not None:
                f_ts, f_rel, f_w, f_names = wfs[fi]
                if f_rel == rel and sec - f_ts <= 120:
                    tot['wf_n'] += 1
                    wf_hit[1] += 1
                    wf_width.append(f_w)
                    if tile in f_names:
                        wf_hit[0] += 1
                        tot['wf_hit'] += 1

    n = tot['n']
    print('\n════ 扩展审计（%s）════' % ','.join(days))
    print('样本 %d（Top3 可用）| 放铳对账 %d | WAITFULL 对账 %d'
          % (n, tot['dealin'], tot['wf_n']))
    if n:
        print('E1 分组：立直行 %d 手 命中 %d（%.1f%%）｜非立直 %d 手 命中 %d（%.1f%%）'
              % (grp[True][1], grp[True][0],
                 grp[True][0] / grp[True][1] * 100 if grp[True][1] else 0,
                 grp[False][1], grp[False][0],
                 grp[False][0] / grp[False][1] * 100 if grp[False][1] else 0))
        print('E2 邻居洞：未命中 %d 手中，邻张在榜 %d（%.0f%%）、无邻张 %d'
              % (tot['miss'], neigh['neigh_in_top3'],
                 neigh['neigh_in_top3'] / tot['miss'] * 100 if tot['miss'] else 0,
                 neigh['no_neigh']))
    if tot['dealin']:
        print('E3 放铳时该牌的预测危险度：%s'
              % ' | '.join('%s=%d' % (k, v)
                           for k, v in sorted(danger_buk.items())))
        for ex in danger_ex[:10]:
            print('   放铳 %s %ds 打 %s 危%s → %s（听牌率%s，立直=%s）'
                  % (ex[0], ex[1] % 86400, ex[2], ex[3], ex[4],
                     ('%s%%' % ex[5]) if ex[5] is not None else '?', ex[6]))
    if tot['wf_n']:
        import statistics
        print('E4 危险度全表Top8 覆盖：%d/%d = %.1f%%（全表中位宽度 %d 张）'
              % (wf_hit[0], wf_hit[1], wf_hit[0] / wf_hit[1] * 100,
                 statistics.median(wf_width) if wf_width else 0))

    # ══════════════════════════════════════════════════════════════
    # 【r58.61】相对基线（2026-11-06 八天窗口）打印差值
    #
    # 路线图要求"每一步都有尺子量着走" —— 但只看绝对值看不出改动的
    # 方向。这里把 r5861 报告里钉下的基线写死，每次跑都打 Δ。
    #
    # ★基线会随样本增长而漂移★ 只在前三个字段（比率）上比，不比样本数。
    # 想让新数据成为新基线：把下面的 BASELINE 改成今天的值即可。
    # ══════════════════════════════════════════════════════════════
    BASELINE = {
        'neigh_pct': 24.0,      # E2 邻居洞（越低越好）
        'riichi_pct': 16.7,     # E1 立直行命中率（越高越好）
        'nonriichi_pct': 18.7,  # E1 非立直命中率（越高越好）
        'top8_pct': 35.7,       # E4 危险度全表 Top8 覆盖（越高越好）
    }
    print('-' * 72)
    print('相对基线（2026-11-06 八天窗口，r5861）：')
    _rows = []
    if tot['miss']:
        _rows.append(('E2 邻居洞', neigh['neigh_in_top3'] / tot['miss'] * 100,
                      BASELINE['neigh_pct'], False))
    if grp[True][1]:
        _rows.append(('E1 立直命中', grp[True][0] / grp[True][1] * 100,
                      BASELINE['riichi_pct'], True))
    if grp[False][1]:
        _rows.append(('E1 非立直命中', grp[False][0] / grp[False][1] * 100,
                      BASELINE['nonriichi_pct'], True))
    if tot['wf_n']:
        _rows.append(('E4 Top8 覆盖', wf_hit[0] / wf_hit[1] * 100,
                      BASELINE['top8_pct'], True))
    for _name, _now, _base, _higher_better in _rows:
        _d = _now - _base
        if abs(_d) < 0.05:
            _tag = '='
        else:
            _good = (_d > 0) if _higher_better else (_d < 0)
            _tag = 'GOOD' if _good else 'WORSE'
        print('  %-14s %5.1f%%  vs %5.1f%%  delta %+5.1f  %s'
              % (_name, _now, _base, _d, _tag))
    print('  （样本 %d 手 / %d 天；样本变小时比率波动大，别过度解读）'
          % (tot['n'], len(days)))


if __name__ == '__main__':
    main()

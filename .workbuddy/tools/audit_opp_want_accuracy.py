# -*- coding: utf-8 -*-
"""对手要牌预测 —— 准确率实测（用 replay 的真实和牌张对账）。

## 用户问的问题

「根据牌理加入预测的对手要的牌，预测得准吗？拿着和对战日志看看」

## 数据来源（两个文件，按时间戳对齐）

  `logs/replay_YYYYMMDD_HHMMSS_game_end.json`
      和牌事件，**45.9% 带牌面**：
        🎉 玩家1荣和（役种信息缺失，和牌 6p）
        🎉 玩家2荣和（役种信息缺失，和牌 5p）
      ⇒ 这是唯一能拿到的"真实待牌"。
        （`[雀魂] 玩家N出牌` 格式在 auto_debug 里没有，只在这个 events 里）

  `logs/auto_debug_YYYYMMDD.log`
      `[WAIT]` = 预测表快照：
        [WAIT] 上家听牌率47%要: 5万6%·6万6%·6条6% ｜ 对家要: ...

## 口径（每一步都要能证伪）

  · "上家/对家/下家" 是**相对方位** ⇒ 用「手牌N张，座位M」换算绝对座位
    （出牌顺时针：下家=+1、对家=+2、上家=+3）。
    这一步最容易错、且错了不会报错，所以单独校验。
  · 和牌者座位 = `🎉 玩家N` 的 N（绝对座位号）；`我` = my_seat。
  · 只统计**对手**和牌（排除 `我荣和`）。
  · 预测表取和牌时刻**之前最近**的一条；同一张桌子跨局要清空。

## 指标

  A 覆盖率：和牌张出现在该对手预测表里的比例
    基线 = 表长/34（随机命中率）。lift = 覆盖率 / 基线。
  B 排名：命中时排第 1/2/3 位各多少
  C 校准：预测 6% 档 vs 4% 档的实际命中率（排序有没有信息）
  D 分组：对手已立直 vs 未立直 的覆盖率差异
     —— 牌理预测对"立直者"应该更准（他的舍牌/宣言更确定）

用法：
  python -X utf8 audit_opp_want_accuracy.py
  python -X utf8 audit_opp_want_accuracy.py 20261103 20261104
"""
import bisect
import collections
import glob
import io
import json
import os
import re
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
LOGDIR = os.path.join(ROOT, 'logs')

# mjai/pai 记法 → 中文牌名
_SUIT = {'m': '万', 'p': '筒', 's': '条'}
_HON = {'E': '东', 'S': '南', 'W': '西', 'N': '北',
        'P': '白', 'F': '发', 'C': '中'}
_RE_TILE = re.compile(r'^(\d)([mps])$')

RE_RON_PAI = re.compile(r'🎉\s*玩家(\d+)\S*\s*\([^)]*?和牌\s*(\S+?)\)')
# 兼容"（役种信息缺失，和牌 6p）"与全角括号
RE_RON_PAI2 = re.compile(r'和牌\s*([0-9][mps]|[ESWN PFC])')


def pai_cn(p):
    """mjai 记法 → 中文（1m→1万，E→东）。已是中文则原样返回。"""
    if not p:
        return ''
    if p in _HON:
        return _HON[p]
    m = _RE_TILE.match(p)
    if m:
        return m.group(1) + _SUIT[m.group(2)]
    return p


RE_WAIT_ITEM = re.compile(r'(上家|对家|下家)(?:听牌率(\d+)%)?要[:：]\s*([^｜｜]+)')
RE_WAIT_TILE = re.compile(r'(\d[万筒条]|[东南西北白发中])\s*(\d+)%')


def abs_seat(my_seat, rel):
    return (my_seat + {'下家': 1, '对家': 2, '上家': 3}[rel]) % 4


def find_my_seat(txt):
    m = re.search(r'我的座位[：:]\s*(\d)', txt)
    if m:
        return int(m.group(1))
    ms = re.findall(r'手牌\d+张，座位(\d)', txt)
    if ms:
        return int(ms[-1])
    return None


def load_wait_series(day):
    """读一天 auto_debug，返回 [(epoch_sec, {abs_seat: [(tile,prob)]})]。

    ★座位换算需要 my_seat，而 my_seat 可能中途变 ⇒ 这里先存
      (ts, rel_dict)，等和牌时再用当时的 my_seat 换算。
    """
    path = os.path.join(LOGDIR, 'auto_debug_%s.log' % day)
    if not os.path.exists(path):
        return []
    out = []
    tsec = 0            # 日志只有 HH:MM:SS，跨天累加
    prev = None
    my_seat = None
    my_seat_ts = []     # [(ts, seat)] 用于"和牌时刻该用哪个座位"
    cur = {}
    for ln in open(path, encoding='utf-8', errors='replace'):
        m = re.match(r'^\[(\d\d):(\d\d):(\d\d)\.\d+\]\s?(.*)$', ln)
        if not m:
            continue
        h, mi, s, body = int(m.group(1)), int(m.group(2)), int(m.group(3)), m.group(4)
        t = h * 3600 + mi * 60 + s
        if prev is not None and t < prev - 3600:
            tsec += 86400        # 跨零点
        prev = t
        ts = tsec + t
        mm = re.search(r'手牌\d+张，座位(\d)', body)
        if mm:
            my_seat = int(mm.group(1))
            my_seat_ts.append((ts, my_seat))
        if '[WAIT]' not in body:
            continue
        items = {}
        for it in RE_WAIT_ITEM.finditer(body):
            rel, trate, tiles = it.group(1), it.group(2), it.group(3)
            lst = [(t2, int(p2)) for t2, p2 in RE_WAIT_TILE.findall(tiles)]
            if lst:
                items[rel] = (int(trate) if trate else None, lst)
        if items:
            cur[ts] = items
            out.append((ts, items))
    return out, my_seat_ts


def load_ron_events(day):
    """读一天所有 replay，返回 [(epoch_sec, seat_or_None, tile_cn, is_riichi)]。

    seat=None 表示"我"。
    ★同一事件会因日志重复导出出现多遍 ⇒ 按 (文件, 秒, 座位, 牌) 去重★
    """
    out = []
    seen = set()
    for p in sorted(glob.glob(os.path.join(LOGDIR,
                                           'replay_%s_*_game_end.json' % day))):
        try:
            d = json.load(open(p, encoding='utf-8'))
        except Exception:
            continue
        fn = os.path.basename(p)
        for e in d.get('events', []):
            msg = str((e.get('details') or {}).get('message', ''))
            if '🎉' not in msg or '和' not in msg:
                continue
            if '荣和' not in msg and '自摸' not in msg:
                continue
            ts_s = str(e.get('timestamp', ''))
            mm = re.match(r'^(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)', ts_s)
            if not mm:
                continue
            sec = (int(mm.group(4)) * 3600 + int(mm.group(5)) * 60
                   + int(mm.group(6)))
            seat = None
            mr = re.search(r'玩家(\d+)', msg)
            if mr:
                seat = int(mr.group(1))
            elif '我荣和' in msg or '我自摸' in msg:
                seat = None            # 我
            else:
                continue
            mt = RE_RON_PAI.search(msg)
            tile = pai_cn(mt.group(2)) if mt else ''
            if not tile:
                mt2 = RE_RON_PAI2.search(msg)
                tile = pai_cn(mt2.group(1)) if mt2 else ''
            # ★去重 key 不能含文件名★：同一局会被导出成多个 replay
            # （实测 13:15:54 与 13:22:59 是同一局的两次快照，事件逐字相同）
            # ⇒ 只按 (秒, 座位, 牌, 是否立直) 去重。
            key = (sec, seat, tile, '立直' in msg)
            if key in seen:
                continue
            seen.add(key)
            out.append((sec, seat, tile, ('立直' in msg)))
    return out


def main():
    days = sys.argv[1:] or ['20261101', '20261102', '20261103', '20261104']
    tot = collections.Counter()
    rank_cnt = collections.Counter()
    prob_stat = collections.defaultdict(lambda: [0, 0])
    grp = collections.defaultdict(lambda: [0, 0])   # 立直?/非 ⇒ [hit, n]
    examples = []

    for day in days:
        waits, seat_ts = load_wait_series(day)
        rons = load_ron_events(day)
        if not waits or not rons:
            print('[%s] WAIT %d 条 / 和牌 %d 条 —— 跳过'
                  % (day, len(waits), len(rons)))
            continue
        wts = [w[0] for w in waits]
        sts = [s[0] for s in seat_ts]

        def seat_at(t):
            i = bisect.bisect_right(sts, t) - 1
            return seat_ts[i][1] if i >= 0 else None

        day_stat = collections.Counter()
        for sec, seat, tile, is_r in rons:
            if not tile:
                day_stat['no_tile'] += 1
                continue
            ms = seat_at(sec)
            if ms is None:
                day_stat['no_seat'] += 1
                continue
            who = ms if seat is None else seat
            if who == ms:
                day_stat['self'] += 1
                continue            # 排除我自己和牌
            i = bisect.bisect_right(wts, sec) - 1
            if i < 0:
                day_stat['no_table_before'] += 1
                continue
            _ts, items = waits[i]
            rel = {v: k for k, v in
                   {'上家': 3, '对家': 2, '下家': 1}.items()}
            d = (who - ms) % 4
            relname = {1: '下家', 2: '对家', 3: '上家'}.get(d)
            if not relname or relname not in items:
                day_stat['no_row'] += 1
                continue
            _tr, lst = items[relname]
            names = [t for t, _p in lst]
            day_stat['n'] += 1
            tot['n'] += 1
            grp[is_r][1] += 1
            if tile in names:
                day_stat['hit'] += 1
                tot['hit'] += 1
                grp[is_r][0] += 1
                r = names.index(tile) + 1
                rank_cnt[r] += 1
                if len(examples) < 12:
                    examples.append((day, _ts, relname, tile, r, lst))
            tot['len_sum'] += len(lst)
            tot['len_n'] += 1
            for t2, p2 in lst:
                prob_stat[p2][1] += 1
                if t2 == tile:
                    prob_stat[p2][0] += 1
        print('[%s] 可用 %d 手：%s'
              % (day, day_stat['n'],
                 ' '.join('%s=%d' % (k, v) for k, v in sorted(day_stat.items())
                          if k != 'n')))

    n = tot['n']
    print('\n══════ 结果 ══════')
    print('带牌面的对手和牌、且能找到预测表的样本：%d 手' % n)
    if not n:
        print('样本为 0 —— 上面的跳过原因就是答案')
        return 1
    hit = tot['hit']
    print('\n── A 覆盖率 ──')
    print('  和牌张出现在该对手预测表里：%d / %d = %.1f%%'
          % (hit, n, hit / n * 100))
    avg = tot['len_sum'] / tot['len_n']
    base = avg / 34 * 100
    print('  表平均长度 %.1f 张（34 种牌）⇒ 随机基线 %.1f%%' % (avg, base))
    print('  ★ lift = %.2fx ★' % ((hit / n * 100) / base if base else 0))

    print('\n── B 命中时排第几 ──')
    for r in sorted(rank_cnt):
        print('  第%d位：%d 次（%.1f%%）'
              % (r, rank_cnt[r], rank_cnt[r] / hit * 100 if hit else 0))

    print('\n── C 概率校准 ──')
    for p in sorted(prob_stat, reverse=True):
        h, m = prob_stat[p]
        if m >= 20:
            print('  预测 %2d%% 档：%d / %d = %.1f%%' % (p, h, m, h / m * 100))

    print('\n── D 对手已立直 vs 未立直 ──')
    for k in (True, False):
        h, m = grp[k]
        if m:
            print('  %s：%d / %d = %.1f%%'
                  % ('已立直' if k else '未立直', h, m, h / m * 100))

    print('\n── 样例（前 8 条）──')
    for day, ts, rel, tile, r, lst in examples[:8]:
        print('  %s %s %s 等 %s ⇒ 排第%d（表：%s）'
              % (day, ts, rel, tile, r,
                 '·'.join('%s%d%%' % (a, b) for a, b in lst)))
    return 0


if __name__ == '__main__':
    sys.exit(main())

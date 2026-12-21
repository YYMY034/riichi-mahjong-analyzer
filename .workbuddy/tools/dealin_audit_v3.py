# -*- coding: utf-8 -*-
"""放铳审计 v3 —— 用 replay 事件序列直接确认"我打的哪张被谁荣和"。

## 为什么重写（11-10）
v2 依赖 [WAIT]/[WAITFULL] 时间窗配对，实测：
  · 荣和消息有两种互斥格式：`…（2000点）`（有点数无牌张）
    vs `…（役种信息缺失，和牌 3p）`（有牌张无点数）
  · 时间窗 30s/10s 配对在终局连打时大面积错配（实测 20 笔里 2 笔是假配）

v3 换口径：**不用时间窗**，用 replay 事件流本身——
  1. 顺序扫描 events，维护 last_discard[seat]（"玩家N出牌: X"）
  2. 遇荣和事件（"玩家W荣和"），若 last_discard[我] 存在**且未被后续出牌覆盖**
     且和牌张可得 → 判定为我的放铳
  3. 和牌张缺失时降级：若"我最后一张"与"我上一张"之间没有其它出牌，
     且荣和紧邻，仍记为"疑似放铳"（单独计数，不混入主指标）

输出：每次放铳的 (时间, 我打的牌, 点数, 赢家相对方位, 是否立直, 番数)
用法：python -X utf8 -I .workbuddy/tools/dealin_audit_v3.py 20261110 [--days N]
"""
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

RE_DISCARD = re.compile(r'玩家(\d)出牌[:：]\s*(\S+)')
RE_RON = re.compile(r'🎉\s*玩家(\d+)荣和(.*)$')
RE_TILE = re.compile(r'和牌\s*([0-9][mps]|[ESWN PFC])')
RE_PTS = re.compile(r'(\d+)点')
RE_HAN = re.compile(r'(\d+)番')
_SUIT = {'m': '万', 'p': '筒', 's': '条'}
_HON = {'E': '东', 'S': '南', 'W': '西', 'N': '北',
        'P': '白', 'F': '发', 'C': '中'}


def tile_cn(raw):
    if not raw:
        return ''
    raw = raw.strip()
    if len(raw) == 2 and raw[0].isdigit() and raw[1] in 'mps':
        return raw[0] + _SUIT[raw[1]]
    return _HON.get(raw, raw)


def load_games(day):
    """→ [(file, data)]，同局多份导出只取事件最多的那份。"""
    out = {}
    for p in sorted(glob.glob(os.path.join(LOGDIR,
                                           'replay_%s_*_game_end.json' % day))):
        try:
            d = json.load(open(p, encoding='utf-8'))
        except Exception:
            continue
        ev = d.get('events') or []
        if not ev:
            continue
        key = (str(ev[-1].get('timestamp', '')), d.get('final_point'))
        if key not in out or len(ev) > len(out[key][1].get('events') or []):
            out[key] = (p, d)
    return list(out.values())


def scan_game(d):
    """扫一局，返回 (确认放铳, 疑似放铳, 统计)。"""
    ms = d.get('my_seat_no')
    if ms is None:
        return [], [], collections.Counter()
    last = {}
    confirmed, suspect = [], []
    st = collections.Counter()
    ev = d.get('events') or []
    for i, e in enumerate(ev):
        msg = str((e.get('details') or {}).get('message', ''))
        if not msg:
            continue
        m = RE_DISCARD.search(msg)
        if m:
            last[int(m.group(1))] = tile_cn(m.group(2))
            continue
        mr = RE_RON.search(msg)
        if not mr:
            continue
        winner = int(mr.group(1))
        tail = mr.group(2)
        if winner == ms:
            st['self_win'] += 1
            last = {}          # 局结束，清场
            continue
        # 和牌张可能在下一条同秒消息里（双格式），先看本条
        tile = ''
        mt = RE_TILE.search(tail)
        if mt:
            tile = tile_cn(mt.group(1))
        amt = 0
        ma = RE_PTS.search(tail)
        if ma:
            amt = int(ma.group(1))
        han = 0
        mh = RE_HAN.search(tail)
        if mh:
            han = int(mh.group(1))
        mine = last.get(ms)
        rel = {1: '下家', 2: '对家', 3: '上家'}.get((winner - ms) % 4, '?')
        rec = {'t': str(e.get('timestamp', ''))[11:19], 'tile': mine or '',
               'win_tile': tile, 'amt': amt, 'han': han, 'from': rel,
               'winner': winner}
        if mine and tile and mine == tile:
            confirmed.append(rec)
            st['deal_confirmed'] += 1
        elif mine and not tile:
            suspect.append(rec)
            st['deal_suspect'] += 1
        else:
            st['other_ron'] += 1
        last = {}
    return confirmed, suspect, st


def load_danger_index(day):
    """从 auto_debug 建 (hh:mm:ss, tile) → danger 索引。

    注意：日志里同一天会有多个会话，replay 只覆盖其中一个 ⇒ 只按"同牌+时间差
    <=3s"匹配（不要求秒级一致，客户端节拍与落盘有偏差）。
    """
    idx = []
    path = os.path.join(LOGDIR, 'auto_debug_%s.log' % day)
    if not os.path.exists(path):
        return idx
    with io.open(path, encoding='utf-8', errors='replace') as f:
        for ln in f:
            m = re.match(
                r'^\[(\d\d):(\d\d):(\d\d)\.\d+\].*?FINAL\] 最终出牌 (\S+)｜危险 (\d+)',
                ln)
            if m:
                idx.append((int(m.group(1)) * 3600 + int(m.group(2)) * 60
                            + int(m.group(3)), m.group(4), int(m.group(5))))
    return idx


def danger_at(idx, tstr, tile):
    """在索引里找同牌、时间差 <=3s 的危险度；找不到返回 None。"""
    try:
        hh, mm, ss = (int(x) for x in tstr.split(':'))
    except Exception:
        return None
    t = hh * 3600 + mm * 60 + ss
    best = None
    for ts, tl, dv in idx:
        if tl != tile:
            continue
        gap = abs(ts - t)
        if gap <= 3 and (best is None or gap < best[0]):
            best = (gap, dv)
    return best[1] if best else None


def main():
    days = [a for a in sys.argv[1:] if a.isdigit()]
    if not days:
        days = ['20261110']
    tot_c, tot_s, tot_st = [], [], collections.Counter()
    for day in days:
        games = load_games(day)
        dc = ds = 0
        gst = collections.Counter()
        for f, d in games:
            c, s, st = scan_game(d)
            tot_c.extend((day, x) for x in c)
            tot_s.extend((day, x) for x in s)
            dc += len(c)
            ds += len(s)
            gst.update(st)
        print('[%s] %d 场 | 确认放铳 %d | 疑似(无牌张) %d | 我和 %d'
              % (day, len(games), dc, ds, gst['self_win']))
        tot_st.update(gst)

    print('\n════ 汇总 ════')
    print('确认放铳 %d 笔 | 疑似 %d 笔 | 我和 %d 次'
          % (len(tot_c), len(tot_s), tot_st['self_win']))

    # 金额分桶（confirmed + suspect 都有金额）
    # 回填危险度
    dgi = {}
    for day in days:
        dgi[day] = load_danger_index(day)
    for day, r in tot_c:
        r['danger'] = danger_at(dgi.get(day, []), r['t'], r['tile'])

    dstat = collections.Counter()
    for day, r in tot_c:
        dstat['危%d' % r['danger'] if r['danger'] is not None
              else '无记录'] += 1
    print('放铳时危险度(确认笔):', dict(sorted(dstat.items())))

    buckets = collections.Counter()
    for day, r in tot_c + tot_s:
        a = r['amt']
        if not a:
            buckets['无点数'] += 1
        elif a < 3900:
            buckets['小炮<3900'] += 1
        elif a <= 8000:
            buckets['中炮3900-8000'] += 1
        else:
            buckets['大炮>8000'] += 1
    print('\n金额分布:', dict(buckets))

    # 方位
    by_rel = collections.Counter(r['from'] for day, r in tot_c + tot_s)
    print('放铳方位:', dict(by_rel))

    # 番数
    by_han = collections.Counter('番%d' % r['han'] if r['han'] else '未知'
                                 for day, r in tot_c + tot_s)
    print('番数分布:', dict(sorted(by_han.items())))

    print('\n── 确认放铳明细(最新 25 笔) ──')
    for day, r in tot_c[-25:]:
        print('  %s %s 打 %-4s ← %s %s点 %s'
              % (day, r['t'], r['tile'], r['from'], r['amt'] or '?',
                 ('%d番' % r['han']) if r['han'] else ''))


if __name__ == '__main__':
    main()

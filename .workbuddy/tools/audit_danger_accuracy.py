# -*- coding: utf-8 -*-
"""r56.70 危险预测(读牌/预警)准确率离线审计 v3。

指标(全部只用现有日志,可证伪):
  A 🚨 预警行的命中率(该张此后是否真被荣和)
  B 我放铳的构成:是否被提前预警 / 是否程序自动打出
  C 对手立直局:和牌张是否落在预测面(🚨 行)上
  ★ D 基线对比(最有说服力):**被预警过的那张牌**打出后放铳率 vs
    **没被预警的牌**打出后放铳率 —— 预警有没有真信号,lift = 两者之比。
  E [WAIT] 埋点(r56.70 新增)解析:预测表 vs 实际和牌张(有数据即算命中率)

踩坑备忘(写解析器必看):
  · 源码**混用全角/半角标点**:`危险：`=U+FF1A、`推荐: `=U+003A、
    行内分隔符`｜`=U+FF5C。只写 ASCII 的正则永远匹配不上。
  · 工作日志 txt = Tk 文本框最后 50 条 + r56.26 全量导出段 ⇒ 同一
    事件出现两遍,必须先按 (时间戳, 行体) 去重。
  · replay/会话 JSON 只有 system_log 文本,无和牌帧载荷 ⇒ 对手真实
    待牌无法回捞(这是 r56.70 补 [WAIT] 埋点的原因)。
"""
import glob
import os
import re
import collections
import json

LOG_DIR = r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\logs'

TS = re.compile(r'^\[(\d\d:\d\d:\d\d)\]\s?(.*)$')
RE_DISCARD = re.compile(r'🃏\s*\[雀魂\]\s*玩家(\d+)出牌[:：]\s*(\S+)')
RE_RON = re.compile(r'🎉\s*(玩家(\d+)|我)荣和')
RE_RON_TILE = re.compile(r'和牌\s*(\d+[mpsz])')
RE_TSUMO = re.compile(r'🎉\s*(玩家(\d+)|我)自摸')
RE_RIICHI = re.compile(r'🎯\s*\[雀魂\]\s*([东南西北]家)宣告立直')
RE_DANGER = re.compile(
    r'推荐[:：]\s*(\S+?)[|｜]🚨\s*危险[:：](上家|下家|对家)正等这张'
    r'[(（]危险度(\d+)/10')
RE_AUTO_OUT = re.compile(r'🤖\s*自动出牌[:：](\S+?)(?:[(（]摸切[)）])?\s*已注入')
RE_NEWROUND = re.compile(r'ActionNewRound -> new_round')
RE_HAND = re.compile(r'🀄\s*手牌更新[:：]\s*(\d+)张\s*([0-9mpsz\s]{2,})')
RE_WAITLOG = re.compile(r'\[WAIT\]\s*(.*)$')
RE_RECO = re.compile(r'智能分析完成\s*-\s*推荐[:：]\s*(\S+?)(?:[|｜]|$)')
RE_RECO_DANGER = re.compile(r'🚨\s*危险[:：]\S+?正等这张[(（]危险度(\d+)/10')
SEAT_ORDER = ['东家', '南家', '西家', '北家']
REL_KEY = {'上家': 'prev', '下家': 'next', '对家': 'opposite'}
HON = {'东': '1z', '東': '1z', '南': '2z', '西': '3z', '北': '4z',
       '白': '5z', '发': '6z', '中': '7z'}
SUIT = {'万': 'm', '筒': 'p', '条': 's'}
WAIT_SEG = re.compile(r'(上家|下家|对家|我)\[?已立直\]?要:\s*([^|｜]+)')
WAIT_TILE = re.compile(r'(\d[mpsz]|[东南西北白发中])')


def _secs(ts):
    h, m, s = (int(x) for x in ts.split(':'))
    return h * 3600 + m * 60 + s


def tile_norm(s):
    if not s:
        return None
    s = s.strip()
    m = re.match(r'^(\d)([mpsz])$', s)
    if m:
        v = int(m.group(1))
        return f'{5 if v == 0 else v}{m.group(2)}'
    m = re.match(r'^(\d)([万筒条])$', s)
    if m:
        return f'{m.group(1)}{SUIT[m.group(2)]}'
    return HON.get(s, s)


class Round:
    def __init__(self, idx, t0, src):
        self.idx, self.t0, self.src = idx, t0, src
        self.discards, self.rons, self.riichis = [], [], []
        self.dangers, self.hands, self.tsumo, self.autos, self.waits = [], [], [], [], []
        self.recs = []          # (ts, tile_raw, 该行危险度 or 0)
        self.order, self.my, self.seat2p, self.rel2p = [], None, {}, {}

    def finish(self):
        for _, p, _t in self.discards:
            if p not in self.order:
                self.order.append(p)
        n = len(self.order)
        for i in range(n):
            self.seat2p[SEAT_ORDER[i]] = self.order[i]
        if self.my is not None and self.my in self.order and n >= 3:
            i = self.order.index(self.my)
            self.rel2p = {'prev': self.order[(i - 1) % n],
                          'next': self.order[(i + 1) % n],
                          'opposite': self.order[(i + 2) % n]}

        def _prev_discard(ts):
            prev = None
            for t2, p2, t3 in self.discards:
                if t2 <= ts:
                    prev = (t2, p2, t3)
                else:
                    break
            return prev

        for x in self.rons + self.tsumo:
            if x['tile_raw']:
                x['tile'] = tile_norm(x['tile_raw'])
                if x['discarder'] is None:
                    pv = _prev_discard(x['ts'])
                    if pv and tile_norm(pv[2]) == x['tile']:
                        x['discarder'] = pv[1]
            else:
                pv = _prev_discard(x['ts'])
                if pv:
                    x['tile_raw'], x['tile'] = pv[2], tile_norm(pv[2])
                    x['tile_src'] = 'prev_discard'
                    if x['discarder'] is None:
                        x['discarder'] = pv[1]
                else:
                    x['tile'] = None
        for d in self.dangers:
            d['tile'] = tile_norm(d['tile_raw'])
            d['target'] = self.rel2p.get(REL_KEY[d['rel']])
        self.riichis = [(t, seat, self.seat2p.get(seat))
                        for t, seat, _ in self.riichis]
        self.waits = [(t, tiles, rel, self.rel2p.get(REL_KEY.get(rel)))
                      for t, tiles, rel, _ in self.waits]
        self.rons = _dedup(self.rons, lambda x: (x['ts'], x['winner'], x['tile_raw']))
        self.tsumo = _dedup(self.tsumo, lambda x: (x['ts'], x['winner'], x['tile_raw']))
        self.dangers = _dedup(self.dangers,
                              lambda d: (d['ts'], d['tile_raw'], d['rel'], d['score']))
        self.riichis = _dedup(self.riichis, lambda x: (x[0], x[1]))
        self.waits = _dedup(self.waits, lambda x: (x[0], x[1], x[2]))
        self.discards = _dedup(self.discards, lambda x: x)
        self.autos = _dedup(self.autos, lambda x: x)
        self.hands = _dedup(self.hands, lambda x: (x[0], x[2]))
        self.recs = _dedup(self.recs, lambda x: x)

    def fatal_discards(self):
        out = set()
        for x in self.rons:
            if x['discarder'] is None or not x.get('tile'):
                continue
            for ts, p, t in self.discards:
                if p == x['discarder'] and tile_norm(t) == x['tile'] and ts <= x['ts']:
                    out.add((ts, p, tile_norm(t)))
                    break
        return out


def _dedup(seq, keyf):
    seen, out = set(), []
    for x in seq:
        k = keyf(x)
        if k in seen:
            continue
        seen.add(k)
        out.append(x)
    return out


def read_lines(path):
    raw = open(path, encoding='utf-8', errors='replace').read().splitlines()
    seen, out = set(), []
    for ln in raw:
        m = TS.match(ln)
        if not m:
            continue
        k = (m.group(1), m.group(2))
        if k in seen:
            continue
        seen.add(k)
        out.append((m.group(1), m.group(2)))
    return out


def parse_wait_text(text):
    out = []
    for m in WAIT_SEG.finditer(text):
        rel = m.group(1)
        tiles = [tile_norm(t.group(1)) for t in WAIT_TILE.finditer(m.group(2))]
        out.append((rel, [t for t in tiles if t]))
    return out


def parse_file(path):
    src = os.path.basename(path)
    rounds, cur, ridx, pend = [], None, 0, None
    for ts, body in read_lines(path):
        if RE_NEWROUND.search(body) or '匹配成功' in body:
            if cur is not None:
                cur.finish()
                rounds.append(cur)
            ridx += 1
            cur = Round(ridx, ts, src)
            pend = None
            continue
        if cur is None:
            ridx += 1
            cur = Round(ridx, ts, src)
        m = RE_WAITLOG.search(body)
        if m:
            segs = parse_wait_text(m.group(1))
            if segs:
                for rel, tiles in segs:
                    cur.waits.append((ts, tuple(tiles), rel, None))
            else:
                cur.waits.append((ts, (), '空', None))
            continue
        m = RE_RECO.search(body)
        if m:
            md = RE_RECO_DANGER.search(body)
            cur.recs.append((ts, m.group(1), int(md.group(1)) if md else 0))
            mf = RE_DANGER.search(body)          # 同一行的 🚨 也照旧收录
            if mf:
                cur.dangers.append({'ts': ts, 'tile_raw': mf.group(1),
                                    'rel': mf.group(2),
                                    'score': int(mf.group(3)), 'target': None})
            continue
        m = RE_AUTO_OUT.search(body)
        if m:
            pend = m.group(1)
            cur.autos.append((ts, tile_norm(m.group(1))))
            continue
        m = RE_DISCARD.search(body)
        if m:
            p, t = int(m.group(1)), m.group(2)
            cur.discards.append((ts, p, t))
            if pend and tile_norm(pend) == tile_norm(t):
                cur.my = p
            pend = None
            continue
        m = RE_RON.search(body)
        if m:
            mt = RE_RON_TILE.search(body)
            cur.rons.append({'ts': ts,
                             'winner': None if m.group(1) == '我' else int(m.group(2)),
                             'tile_raw': mt.group(1) if mt else None,
                             'tile_src': 'line' if mt else 'infer',
                             'discarder': None})
            continue
        m = RE_TSUMO.search(body)
        if m:
            cur.tsumo.append({'ts': ts,
                              'winner': None if m.group(1) == '我' else int(m.group(2)),
                              'tile_raw': None, 'tile_src': 'tsumo',
                              'discarder': None})
            continue
        m = RE_RIICHI.search(body)
        if m:
            cur.riichis.append((ts, m.group(1), None))
            continue
        m = RE_DANGER.search(body)
        if m:
            cur.dangers.append({'ts': ts, 'tile_raw': m.group(1),
                                'rel': m.group(2), 'score': int(m.group(3)),
                                'target': None})
            continue
        m = RE_HAND.search(body)
        if m:
            cur.hands.append((ts, int(m.group(1)), m.group(2).replace(' ', '')))
    if cur is not None:
        cur.finish()
        rounds.append(cur)
    return rounds


def _is_top1(r, ts, tn, window=20):
    """该次舍牌前 window 秒内,程序最后一条推荐是不是这张牌。"""
    for rt, rtile, _d in reversed(r.recs):
        if rt <= ts and _secs(ts) - _secs(rt) <= window:
            return tile_norm(rtile) == tn
    return False


def hand_has(hand_raw, tile):
    if not hand_raw or not tile:
        return False
    for grp in re.finditer(r'([0-9]+)([mpsz])', hand_raw):
        vals, suit = grp.group(1), grp.group(2)
        if tile.endswith(suit):
            tv = tile[:-1]
            if suit == 'z':
                if tv in list(vals):
                    return True
            else:
                for ch in vals:
                    if str(5 if ch == '0' else ch) == tv:
                        return True
    return False


def main():
    files = sorted(glob.glob(os.path.join(LOG_DIR, '工作日志_2026*.txt')))
    rounds = []
    for f in files:
        rounds.extend(parse_file(f))

    QC = collections.Counter()
    for r in rounds:
        QC['局数'] += 1
        QC['舍牌'] += len(r.discards)
        QC['荣和'] += len(r.rons)
        QC['自摸'] += len(r.tsumo)
        QC['立直宣告'] += len(r.riichis)
        QC['🚨预警'] += len(r.dangers)
        QC['[WAIT]埋点'] += len(r.waits)
        QC['我坐标已识别'] += 1 if r.my is not None else 0
        QC['四家定位完成'] += 1 if len(r.seat2p) == 4 else 0
        QC['自动出牌注入'] += len(r.autos)
    print('== 数据质量自检 ==')
    for k, v in QC.items():
        print(f'  {k}: {v}')

    print('\n== 指标D(最有说服力):预警过的牌 vs 无预警的牌,我打出后放铳率 ==')
    D = collections.Counter()
    for r in rounds:
        if r.my is None:
            continue
        fatal = r.fatal_discards()
        for ts, p, t in r.discards:
            if p != r.my:
                continue
            tn = tile_norm(t)
            warned = [d for d in r.dangers if d['tile'] == tn and d['ts'] <= ts]
            died = (ts, p, tn) in fatal
            if warned:
                D['预警过的舍牌'] += 1
                D['预警过-放铳'] += 1 if died else 0
            else:
                D['无预警的舍牌'] += 1
                D['无预警-放铳'] += 1 if died else 0
    for k, v in D.items():
        print(f'  {k}: {v}')
    w, wn = D['预警过的舍牌'], D['预警过-放铳']
    u, un = D['无预警的舍牌'], D['无预警-放铳']
    if w:
        print(f'  => 预警过的牌放铳率 {wn}/{w} = {wn/w*100:.1f}%')
    if u:
        print(f'  => 无预警的牌放铳率 {un}/{u} = {un/u*100:.1f}%')
    if w and u and un and wn:
        print(f'  => lift = {(wn/w)/(un/u):.1f} 倍')

    print('\n== 指标B:我的放铳构成(是否程序自动打出 / 是否被预警)==')
    B = collections.Counter()
    detail = []
    for r in rounds:
        if r.my is None:
            continue
        fatal = r.fatal_discards()
        for ts, p, t in r.discards:
            if p != r.my or (ts, p, tile_norm(t)) not in fatal:
                continue
            tn = tile_norm(t)
            B['我放铳'] += 1
            w = [d for d in r.dangers if d['tile'] == tn and d['ts'] <= ts]
            auto = any(a[1] == tn and 0 <= _secs(ts) - _secs(a[0]) <= 5
                       for a in r.autos)
            sc = max([z['score'] for z in w], default=0)
            B['自动打出' if auto else '手动/未捕获注入'] += 1
            if auto and w:
                B['自动打出且预警过'] += 1
            elif auto:
                B['自动打出且无预警'] += 1
            elif w:
                B['手动且预警过'] += 1
            else:
                B['手动且无预警'] += 1
            detail.append((r, ts, tn, auto, sc))
            B['  · 该次点炮是程序此刻Top1推荐' if _is_top1(r, ts, tn) else
              '  · 该次点炮不是当刻Top1(手动/顺延)'] += 1
            B['  · 推荐行自带危险度标注' if sc else '  · 推荐行没标危险度(档<5)'] += 1
            if any(p2 is not None and p2 != r.my and t2 <= ts
                   for t2, _s, p2 in r.riichis):
                B['  · 点炮时对手已立直(有确定信号)'] += 1
            else:
                B['  · 点炮时无人立直(无确定信号)'] += 1
    for k, v in B.most_common():
        print(f'  {k}: {v}')
    print('  明细(局/时间/牌/自动?/预警档/当刻推荐):')
    for r, ts, tn, auto, sc in detail:
        _last = None
        for rt, rtile, rd in r.recs:
            if rt <= ts and _secs(ts) - _secs(rt) <= 20:
                _last = (rt, tile_norm(rtile), rd)
        print(f'    {r.src} 局{r.idx} {ts} {tn} 自动={auto} 预警档={sc or "-"}'
              f' 当刻推荐={_last}')

    print('\n== 指标C:对手立直局的荣和 ── 和牌张是否落在预测面 ==')
    C = collections.Counter()
    for r in rounds:
        for ts, seat, p in r.riichis:
            if p is None:
                C['坐标未知'] += 1
                continue
            if p == r.my:
                C['自己立直'] += 1
                continue
            C['对手立直局面'] += 1
            ends = [x for x in r.rons + r.tsumo
                    if x['winner'] == p and x['ts'] >= ts and x.get('tile')]
            if not ends:
                C['未和牌'] += 1
                continue
            for x in ends:
                C['立直者和牌'] += 1
                if [d for d in r.dangers if d['ts'] >= ts and d['tile'] == x['tile']]:
                    C['和牌张被🚨预警过'] += 1
                else:
                    C['和牌张未被🚨预警'] += 1
                    inhand = any(hand_has(h, x['tile']) for t2, _n, h in r.hands
                                 if t2 >= ts)
                    if inhand:
                        C['  其中:该张曾在我手(有机会预警)'] += 1
                    else:
                        C['  其中:从未进我手(无预警机会)'] += 1
                if x['discarder'] == r.my:
                    C['  其中:是我打的(我放铳)'] += 1
    for k, v in C.most_common():
        print(f'  {k}: {v}')

    print('\n== 指标E:[WAIT] 预测表 vs 实际和牌张(r56.70 新埋点)==')
    E = collections.Counter()
    for r in rounds:
        for ts, seat, p in r.riichis:
            if p is None or p == r.my:
                continue
            ends = [x for x in r.rons + r.tsumo
                    if x['winner'] == p and x['ts'] >= ts and x.get('tile')]
            for x in ends:
                segs = [w for w in r.waits
                        if w[0] >= ts and w[0] <= x['ts'] and w[3] == p]
                if not segs:
                    E['无预测表记录(埋点前的历史数据)'] += 1
                    continue
                last = segs[-1]
                E['有预测表'] += 1
                if x['tile'] in last[1]:
                    E['命中:和牌张在预测表内'] += 1
                    E['  最好排名'] = min(E.get('  最好排名', 99),
                                          last[1].index(x['tile']) + 1)
                else:
                    E['漏报:预测表没列这张'] += 1
    for k, v in E.most_common():
        print(f'  {k}: {v}')

    print('\n== 指标A:🚨 预警行(该张此后是否真被荣和)==')
    A = collections.Counter()
    for r in rounds:
        for d in r.dangers:
            A['预警总数'] += 1
            if not d['tile'] or d['target'] is None:
                A['坐标缺失'] += 1
                continue
            later = [1 for ts, p, t in r.discards
                     if ts >= d['ts'] and tile_norm(t) == d['tile']]
            hit = any(x.get('tile') == d['tile'] and x['ts'] >= d['ts']
                      for x in r.rons)
            if not later:
                A['此后没人打出(无法证伪)'] += 1
            elif hit:
                A['命中:真被荣和'] += 1
            else:
                A['未命中:打出但无人荣和'] += 1
    for k, v in A.most_common():
        print(f'  {k}: {v}')

    json.dump({k: dict(v) for k, v in
               {'QC': QC, 'A': A, 'B': B, 'C': C, 'D': D, 'E': E}.items()},
              open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                'audit_danger_result.json'), 'w',
                   encoding='utf-8'), ensure_ascii=False, indent=1)
    print('\n结果已存 audit_danger_result.json')


if __name__ == '__main__':
    main()
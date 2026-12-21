# -*- coding: utf-8 -*-
"""r57.91 审计：晚盘（剩余牌 <= 阈值）的出牌决策，引擎有没有「该听不听」？

用户口径（2026-11-01）：
    「这个牌山没剩多少牌的时候，不是得尽快听牌吗，流局扣点数的」

判据 —— 不看「向听档」也不看「进张数」，看**到听牌概率**：
    单次摸牌命中率 p = 进张 / 未见面张数
    向听推进后进张会收敛（实测 2向 26.5 → 1向 13.8，比例 ≈0.52），
    所以用 DP 递推 f(向听, 进张, 剩余摸牌次数)：
        f(0, ·, d) = 1
        f(k, u, 0) = 0
        f(k, u, d) = p*f(k-1, u*SHRINK, d-1) + (1-p)*f(k, u, d-1)

向听/进张一律用**独立实现** _shanten_ref（不引用引擎）。

用法：
    python .workbuddy/tools/audit_late_wall.py [日期] [--wall=25] [--all]
"""
import json
import re
import sys
import glob

sys.path.insert(0, '.workbuddy/tools')
sys.stdout.reconfigure(encoding='utf-8')

from _shanten_ref import parse, _std, _chiitoi, _kokushi

SHRINK = 0.52          # 向听推进后进张收敛比例（实测量级）

CN = {}
for _s, _n in (('m', '万'), ('p', '筒'), ('s', '条')):
    for _v in range(1, 10):
        CN[_s + str(_v)] = str(_v) + _n
for _v, _n in zip(range(1, 8), '东南西北白发中'):
    CN['z' + str(_v)] = _n
NAME2IDX = {v: k for k, v in CN.items()}
SUIT_BASE = {'m': 0, 'p': 9, 's': 18, 'z': 27}


def name(idx):
    if idx < 9:
        return CN['m' + str(idx + 1)]
    if idx < 18:
        return CN['p' + str(idx - 8)]
    if idx < 27:
        return CN['s' + str(idx - 17)]
    return CN['z' + str(idx - 26)]


def tile_idx(cn_name):
    key = NAME2IDX.get(cn_name)
    if not key:
        return None
    return SUIT_BASE[key[0]] + int(key[1:]) - 1


def to_cnt(tiles):
    c = [0] * 34
    for t in tiles:
        c[t] += 1
    return c


_SH_CACHE = {}


def sh(cnt):
    key = tuple(cnt)
    v = _SH_CACHE.get(key)
    if v is not None:
        return v
    n = sum(cnt)
    v = min(_std(list(cnt)), _chiitoi(cnt, n), _kokushi(cnt, n))
    _SH_CACHE[key] = v
    return v


def ukeire(cnt13, visible):
    base = sh(cnt13)
    tot = 0
    for t in range(34):
        left = 4 - cnt13[t] - visible[t]
        if left <= 0:
            continue
        c2 = list(cnt13)
        c2[t] += 1
        if sh(c2) < base:
            tot += left
    return base, tot


_MEMO = {}


def p_tenpai(k, uk, draws, unseen):
    """到听牌概率 DP。"""
    if k <= 0:
        return 1.0
    if draws <= 0:
        return 0.0
    key = (k, uk, draws, unseen)
    if key in _MEMO:
        return _MEMO[key]
    p = min(1.0, uk / float(max(1, unseen)))
    val = p * p_tenpai(k - 1, max(1, int(uk * SHRINK)), draws - 1, unseen) \
        + (1.0 - p) * p_tenpai(k, uk, draws - 1, unseen)
    _MEMO[key] = val
    return val


RE_HAND14 = re.compile(r'手牌更新: 14张 ([\dmpsz ]+?)\s*\(回合=True\)')
RE_WALL = re.compile(r'剩余牌: (\d+)')
RE_SEAT = re.compile(r'my_seat=(\d)')
RE_MYOUT = re.compile(r'玩家(\d)出牌: (\S+)')
RE_INIT = re.compile(r'对局初始化')
RE_REC = re.compile(r'推荐: (\S+?)｜(.+)')


def msg_of(ev):
    d = ev.get('details')
    if isinstance(d, dict):
        return d.get('message') or ''
    if isinstance(d, str):
        return d
    return ''


def scan(path):
    d = json.load(open(path, encoding='utf-8'))
    evs = d.get('events') or []
    rounds = []
    cur = None
    wall = None
    for i, e in enumerate(evs):
        m = msg_of(e)
        if not m:
            continue
        if RE_INIT.search(m):
            if cur is not None:
                rounds.append(cur)
            cur = {'start': i, 'pts': [], 'visible': [0] * 34,
                   'my_seat': None, 'ts': e.get('timestamp', '')}
            wall = None
            continue
        if cur is None:
            continue
        ms = RE_SEAT.search(m)
        if ms and cur['my_seat'] is None:
            cur['my_seat'] = int(ms.group(1))
        mw = RE_WALL.search(m)
        if mw:
            wall = int(mw.group(1))
        mo = RE_MYOUT.search(m)
        if mo:
            seat = cur['my_seat']
            if seat is not None and int(mo.group(1)) != seat:
                t = tile_idx(mo.group(2))
                if t is not None:
                    cur['visible'][t] += 1
            else:
                if cur.get('pend'):
                    cur['pend']['actual'] = mo.group(2)
                    cur['pts'].append(cur['pend'])
                    cur['pend'] = None
            continue
        mh = RE_HAND14.search(m)
        if mh:
            try:
                tiles = parse(mh.group(1).strip())
            except Exception:
                continue
            if len(tiles) != 14:
                continue
            cur['pend'] = {
                'idx': i, 'ts': e.get('timestamp', ''), 'hand': mh.group(1).strip(),
                'tiles': tiles, 'wall': wall, 'visible': list(cur['visible']),
                'actual': None, 'reason': '',
            }
            continue
        mr = RE_REC.search(m)
        if mr and cur.get('pend'):
            cur['pend']['reason'] = mr.group(2).strip()[:60]
    if cur is not None:
        rounds.append(cur)
    return rounds


def main():
    day = '20261101'
    wall_max = 25
    show_all = False
    since = None
    for a in sys.argv[1:]:
        if a.startswith('--wall='):
            wall_max = int(a.split('=')[1])
        elif a.startswith('--since='):
            since = a.split('=')[1]
        elif a == '--all':
            show_all = True
        elif a.isdigit():
            day = a

    if since:
        files = []
        for f in sorted(glob.glob('logs/mahjong_session_*_on_close.json')):
            m = re.search(r'mahjong_session_(\d{8})_', f)
            if m and m.group(1) >= since:
                files.append(f)
        tag = '%s 起' % since
    else:
        files = sorted(glob.glob('logs/mahjong_session_*%s*_on_close.json' % day))
        tag = day
    if not files:
        print('没有 %s 的 session 文件' % tag)
        return
    print('=' * 96)
    print('晚盘出牌审计（判据 = 到听牌概率，独立向听实现）')
    print('范围：%s｜剩余牌 <= %d｜%d 个 session 文件'
          % (tag, wall_max, len(files)))
    print('=' * 96)

    pts = []
    for f in files:
        rounds = scan(f)
        for ri, r in enumerate(rounds, 1):
            for p in r['pts']:
                if p['wall'] is None or p['wall'] > wall_max or not p.get('actual'):
                    continue
                p['round'] = ri
                p['file'] = f.split('/')[-1].split('_on_close')[0][-13:]
                pts.append(p)

    if not pts:
        print('\n没有剩余牌 <= %d 且配得上出牌的决策点。' % wall_max)
        return

    print('\n晚盘决策点合计 %d 个' % len(pts))

    rows = []
    for p in pts:
        cnt14 = to_cnt(p['tiles'])
        vis = p['visible']
        unseen = 136 - 14 - sum(vis)
        draws = max(1, p['wall'] // 4)
        per = []
        for t in sorted(set(p['tiles'])):
            c13 = list(cnt14)
            c13[t] -= 1
            st, uk = ukeire(c13, vis)
            per.append((name(t), st, uk, p_tenpai(st, uk, draws, unseen)))
        per.sort(key=lambda x: -x[3])
        act = [x for x in per if x[0] == p['actual']]
        if not act:
            continue
        act = act[0]
        best = per[0]
        gap = best[3] - act[3]
        rows.append((gap, p, act, best, per))

    rows.sort(key=lambda x: x[0])
    n_ok = sum(1 for w in rows if w[0] < 0.02)
    n_warn = sum(1 for w in rows if 0.02 <= w[0] < 0.08)
    n_bad = sum(1 for w in rows if w[0] >= 0.08)

    print('\n  %-14s %-9s %-4s %-4s %-17s %-10s %-10s %-7s %s'
          % ('session', '时间', '局', '余牌', '手牌', '引擎打', '最优打', '概率差', '引擎理由'))
    for gap, p, act, best, per in rows:
        if not show_all and gap < 0.02:
            continue
        grade = '✅' if gap < 0.02 else ('⚠️' if gap < 0.08 else '❌')
        print('  %-14s %-9s %-4d %-4s %-17s %-10s %-10s %+6.1f%% %s %s'
              % (p['file'], p['ts'][11:19], p['round'], p['wall'], p['hand'],
                 '%s(%d向%d张)' % (act[0], act[1], act[2]),
                 '%s(%d向%d张)' % (best[0], best[1], best[2]),
                 100 * (act[3] - best[3]), grade, p.get('reason', '')[:28]))

    print('\n' + '-' * 96)
    print('合计 %d 点：✅完全最优 %d (%.0f%%) ｜ ⚠️小差(<8pp) %d ｜ ❌明显更慢(>=8pp) %d'
          % (len(rows), n_ok, 100.0 * n_ok / len(rows), n_warn, n_bad))
    avg_gap = sum(w[0] for w in rows) / max(1, len(rows))
    print('平均损失 %.1f 个百分点（到听牌概率）｜ 总损失 %.1f 个"局-期望"'
          % (100 * avg_gap, avg_gap * len(rows)))
    print('\n注：只看「向听+进张」轴，不含危险度/役/打点。')
    print('    ❌ 里有一部分是**主动弃和**（对手听牌率高时故意打安全牌），'
          '要结合「引擎理由」列人工分辨。')


if __name__ == '__main__':
    main()

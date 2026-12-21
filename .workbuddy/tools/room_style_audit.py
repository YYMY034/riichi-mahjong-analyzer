import collections
import glob
import json
import os
import re
import sys

sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
LOGS = os.path.join(ROOT, 'logs')
args = [a for a in sys.argv[1:] if a]
days = sorted({os.path.basename(p)[7:15] for p in glob.glob(os.path.join(LOGS, 'replay_*_game_end.json'))})
if args:
    lo, hi = args[0], (args[1] if len(args) > 1 else args[0])
    days = [d for d in days if lo <= d <= hi]


def _ts_arg(v):
    return '%s-%s-%sT%s:%s:%s' % (v[0:4], v[4:6], v[6:8], v[8:10], v[10:12], v[12:14]) if v and len(v) == 14 else None


SINCE = next((a.split('=', 1)[1] for a in args if a.startswith('since=')), '')
UNTIL = next((a.split('=', 1)[1] for a in args if a.startswith('until=')), '')
SINCE_TS, UNTIL_TS = _ts_arg(SINCE), _ts_arg(UNTIL)
try:
    with open(os.path.join(ROOT, '.workbuddy', 'room_map.json'), encoding='utf-8') as f:
        rmap = {int(k): v for k, v in json.load(f).items()}
except Exception:
    rmap = {5: '银间', 2: '铜间', 8: '金间'}

RE_PROFILE = re.compile(r'房间档位\[(金间|银间|铜间)(?:→(金间|银间|铜间))?\]')
RE_MODE = re.compile(r'匹配成功: match_mode_id=(\d+)')
RE_END = re.compile(r'游戏结束 —— 终局点数 .*?（我 (-?\d+) 点，第 (\d) 名）')
RE_KYOKU = re.compile(r'对局初始化: \S+ 庄家=(\d) 场风=(\S) 本场=(\d+)')
RE_MY_RIICHI = re.compile(r'📌 \[雀魂\] 我已立直')
RE_OPP_RIICHI = re.compile(r'🎯 \[雀魂\] (东|南|西|北)家宣告立直')
RE_MY_CALL = re.compile(r'已排队吃碰杠请求（seq=\d+ type=(\d+)')


def final_sessions(day_list):
    sess = {}
    for day in day_list:
        for p in glob.glob(os.path.join(LOGS, 'replay_%s_*_game_end.json' % day)):
            try:
                with open(p, 'rb') as f:
                    head = f.read(4096).decode('utf-8', 'replace')
                ss = head.split('"session_start"', 1)[1].split('"', 2)[1]
            except Exception:
                continue
            if ss not in sess or os.path.getsize(p) > os.path.getsize(sess[ss]):
                sess[ss] = p
    return [sess[k] for k in sorted(sess)]


def scan(path):
    profile = None
    mode = None
    game = None
    hand = None
    games = []
    hands = []
    try:
        with open(path, encoding='utf-8') as f:
            doc = json.load(f) or {}
        evs = doc.get('events') or []
    except Exception:
        return games, []
    for e in evs:
        m = str((e.get('details') or {}).get('message') or '')
        ts = e.get('timestamp', '')
        mp = RE_PROFILE.search(m)
        if mp:
            profile = mp.group(2) or mp.group(1)
        mm = RE_MODE.search(m)
        if mm:
            mode = int(mm.group(1))
        if RE_KYOKU.search(m):
            hand = {'ts': ts, 'me_riichi': False, 'opp_riichi': 0, 'my_calls': 0}
            hands.append(hand)
            if game is None:
                game = {'day': ts[:10].replace('-', ''), 'start': ts, 'profile': profile, 'mode': mode,
                        'first': len(hands) - 1}
        if hand is not None:
            if RE_MY_RIICHI.search(m):
                hand['me_riichi'] = True
            if RE_OPP_RIICHI.search(m):
                hand['opp_riichi'] += 1
            if RE_MY_CALL.search(m):
                hand['my_calls'] += 1
        me = RE_END.search(m)
        if me and game is not None:
            g = dict(game)
            g['rank'] = int(me.group(2))
            g['pts'] = int(me.group(1))
            g['end'] = ts
            g['hands'] = hands[game['first']:]
            games.append(g)
            game = None
            hand = None
    return games, doc.get('score_history') or []


def game_hands(g):
    return [h for h in g['hands'] if g['start'] <= h['ts'] <= g['end']]


def seat_from_points(scores, pts):
    hit = [i for i, s in enumerate(scores) if s == pts]
    return hit[0] if len(hit) == 1 else None


def rank_of(scores, me):
    return sorted(range(4), key=lambda i: -scores[i]).index(me) + 1


def game_rounds(g, seg):
    end = seg[-1] if seg and seg[-1].get('tag') == 'game_end' else {}
    me = seat_from_points(end.get('scores') or [], g['pts'])
    if me is None:
        return None
    rounds = []
    for x in seg:
        tag = x.get('tag')
        sc = x.get('scores')
        if tag == 'new_round':
            if not sc or len(sc) != 4:
                return None
            rounds.append({'chang': x.get('chang'), 'kyoku': x.get('kyoku'), 'honba': x.get('honba'),
                           'scores': list(sc), 'dealer': x.get('kyoku') == me, 'res': 'draw', 'my': 0})
        elif tag == 'hule' and rounds:
            d = list(x.get('delta') or [])
            if len(d) != 4:
                continue
            r = rounds[-1]
            if d[me] > 0:
                r['res'] = 'win'
            elif d[me] < 0:
                r['res'] = 'deal_in' if sum(1 for v in d if v < 0) == 1 else 'tsumo'
            else:
                r['res'] = 'other_win'
        elif tag == 'game_end' and rounds and sc and len(sc) == 4:
            rounds[-1]['my'] = sc[me] - rounds[-1]['scores'][me]
    for a, b in zip(rounds, rounds[1:]):
        a['my'] = b['scores'][me] - a['scores'][me]
    for r in rounds:
        r['st'] = rank_of(r['scores'], me) if r['scores'].count(r['scores'][me]) == 1 else 0
    return me, rounds


def last_kind(r):
    if r['chang'] == 0 and r['kyoku'] == 3:
        return '东4'
    if r['chang'] == 1 and r['kyoku'] == 3:
        return '南4'
    if r['chang'] == 2:
        return '西入'
    return '提前结束'


def flow_rows(g):
    if not g['rounds']:
        return []
    last = g['rounds'][-1]
    sc = last['scores']
    me = g['me']
    if sc.count(sc[me]) > 1:
        return []
    st = rank_of(sc, me)
    order = sorted(range(4), key=lambda i: -sc[i])
    gap = sc[me] - sc[order[1]] if st == 1 else sc[order[st - 2]] - sc[me]
    return [(st, g['rank'], gap, last_kind(last), last['dealer'])]


def room_of(x):
    if x['mode'] is None:
        return '?(漏记)'
    return rmap.get(x['mode'], '?(%s)' % x['mode'])


def summarize(label, gs):
    n = len(gs)
    if not n:
        return
    ranks = [g['rank'] for g in gs]
    rs = [r for g in gs for r in g['rounds']]
    hn = len(rs) or 1
    cnt = collections.Counter(r['res'] for r in rs)
    paired = [pr for g in gs for pr in g['pairs']]
    pn = len(paired) or 1
    mr = sum(1 for h, r in paired if h['me_riichi'])
    mres = collections.Counter(r['res'] for h, r in paired if h['me_riichi'])
    gain = [r['my'] for r in rs if r['res'] == 'win']
    loss = [r['my'] for r in rs if r['res'] == 'deal_in']
    print('%-16s %3d 场 %4d 局 | 均顺 %.2f  1位 %3.0f%% 2位 %3.0f%% 3位 %3.0f%% 4位 %3.0f%% | 净 %+6d/场' % (
        label, n, len(rs), sum(ranks) / n, 100.0 * ranks.count(1) / n, 100.0 * ranks.count(2) / n,
        100.0 * ranks.count(3) / n, 100.0 * ranks.count(4) / n,
        sum(g['pts'] - 25000 for g in gs) / n))
    print('%-16s      和率 %4.1f%%  放铳 %4.1f%%  被自摸 %4.1f%%  流局 %4.1f%%  旁家和 %4.1f%%' % (
        '', 100.0 * cnt['win'] / hn, 100.0 * cnt['deal_in'] / hn, 100.0 * cnt['tsumo'] / hn,
        100.0 * cnt['draw'] / hn, 100.0 * cnt['other_win'] / hn))
    print('%-16s      均和牌 %+6d  均放铳 %6d | 我立直 %4.1f%%/局  对手立直 %.2f 家/局  我鸣牌 %.2f 次/局（配对 %d 局）' % (
        '', (sum(gain) / len(gain)) if gain else 0, (sum(loss) / len(loss)) if loss else 0,
        100.0 * mr / pn, sum(h['opp_riichi'] for h, r in paired) / pn,
        sum(h['my_calls'] for h, r in paired) / pn, len(paired)))
    print('%-16s      立直后：和 %d / 放铳 %d / 被自摸 %d / 流局 %d / 旁家和 %d / 共 %d' % (
        '', mres['win'], mres['deal_in'], mres['tsumo'], mres['draw'], mres['other_win'], mr))


sessions = final_sessions(days)
games = []
bad_align = 0
for p in sessions:
    g, sh = scan(p)
    ends = [i for i, x in enumerate(sh) if x.get('tag') == 'game_end']
    if not g or not ends:
        continue
    if len(ends) != len(g):
        bad_align += 1
    lo = 0
    pair = g[-len(ends):] if len(ends) <= len(g) else []
    for gg, ei in zip(pair, ends):
        res = game_rounds(gg, sh[lo:ei + 1])
        lo = ei + 1
        gg['me'] = res[0] if res else None
        gg['rounds'] = res[1] if res else []
        hs = game_hands(gg)
        gg['pairs'] = list(zip(hs, gg['rounds'])) if res and len(hs) == len(gg['rounds']) else []
        games.append(gg)
games = [g for g in games if (not SINCE_TS or g['start'] >= SINCE_TS)
         and (not UNTIL_TS or g['start'] < UNTIL_TS)]

print('日期 %s ~ %s  (%d 天, %d 个会话)  房间映射 %s' % (
    days[0] if days else '-', days[-1] if days else '-', len(days), len(sessions), rmap))
print('点数账可用 %d 场 / %d 场；score_history 与事件流局数对不上的会话 %d 个；立直/鸣牌配对上的局 %d / %d' % (
    sum(1 for g in games if g['rounds']), len(games), bad_align,
    sum(len(g['pairs']) for g in games), len(games) and sum(len(g['rounds']) for g in games)))
print()
print('══ 按房间 ══')
by_room = collections.defaultdict(list)
for g in games:
    by_room[room_of(g)].append(g)
for r in sorted(by_room):
    summarize(r, by_room[r])
print()
print('══ 按房间 × 当时的档位 ══')
by_rp = collections.defaultdict(list)
for g in games:
    by_rp[(room_of(g), g['profile'] or '?')].append(g)
for k in sorted(by_rp):
    summarize('%s / %s档' % k, by_rp[k])
print()
print('══ 逐日 × 房间（场数 均顺 净分） ══')
by_dr = collections.defaultdict(list)
for g in games:
    by_dr[(g['day'], room_of(g))].append(g)
rooms = sorted({k[1] for k in by_dr})
for d in days:
    row = []
    for r in rooms:
        gs = by_dr.get((d, r)) or []
        if gs:
            row.append('%s %d场 %.2f %+d' % (r, len(gs), sum(g['rank'] for g in gs) / len(gs),
                                           sum(g['pts'] - 25000 for g in gs)))
    print(' ', d, ' | '.join(row))
print()
print('══ 对手立直在场时（按房间 × 档位；只算配对上的局） ══')
for k in sorted(by_rp):
    prs = [pr for g in by_rp[k] for pr in g['pairs']]
    for cond, nm in ((True, '有对手立直'), (False, '无对手立直')):
        sub = [r for h, r in prs if bool(h['opp_riichi']) == cond]
        if not sub:
            continue
        n = len(sub)
        cnt = collections.Counter(r['res'] for r in sub)
        print('  %-16s %s：%4d 局  和 %4.1f%%  放铳 %4.1f%%  被自摸 %4.1f%%  流局 %4.1f%%  我均 %+5d 点' % (
            '%s / %s档' % k, nm, n, 100.0 * cnt['win'] / n, 100.0 * cnt['deal_in'] / n,
            100.0 * cnt['tsumo'] / n, 100.0 * cnt['draw'] / n, sum(r['my'] for r in sub) / n))
print()
print('══ 1位/4位局的特征（按房间 × 档位） ══')
for k in sorted(by_rp):
    for rk, nm in ((1, '1位'), (4, '4位')):
        sel = [g for g in by_rp[k] if g['rank'] == rk]
        rs = [r for g in sel for r in g['rounds']]
        prs = [pr for g in sel for pr in g['pairs']]
        if not rs:
            continue
        hn = len(rs)
        cnt = collections.Counter(r['res'] for r in rs)
        print('  %-16s %s：%3d 场 %4d 局  和率 %4.1f%%  放铳 %4.1f%%  被自摸 %4.1f%%  流局 %4.1f%%  我立直 %4.1f%%' % (
            '%s / %s档' % k, nm, len(sel), hn, 100.0 * cnt['win'] / hn, 100.0 * cnt['deal_in'] / hn,
            100.0 * cnt['tsumo'] / hn, 100.0 * cnt['draw'] / hn,
            100.0 * sum(1 for h, r in prs if h['me_riichi']) / (len(prs) or 1)))
print()
print('══ 该局开局顺位 × 该局结果（只看四人东的东1-东4；同分并列的局不计） ══')
for k in sorted(by_rp):
    rs = [r for g in by_rp[k] if g['me'] is not None
          for r in g['rounds'] if r['chang'] == 0 and r['kyoku'] in (0, 1, 2, 3) and r['st']]
    if not rs:
        continue
    print('  %s / %s档' % k)
    for st in (1, 2, 3, 4):
        sub = [r for r in rs if r['st'] == st]
        if not sub:
            continue
        n = len(sub)
        cnt = collections.Counter(r['res'] for r in sub)
        print('    开局 %d位 %4d 局  和 %4.1f%%  放铳 %4.1f%%  被自摸 %4.1f%%  流局 %4.1f%%  我均 %+6d 点' % (
            st, n, 100.0 * cnt['win'] / n, 100.0 * cnt['deal_in'] / n, 100.0 * cnt['tsumo'] / n,
            100.0 * cnt['draw'] / n, sum(r['my'] for r in sub) / n))
print()
print('══ 终局流转：末局开局顺位 → 终局顺位（末局开局同分并列的场不计） ══')
for k in sorted(by_rp):
    have = [g for g in by_rp[k] if g['rounds']]
    for kind in ('东4', '西入'):
        rows = [fr for g in have for fr in flow_rows(g) if fr[3] == kind]
        if not rows:
            continue
        print('  %s / %s档  末局=%s：%d 场' % (k[0], k[1], kind, len(rows)))
        for st in (1, 2, 3, 4):
            sub = [r for r in rows if r[0] == st]
            if not sub:
                continue
            fins = [r[1] for r in sub]
            near = [r for r in sub if r[2] <= 8000]
            if st == 1:
                note = '领先≤8000 的 %d 场里守住 %d 场' % (len(near), sum(1 for r in near if r[1] == 1))
            else:
                note = '距上一名≤8000 的 %d 场里升位 %d 场' % (len(near), sum(1 for r in near if r[1] < st))
            print('    开局 %d位 %3d 场 → 终局 1位 %3.0f%% 2位 %3.0f%% 3位 %3.0f%% 4位 %3.0f%% | %s' % (
                st, len(sub), 100.0 * fins.count(1) / len(sub), 100.0 * fins.count(2) / len(sub),
                100.0 * fins.count(3) / len(sub), 100.0 * fins.count(4) / len(sub), note))
print()
print('══ 逐局拆账（点数=我方该局净变动，含本场/立直棒/流局罚分） ══')
KYOKUS = (('东1', 0, 0), ('东2', 0, 1), ('东3', 0, 2), ('东4', 0, 3), ('南1', 1, 0), ('南2', 1, 1),
          ('南3', 1, 2), ('南4', 1, 3))
for k in sorted(by_rp):
    have = [g for g in by_rp[k] if g['rounds']]
    rs = [r for g in have for r in g['rounds']]
    if not rs:
        continue
    ng = len(have)
    print('  %s / %s档（%d 场）' % (k[0], k[1], ng))

    def line(lab, sub):
        n = len(sub)
        cnt = collections.Counter(r['res'] for r in sub)
        print('    %-6s %4d 局  和 %4.1f%%  放铳 %4.1f%%  被自摸 %4.1f%%  流局 %4.1f%%  我均 %+6d 点' % (
            lab, n, 100.0 * cnt['win'] / n, 100.0 * cnt['deal_in'] / n, 100.0 * cnt['tsumo'] / n,
            100.0 * cnt['draw'] / n, sum(r['my'] for r in sub) / n))

    for lab, ch, ky in KYOKUS:
        sub = [r for r in rs if r['chang'] == ch and r['kyoku'] == ky]
        if sub:
            line(lab, sub)
    sub = [r for r in rs if r['chang'] == 2]
    if sub:
        line('西入', sub)
    line('庄家局', [r for r in rs if r['dealer']])
    line('闲家局', [r for r in rs if not r['dealer']])
    win = sum(r['my'] for r in rs if r['res'] == 'win')
    di = sum(r['my'] for r in rs if r['res'] == 'deal_in')
    tx = sum(r['my'] for r in rs if r['res'] == 'tsumo')
    net = sum(g['pts'] - 25000 for g in have)
    print('    点数账/场：和牌 %+6d  放铳 %+6d  被自摸 %+6d  其余 %+6d  合计 %+6d' % (
        win / ng, di / ng, tx / ng, (net - win - di - tx) / ng, net / ng))

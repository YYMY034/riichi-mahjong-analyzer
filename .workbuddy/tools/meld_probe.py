# -*- coding: utf-8 -*-
"""鸣牌评测 ①：重建「可鸣未鸣」状态

为什么先做这一步：
    切牌评测有 5013 个 tsumo 决策点，鸣牌只有 249 次实际发生 —— 但**"没鸣"
    的那 1 万多次里，有多少是"本来能鸣"？** 不知道分母就没法评测。日志里
    只有 `🔕 无可碰/杠/吃（本张 X）`（程序自己判断的）和
    `📡 [雀魂] 服务器允许的操作`（含其他玩家的权限，不是我的口径）——
    两者都不能当分母：前者是**被测对象自己的判断**（循环论证）。

    正确做法：从 mjson 事件流**独立重建**。我的手牌完全可见，规则是确定的：
      · 碰   = 他家打出 X，我暗手有 ≥2 张 X（任何人打出都行）
      · 吃   = 打出者是**我的上家**（(p+1)%4 == my_seat），且我暗手有 X±1/X±2 成顺
      · 大明杠 = 他家打出 X，我暗手有 3 张 X
      · 暗杠 = 我摸牌后暗手有 4 张 X
      · 加杠 = 我摸牌后，已有 X 的碰，且暗手有第 4 张 X
    立直后除暗杠外一律不可鸣。

校验（--validate）：
    与程序自身 `🔔 碰杠吃机会` 行数逐会话对比 —— 程序是独立实现，
    两边吻合说明重建可信。实测 1455 vs 1545 = 94%，逐会话 78%~106%。

输出：每个"可鸣点"一条记录，含完整状态快照（可直接喂
      offline_discard_probe.Probe.set_state）+ 可鸣类型 + 实际动作。

用法：
    python meld_probe.py --out ../tmp/meld_points.json
    python meld_probe.py --validate
"""
import argparse
import collections
import glob
import io
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MJAI = os.path.join(ROOT, 'logs', 'mjai')

HONOR = {'E': 1, 'S': 2, 'W': 3, 'N': 4, 'P': 5, 'F': 6, 'C': 7}
SUIT = {'m': 'man', 'p': 'pin', 's': 'sou'}
BACK = {'man': 'm', 'pin': 'p', 'sou': 's'}
WIND_ORDER = ['east', 'south', 'west', 'north']
WIND_NAMES = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}
BAKAZE = {'E': '东', 'S': '南', 'W': '西', 'N': '北'}


def tok2k(tok):
    """mjson token -> 归一化 kind ('5mr' -> ('man',5))"""
    if not tok or tok == '?':
        return None
    if tok in HONOR:
        return ('honor', HONOR[tok])
    t = tok[:-1] if tok.endswith('r') else tok
    return (SUIT[t[-1]], int(t[0]))


def seq_partners(k):
    """与 k 能组成顺子的两张牌的所有组合（仅数牌）"""
    if k[0] == 'honor':
        return []
    s, v = k
    out = []
    for d1, d2 in ((-2, -1), (-1, 1), (1, 2)):
        a, b = v + d1, v + d2
        if 1 <= a <= 9 and 1 <= b <= 9:
            out.append(((s, a), (s, b)))
    return out


def k2tok(k):
    if not k:
        return None
    if k[0] == 'honor':
        return {1: 'E', 2: 'S', 3: 'W', 4: 'N', 5: 'P', 6: 'F', 7: 'C'}[k[1]]
    return '%d%s' % (k[1], BACK[k[0]])


def detect_seat(events):
    for e in events:
        if e.get('type') == 'start_kyoku':
            best, bv = 0, -1
            for pid, t in enumerate(e.get('tehais') or []):
                vis = sum(1 for x in t if x != '?')
                if vis > bv:
                    bv, best = vis, pid
            return best
    return 3


def _rm(hand, k):
    if hand.get(k, 0) > 0:
        hand[k] -= 1
        if hand[k] <= 0:
            del hand[k]


def replay(path):
    """-> [(snapshot, meta)]，snapshot 与 offline_discard_probe.set_state 同格式"""
    events = []
    with io.open(str(path), encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line:
                events.append(json.loads(line))
    seat = detect_seat(events)
    name = os.path.basename(str(path))[:-6]

    # trigger 序：与 engine_review 同口径（我的 tsumo + 对手 dahai/kakan）
    triggers = [e for e in events
                if e.get('actor') is not None and
                ((e['actor'] == seat and e['type'] == 'tsumo') or
                 (e['actor'] != seat and e['type'] in ('dahai', 'kakan')))]
    tix = {}
    for i, e in enumerate(triggers):
        tix.setdefault(id(e), i)

    st = None
    out = []
    pending = None

    def snap(extra):
        """全 token 口径（set_state 侧统一转 MahjongTile）"""
        s = {
            'hand': [k2tok(k) for k in _hand_list()],
            'melds': [dict(tiles=list(m['tiles']),
                           type=m['type'], is_ankan=m['is_ankan'])
                      for m in melds],
            'melds_by_pos': {p: [dict(tiles=list(m['tiles']), type=m['type'],
                                      is_ankan=m['is_ankan']) for m in v]
                             for p, v in melds_by_pos.items()},
            'discards': {p: [k2tok(k) for k in v] for p, v in discards.items()},
            'dora': [k2tok(k) for k in dora],
            'riichi': sorted(riichi),
            'riichi_abs': sorted(riichi_abs),
            'my_pos': my_pos,
            'round_wind': round_wind,
            'is_dealer': is_dealer,
            'tiles_left': max(0, 70 - tsumo_seen),
            'scores': dict(scores),
            'kyoku': kyoku, 'honba': honba, 'junme': junme,
            'my_seat_abs': seat, 'oya': oya,
        }
        s.update(extra)
        return s

    def _hand_list():
        lst = []
        for k, c in hand.items():
            lst.extend([k] * c)
        return lst

    # 状态
    oya = 0
    my_pos = 'north'
    round_wind = '东'
    is_dealer = False
    scores = {}
    kyoku = honba = junme = 0
    tsumo_seen = 0
    hand = collections.Counter()
    melds = []
    melds_by_pos = {p: [] for p in WIND_ORDER}
    discards = {p: [] for p in WIND_ORDER}
    dora = []
    riichi = set()
    riichi_abs = set()

    def flush(acted):
        nonlocal pending
        if pending is None:
            return
        pending[0]['actual'] = acted
        out.append(pending)
        pending = None

    for e in events:
        t = e.get('type')
        actor = e.get('actor')

        if t == 'start_kyoku':
            flush('pass')
            oya = e.get('oya', 0)
            pidx = (seat - oya) % 4
            my_pos = WIND_ORDER[pidx]
            round_wind = BAKAZE.get(e.get('bakaze', 'E'), '东')
            is_dealer = (seat == oya)
            scores = {WIND_ORDER[(i - oya) % 4]: s
                      for i, s in enumerate(e.get('scores') or [])}
            kyoku = e.get('kyoku') or 0
            honba = e.get('honba') or 0
            junme = 0
            tsumo_seen = 0
            hand = collections.Counter()
            melds = []
            melds_by_pos = {p: [] for p in WIND_ORDER}
            discards = {p: [] for p in WIND_ORDER}
            dora = []
            riichi = set()
            riichi_abs = set()
            teh = (e.get('tehais') or [])
            if seat < len(teh):
                for x in teh[seat]:
                    k = tok2k(x)
                    if k:
                        hand[k] += 1
            dm = e.get('dora_marker')
            if dm and tok2k(dm):
                dora.append(tok2k(dm))
            continue

        if st is None and t != 'start_kyoku':
            pass
        if not my_pos:
            continue

        if t == 'tsumo':
            tsumo_seen += 1
            if actor == seat:
                junme += 1
                k = tok2k(e.get('pai'))
                if k:
                    hand[k] += 1
                kinds = set()
                if my_pos not in riichi:
                    for kk, c in hand.items():
                        if c >= 4:
                            kinds.add('ankan')
                        if c >= 1 and any(m['type'] == 'pon' and
                                          tok2k(m['tile']) == kk for m in melds):
                            kinds.add('kakan')
                flush('pass')
                if kinds:
                    pending = (snap({
                        'idx': tix.get(id(e)), 'trigger_pai': e.get('pai'),
                        'kinds': sorted(kinds), 'src': 'tsumo',
                        'source_seat': None, 'game': name,
                        'taken_by_other': False,
                    }), None)
            continue

        if t == 'dahai':
            flush('pass')
            k = tok2k(e.get('pai'))
            pos = WIND_ORDER[(actor - oya) % 4] if actor is not None else None
            if actor == seat:
                if k:
                    _rm(hand, k)
                if k and pos:
                    discards[pos].append(k)
                continue
            if k is None or pos is None:
                continue
            discards[pos].append(k)
            kinds = set()
            if hand.get(k, 0) >= 3:
                kinds.add('daiminkan')
            if hand.get(k, 0) >= 2:
                kinds.add('pon')
            if (actor + 1) % 4 == seat and my_pos not in riichi:
                for a, b in seq_partners(k):
                    if hand.get(a, 0) >= 1 and hand.get(b, 0) >= 1:
                        kinds.add('chi')
                        break
            if my_pos in riichi:
                kinds = set()
            if kinds:
                pending = (snap({
                    'idx': tix.get(id(e)), 'trigger_pai': e.get('pai'),
                    'kinds': sorted(kinds), 'src': 'dahai',
                    'source_seat': actor, 'game': name,
                    'taken_by_other': False,
                }), None)
            continue

        if t in ('pon', 'chi', 'daiminkan'):
            k = tok2k(e.get('pai'))
            pos = WIND_ORDER[(actor - oya) % 4] if actor is not None else None
            if actor == seat:
                flush(t)
                if t == 'pon':
                    for _ in range(2):
                        _rm(hand, k)
                elif t == 'daiminkan':
                    for _ in range(3):
                        _rm(hand, k)
                else:
                    for c in (e.get('consumed') or []):
                        _rm(hand, tok2k(c))
                n = 3 if t == 'pon' else 4
                melds.append({'tiles': [e.get('pai')] * n,
                              'type': 'pon' if t == 'pon' else 'kan',
                              'is_ankan': False, 'tile': e.get('pai')})
            else:
                if pending is not None and pending[0].get('src') == 'dahai' \
                        and k == tok2k(pending[0].get('trigger_pai')):
                    pending[0]['taken_by_other'] = True
                flush('pass')
                src = WIND_ORDER[(e.get('target', 0) - oya) % 4]
                if discards[src]:
                    discards[src].pop()
                if pos:
                    n = 3 if t == 'pon' else 4
                    melds_by_pos[pos].append({'tiles': [e.get('pai')] * n,
                                              'type': 'pon' if t == 'pon' else 'kan',
                                              'is_ankan': False})
            continue

        if t == 'ankan':
            pos = WIND_ORDER[(actor - oya) % 4] if actor is not None else None
            if actor == seat:
                flush('ankan')
                ct = [c for c in (e.get('consumed') or [])]
                for c in ct:
                    _rm(hand, tok2k(c))
                melds.append({'tiles': ct, 'type': 'kan', 'is_ankan': True,
                              'tile': ct[0] if ct else None})
            else:
                flush('pass')
                ct = list(e.get('consumed') or [])
                if pos:
                    melds_by_pos[pos].append({'tiles': ct, 'type': 'kan',
                                              'is_ankan': True})
            continue

        if t == 'kakan':
            pos = WIND_ORDER[(actor - oya) % 4] if actor is not None else None
            if actor == seat:
                flush('kakan')
                k = tok2k(e.get('pai'))
                if k:
                    _rm(hand, k)
                for m in melds:
                    if m['type'] == 'pon' and tok2k(m['tile']) == k:
                        m['tiles'].append(e.get('pai'))
                        m['type'] = 'kan'
                        break
            else:
                flush('pass')
                k = tok2k(e.get('pai'))
                if pos:
                    for m in melds_by_pos[pos]:
                        if m['type'] == 'pon' and tok2k(m['tiles'][0]) == k:
                            m['tiles'].append(e.get('pai'))
                            m['type'] = 'kan'
                            break
            continue

        if t == 'reach':
            riichi_abs.add(actor)
            if actor == seat:
                riichi.add(my_pos)
            continue

        if t == 'dora':
            dm = e.get('dora_marker')
            if dm and tok2k(dm):
                dora.append(tok2k(dm))
            continue

        if t in ('hora', 'ryukyoku'):
            flush('pass')
            continue

    flush('pass')
    # 把 hand 的 kind 形式转成 token 串（供 set_state 用 tok2tile 还原）
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=os.path.join(ROOT, '.workbuddy', 'tmp',
                                                 'meld_points.json'))
    ap.add_argument('--validate', action='store_true')
    args = ap.parse_args()

    files = sorted(glob.glob(os.path.join(MJAI, '*.mjson')))
    allp = []
    for i, f in enumerate(files):
        try:
            allp.extend(replay(f))
        except Exception as ex:
            print('  ERR %s %s' % (os.path.basename(f), ex))
        if (i + 1) % 100 == 0:
            print('  %d/%d 文件，累计 %d 可鸣点' % (i + 1, len(files), len(allp)),
                  flush=True)

    kinds_c = collections.Counter()
    act_c = collections.Counter()
    for s, _ in allp:
        for k in s['kinds']:
            kinds_c[k] += 1
        act_c[s['actual']] += 1
    print()
    print('=' * 66)
    print('「可鸣」状态重建结果')
    print('=' * 66)
    print('局数 %d / 可鸣点 %d' % (len(files), len(allp)))
    print('可鸣类型分布：', dict(kinds_c))
    print('实际动作分布：', dict(act_c))
    n_melded = sum(v for k, v in act_c.items()
                   if k in ('pon', 'chi', 'daiminkan', 'ankan', 'kakan'))
    n_taken = sum(1 for s, _ in allp if s['taken_by_other'])
    n_pass = sum(1 for s, _ in allp
                 if s['actual'] == 'pass' and not s['taken_by_other'])
    print()
    print('  实际鸣了            : %5d  (%.1f%%)'
          % (n_melded, n_melded / len(allp) * 100))
    print('  可鸣但没鸣（真空档）: %5d  (%.1f%%)  ← 评测的分母'
          % (n_pass, n_pass / len(allp) * 100))
    print('  被别人先鸣走        : %5d  (%.1f%%)'
          % (n_taken, n_taken / len(allp) * 100))

    json.dump(allp, io.open(args.out, 'w', encoding='utf-8'), ensure_ascii=False)
    print('\n-> %s' % args.out)

    if args.validate:
        validate(allp)


def validate(allp):
    """与程序自身 `🔔 碰杠吃机会` 行数逐会话对比（独立实现互证）"""
    bysrc = collections.defaultdict(list)
    for f in sorted(glob.glob(os.path.join(MJAI, '*.meta.json'))):
        m = json.load(io.open(f, encoding='utf-8'))
        bysrc[m.get('source')].append(os.path.basename(f)[:-10])
    persrc = collections.Counter()
    for s, _ in allp:
        for src, gs in bysrc.items():
            if s['game'] in gs:
                persrc[src] += 1
                break
    print()
    print('=' * 66)
    print('校验：与程序自身「🔔 碰杠吃机会」行数对比（逐会话）')
    print('=' * 66)
    print('%-42s %4s %6s %6s %7s' % ('会话', '局数', '程序', '重建', '重建/程序'))
    tm = tl = 0
    for src in sorted(persrc):
        d = json.load(io.open(os.path.join(ROOT, 'logs', src), encoding='utf-8'))
        c = sum(1 for e in (d.get('events') or [])
                if '碰杠吃机会' in ((e.get('details') or {}).get('message') or ''))
        tm += persrc[src]
        tl += c
        r = persrc[src] / c * 100 if c else 0
        print('%-42s %4d %6d %6d %6.0f%%' % (src, len(bysrc[src]), c,
                                             persrc[src], r))
    print('%-42s %4s %6d %6d %6.0f%%' % ('合计', '', tl, tm, tm / max(tl, 1) * 100))


if __name__ == '__main__':
    main()

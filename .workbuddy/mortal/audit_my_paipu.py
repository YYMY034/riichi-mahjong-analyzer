# -*- coding: utf-8 -*-
import argparse
import bisect
import collections
import ctypes
import glob
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
MORTAL = HERE
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(MORTAL, 'lib'))
sys.path.insert(0, os.path.join(MORTAL, 'vendored'))
sys.path.insert(0, MORTAL)

import mahjong_analyzer_complete as mac

SELF_ACCOUNT_ID = 23773735
HONORS = 'ESWNPFC'
HONOR_MT = {'E': 1, 'S': 2, 'W': 3, 'N': 4, 'P': 5, 'F': 6, 'C': 7}
SUIT_MT = {'m': 'man', 'p': 'pin', 's': 'sou'}
TILE_LIST = [str(n) + s for s in 'mps' for n in range(1, 10)] + list(HONORS)
TILE_IDX = {t: i for i, t in enumerate(TILE_LIST)}

MODE_NAMES = {
    2: '铜间四人东',
    3: '铜间四人南',
    5: '银间四人东',
    6: '银间四人南',
    8: '金间四人东',
    9: '金间四人南',
}
SOUTH_MODES = {3, 6, 9}

PTS_KINGDOM = [6.0, 4.0, 2.0, 0.0]


def norm(t):
    t = str(t or '')
    if len(t) == 3 and t.endswith('r'):
        return '5' + t[1]
    if t == '0m':
        return '5m'
    if t == '0p':
        return '5p'
    if t == '0s':
        return '5s'
    return t


def to_mt(t, red=False):
    t = norm(t)
    if t in HONOR_MT:
        return mac.MahjongTile('honor', HONOR_MT[t])
    return mac.MahjongTile(SUIT_MT[t[-1]], int(t[0]), is_red=bool(red))


def tile_name_idx(i):
    if i >= 27:
        return HONORS[i - 27]
    suit, num = divmod(i, 9)
    return '%d%s' % (num + 1, 'mps'[suit])


def set_below_normal():
    try:
        ctypes.windll.kernel32.SetPriorityClass(
            ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)
    except Exception:
        pass


def decode_paipu(paipu_dir, mjai_dir):
    cmd = [sys.executable, '-I', os.path.join(HERE, 'lab', 'decode_paipu.py'),
           '--src', paipu_dir, '--out', mjai_dir]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8',
                       errors='replace')
    print('decode:', (r.stdout or '').strip()[-200:], flush=True)


def build_meta(paipu_dir):
    idx_path = os.path.join(paipu_dir, 'index.jsonl')
    idx = {}
    for l in open(idx_path, encoding='utf-8'):
        r = json.loads(l)
        idx[r['uuid']] = r
    pat_ts = re.compile(r'"timestamp":\s*"([^"]+)"')
    pat_mode = re.compile(r'匹配成功: match_mode_id=(\d+)')
    pat_uuid = re.compile(r'game_uuid=[^0-9a-zA-Z]{0,4}([0-9a-zA-Z-]+)')
    pat_seat1 = re.compile(r'(\d)号%d:真人' % SELF_ACCOUNT_ID)
    pat_seat2 = re.compile(r'my_seat=(\d+)')
    mode_events = []
    seat_events = []
    for fp in sorted(glob.glob(os.path.join(ROOT, 'logs', 'mahjong_session_*_on_close.json'))):
        last_ts = None
        with open(fp, encoding='utf-8', errors='replace') as f:
            for line in f:
                if '"timestamp"' in line:
                    m = pat_ts.search(line)
                    if m:
                        last_ts = m.group(1)
                if not last_ts:
                    continue
                if '匹配成功' in line and 'match_mode_id=' in line:
                    mm = pat_mode.search(line)
                    if mm:
                        try:
                            ts = time.mktime(time.strptime(last_ts[:19], '%Y-%m-%dT%H:%M:%S'))
                        except Exception:
                            continue
                        um = pat_uuid.search(line)
                        mode_events.append((ts, int(mm.group(1)), um.group(1) if um else None))
                if 'BOT-AUDIT' in line and str(SELF_ACCOUNT_ID) in line:
                    sm = pat_seat1.search(line)
                    if sm:
                        try:
                            ts = time.mktime(time.strptime(last_ts[:19], '%Y-%m-%dT%H:%M:%S'))
                        except Exception:
                            continue
                        seat_events.append((ts, int(sm.group(1))))
                elif 'my_seat=' in line:
                    sm2 = pat_seat2.search(line)
                    if sm2 and ('锁定' in line or 'AuthGame' in line):
                        try:
                            ts = time.mktime(time.strptime(last_ts[:19], '%Y-%m-%dT%H:%M:%S'))
                        except Exception:
                            continue
                        seat_events.append((ts, int(sm2.group(1))))
    pat_sid = re.compile(r'match_sid=1:(\d+)')
    for fp in sorted(glob.glob(os.path.join(ROOT, 'logs', 'auto_debug_202612*.log'))):
        m = re.search(r'(\d{8})\.log', os.path.basename(fp))
        if not m:
            continue
        try:
            d = time.strptime(m.group(1), '%Y%m%d')
        except Exception:
            continue
        for line in open(fp, encoding='utf-8', errors='replace'):
            if 'match_sid=1:' in line and line[:1] == '[':
                mm = pat_sid.search(line)
                if mm:
                    try:
                        hh, mi, ss = line[1:9].split(':')
                        ts = time.mktime((d.tm_year, d.tm_mon, d.tm_mday,
                                          int(hh), int(mi), int(ss), 0, 0, -1))
                        mode_events.append((ts, int(mm.group(1)), None))
                    except Exception:
                        pass
    ako_rows = []
    for f in sorted(glob.glob(os.path.join(ROOT, 'logs', 'ako_record_202612*.jsonl'))):
        for l in open(f, encoding='utf-8'):
            l = l.strip()
            if not l:
                continue
            try:
                d = json.loads(l)
            except Exception:
                continue
            ts = d.get('ts')
            if not ts:
                continue
            try:
                t = time.mktime(time.strptime(ts[:19], '%Y-%m-%d %H:%M:%S'))
            except Exception:
                continue
            ako_rows.append((t, int(d.get('my_seat') or 0)))
    ako_rows.sort(key=lambda x: x[0])
    mode_events.sort(key=lambda x: x[0])
    seat_events.sort(key=lambda x: x[0])
    mt = [e[0] for e in mode_events]
    stt = [e[0] for e in seat_events]
    ats = [x[0] for x in ako_rows]
    byuuid = {e[2]: e[1] for e in mode_events if e[2]}
    m200 = {}
    p200 = os.path.join(paipu_dir, 'my_200_games.json')
    if os.path.isfile(p200):
        for g in json.load(open(p200, encoding='utf-8')):
            m200[g.get('uuid')] = g.get('seat')

    def near_idx(ts_list, t0, lo, hi):
        i = bisect.bisect_left(ts_list, t0 + lo)
        if i < len(ts_list) and ts_list[i] <= t0 + hi:
            return i
        return None

    meta = {}
    for u in idx:
        info = idx[u]
        st, et = int(info['start_time']), int(info['end_time'])
        mets = []
        if u in byuuid:
            mets = [byuuid[u]]
        else:
            lo = bisect.bisect_left(mt, st - 60)
            hi = bisect.bisect_right(mt, st + 300)
            for k in range(lo, hi):
                mets.append(mode_events[k][1])
        seat = None
        i = near_idx(stt, st, -60, 300)
        if i is not None:
            seat = seat_events[i][1]
        if seat is None:
            lo = bisect.bisect_left(ats, st - 180)
            hi = bisect.bisect_right(ats, et + 180)
            if hi > lo:
                c = collections.Counter(x[1] for x in ako_rows[lo:hi])
                seat = c.most_common(1)[0][0]
        if seat is None and u in m200:
            seat = m200[u]
        meta[u] = {'start_time': st, 'end_time': et,
                   'modes': mets, 'seat': seat}
    return meta


def load_mjson(fp):
    return [json.loads(l) for l in open(fp, encoding='utf-8') if l.strip()]


def game_shape(evs):
    ks = [e for e in evs if e.get('type') == 'start_kyoku']
    has_south = any(e.get('bakaze') == 'S' for e in ks)
    return len(ks), has_south


def resolve_mode(meta_row, has_south):
    mets = list(meta_row.get('modes') or [])
    if not mets:
        return None
    if len(set(mets)) == 1:
        m = mets[0]
        if (m in SOUTH_MODES) != bool(has_south) and m == 9:
            return None
        return m
    for m in mets:
        if (m in SOUTH_MODES) == bool(has_south):
            return m
    return mets[0]


def rotate_events(evs, seat):
    out = []
    for e in evs:
        t = e.get('type')
        ev = dict(e)
        if t == 'start_kyoku':
            ev['oya'] = (int(e.get('oya', 0)) - seat) % 4
            ev['scores'] = [e['scores'][(seat + i) % 4] for i in range(4)]
            ev['tehais'] = [e['tehais'][(seat + i) % 4] for i in range(4)]
        elif t in ('tsumo', 'dahai', 'reach', 'reach_accepted', 'ankan', 'kakan'):
            ev['actor'] = (int(e.get('actor', 0)) - seat) % 4
        elif t in ('chi', 'pon', 'daiminkan'):
            ev['actor'] = (int(e.get('actor', 0)) - seat) % 4
            ev['target'] = (int(e.get('target', 0)) - seat) % 4
        elif t == 'hora':
            ev['actor'] = (int(e.get('actor', 0)) - seat) % 4
            ev['target'] = (int(e.get('target', 0)) - seat) % 4
            if isinstance(e.get('deltas'), list) and len(e['deltas']) == 4:
                ev['deltas'] = [e['deltas'][(seat + i) % 4] for i in range(4)]
        elif t == 'ryukyoku':
            if isinstance(e.get('deltas'), list) and len(e['deltas']) == 4:
                ev['deltas'] = [e['deltas'][(seat + i) % 4] for i in range(4)]
        out.append(ev)
    return out


class Tracker:
    def __init__(self):
        self.hands = [[] for _ in range(4)]
        self.melds = [[] for _ in range(4)]
        self.discards = [[] for _ in range(4)]
        self.riichi = [False] * 4
        self.reach_decl = [False] * 4
        self.tiles_left = 70
        self.oya = 0
        self.bakaze = 'E'
        self.kyoku = 1
        self.honba = 0
        self.scores = [25000] * 4
        self.my_turn = 0
        self.kyoku_idx = 0

    def snapshot(self):
        return {
            'hands': [list(h) for h in self.hands],
            'melds': [[{'tiles': list(m['tiles']), 'kind': m['kind']} for m in ms]
                      for ms in self.melds],
            'discards': [list(d) for d in self.discards],
            'riichi': list(self.riichi),
            'reach_decl': list(self.reach_decl),
            'tiles_left': self.tiles_left,
            'oya': self.oya,
            'bakaze': self.bakaze,
            'kyoku': self.kyoku,
            'honba': self.honba,
            'my_turn': self.my_turn,
            'scores': list(self.scores),
        }

    def update(self, ev):
        t = ev.get('type')
        a = ev.get('actor')
        if t == 'start_kyoku':
            self.hands = [[norm(x) for x in h] for h in ev['tehais']]
            self.melds = [[] for _ in range(4)]
            self.discards = [[] for _ in range(4)]
            self.riichi = [False] * 4
            self.reach_decl = [False] * 4
            self.tiles_left = 70
            self.oya = int(ev.get('oya', 0))
            self.bakaze = ev.get('bakaze', 'E')
            self.kyoku = int(ev.get('kyoku', 1))
            self.honba = int(ev.get('honba', 0))
            self.scores = [int(x) for x in ev.get('scores', [25000] * 4)]
            self.my_turn = 0
            self.kyoku_idx += 1
        elif t == 'tsumo':
            p = norm(ev.get('pai'))
            if p and p != '?':
                self.hands[a].append(p)
            self.tiles_left -= 1
        elif t == 'dahai':
            p = norm(ev.get('pai'))
            if p in self.hands[a]:
                self.hands[a].remove(p)
            self.discards[a].append(p)
            if a == 0:
                self.my_turn += 1
        elif t in ('chi', 'pon'):
            cons = [norm(x) for x in (ev.get('consumed') or [])]
            for x in cons:
                if x in self.hands[a]:
                    self.hands[a].remove(x)
            tile = norm(ev.get('pai'))
            self.melds[a].append({'tiles': cons + [tile], 'kind': t})
        elif t == 'daiminkan':
            cons = [norm(x) for x in (ev.get('consumed') or [])]
            for x in cons:
                if x in self.hands[a]:
                    self.hands[a].remove(x)
            tile = norm(ev.get('pai'))
            self.melds[a].append({'tiles': cons + [tile], 'kind': 'minkan'})
        elif t == 'ankan':
            cons = [norm(x) for x in (ev.get('consumed') or [])]
            for x in cons:
                if x in self.hands[a]:
                    self.hands[a].remove(x)
            self.melds[a].append({'tiles': cons, 'kind': 'ankan'})
        elif t == 'kakan':
            p = norm(ev.get('pai'))
            if p in self.hands[a]:
                self.hands[a].remove(p)
            up = False
            for m in self.melds[a]:
                if m['kind'] == 'pon' and norm(m['tiles'][0]) == p:
                    m['kind'] = 'kakan'
                    m['tiles'] = list(m['tiles']) + [p]
                    up = True
                    break
            if not up:
                self.melds[a].append({'tiles': [p, p, p, p], 'kind': 'kakan'})
        elif t == 'reach':
            self.reach_decl[a] = True
        elif t == 'reach_accepted':
            self.riichi[a] = True


def meld_equiv_tiles(melds):
    out = []
    desc = []
    for m in melds:
        tiles = list(m['tiles'])
        kind = m['kind']
        t3 = tiles[:3]
        out.extend(t3)
        if kind in ('ankan', 'minkan', 'kakan'):
            desc.append({'tiles': list(tiles), 'type': 'kan',
                         'is_ankan': kind == 'ankan'})
        elif kind == 'pon':
            desc.append({'tiles': list(tiles), 'type': 'pon'})
        else:
            desc.append({'tiles': list(tiles), 'type': 'chi'})
    return out, desc


def is_menzen(melds):
    return all(m['kind'] == 'ankan' for m in melds)


def round_wind_num(bakaze):
    return {'E': 1, 'S': 2, 'W': 3, 'N': 4}.get(bakaze, 1)


def seat_wind_num(seat_rel, oya_rel):
    return ((seat_rel - oya_rel) % 4) + 1


def ron_hitters(cand, snap):
    out = []
    rw = round_wind_num(snap['bakaze'])
    for j in range(1, 4):
        if cand in snap['discards'][j]:
            continue
        equiv, desc = meld_equiv_tiles(snap['melds'][j])
        tiles = list(snap['hands'][j]) + [cand] + equiv
        if len(tiles) != 14:
            continue
        try:
            detail = mac.YakuAnalyzer.analyze_yaku_detail(
                [to_mt(x) for x in tiles], winning_tile=to_mt(cand),
                is_menzen=is_menzen(snap['melds'][j]),
                is_richi=bool(snap['riichi'][j] or snap['reach_decl'][j]),
                is_tsumo=False, round_wind=rw,
                seat_wind=seat_wind_num(j, snap['oya']), melds=desc)
        except Exception:
            continue
        if detail.get('is_win_form') and (
                int(detail.get('total_han') or 0) > 0
                or int(detail.get('yakuman') or 0) > 0):
            out.append(j)
    return out


def load_engine(weights, device):
    import torch
    from model import Brain, DQN
    from engine import MortalEngine
    import mortal_pipe as mp
    torch.set_num_threads(4)
    st = torch.load(weights, map_location='cpu', weights_only=True)
    cfg = st.get('config') or {}
    ctl = cfg.get('control') or {}
    rs = cfg.get('resnet') or {}
    ver = int(ctl.get('version', 4))
    blocks = int(rs.get('num_blocks', 40))
    ch = int(rs.get('conv_channels', 192))
    brain = Brain(version=ver, num_blocks=blocks, conv_channels=ch).eval()
    dqn = DQN(version=ver).eval()
    brain.load_state_dict(st['mortal'])
    dqn.load_state_dict(st['current_dqn'])
    return MortalEngine(brain, dqn, is_oracle=False, version=ver, device=device,
                        enable_amp=(device.type == 'cuda'),
                        enable_quick_eval=False,
                        enable_rule_based_agari_guard=True, name='s42_audit')


def my_hand_value(hand13, melds, waits_tiles, rw, sw, is_richi, riichi_bonus):
    equiv, desc = meld_equiv_tiles(melds)
    menzen = is_menzen(melds)
    best = 0
    for wt in waits_tiles:
        tiles = list(hand13) + [wt] + equiv
        if len(tiles) != 14:
            continue
        try:
            detail = mac.YakuAnalyzer.analyze_yaku_detail(
                [to_mt(x) for x in tiles], winning_tile=to_mt(wt),
                is_menzen=menzen, is_richi=is_richi, is_tsumo=False,
                round_wind=rw, seat_wind=sw, melds=desc)
        except Exception:
            continue
        if not detail.get('is_win_form'):
            continue
        han = int(detail.get('total_han') or 0)
        if int(detail.get('yakuman') or 0) > 0:
            han = max(han, 13)
        if riichi_bonus and menzen and not is_richi:
            han += 1
        best = max(best, han)
    return best


def live_wait_tiles(waits_tiles, snap, my_hand13):
    seen = collections.Counter(my_hand13)
    for j in range(4):
        for t in snap['discards'][j]:
            seen[t] += 1
        for m in snap['melds'][j]:
            for t in m['tiles'][:3]:
                seen[t] += 1
    live = 0
    for t in waits_tiles:
        live += max(0, 4 - seen[t])
    return live


def analyze_game(evs, seat, eng, Bot, PS, meta_mode):
    revs = rotate_events(evs, seat)
    bot = Bot(eng, 0)
    ps = PS(0)
    ps.update(json.dumps({'type': 'start_game'}))
    tr = Tracker()
    fed = []
    cur = None
    last_dec = None
    after_dahai_dec = None
    decisions = []
    dealins = []
    kyoku_stats = []
    cur_kyoku = None

    def reach_tile_shadow(fed_seq):
        try:
            b = Bot(eng, 0)
            for e in fed_seq:
                b.react(json.dumps(e, ensure_ascii=False), can_act=False)
            r = b.react(json.dumps({'type': 'reach', 'actor': 0}), can_act=True)
            if not r:
                return None
            d = json.loads(r)
            if isinstance(d, dict) and d.get('type') == 'dahai':
                return norm(d.get('pai'))
        except Exception:
            return None
        return None

    for ev in revs:
        t = ev.get('type')
        a = ev.get('actor')
        if after_dahai_dec is not None and t != 'hora':
            after_dahai_dec = None
        if t in ('dahai', 'reach') and a == 0 and cur is not None:
            cur['snap'] = tr.snapshot()
        can_act = ((t == 'tsumo' and a == 0) or
                   (t in ('chi', 'pon', 'daiminkan') and a == 0))
        r = None
        try:
            r = bot.react(json.dumps(ev, ensure_ascii=False), can_act=can_act)
        except Exception:
            r = None
        fed.append(ev)
        if can_act:
            prop = None
            if r:
                try:
                    prop = json.loads(r)
                except Exception:
                    prop = None
            ptype = (prop or {}).get('type') if isinstance(prop, dict) else None
            dec = {'kind': 'meld' if t in ('chi', 'pon', 'daiminkan') else 'draw',
                   'trigger': t, 'prop_type': ptype,
                   's42_tile': None, 's42_reach': False, 'prop': prop}
            if isinstance(prop, dict):
                if ptype == 'dahai':
                    dec['s42_tile'] = norm(prop.get('pai'))
                elif ptype == 'reach':
                    dec['s42_reach'] = True
                    dec['s42_tile'] = reach_tile_shadow(fed)
            dec['tiles_left'] = tr.tiles_left
            dec['my_turn_next'] = tr.my_turn + 1
            dec['oya'] = tr.oya
            dec['bakaze'] = tr.bakaze
            dec['kyoku'] = tr.kyoku
            dec['honba'] = tr.honba
            dec['riichi_before'] = tr.riichi[0]
            dec['n_opp_riichi'] = sum(1 for j in range(1, 4)
                                      if tr.riichi[j] or tr.reach_decl[j])
            dec['n_melds'] = len(tr.melds[0])
            dec['menzen'] = is_menzen(tr.melds[0])
            cur = dec
        if t == 'reach' and a == 0 and cur is not None:
            cur['actual_riichi_ev'] = True
            cur['await_reach_dahai'] = True
        if t == 'dahai' and a == 0 and cur is not None:
            actual_tile = norm(ev.get('pai'))
            snap = cur.pop('snap', None) or tr.snapshot()
            act_riichi = bool(cur.get('actual_riichi_ev') or cur.get('await_reach_dahai'))
            cur['actual_tile'] = actual_tile
            cur['actual_riichi'] = act_riichi
            cur['snap'] = snap
            if cur.get('prop') is None:
                cur['state'] = 'no_prop'
            elif cur.get('s42_tile') is not None:
                cur['agree'] = (cur['s42_tile'] == actual_tile)
            decisions.append(cur)
            last_dec = cur
            after_dahai_dec = cur
            cur = None
        try:
            ps.update(json.dumps(ev, ensure_ascii=False))
        except Exception:
            pass
        if t == 'dahai' and a == 0 and last_dec is not None and '_my_shanten' not in last_dec:
            try:
                wmask = list(ps.waits or [])
                waits_tiles = [tile_name_idx(i) for i, v in enumerate(wmask) if v]
                last_dec['_my_shanten'] = int(ps.shanten)
                last_dec['_my_waits'] = waits_tiles
            except Exception:
                last_dec['_my_shanten'] = None
                last_dec['_my_waits'] = []
        tr.update(ev)
        if t == 'start_kyoku':
            cur_kyoku = {'kyoku': tr.kyoku, 'bakaze': tr.bakaze, 'honba': tr.honba,
                         'scores': list(tr.scores), 'my_reach': False,
                         'my_agari': 0, 'my_dealin': 0, 'tsumo_lost': 0,
                         'opp_reach': 0}
            kyoku_stats.append(cur_kyoku)
        if cur_kyoku is not None and t == 'reach_accepted':
            if a == 0:
                cur_kyoku['my_reach'] = True
            else:
                cur_kyoku['opp_reach'] += 1
        if cur_kyoku is not None and t == 'hora':
            ha = int(ev.get('actor', -1))
            ht = int(ev.get('target', -1))
            if ha == 0:
                cur_kyoku['my_agari'] += 1
                if cur_kyoku['my_reach']:
                    cur_kyoku['my_riichi_agari'] = cur_kyoku.get('my_riichi_agari', 0) + 1
            if ht == 0 and ha != 0:
                cur_kyoku['my_dealin'] += 1
            if ha != 0 and ha == ht:
                cur_kyoku['tsumo_lost'] += 1
        if t == 'hora' and int(ev.get('target', -1)) == 0 and int(ev.get('actor', -1)) != 0:
            dec = after_dahai_dec
            if dec is not None and dec.get('_dealin_recorded'):
                dec = None
            if dec is not None:
                dec['_dealin_recorded'] = True
                loss = 0
                dl = ev.get('deltas')
                if isinstance(dl, list) and len(dl) == 4:
                    loss = -int(dl[0])
                ronner = int(ev.get('actor'))
                snap = dec.get('snap') or {}
                waits_tiles = list(dec.get('_my_waits') or [])
                snap_after = tr.snapshot()
                info = {
                    'loss': loss, 'ronner': ronner,
                    'ronner_riichi': bool((snap.get('riichi') or [False] * 4)[ronner] or
                                          (snap.get('reach_decl') or [False] * 4)[ronner]),
                    'ronner_open_melds': len((snap.get('melds') or [[]] * 4)[ronner]),
                    'turn_no': dec.get('my_turn_next'),
                    'tiles_left': dec.get('tiles_left'),
                    'actual_tile': dec.get('actual_tile'),
                    's42_tile': dec.get('s42_tile'),
                    's42_same': (dec.get('s42_tile') == dec.get('actual_tile')) if dec.get('s42_tile') else None,
                    'my_waits': waits_tiles,
                    'my_shanten_after': dec.get('_my_shanten'),
                    'n_opp_riichi': dec.get('n_opp_riichi'),
                    'my_riichi_before': dec.get('riichi_before'),
                    'kyoku': dec.get('kyoku'),
                    'honba': dec.get('honba'),
                    'bakaze': dec.get('bakaze'),
                }
                if waits_tiles:
                    info['my_live_waits'] = live_wait_tiles(
                        waits_tiles, snap_after, snap_after['hands'][0])
                    info['my_max_han'] = my_hand_value(
                        snap_after['hands'][0], snap_after['melds'][0], waits_tiles,
                        round_wind_num(snap_after['bakaze']),
                        seat_wind_num(0, snap_after['oya']),
                        is_richi=bool(snap_after['riichi'][0]),
                        riichi_bonus=True)
                else:
                    info['my_live_waits'] = 0
                    info['my_max_han'] = 0
                if info['s42_tile'] and not info['s42_same']:
                    info['s42_tile_hitters'] = ron_hitters(info['s42_tile'], snap)
                else:
                    info['s42_tile_hitters'] = None
                info['actual_tile_hitters'] = ron_hitters(info['actual_tile'], snap) if info.get('actual_tile') else []
                dealins.append(info)
    return {
        'decisions': decisions,
        'dealins': dealins,
        'kyoku_stats': kyoku_stats,
    }


def final_scores_from_events(evs):
    scores = None
    deltas = [0, 0, 0, 0]
    applied = False
    for e in evs:
        t = e.get('type')
        if t == 'start_kyoku':
            scores = [int(x) for x in (e.get('scores') or [25000] * 4)]
            deltas = [0, 0, 0, 0]
            applied = False
        elif t == 'hora' and not applied:
            dl = e.get('deltas')
            if isinstance(dl, list) and len(dl) == 4:
                deltas = [int(x) for x in dl]
                applied = True
        elif t == 'ryukyoku' and not applied:
            dl = e.get('deltas')
            if isinstance(dl, list) and len(dl) == 4:
                deltas = [int(x) for x in dl]
                applied = True
    if scores is None:
        return None
    return [scores[i] + deltas[i] for i in range(4)]


def rank_of(scores):
    order = sorted(range(4), key=lambda i: (-scores[i], i))
    out = [0] * 4
    for pos, seat in enumerate(order):
        out[seat] = pos + 1
    return out


def room_bucket(mode, has_south):
    if mode is None:
        return '未知'
    return MODE_NAMES.get(mode, '模式%d' % mode)


def build_report(rows, decisions_agg, dealin_rows, unknown_meta, n_total, elapsed_s):
    lines = []
    lines.append('# 个人真实牌谱复盘体检报告（r67.76 完全体 S42）')
    lines.append('')
    lines.append('- 生成时间: %s' % time.strftime('%Y-%m-%d %H:%M:%S'))
    lines.append('- 数据源: logs/paipu（已解码 mjson 全明牌四家手牌 %d 局）' % n_total)
    lines.append('- 无法定位座位/房间的局: 座位未知 %d, 房间未知 %d（统计时不计入对应分房）' % (
        unknown_meta.get('seat', 0), unknown_meta.get('mode', 0)))
    lines.append('')
    lines.append('## 1. 分房真实对局大盘')
    lines.append('')
    buckets = ['金间四人南', '金间四人东', '银间四人东']
    others = [b for b in rows if b not in buckets and b not in ('未知', '__all__')]
    lines.append('| 房间 | 场数 | 均顺 | 1位 | 2位 | 3位 | 4位 | 和率 | 放铳率 | 被自摸率 | 立直后和率 | 对手立直/局 |')
    lines.append('|---|---|---|---|---|---|---|---|---|---|---|---|')

    def fmt_bucket(b, st):
        n = st['games']
        k = max(1, st['kyoku'])
        return ('| %s | %d | %.3f | %.1f%% | %.1f%% | %.1f%% | %.1f%% | %.1f%% | %.1f%% | %.1f%% | %s | %.2f |' % (
            b, n, st['avg_rank'],
            100.0 * st['rank'][1] / max(1, n), 100.0 * st['rank'][2] / max(1, n),
            100.0 * st['rank'][3] / max(1, n), 100.0 * st['rank'][4] / max(1, n),
            100.0 * st['agari'] / k, 100.0 * st['dealin'] / k,
            100.0 * st['tsumo_lost'] / k,
            ('%.1f%% (%d/%d)' % (100.0 * st['riichi_agari'] / max(1, st['my_riichi']),
                                 st['riichi_agari'], st['my_riichi'])) if st['my_riichi'] else '—',
            st['opp_riichi'] / max(1, st['kyoku'])))
    for b in buckets:
        if b in rows:
            lines.append(fmt_bucket(b, rows[b]))
    for b in sorted(others):
        lines.append(fmt_bucket(b, rows[b]))
    if '未知' in rows:
        lines.append(fmt_bucket('未知', rows['未知']))
    lines.append('')
    all_st = rows.get('__all__')
    if all_st:
        lines.append(fmt_bucket('全部', all_st))
        lines.append('')
    lines.append('说明: 和率/放铳率/被自摸率按「每局」计（和次数或放铳次数 ÷ 局数）；立直后和率 = 我立直局中我和了次数 ÷ 我立直次数；对手立直/局 = 三家立直宣言合计 ÷ 局数。')
    lines.append('')
    lines.append('## 2. 完全体 S42 复盘对比')
    lines.append('')
    a = decisions_agg
    lines.append('- 复盘的我的出牌决策点: %d 个（S42 给出推荐: %d 个；其中一致 %d 个 = %.1f%%）' % (
        a['total'], a['proposed'], a['agree'], 100.0 * a['agree'] / max(1, a['proposed'])))
    lines.append('')
    lines.append('| 场景 | 决策数 | 一致 | 一致率 |')
    lines.append('|---|---|---|---|')
    for key, name in (('all', '全部'), ('post_meld', '副露后补打'), ('late', '残山<=30（中终盘）'),
                      ('tenpai', '我打后听牌'), ('menzen', '门清打出')):
        s = a['by'].get(key, {'n': 0, 'agree': 0})
        lines.append('| %s | %d | %d | %.1f%% |' % (
            name, s['n'], s['agree'], 100.0 * s['agree'] / max(1, s['n'])))
    r = a['riichi']
    lines.append('')
    lines.append('- **立直抉择**: 实盘立直 %d 次、S42 主张立直 %d 次；两者同时立直 %d 次，S42 想立而实盘未立 %d 次，实盘立而 S42 不立 %d 次；立直抉择一致率 %.1f%%（%d/%d）' % (
        r['actual_reach'], r['s42_reach'], r['both'], r['s42_only'], r['actual_only'],
        100.0 * r['both_same'] / max(1, r['opps']), r['both_same'], r['opps']))
    d = a['dealins']
    lines.append('')
    lines.append('- **我方实际放铳（被荣和）%d 次**:' % d['total'])
    lines.append('  - S42 首选与实盘同牌（完全体 S42 也会点炮）: %d 次 (%.1f%%)' % (
        d['same'], 100.0 * d['same'] / max(1, d['total'])))
    lines.append('  - S42 会改打别的牌: %d 次 (%.1f%%)' % (
        d['changed'], 100.0 * d['changed'] / max(1, d['total'])))
    lines.append('    - 改打后无人可荣和（直接避开荣和）: %d 次（占改牌 %.1f%%, 占全部放铳 %.1f%%）' % (
        d['changed_avoid'], 100.0 * d['changed_avoid'] / max(1, d['changed']),
        100.0 * d['changed_avoid'] / max(1, d['total'])))
    lines.append('    - 改打后仍会被某家荣和: %d 次' % d['changed_still'])
    lines.append('  - S42 无推荐(强/无反应)的情况: %d 次' % d['no_prop'])
    if d.get('ron_sanity_n'):
        lines.append('  - 判定自检: 实盘放铳牌在四家明牌下判「可荣和」命中率 %d/%d（应为 100%%，差异来自持久振听/役种边界）' % (
            d['ron_sanity_hit'], d['ron_sanity_n']))
    lines.append('')
    lines.append('## 3. 完全体 S42 依然点炮的大炮分类（损失 ≥ 5200）')
    lines.append('')
    b = a['big']
    lines.append('满足条件（S42 首选=实盘同牌且损失≥5200）共 **%d** 次；类别占比:' % b['n'])
    lines.append('')
    lines.append('| 类别 | 次数 | 占比 |')
    lines.append('|---|---|---|')
    cat_names = [('A', 'A. 不可防早巡默听'), ('B', 'B. 我方立直后强制摸切'),
                 ('C', 'C. 好型有打点对日必攻'), ('D', 'D. 可优化的激进进攻或读牌盲区')]
    for k, name in cat_names:
        c = b['cats'].get(k, 0)
        lines.append('| %s | %d | %.1f%% |' % (name, c, 100.0 * c / max(1, b['n'])))
    lines.append('')
    lines.append('Top 15 大炮（按损失排序）:')
    lines.append('')
    lines.append('| # | 日期/局/局号 | 巡目 | 残山 | 损失 | 放铳家状态 | 我方(打后) | 打牌 | 类别 |')
    lines.append('|---|---|---|---|---|---|---|---|---|')
    for i, row in enumerate(dealin_rows[:15]):
        lines.append('| %d | %s | %d | %d | %d | %s | %s | %s | %s |' % (
            i + 1, row.get('label'), row.get('turn_no') or 0,
            row.get('tiles_left') if row.get('tiles_left') is not None else -1,
            row.get('loss', 0), row.get('ronner_state', ''),
            row.get('my_state', ''), row.get('actual_tile', ''), row.get('category', '')))
    lines.append('')
    lines.append('分类口径:')
    lines.append('- A 不可防早巡默听: 决策时无人立直，放铳家为门清默听(未立直)，且我方本局第 ≤5 次出牌。')
    lines.append('- B 我方立直后强制摸切: 我方立直已被接受，此张为立直后强制摸切的牌。')
    lines.append('- C 好型有打点对日必攻: 决策时至少一家对手已立直，我方打后听牌(shanten=0)、待牌型宽/活张≥4、且含立直预期最大番数≥2。')
    lines.append('- D 可优化的激进进攻或读牌盲区: 其余（无立直信号的默听/副露读牌失误、非听牌硬推危险牌、或在对手立直下既不成好型也无打点的硬攻）。')
    lines.append('')
    lines.append('- 总耗时: %.1fs' % elapsed_s)
    return '\n'.join(lines) + '\n'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--paipu', default=os.path.join(ROOT, 'logs', 'paipu'))
    ap.add_argument('--mjai', default=os.path.join(ROOT, 'logs', 'paipu', 'mjai'))
    ap.add_argument('--weights', default=os.path.join(MORTAL, 'weights', 's42-inference.pth'))
    ap.add_argument('--out-md', default=os.path.join(MORTAL, 'eval', 'my_paipu_audit_report.md'))
    ap.add_argument('--out-json', default=os.path.join(MORTAL, 'eval', 'my_paipu_audit.json'))
    ap.add_argument('--device', default='cuda')
    ap.add_argument('--no-decode', action='store_true')
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--skip-s42', action='store_true')
    args = ap.parse_args()
    t0 = time.time()
    set_below_normal()
    if not args.no_decode:
        decode_paipu(args.paipu, args.mjai)
    meta = build_meta(args.paipu)
    files = sorted(glob.glob(os.path.join(args.mjai, '*.mjson')))
    if args.limit:
        files = files[:args.limit]
    print('games to audit:', len(files), flush=True)

    import torch
    from libriichi.mjai import Bot
    from libriichi.state import PlayerState
    dev = torch.device(args.device if (args.device != 'cuda' or torch.cuda.is_available()) else 'cpu')
    eng = None
    if not args.skip_s42:
        print('loading S42...', flush=True)
        eng = load_engine(args.weights, dev)
        print('S42 loaded on', dev, flush=True)

    rows = collections.OrderedDict()
    rows['__all__'] = collections.Counter()
    unknown = collections.Counter()
    decision_agg = collections.Counter()
    agg_by = collections.defaultdict(lambda: {'n': 0, 'agree': 0})
    riichi_agg = collections.Counter()
    dealin_agg = collections.Counter()
    big_cats = collections.Counter()
    big_rows = []
    dealin_detail = []
    per_game = []
    n_done = 0
    for fp in files:
        u = os.path.basename(fp)[:-6]
        evs = load_mjson(fp)
        if not evs:
            continue
        nk, has_s = game_shape(evs)
        mr = meta.get(u) or {}
        seat = mr.get('seat')
        mode = resolve_mode(mr, has_s)
        if seat is None:
            unknown['seat'] += 1
        if mode is None:
            unknown['mode'] += 1
        final = final_scores_from_events(evs)
        if final is None or len(final) != 4:
            continue
        rk = rank_of(final)
        my_rank = rk[seat] if seat is not None else None
        bucket = room_bucket(mode, has_s)
        st = rows.get(bucket)
        if st is None:
            st = rows[bucket] = collections.Counter()
            st['rank'] = collections.Counter()
        st['games'] += 1
        st['kyoku'] += nk
        if my_rank:
            st['rank'][my_rank] += 1
        for e in evs:
            t = e.get('type')
            if seat is not None and t == 'hora':
                ha = (int(e.get('actor', -1)) - seat) % 4
                ht = (int(e.get('target', -1)) - seat) % 4
                if ha == 0:
                    st['agari'] += 1
                if ht == 0 and ha != 0:
                    st['dealin'] += 1
                if ha != 0 and ha == ht:
                    st['tsumo_lost'] += 1
            if seat is not None and t == 'reach_accepted':
                a = (int(e.get('actor', -1)) - seat) % 4
                if a == 0:
                    st['my_riichi'] += 1
                else:
                    st['opp_riichi'] += 1
        if seat is not None:
            cur_my_reach = False
            for e in evs:
                t = e.get('type')
                if t == 'start_kyoku':
                    cur_my_reach = False
                elif t == 'reach_accepted' and ((int(e.get('actor', -1)) - seat) % 4) == 0:
                    cur_my_reach = True
                elif t == 'hora' and ((int(e.get('actor', -1)) - seat) % 4) == 0:
                    if cur_my_reach:
                        st['riichi_agari'] += 1
        allst = rows['__all__']
        allst['games'] += 0
        per_game.append({'uuid': u, 'bucket': bucket, 'mode': mode, 'seat': seat,
                         'rank': my_rank, 'final': final, 'kyoku': nk, 'has_south': has_s})
        if seat is None or eng is None:
            continue
        res = analyze_game(evs, seat, eng, Bot, PlayerState, mode)
        n_done += 1
        # aggregate decisions
        for dec in res['decisions']:
            if dec.get('state') == 'no_prop' or dec.get('prop') is None:
                if dec.get('s42_tile') is None and not dec.get('s42_reach'):
                    decision_agg['nop'] += 1
                    dealin_agg['no_prop_unused'] += 0
                    continue
            proposal_ok = (dec.get('s42_tile') is not None) or dec.get('s42_reach')
            decision_agg['total'] += 1
            if proposal_ok:
                decision_agg['proposed'] += 1
                ag = 1 if dec.get('agree') else 0
                decision_agg['agree'] += ag
                agg_by['all']['n'] += 1
                agg_by['all']['agree'] += ag
                if dec.get('kind') == 'meld':
                    agg_by['post_meld']['n'] += 1
                    agg_by['post_meld']['agree'] += ag
                if dec.get('tiles_left') is not None and dec['tiles_left'] <= 30:
                    agg_by['late']['n'] += 1
                    agg_by['late']['agree'] += ag
                if dec.get('_my_shanten') == 0:
                    agg_by['tenpai']['n'] += 1
                    agg_by['tenpai']['agree'] += ag
                if dec.get('menzen'):
                    agg_by['menzen']['n'] += 1
                    agg_by['menzen']['agree'] += ag
                if dec.get('actual_riichi'):
                    riichi_agg['actual_reach'] += 1
                if dec.get('s42_reach'):
                    riichi_agg['s42_reach'] += 1
                if dec.get('actual_riichi') and dec.get('s42_reach'):
                    riichi_agg['both'] += 1
                if (dec.get('actual_riichi') or dec.get('s42_reach')):
                    riichi_agg['opps'] += 1
                    riichi_agg['both_same'] += 1 if (bool(dec.get('actual_riichi')) == bool(dec.get('s42_reach'))) else 0
                if dec.get('s42_reach') and not dec.get('actual_riichi'):
                    riichi_agg['s42_only'] += 1
                if dec.get('actual_riichi') and not dec.get('s42_reach'):
                    riichi_agg['actual_only'] += 1
        # dealins
        for dl in res['dealins']:
            dl['uuid'] = u
            dl['start_time'] = mr.get('start_time')
            dl['mode_name'] = bucket
            dealin_agg['total'] += 1
            at = dl.get('actual_tile')
            if dl.get('actual_tile_hitters') is not None:
                dealin_agg['ron_sanity_n'] += 1
                if dl.get('ronner') in dl.get('actual_tile_hitters'):
                    dealin_agg['ron_sanity_hit'] += 1
            s42t = dl.get('s42_tile')
            if s42t is None:
                dealin_agg['no_prop'] += 1
                same = None
            elif s42t == at:
                dealin_agg['same'] += 1
                same = True
            else:
                dealin_agg['changed'] += 1
                same = False
                hits = dl.get('s42_tile_hitters')
                if hits is None:
                    hits = ron_hitters(s42t, dl.get('snap') or {})
                    dl['s42_tile_hitters'] = hits
                if not hits:
                    dealin_agg['changed_avoid'] += 1
                else:
                    dealin_agg['changed_still'] += 1
            if same:
                turn_no = dl.get('turn_no') or 0
                riichi_before = bool(dl.get('my_riichi_before'))
                ronner_riichi = bool(dl.get('ronner_riichi'))
                n_opp_riichi = int(dl.get('n_opp_riichi') or 0)
                shanten_after = dl.get('my_shanten_after')
                live = int(dl.get('my_live_waits') or 0)
                maxhan = int(dl.get('my_max_han') or 0)
                waits_tiles = dl.get('my_waits') or []
                if riichi_before:
                    cat = 'B'
                elif (n_opp_riichi == 0) and (not ronner_riichi) and (dl.get('ronner_open_melds') or 0) == 0 and turn_no <= 5:
                    cat = 'A'
                elif (n_opp_riichi > 0) and shanten_after == 0 and (live >= 4 or len(waits_tiles) >= 2) and maxhan >= 2:
                    cat = 'C'
                else:
                    cat = 'D'
                if int(dl.get('loss') or 0) >= 5200:
                    big_cats[cat] += 1
                    big_rows.append(dict(dl, category=cat))
            dealin_detail.append(dict(dl))
        if n_done % 10 == 0:
            print('audited %d/%d (decisions=%d dealins=%d)' % (
                n_done, len(files), decision_agg.get('total', 0), dealin_agg.get('total', 0)),
                flush=True)
    # finalize stats rows
    out_rows = collections.OrderedDict()
    for b, st in rows.items():
        if b == '__all__':
            continue
        n = st['games']
        k = st['kyoku']
        out_rows[b] = {
            'games': n, 'kyoku': k,
            'rank': {r: st['rank'][r] for r in (1, 2, 3, 4)},
            'avg_rank': sum(r * st['rank'][r] for r in (1, 2, 3, 4)) / max(1, n),
            'agari': st['agari'], 'dealin': st['dealin'], 'tsumo_lost': st['tsumo_lost'],
            'my_riichi': st['my_riichi'], 'riichi_agari': st['riichi_agari'],
            'opp_riichi': st['opp_riichi'],
        }
    tot = collections.Counter()
    tot['rank'] = collections.Counter()
    for b, st in rows.items():
        if b == '__all__':
            continue
        for k in ('games', 'kyoku', 'agari', 'dealin', 'tsumo_lost', 'my_riichi', 'riichi_agari', 'opp_riichi'):
            tot[k] += st.get(k, 0)
        for r in (1, 2, 3, 4):
            tot['rank'][r] += st['rank'][r]
    n = tot['games']
    kk = max(1, tot['kyoku'])
    out_rows['__all__'] = {
        'games': n, 'kyoku': kk,
        'rank': {r: tot['rank'][r] for r in (1, 2, 3, 4)},
        'avg_rank': sum(r * tot['rank'][r] for r in (1, 2, 3, 4)) / max(1, n),
        'agari': tot['agari'], 'dealin': tot['dealin'], 'tsumo_lost': tot['tsumo_lost'],
        'my_riichi': tot['my_riichi'], 'riichi_agari': tot['riichi_agari'],
        'opp_riichi': tot['opp_riichi'],
    }
    big_sorted = sorted(big_rows, key=lambda x: -int(x.get('loss') or 0))
    def label_row(r):
        ts = r.get('start_time')
        date = time.strftime('%m-%d %H:%M', time.localtime(ts)) if ts else '?'
        return '%s / 局%d' % (date, r.get('kyoku') or 0)
    for r in big_sorted:
        r['label'] = label_row(r)
        rs = []
        if r.get('ronner_riichi'):
            rs.append('立直')
        else:
            rs.append('门清默听' if (r.get('ronner_open_melds') == 0) else '副露(%d)' % (r.get('ronner_open_melds') or 0))
        r['ronner_state'] = ' / '.join(rs)
        w = r.get('my_waits') or []
        ms = []
        if r.get('my_riichi_before'):
            ms.append('立直中')
        if r.get('my_shanten_after') is not None:
            ms.append('shanten=%s' % r['my_shanten_after'])
        if w:
            ms.append('听' + ','.join(w[:4]) + ('+' if len(w) > 4 else ''))
        ms.append('活%d 番%d' % (r.get('my_live_waits') or 0, r.get('my_max_han') or 0))
        r['my_state'] = ' '.join(ms)
    dec_agg = {
        'total': decision_agg.get('total', 0),
        'proposed': decision_agg.get('proposed', 0),
        'agree': decision_agg.get('agree', 0),
        'by': {k: dict(v) for k, v in agg_by.items()},
        'riichi': {k: riichi_agg.get(k, 0) for k in
                   ('actual_reach', 's42_reach', 'both', 's42_only', 'actual_only', 'opps', 'both_same')},
        'dealins': {k: dealin_agg.get(k, 0) for k in
                    ('total', 'same', 'changed', 'changed_avoid', 'changed_still', 'no_prop',
                     'ron_sanity_n', 'ron_sanity_hit')},
        'big': {'n': len(big_rows), 'cats': {c: big_cats.get(c, 0) for c in 'ABCD'}},
    }
    elapsed = time.time() - t0
    md = build_report(out_rows, dec_agg, big_sorted, unknown, len(files), elapsed)
    os.makedirs(os.path.dirname(args.out_md), exist_ok=True)
    with open(args.out_md, 'w', encoding='utf-8') as f:
        f.write(md)
    raw = {
        'generated': time.strftime('%Y-%m-%d %H:%M:%S'),
        'games_total': len(files),
        'audited_games': n_done,
        'unknown': dict(unknown),
        'rooms': out_rows,
        'decisions': dec_agg,
        'dealins': dealin_detail,
        'big_cats': dict(big_cats),
        'big_top': big_sorted[:30],
        'elapsed_s': round(elapsed, 1),
    }
    with open(args.out_json, 'w', encoding='utf-8') as f:
        json.dump(raw, f, ensure_ascii=False, indent=1, default=str)
    print('report saved', args.out_md, 'json saved', args.out_json, flush=True)
    print('AUDIT_DONE games=%d audited=%d decisions=%d agree=%.1f%% dealins=%d big=%d elapsed=%.0fs' % (
        len(files), n_done, dec_agg['proposed'],
        100.0 * dec_agg['agree'] / max(1, dec_agg['proposed']),
        dec_agg['dealins']['total'], len(big_rows), elapsed), flush=True)


if __name__ == '__main__':
    main()

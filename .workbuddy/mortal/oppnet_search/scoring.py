import math

import base as B
from mahjong_analyzer_complete import YakuAnalyzer, MahjongTile

DORA_NEXT = {}
for _s in range(3):
    for _v in range(9):
        DORA_NEXT[_s * 9 + _v] = _s * 9 + ((_v + 1) % 9)
for _v in range(4):
    DORA_NEXT[27 + _v] = 27 + ((_v + 1) % 4)
for _v in range(3):
    DORA_NEXT[31 + _v] = 31 + ((_v + 1) % 3)
RW = {'E': 1, 'S': 2, 'W': 3, 'N': 4}
TSUMO_ADD8 = False
KAN_STD = False


def mj(b):
    b = int(b)
    if b < 27:
        return MahjongTile('m' if b < 9 else 'p' if b < 18 else 's', b % 9 + 1)
    return MahjongTile('honor', b - 26)


def red_count_of(tiles):
    seen = set()
    for t in tiles or []:
        if isinstance(t, str) and t in B.TID:
            if B.TID[t] >= 34:
                seen.add(B.base_of(B.TID[t]))
    return len(seen)


def hand_points(tehai, akas, chis, pons, minkans, ankans, meld_red, win, win_red,
                is_ron, flags, doras, uras, round_wind, seat_wind, is_dealer):
    tehai = [int(x) for x in tehai]
    eq = list(tehai)
    actual = list(tehai)
    melds = []
    for c in chis:
        for v in (int(c), int(c) + 1, int(c) + 2):
            eq[v] += 1
            actual[v] += 1
        melds.append({'tiles': [mj(int(c) + k) for k in range(3)], 'type': 'chi', 'is_ankan': False})
    for p in pons:
        p = int(p)
        for _ in range(3):
            eq[p] += 1
            actual[p] += 1
        melds.append({'tiles': [mj(p)] * 3, 'type': 'pon', 'is_ankan': False})
    for k in minkans:
        k = int(k)
        for _ in range(3):
            eq[k] += 1
        actual[k] += 4
        melds.append({'tiles': [mj(k)] * 4, 'type': 'kan', 'is_ankan': False})
    for k in ankans:
        k = int(k)
        for _ in range(3):
            eq[k] += 1
        actual[k] += 4
        melds.append({'tiles': [mj(k)] * 4, 'type': 'kan', 'is_ankan': True})
    eq[win] += 1
    actual[win] += 1
    menzen = len(chis) + len(pons) + len(minkans) == 0
    tiles = []
    for b, c in enumerate(eq):
        if c > 0:
            tiles.extend([mj(b)] * c)
    ctx = {
        'is_ippatsu': bool(flags.get('ippatsu')),
        'is_rinshan': bool(flags.get('rinshan')),
        'is_chankan': bool(flags.get('chankan')),
        'is_haitei': bool(flags.get('haitei')),
        'is_houtei': bool(flags.get('houtei')),
        'is_tenhou': bool(flags.get('tenhou')),
        'is_chiihou': bool(flags.get('chiihou')),
        'kan_count': len(minkans) + len(ankans),
        'is_dealer': bool(is_dealer),
    }
    try:
        detail = YakuAnalyzer.analyze_yaku_detail(
            tiles, winning_tile=mj(win), is_menzen=menzen,
            is_richi=bool(flags.get('riichi')), is_tsumo=not is_ron,
            round_wind=int(round_wind), seat_wind=int(seat_wind), melds=melds, context=ctx)
    except Exception:
        return None
    if not detail.get('is_win_form'):
        return None
    han = int(detail.get('total_han') or 0)
    yak = int(detail.get('yakuman') or 0)
    fu = detail.get('fu')
    if yak > 0 and fu is None:
        fu = 30
    fd = detail.get('fu_detail') or []
    if (not is_ron) and yak <= 0 and fd and (TSUMO_ADD8 or KAN_STD):
        raw = 0
        for nm, v in fd:
            if nm == '自摸':
                v = v + 8 if TSUMO_ADD8 else v
            elif '杠' in nm and KAN_STD:
                t = nm[2:]
                if nm.startswith('暗'):
                    v = 32 if len(t) == 1 or t[0] in '19' else 24
                else:
                    v = 16
            raw += v
        fu = YakuAnalyzer._finalize_fu(raw, detail.get('names') or [], True, menzen)
    if (han <= 0 and yak <= 0) or fu is None:
        return None
    dora = 0
    for ind in list(doras) + list(uras):
        dora += actual[DORA_NEXT.get(int(ind), 0)]
    reds = int(sum(1 for x in akas if x)) + int(meld_red) + (1 if win_red else 0)
    if flags.get('double_riichi') and flags.get('riichi'):
        han += 1
    total_han = han + (0 if yak > 0 else dora + reds)
    sc = YakuAnalyzer.score(total_han, int(fu), is_dealer=bool(is_dealer),
                            is_tsumo=not is_ron, yakuman=yak)
    return {'han': total_han, 'fu': int(fu), 'yakuman': yak,
            'ron': int(sc.get('ron') or 0), 'tsumo_dealer': int(sc.get('tsumo_dealer') or 0),
            'tsumo_non': int(sc.get('tsumo_non') or 0), 'base': int(sc.get('base') or 0),
            'names': list(detail.get('names') or [])}


def deltas_from_points(pt, actor, target, is_ron, is_dealer, oya, honba, kyotaku):
    d = [0] * 4
    hb = int(honba)
    if is_ron:
        pay = pt['ron'] + 300 * hb
        d[target] -= pay
        d[actor] += pay + 1000 * int(kyotaku)
    elif is_dealer:
        each = pt['tsumo_dealer'] + 100 * hb
        for p in range(4):
            if p == actor:
                d[p] += each * 3 + 1000 * int(kyotaku)
            else:
                d[p] -= each
    else:
        d[oya] -= pt['tsumo_dealer'] + 100 * hb
        for p in range(4):
            if p != actor and p != oya:
                d[p] -= pt['tsumo_non'] + 100 * hb
        d[actor] += pt['tsumo_dealer'] + 2 * pt['tsumo_non'] + 300 * hb + 1000 * int(kyotaku)
    return d


class KyokuInfo:
    def __init__(self):
        self.reset()

    def reset(self):
        self.bakaze = 'E'
        self.kyoku = 1
        self.honba = 0
        self.kyotaku = 0
        self.oya = 0
        self.scores = [25000] * 4
        self.riichi_acc = [False] * 4
        self.riichi_decl = [False] * 4
        self.double_riichi = [False] * 4
        self.ippatsu = [False] * 4
        self.can_w = [True] * 4
        self.doras = []
        self.tiles_left = 70
        self.calls = 0
        self.rinshan_next = False
        self.rinshan = False
        self.chankan_next = False
        self.meld_red = [0] * 4
        self.rivers = [[] for _ in range(4)]
        self.reach_dahai_idx = [-1] * 4
        self.decl_idx = [-1] * 4
        self.melds = [0] * 4
        self.kans = [0] * 4
        self.last_dahai_idx = -1
        self.last_tsumo_actor = -1
        self.public = [0] * 34

    def add_public(self, pai):
        if pai in B.TID and B.TID[pai] < 37:
            self.public[B.base_of(B.TID[pai])] += 1

    def clone(self):
        import copy
        return copy.deepcopy(self)

    def stage(self):
        return B.BAVAZE_IDX[self.bakaze] + int(self.kyoku) - 1

    def update(self, ev, idx):
        t = ev.get('type')
        if t == 'start_kyoku':
            self.reset()
            self.bakaze = ev.get('bakaze', 'E')
            self.kyoku = int(ev.get('kyoku', 1))
            self.honba = int(ev.get('honba', 0))
            self.kyotaku = int(ev.get('kyotaku', 0))
            self.oya = int(ev.get('oya', 0))
            self.scores = [int(x) for x in (ev.get('scores') or [25000] * 4)]
            dm = ev.get('dora_marker')
            if dm in B.TID:
                self.doras.append(B.base_of(B.TID[dm]))
                self.add_public(dm)
        elif t == 'tsumo':
            if not self.rinshan_next:
                self.tiles_left -= 1
            a = int(ev['actor'])
            self.rinshan = self.rinshan_next
            self.rinshan_next = False
            self.last_tsumo_actor = a
        elif t == 'dahai':
            a = int(ev['actor'])
            pai = ev.get('pai')
            self.last_dahai_idx = idx
            self.add_public(pai)
            if pai in B.TID and B.TID[pai] < 37:
                self.rivers[a].append((idx, B.base_of(B.TID[pai])))
            if self.riichi_decl[a] and not self.riichi_acc[a]:
                self.decl_idx[a] = idx
            self.ippatsu[a] = False
            self.can_w[a] = False
            self.chankan_next = False
            self.rinshan = False
        elif t == 'reach':
            a = int(ev['actor'])
            self.riichi_decl[a] = True
            self.double_riichi[a] = self.can_w[a]
        elif t == 'reach_accepted':
            a = int(ev['actor'])
            self.riichi_acc[a] = True
            self.scores[a] -= 1000
            self.kyotaku += 1
            self.ippatsu[a] = True
            self.reach_dahai_idx[a] = self.decl_idx[a]
        elif t in ('chi', 'pon', 'daiminkan'):
            a = int(ev['actor'])
            self.calls += 1
            self.ippatsu = [False] * 4
            self.can_w = [False] * 4
            self.meld_red[a] += red_count_of(ev.get('consumed')) + red_count_of([ev.get('pai')])
            for x in (ev.get('consumed') or []) + [ev.get('pai')]:
                self.add_public(x)
            if t == 'daiminkan':
                self.kans[a] += 1
                self.rinshan_next = True
            self.melds[a] += 1
        elif t == 'ankan':
            a = int(ev['actor'])
            self.calls += 1
            self.ippatsu = [False] * 4
            self.can_w = [False] * 4
            self.meld_red[a] += red_count_of(ev.get('consumed'))
            for x in (ev.get('consumed') or []):
                self.add_public(x)
            self.kans[a] += 1
            self.melds[a] += 1
            self.rinshan_next = True
        elif t == 'kakan':
            a = int(ev['actor'])
            self.calls += 1
            self.ippatsu = [False] * 4
            self.can_w = [False] * 4
            self.meld_red[a] += red_count_of([ev.get('pai')])
            self.add_public(ev.get('pai'))
            self.rinshan_next = True
            self.chankan_next = True
        elif t == 'dora':
            dm = ev.get('dora_marker')
            if dm in B.TID:
                self.doras.append(B.base_of(B.TID[dm]))
                self.add_public(dm)

    def safe_sets(self):
        out = [set() for _ in range(4)]
        for p in range(4):
            out[p] |= set(b for _, b in self.rivers[p])
            if self.riichi_acc[p] and self.reach_dahai_idx[p] >= 0:
                lim = self.reach_dahai_idx[p]
                for q in range(4):
                    if q == p:
                        continue
                    for idx, b in self.rivers[q]:
                        if idx > lim:
                            out[p].add(b)
        return out

    def win_flags(self, actor, is_ron):
        return {
            'riichi': self.riichi_acc[actor],
            'double_riichi': self.double_riichi[actor],
            'ippatsu': self.ippatsu[actor],
            'haitei': (not is_ron) and self.tiles_left == 0,
            'houtei': is_ron and self.tiles_left == 0,
            'rinshan': (not is_ron) and self.rinshan,
            'chankan': is_ron and self.chankan_next,
            'tenhou': (not is_ron) and self.can_w[actor] and actor == self.oya,
            'chiihou': (not is_ron) and self.can_w[actor] and actor != self.oya,
        }

    def score_hora(self, st, actor, target, pai, uras=()):
        is_ron = actor != target
        win = B.base_of(B.TID[pai]) if pai in B.TID else None
        if win is None:
            return None
        win_red = pai in B.TID and B.TID[pai] >= 34
        flags = self.win_flags(actor, is_ron)
        if flags['tenhou'] or flags['chiihou']:
            oya = actor == self.oya
            d = [0] * 4
            if oya:
                for p in range(4):
                    if p != actor:
                        d[p] -= 16000
            else:
                d[self.oya] -= 16000
                for p in range(4):
                    if p != actor and p != self.oya:
                        d[p] -= 8000
            d[actor] = (48000 if oya else 32000) + 1000 * self.kyotaku
            return {'han': 13, 'fu': 30, 'yakuman': 1,
                    'names': ['天和' if oya else '地和'], 'deltas': d}
        tehai = [int(x) for x in st.tehai]
        if not is_ron:
            if tehai[win] <= 0:
                return None
            tehai[win] -= 1
        pt = hand_points(tehai, st.akas_in_hand, st.chis, st.pons, st.minkans,
                         st.ankans, self.meld_red[actor], win, win_red and is_ron, is_ron,
                         flags, self.doras, uras, RW[self.bakaze],
                         ((actor - self.oya) % 4) + 1, actor == self.oya)
        if pt is None:
            return None
        pt['deltas'] = deltas_from_points(pt, actor, target, is_ron, actor == self.oya,
                                          self.oya, self.honba, self.kyotaku)
        return pt

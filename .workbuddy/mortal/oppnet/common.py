import gzip
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
MORTAL = os.path.join(ROOT, '.workbuddy', 'mortal')
CACHE = os.path.join(HERE, 'cache')
TRAIN_DIR = os.path.join(CACHE, 'train')
VAL_DIR = os.path.join(CACHE, 'val')
META_DIR = os.path.join(HERE, 'meta')

TILES = [
    '1m', '2m', '3m', '4m', '5m', '6m', '7m', '8m', '9m',
    '1p', '2p', '3p', '4p', '5p', '6p', '7p', '8p', '9p',
    '1s', '2s', '3s', '4s', '5s', '6s', '7s', '8s', '9s',
    'E', 'S', 'W', 'N', 'P', 'F', 'C',
    '5mr', '5pr', '5sr',
    '?',
]
TID = {s: i for i, s in enumerate(TILES)}
AKA_BASE = {34: 4, 35: 13, 36: 22}
BASE_OF = {i: i for i in range(34)}
BASE_OF.update(AKA_BASE)
HONOR_NAMES = {'E': 1, 'S': 2, 'W': 3, 'N': 4, 'P': 5, 'F': 6, 'C': 7}
WIND_NUM = {'E': 1, 'S': 2, 'W': 3, 'N': 4}


def base_of_tile(t):
    return BASE_OF[int(t)]


def tile_id_of_char(s):
    return TID[s]


def canonicalize_events(evs):
    out = []
    for i, e in enumerate(evs):
        if not isinstance(e, dict):
            continue
        e = {k: v for k, v in e.items() if k != 'meta'}
        t = e.get('type')
        if t == 'start_kyoku':
            th = [list(x) for x in (e.get('tehais') or [])]
            oya = int(e.get('oya', 0))
            if len(th) == 4 and len(th[oya]) == 14:
                nxt = None
                for k in range(i + 1, min(i + 8, len(evs))):
                    if isinstance(evs[k], dict) and evs[k].get('type') in (
                            'dahai', 'reach', 'ryukyoku', 'hora', 'end_kyoku'):
                        nxt = evs[k]
                        break
                drawn = None
                if nxt is not None and nxt.get('type') == 'dahai' and \
                        int(nxt.get('actor', -1)) == oya and nxt.get('tsumogiri'):
                    drawn = nxt.get('pai')
                if drawn not in th[oya]:
                    drawn = th[oya][-1]
                th[oya].remove(drawn)
                e2 = dict(e)
                e2['tehais'] = th
                out.append(e2)
                out.append({'type': 'tsumo', 'actor': oya, 'pai': drawn})
                continue
            out.append(e)
            continue
        if t == 'kakan':
            a = int(e.get('actor', -1))
            pai = e.get('pai')
            tb = BASE_OF.get(TID[pai], -1) if pai in TID else -1
            has_pon = False
            for x in reversed(out):
                if x.get('type') == 'start_kyoku':
                    break
                if x.get('type') == 'pon' and int(x.get('actor', -1)) == a:
                    pp = x.get('pai')
                    if pp in TID and BASE_OF.get(TID[pp], -1) == tb:
                        has_pon = True
                        break
            if not has_pon:
                pd = pai[:-1] if isinstance(pai, str) and pai.endswith('r') else pai
                out.append({'type': 'ankan', 'actor': a,
                            'consumed': [pai, pd, pd, pd]})
            else:
                ee = dict(e)
                if not ee.get('consumed'):
                    ee['consumed'] = [pai, pai, pai]
                out.append(ee)
            continue
        if t == 'ankan':
            a = int(e.get('actor', -1))
            cons = e.get('consumed') or []
            tile = cons[0] if cons else None
            has_pon = False
            tb = BASE_OF.get(TID[tile], -1) if tile in TID else -1
            for x in reversed(out):
                if x.get('type') == 'start_kyoku':
                    break
                if x.get('type') == 'pon' and int(x.get('actor', -1)) == a:
                    pp = x.get('pai')
                    if pp in TID and BASE_OF.get(TID[pp], -1) == tb:
                        has_pon = True
                        break
            if has_pon and tile is not None:
                out.append({'type': 'kakan', 'actor': a, 'pai': tile,
                            'consumed': [tile, tile, tile]})
            else:
                out.append(e)
            continue
        if t == 'daiminkan' and not e.get('consumed'):
            e = dict(e)
            p = e.get('pai')
            e['consumed'] = [p, p, p]
        out.append(e)
    return out


def read_canonical_game(path):
    evs = []
    with open(path, 'rt', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line:
                evs.append(json.loads(line))
    return evs


def hand_tiles_from_state(state):
    th = state.tehai
    ak = state.akas_in_hand
    base = [int(x) for x in th]
    red = [False, False, False]
    for i in range(3):
        if ak[i]:
            red[i] = True
    return base, red


def meld_lists_from_state(state):
    chis = [int(x) for x in state.chis]
    pons = [int(x) for x in state.pons]
    minkans = [int(x) for x in state.minkans]
    ankans = [int(x) for x in state.ankans]
    return chis, pons, minkans, ankans


def mahjong_tile_from_base(b):
    if b < 27:
        suit = 'm' if b < 9 else 'p' if b < 18 else 's'
        val = b % 9 + 1
        return suit, val
    return 'honor', b - 26

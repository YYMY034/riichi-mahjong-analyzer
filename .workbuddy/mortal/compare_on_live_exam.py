import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'lib'))
sys.path.insert(0, os.path.join(HERE, 'vendored'))

import torch
from model import Brain, DQN
from engine import MortalEngine
from libriichi.mjai import Bot

TYPES = ('dahai', 'reach', 'pon', 'chi', 'daiminkan', 'ankan', 'kakan', 'hora')
CALLS = ('pon', 'chi', 'daiminkan', 'ankan', 'kakan')


def norm(pai):
    return {'5mr': '5m', '5pr': '5p', '5sr': '5s', '0m': '5m', '0p': '5p',
            '0s': '5s'}.get(str(pai or ''), str(pai or ''))


def load_engine(path, device):
    st = torch.load(path, map_location='cpu', weights_only=True)
    cfg = st.get('config') or {}
    ver = int((cfg.get('control') or {}).get('version', 4))
    rs = cfg.get('resnet') or {}
    blocks = int(rs.get('num_blocks', 40))
    ch = int(rs.get('conv_channels', 192))
    b = Brain(version=ver, num_blocks=blocks, conv_channels=ch).eval()
    d = DQN(version=ver).eval()
    b.load_state_dict(st['mortal'])
    d.load_state_dict(st['current_dqn'])
    return MortalEngine(b, d, is_oracle=False, version=ver, device=device,
                        enable_amp=True, enable_quick_eval=False,
                        enable_rule_based_agari_guard=True, name=os.path.basename(path))


def tile_name(idx):
    if idx in (34, 35, 36):
        return {34: '5mr', 35: '5pr', 36: '5sr'}[idx]
    if idx >= 27:
        return 'ESWNPFC'[idx - 27]
    suit, num = divmod(idx, 9)
    return '%d%s' % (num + 1, 'mps'[suit])


def tile_idx(pai):
    if not pai:
        return -1
    if pai in ('5mr', '0m'):
        return 34
    if pai in ('5pr', '0p'):
        return 35
    if pai in ('5sr', '0s'):
        return 36
    if pai in 'ESWNPFC' and len(pai) == 1:
        return 27 + 'ESWNPFC'.index(pai)
    try:
        num, suit = int(pai[0]), pai[1]
    except Exception:
        return -1
    return {'m': 0, 'p': 9, 's': 18}.get(suit, 0) + num - 1


def top_moves(meta, k=3):
    if not meta:
        return []
    q = meta.get('q_values')
    bits = meta.get('mask_bits')
    if not q or bits is None:
        return []
    acts = [i for i in range(46) if (bits >> i) & 1]
    if len(acts) != len(q):
        return []
    pairs = sorted(zip(acts, q), key=lambda x: -x[1])
    out = []
    for aid, v in pairs[:k]:
        if aid <= 36:
            nm = tile_name(aid)
        elif aid == 37:
            nm = 'reach'
        elif aid in (38, 39, 40):
            nm = 'chi'
        elif aid == 41:
            nm = 'pon'
        elif aid == 42:
            nm = 'kan'
        elif aid == 43:
            nm = 'hora'
        elif aid == 44:
            nm = 'ryukyoku'
        else:
            nm = 'none'
        out.append([nm, round(float(v), 3)])
    return out


def q_of_tile(meta, pai):
    if not meta or not pai:
        return None
    q = meta.get('q_values')
    bits = meta.get('mask_bits')
    if not q or bits is None:
        return None
    acts = [i for i in range(46) if (bits >> i) & 1]
    if len(acts) != len(q):
        return None
    tgt = tile_idx(pai)
    for aid, v in zip(acts, q):
        if aid <= 36 and tile_name(aid) == pai:
            return round(float(v), 3)
    for aid, v in zip(acts, q):
        if aid <= 36 and norm(tile_name(aid)) == norm(pai) and tgt in (34, 35, 36):
            return round(float(v), 3)
    return None


def evaluate_game(engines, game):
    out = {}
    for name, eng in engines.items():
        out[name] = {'discard': [0, 0], 'riichi': [0, 0], 'call': [0, 0],
                     'hora': [0, 0], 'e4_discard': [0, 0], 'e4_riichi': [0, 0],
                     'samples': [], 'decisions': 0, 'e4_decisions': 0}
    for k in game['kyokus']:
        rec = k['record']
        is_e4 = (k['bakaze'] == 'E' and k['kyoku'] >= 4)
        hand = list(k['our_hand'])
        actual = {}
        for a in k['our_actions']:
            actual[a['idx']] = a
        bots = {n: Bot(e, 0) for n, e in engines.items()}
        for i, ev in enumerate(rec):
            reacts = {}
            for n, bot in bots.items():
                try:
                    r = bot.react(json.dumps(ev, ensure_ascii=False), can_act=True)
                except Exception:
                    r = ''
                reacts[n] = json.loads(r) if r else None
            if ev.get('type') == 'tsumo' and ev.get('actor') == 0:
                hand.append(ev.get('pai'))
            elif ev.get('type') == 'dahai' and ev.get('actor') == 0:
                p = ev.get('pai')
                if p in hand:
                    hand.remove(p)
            nxt = None
            for j in range(i + 1, min(len(rec), i + 4)):
                if rec[j].get('type') in ('end_kyoku', 'start_kyoku'):
                    break
                if rec[j].get('actor') == 0 and rec[j].get('type') in TYPES:
                    nxt = (j, rec[j])
                    break
            for n, rd in reacts.items():
                st = out[n]
                if rd is None:
                    continue
                rt = rd.get('type')
                if rt == 'none':
                    if nxt and nxt[0] == i + 1 and nxt[1].get('type') in CALLS:
                        st['call'][1] += 1
                        if is_e4:
                            st['decisions'] += 1
                    continue
                if rt == 'dahai':
                    st['decisions'] += 1
                    if is_e4:
                        st['e4_decisions'] += 1
                    st['discard'][1] += 1
                    if is_e4:
                        st['e4_discard'][1] += 1
                    ok = bool(nxt and nxt[1].get('type') == 'dahai'
                              and norm(nxt[1].get('pai')) == norm(rd.get('pai')))
                    if ok:
                        st['discard'][0] += 1
                        if is_e4:
                            st['e4_discard'][0] += 1
                    elif len(st['samples']) < 40:
                        st['samples'].append({
                            'date': game['date'], 'kyoku': k['kyoku'],
                            'honba': k['honba'], 'scores': k['start_scores'],
                            'rank_start': k['rank_at_start'],
                            'hand': list(hand), 'dora': k.get('dora_marker'),
                            'actual': (nxt[1].get('pai') if nxt else None),
                            'actual_type': (nxt[1].get('type') if nxt else None),
                            'model': rd.get('pai'), 'top': top_moves(rd.get('meta')),
                            'q_actual': q_of_tile(rd.get('meta'),
                                                  nxt[1].get('pai') if nxt else None),
                            'is_e4': is_e4, 'ts': rec[i].get('type')})
                elif rt == 'reach':
                    st['riichi'][1] += 1
                    if is_e4:
                        st['e4_riichi'][1] += 1
                        st['decisions'] += 1
                        st['e4_decisions'] += 1
                    else:
                        st['decisions'] += 1
                    ok = bool(nxt and nxt[1].get('type') == 'reach')
                    if ok:
                        st['riichi'][0] += 1
                        if is_e4:
                            st['e4_riichi'][0] += 1
                elif rt in CALLS:
                    st['call'][1] += 1
                    st['decisions'] += 1
                    if is_e4:
                        st['e4_decisions'] += 1
                    if nxt and nxt[1].get('type') == rt:
                        st['call'][0] += 1
                elif rt == 'hora':
                    st['hora'][1] += 1
                    st['decisions'] += 1
                    if is_e4:
                        st['e4_decisions'] += 1
                    if nxt and nxt[1].get('type') == 'hora':
                        st['hora'][0] += 1
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--model-a', default=os.path.join(HERE, 'weights', 's42-inference.pth'))
    ap.add_argument('--model-b', required=True)
    ap.add_argument('--exam', default=os.path.join(HERE, 'data', 'my_live_eval.jsonl'))
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--show', type=int, default=10)
    ap.add_argument('--out', default='')
    args = ap.parse_args()
    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    engines = {'a': load_engine(args.model_a, device),
               'b': load_engine(args.model_b, device)}
    games = []
    with open(args.exam, encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line:
                games.append(json.loads(line))
    if args.limit:
        games = games[:args.limit]
    agg = {'a': {}, 'b': {}}
    for g in games:
        res = evaluate_game(engines, g)
        for n in ('a', 'b'):
            dst = agg[n]
            for k, v in res[n].items():
                if isinstance(v, list) and len(v) == 2 and isinstance(v[0], int):
                    cur = dst.setdefault(k, [0, 0])
                    cur[0] += v[0]
                    cur[1] += v[1]
                elif k == 'samples':
                    dst.setdefault(k, []).extend(v)
                elif isinstance(v, int):
                    dst[k] = dst.get(k, 0) + v
    summary = {}
    for n in ('a', 'b'):
        d = agg[n]
        summary[n] = {k: v for k, v in d.items() if k != 'samples'}

        def rate(x):
            return x[0] / x[1] if x[1] else 0.0
        summary[n]['discard_agree_rate'] = rate(d.get('discard', [0, 0]))
        summary[n]['riichi_agree_rate'] = rate(d.get('riichi', [0, 0]))
        summary[n]['call_agree_rate'] = rate(d.get('call', [0, 0]))
        summary[n]['e4_discard_agree_rate'] = rate(d.get('e4_discard', [0, 0]))
        summary[n]['e4_riichi_agree_rate'] = rate(d.get('e4_riichi', [0, 0]))
    e4_a = [s for s in agg['a']['samples'] if s.get('is_e4')]
    e4_b = [s for s in agg['b']['samples'] if s.get('is_e4')]
    res = {'games': len(games), 'models': {'a': args.model_a, 'b': args.model_b},
           'summary': summary,
           'e4_discard_disagree': {'a': len(e4_a), 'b': len(e4_b),
                                   'samples_a': e4_a[:args.show],
                                   'samples_b': e4_b[:args.show]}}
    out = args.out or os.path.join(HERE, 'eval', 'live_exam_diff.json')
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    print('saved', out)


if __name__ == '__main__':
    main()

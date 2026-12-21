import argparse
import glob
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
MORTAL = os.path.join(ROOT, '.workbuddy', 'mortal')
sys.path.insert(0, os.path.join(MORTAL, 'lib'))
sys.path.insert(0, os.path.join(MORTAL, 'vendored'))
sys.path.insert(0, MORTAL)

import torch
from model import Brain, DQN
from engine import MortalEngine
from libriichi.mjai import Bot
import mortal_pipe as mp


def norm(pai):
    return {'5mr': '5m', '5pr': '5p', '5sr': '5s', '0m': '5m', '0p': '5p',
            '0s': '5s'}.get(str(pai or ''), str(pai or ''))


def load_engine(path, device):
    st, ver, blocks, ch = mp.load_weights(path)
    b = Brain(version=ver, num_blocks=blocks, conv_channels=ch).eval()
    d = DQN(version=ver).eval()
    b.load_state_dict(st['mortal'])
    d.load_state_dict(st['current_dqn'])
    return MortalEngine(b, d, is_oracle=False, version=ver, device=device,
                        enable_amp=True, enable_quick_eval=True,
                        enable_rule_based_agari_guard=True,
                        name=os.path.basename(path))


def reach_tile(eng, Bot, fed):
    try:
        b = Bot(eng, 0)
        for e in fed:
            b.react(json.dumps(e, ensure_ascii=False), can_act=False)
        r = b.react(json.dumps({'type': 'reach', 'actor': 0}), can_act=True)
        if not r:
            return ''
        d = json.loads(r)
        return norm(d.get('pai')) if d.get('type') == 'dahai' else ''
    except Exception:
        return ''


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
            nm = {34: '5mr', 35: '5pr', 36: '5sr'}.get(aid)
            if nm is None:
                if aid >= 27:
                    nm = 'ESWNPFC'[aid - 27]
                else:
                    suit, num = divmod(aid, 9)
                    nm = '%d%s' % (num + 1, 'mps'[suit])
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--weights', default=os.path.join(MORTAL, 'weights', 's42-inference.pth'))
    ap.add_argument('--src', default=os.path.join(ROOT, 'logs', 'paipu', 'mjai'))
    ap.add_argument('--out', default=os.path.join(ROOT, 'logs', 'paipu', 'mortal_table.jsonl'))
    ap.add_argument('--summary', default=os.path.join(ROOT, 'logs', 'paipu', 'mortal_summary.json'))
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--max-decisions', type=int, default=0)
    ap.add_argument('--shard', type=int, default=0)
    ap.add_argument('--num-shards', type=int, default=1)
    args = ap.parse_args()

    torch.set_num_threads(4)
    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    eng = load_engine(args.weights, device)
    files = sorted(glob.glob(os.path.join(args.src, '*.mjson')))
    if args.num_shards > 1:
        files = [f for i, f in enumerate(files) if i % args.num_shards == args.shard]
    if args.limit:
        files = files[:args.limit]

    t0 = time.time()
    total_dec = 0
    agree = 0
    by_seat = {s: [0, 0] for s in range(4)}
    rows = []
    done_games = 0
    for fp in files:
        u = os.path.basename(fp)[:-6]
        try:
            evs = [json.loads(l) for l in open(fp, encoding='utf-8') if l.strip()]
        except Exception:
            continue
        bots = {s: Bot(eng, s) for s in range(4)}
        pending = {s: None for s in range(4)}
        fed = {s: [] for s in range(4)}
        cur = {'kyoku': 1, 'honba': 0, 'bakaze': 'E', 'scores': None}
        for ev in evs:
            t = ev.get('type')
            if t == 'start_game':
                for s in bots:
                    bots[s].react(json.dumps({'type': 'start_game'}))
                continue
            if t == 'start_kyoku':
                cur = {'kyoku': ev.get('kyoku'), 'honba': ev.get('honba'),
                       'bakaze': ev.get('bakaze'), 'scores': ev.get('scores')}
            if t in ('hora', 'ryukyoku'):
                continue
            nev = ev
            for s in range(4):
                try:
                    r = bots[s].react(json.dumps(nev, ensure_ascii=False))
                except Exception:
                    r = None
                fed[s].append(nev)
                if r:
                    try:
                        pending[s] = json.loads(r)
                    except Exception:
                        pending[s] = None
            if t == 'dahai':
                s = int(ev.get('actor', -1))
                actual = norm(ev.get('pai'))
                p = pending.get(s)
                eng_tile = None
                if p and p.get('type') == 'dahai':
                    eng_tile = norm(p.get('pai'))
                elif p and p.get('type') == 'reach':
                    eng_tile = reach_tile(eng, Bot, fed[s][:-1])
                ok = (eng_tile == actual)
                total_dec += 1
                if ok:
                    agree += 1
                by_seat[s][1] += 1
                if ok:
                    by_seat[s][0] += 1
                rows.append({
                    'uuid': u, 'bakaze': cur['bakaze'], 'kyoku': cur['kyoku'],
                    'honba': cur['honba'], 'scores': cur['scores'],
                    'seat': s, 'actual': actual, 'mortal': eng_tile,
                    'agree': ok,
                    'mortal_type': (p or {}).get('type'),
                    'top': top_moves((p or {}).get('meta')),
                })
                pending[s] = None
                if args.max_decisions and total_dec >= args.max_decisions:
                    break
        done_games += 1
        if done_games % 10 == 0:
            print('games %d decisions %d agree %.1f%% %.0fs' % (
                done_games, total_dec, 100.0 * agree / max(1, total_dec),
                time.time() - t0), flush=True)
        if args.max_decisions and total_dec >= args.max_decisions:
            break
    with open(args.out, 'w', encoding='utf-8') as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')
    summary = {
        'games': done_games,
        'decisions': total_dec,
        'agree': agree,
        'agree_pct': round(100.0 * agree / max(1, total_dec), 2),
        'by_seat': {str(s): {'agree': by_seat[s][0], 'total': by_seat[s][1],
                             'pct': round(100.0 * by_seat[s][0] / max(1, by_seat[s][1]), 2)}
                    for s in range(4)},
        'elapsed_s': round(time.time() - t0, 1),
    }
    with open(args.summary, 'w', encoding='utf-8') as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()

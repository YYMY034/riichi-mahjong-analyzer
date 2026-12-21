# -*- coding: utf-8 -*-
"""多权重对比：在高段真实对局上测「与人类出牌一致率」和「点炮点上是否换牌」。

样本：majsoul-throne-2026.tar（王座之间，四人半庄，人类高段）。
每局 4 个座位各建一个 Bot 共享同一个引擎，事件顺序喂入；在每张人类出牌
处比较 Bot 当时的 top1（若 Bot 主张立直，则用影子回放算宣言牌）。

用法：
  python -I rank_weights.py --tar data/majsoul-throne-2026.tar --games 40 \
      --weights mortal_298k.pth weights/mortal_582500.pth weights/s42-inference.pth
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tarfile

import zstandard

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, 'lib'))
sys.path.insert(0, os.path.join(HERE, 'vendored'))

import mortal_pipe as mp


def norm(pai):
    return {'5mr': '5m', '5pr': '5p', '5sr': '5s',
            '0m': '5m', '0p': '5p', '0s': '5s'}.get(str(pai or ''),
                                                    str(pai or ''))


def load_engine(path):
    import torch
    torch.set_num_threads(4)
    from model import Brain, DQN
    from engine import MortalEngine
    from libriichi.mjai import Bot
    dev = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    if str(path).startswith('ens:'):
        sys.path.insert(0, HERE)
        from ensemble_engine import EnsembleMortalEngine, NAME_TO_PATH
        mode, temp, models = mp.parse_ensemble_env(str(path)[4:])
        models = [(p if os.path.isfile(p) else NAME_TO_PATH.get(p, p), w)
                  for p, w in models]
        eng = EnsembleMortalEngine(
            models, mode=mode, temp=temp, device=dev, version=4,
            enable_amp=True, enable_quick_eval=False,
            enable_rule_based_agari_guard=True, name='ensemble')
        return eng, Bot
    st, ver, blocks, ch = mp.load_weights(path)
    b = Brain(version=ver, num_blocks=blocks, conv_channels=ch).eval()
    d = DQN(version=ver).eval()
    b.load_state_dict(st['mortal'])
    d.load_state_dict(st['current_dqn'])
    return MortalEngine(b, d, is_oracle=False, version=ver, device=dev,
                        enable_amp=False, enable_quick_eval=False,
                        enable_rule_based_agari_guard=True,
                        name=os.path.basename(path)), Bot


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


def eval_weight(path, games, raw_games):
    eng, Bot = load_engine(path)
    agree = total = 0
    deal = avoided = 0
    for gi, raw in enumerate(raw_games[:games]):
        evs = [json.loads(x) for x in raw.decode('utf-8', 'ignore')
               .splitlines() if x.strip()]
        bots = {s: Bot(eng, s) for s in range(4)}
        pending = {s: None for s in range(4)}
        last_discard = {s: None for s in range(4)}
        fed = {s: [] for s in range(4)}
        for ev in evs:
            t = ev.get('type')
            if t == 'start_game':
                for s in bots:
                    bots[s].react(json.dumps({'type': 'start_game'}))
                continue
            if t == 'hora':
                loser = int(ev.get('target', -1))
                winner = int(ev.get('actor', -1))
                if loser != winner and last_discard.get(loser) is not None:
                    dinfo = last_discard[loser]
                    deal += 1
                    if dinfo.get('eng') and dinfo['eng'] != dinfo['pai']:
                        avoided += 1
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
                total += 1
                if eng_tile == actual:
                    agree += 1
                last_discard[s] = {'pai': actual, 'eng': eng_tile}
                pending[s] = None
    label = ('ensemble:' + str(path)[4:].split('|')[0]) \
        if str(path).startswith('ens:') else os.path.basename(path)
    return {'weights': label, 'discards': total,
            'agree': agree,
            'agree_pct': round(100.0 * agree / max(1, total), 1),
            'dealins': deal, 'avoided': avoided}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--tar', required=True)
    ap.add_argument('--games', type=int, default=40)
    ap.add_argument('--weights', nargs='+', required=True)
    args = ap.parse_args()
    tf = tarfile.open(args.tar)
    names = [n for n in tf.getnames() if n.endswith('.zst')][:args.games]
    raw_games = []
    for n in names:
        try:
            raw_games.append(zstandard.ZstdDecompressor().decompressobj()
                             .decompress(tf.extractfile(n).read()))
        except Exception:
            pass
    out = []
    for w in args.weights:
        wp = w if (str(w).startswith('ens:') or os.path.isabs(w)) \
            else os.path.join(HERE, w)
        r = eval_weight(wp, args.games, raw_games)
        print(json.dumps(r, ensure_ascii=False), flush=True)
        out.append(r)
    print('RESULT', json.dumps(out, ensure_ascii=False))


if __name__ == '__main__':
    main()

# -*- coding: utf-8 -*-
from __future__ import annotations

import argparse
import json
import os
import queue
import statistics
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'lib'))
sys.path.insert(0, os.path.join(HERE, 'vendored'))
sys.path.insert(0, HERE)

import mortal_pipe as mp

HONORS = 'ESWNPFC'


def tile_index(pai):
    if pai in ('5mr', '0m'):
        return 34
    if pai in ('5pr', '0p'):
        return 35
    if pai in ('5sr', '0s'):
        return 36
    if pai in HONORS:
        return 27 + HONORS.index(pai)
    num, suit = int(pai[0]), pai[1]
    return {'m': 0, 'p': 9, 's': 18}[suit] + num - 1


class Pipeline:
    def __init__(self, python, script, env):
        self.proc = subprocess.Popen(
            [python, '-I', script], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            cwd=os.path.dirname(os.path.dirname(script)), env=env)
        self.lines = queue.Queue()
        self.dead = False
        threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self):
        try:
            for raw in iter(self.proc.stdout.readline, b''):
                self.lines.put(raw.decode('utf-8', 'replace').strip())
        except Exception:
            pass
        self.dead = True

    def write(self, obj):
        self.proc.stdin.write((json.dumps(obj, ensure_ascii=False) + '\n')
                              .encode('utf-8'))
        self.proc.stdin.flush()

    def ask(self, kind, timeout=5.0):
        self.write({'type': kind})
        try:
            line = self.lines.get(timeout=timeout)
        except queue.Empty:
            return None, timeout * 1000.0
        return line, None

    def close(self):
        try:
            self.proc.stdin.close()
        except Exception:
            pass
        try:
            self.proc.wait(timeout=10)
        except Exception:
            self.proc.kill()


def normalize(ev, kyoku_first):
    t = ev.get('type')
    if t == 'start_kyoku':
        bakaze = str(ev.get('bakaze') or 'E')
        if kyoku_first == 4 and bakaze == 'E':
            bakaze = 'S'
        out = dict(ev)
        out['bakaze'] = bakaze
        return out
    return ev


def hand_tiles(state):
    raw = state.tehai
    out = []
    for idx, n in enumerate(raw):
        for _ in range(int(n)):
            out.append(tile_name(idx))
    return out


def tile_name(idx):
    if idx in (34, 35, 36):
        return {34: '5mr', 35: '5pr', 36: '5sr'}[idx]
    if idx >= 27:
        return HONORS[idx - 27]
    suit, num = divmod(idx, 9)
    return '%d%s' % (num + 1, 'mps'[suit])


def same_tile(a, b):
    norm = {'5mr': '5m', '5pr': '5p', '5sr': '5s'}
    return norm.get(a, a) == norm.get(b, b)


def validate(state, moves):
    problems = []
    if not moves:
        return ['empty moves']
    first = moves[0]
    t = first.get('type')
    if t in ('none', 'ryukyoku'):
        return problems
    try:
        state.validate_reaction(json.dumps(first))
    except Exception as e:
        problems.append('reject %s: %s' % (t, e))
        return problems
    if t == 'reach':
        if len(moves) < 2 or moves[1].get('type') != 'dahai':
            problems.append('reach without dahai')
        else:
            hand = hand_tiles(state)
            pai = moves[1].get('pai')
            if not any(same_tile(pai, x) for x in hand):
                problems.append('reach discard %s not in hand %s'
                                % (pai, hand))
    return problems


def parse_plain(moves):
    if not isinstance(moves, list) or not moves:
        return None
    m0 = moves[0] if isinstance(moves[0], dict) else {}
    if m0.get('type') in ('ankan', 'kakan'):
        return ('kan', m0.get('pai') or ((m0.get('consumed') or [None])[0]))
    if m0.get('type') == 'reach':
        if len(moves) > 1 and moves[1].get('type') == 'dahai':
            return ('reach', moves[1].get('pai'))
        return None
    if m0.get('type') == 'dahai':
        return ('dahai', m0.get('pai'))
    if m0.get('type') == 'none':
        return ('none', None)
    if m0.get('type') == 'hora':
        return ('hora', None)
    if m0.get('type') in ('pon', 'chi', 'daiminkan'):
        return (m0.get('type'), m0.get('pai'))
    return None


def parse_ranked(moves):
    out = []
    for e in moves or []:
        if not isinstance(e, dict):
            continue
        mv = e.get('moves')
        if isinstance(mv, dict):
            mv = [mv]
        if not isinstance(mv, list) or not mv:
            continue
        pai = None
        reach = False
        for m in mv:
            if not isinstance(m, dict):
                continue
            if m.get('type') == 'reach':
                reach = True
            elif m.get('type') == 'dahai':
                pai = m.get('pai')
                break
        if pai:
            out.append({'pai': pai, 'reach': reach, 'score': e.get('score')})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--records', default='logs/ako_record_20261214.jsonl')
    ap.add_argument('--games', type=int, default=20)
    ap.add_argument('--python', default=sys.executable)
    ap.add_argument('--script', default=os.path.join(HERE, 'mortal_pipe.py'))
    ap.add_argument('--ask2-every', type=int, default=5)
    ap.add_argument('--timeout', type=float, default=8.0)
    args = ap.parse_args()

    from libriichi.state import PlayerState

    lines = [json.loads(x) for x in open(args.records, encoding='utf-8')
             if x.strip()]
    games = lines[-args.games:]
    env = dict(os.environ)
    env.setdefault('ZSMJ_MORTAL_THREADS', '4')
    pipe = Pipeline(args.python, args.script, env)
    tw = time.time()
    pipe.ask('__ask', timeout=60.0)
    warm = time.time() - tw
    print('warmup %.2fs (模型加载+CUDA 初始化，只算一次)' % warm)

    lat = []
    lat2 = []
    asks = 0
    ask2 = 0
    errors = []
    invalid = []
    broken = []
    t_start = time.time()

    for gi, game in enumerate(games):
        evs = game.get('record') or []
        pipe.write({'type': 'start_game', 'kyoku_first': 4,
                    'aka_flag': True})
        state = PlayerState(0)
        state.update(json.dumps({'type': 'start_game'}))
        kf = 4
        n_in_game = 0
        for ev in evs:
            n_in_game += 1
            nev = normalize(ev, kf)
            st, detail = mp.mirror_update(state, nev)
            if st == 'skip' and gi not in broken:
                broken.append(gi)
            t = ev.get('type')
            trig = ((t == 'tsumo' and int(ev.get('actor', -1)) == 0)
                    or (t in ('dahai', 'kakan')
                        and int(ev.get('actor', -1)) != 0))
            pipe.write(ev)
            if not trig:
                continue
            t0 = time.time()
            line, terr = pipe.ask('__ask', args.timeout)
            ms = (time.time() - t0) * 1000.0
            asks += 1
            if terr is not None or not line:
                errors.append('game %d ev %d ask timeout' % (gi, n_in_game))
                continue
            lat.append(ms)
            try:
                moves = json.loads(line)
            except Exception as e:
                errors.append('game %d ev %d bad json: %s'
                              % (gi, n_in_game, e))
                continue
            if gi not in broken:
                prob = validate(state, moves)
                if prob:
                    invalid.append('game %d ev %d %s %s'
                                   % (gi, n_in_game, prob, line[:160]))
            if parse_plain(moves) is None:
                invalid.append('game %d ev %d unparsable %s'
                               % (gi, n_in_game, line[:160]))
            if asks % max(1, args.ask2_every) == 0:
                t0 = time.time()
                line2, terr2 = pipe.ask('__ask2', args.timeout)
                ms2 = (time.time() - t0) * 1000.0
                ask2 += 1
                if terr2 is not None or not line2:
                    errors.append('game %d ev %d ask2 timeout'
                                  % (gi, n_in_game))
                else:
                    lat2.append(ms2)
                    try:
                        ranked = json.loads(line2)
                    except Exception as e:
                        errors.append('game %d ev %d ask2 bad json: %s'
                                      % (gi, n_in_game, e))
                        ranked = []
                    if not isinstance(ranked, list) or not ranked:
                        invalid.append('game %d ev %d ask2 empty'
                                       % (gi, n_in_game))
                    elif not any(isinstance(r, dict) and 'moves' in r
                                 for r in ranked):
                        invalid.append('game %d ev %d ask2 shape %s'
                                       % (gi, n_in_game, line2[:120]))
        pipe.write({'type': 'end_game'})

    pipe.close()
    wall = time.time() - t_start

    def pct(xs, p):
        if not xs:
            return 0.0
        xs = sorted(xs)
        return xs[min(len(xs) - 1, int(len(xs) * p))]

    print('games=%d asks=%d ask2=%d wall=%.1fs'
          % (len(games), asks, ask2, wall))
    print('ask  n=%d p50=%.1fms p90=%.1fms max=%.1fms avg=%.1fms'
          % (len(lat), pct(lat, .5), pct(lat, .9),
             max(lat) if lat else 0, statistics.mean(lat) if lat else 0))
    if lat2:
        print('ask2 n=%d p50=%.1fms p90=%.1fms max=%.1fms'
              % (len(lat2), pct(lat2, .5), pct(lat2, .9), max(lat2)))
    print('errors=%d invalid=%d broken_records=%d %s'
          % (len(errors), len(invalid), len(broken), broken[:6]))
    for line in errors[:8]:
        print('  ERR ', line)
    for line in invalid[:8]:
        print('  BAD ', line)
    ok = not errors and not invalid and (not lat or pct(lat, .9) < 500)
    print('RESULT', 'PASS' if ok else 'FAIL')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())

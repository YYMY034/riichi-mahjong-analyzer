# -*- coding: utf-8 -*-
from __future__ import annotations

import collections
import json
import os
import queue
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(HERE, 'lib'))
sys.path.insert(0, HERE)

AKO_DIR = os.path.join(ROOT, '.workbuddy', 'akochan_src')
AKO_BIN = os.path.join(AKO_DIR, 'system.exe')
AKO_TACTICS = 'setup_mjai.json'

NORM = {'0m': '5m', '0p': '5p', '0s': '5s',
        '5mr': '5m', '5pr': '5p', '5sr': '5s'}


def norm(pai):
    if not pai:
        return ''
    return NORM.get(str(pai), str(pai))


class Pipe:
    def __init__(self, cmd, cwd, env=None):
        self.proc = subprocess.Popen(
            cmd, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, env=env,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        self.q = queue.Queue()
        threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self):
        try:
            for raw in iter(self.proc.stdout.readline, b''):
                self.q.put(raw.decode('utf-8', 'replace').strip())
        except Exception:
            pass
        self.q.put(None)

    def write(self, obj):
        try:
            self.proc.stdin.write(
                (json.dumps(obj, ensure_ascii=False) + '\n').encode('utf-8'))
            self.proc.stdin.flush()
            return True
        except Exception:
            return False

    def ask(self, timeout):
        while True:
            try:
                line = self.q.get_nowait()
            except queue.Empty:
                break
            if line is None:
                return None
        self.write({'type': '__ask'})
        t0 = time.time()
        while time.time() - t0 < timeout:
            try:
                line = self.q.get(timeout=max(0.01, timeout - (time.time() - t0)))
            except queue.Empty:
                return None
            if line is None:
                return None
            if line:
                try:
                    return json.loads(line)
                except Exception:
                    continue
        return None

    def kill(self):
        try:
            self.proc.stdin.close()
        except Exception:
            pass
        try:
            self.proc.kill()
        except Exception:
            pass


def top_of(moves):
    if not isinstance(moves, list) or not moves:
        return None
    m0 = moves[0] if isinstance(moves[0], dict) else {}
    if isinstance(m0.get('moves'), (list, dict)):
        return top_of(m0['moves'] if isinstance(m0['moves'], list)
                      else [m0['moves']])
    t = m0.get('type')
    if t == 'reach':
        pai = ''
        if len(moves) > 1 and isinstance(moves[1], dict):
            pai = moves[1].get('pai') or ''
        return ('reach', norm(pai))
    if t in ('dahai', 'pon', 'chi', 'daiminkan', 'ankan', 'kakan',
             'hora', 'none'):
        return (t, norm(m0.get('pai') or
                        ((m0.get('consumed') or [None])[0])))
    return None


def main():
    n_games = int(sys.argv[1]) if len(sys.argv) > 1 else 20
    lines = [json.loads(x) for x in
             open(os.path.join(ROOT, 'logs', 'ako_record_20261214.jsonl'),
                  encoding='utf-8') if x.strip()][-n_games:]
    env = dict(os.environ)
    env['OMP_NUM_THREADS'] = env.get('OMP_NUM_THREADS', '4')
    env['ZSMJ_MORTAL_THREADS'] = '4'
    ako = Pipe([AKO_BIN, 'pipe', AKO_TACTICS, '0'], AKO_DIR, env)
    mor = Pipe([sys.executable, '-I',
                os.path.join(HERE, 'mortal_pipe.py')], HERE, env)
    time.sleep(0.5)

    stats = collections.Counter()
    diffs = []
    agree_examples = []
    for gi, game in enumerate(lines):
        print('game %d/%d ...' % (gi + 1, len(lines)), flush=True)
        for p in (ako, mor):
            p.write({'type': 'start_game', 'kyoku_first': 4,
                     'aka_flag': True})
        for ev in game.get('record') or []:
            for p in (ako, mor):
                p.write(ev)
            t = ev.get('type')
            trig = None
            if t == 'tsumo' and int(ev.get('actor', -1)) == 0:
                trig = 'self_tsumo'
            elif t in ('dahai', 'kakan') and int(ev.get('actor', -1)) != 0:
                trig = 'opp_' + t
            if not trig:
                continue
            a = top_of(ako.ask(2.5))
            m = top_of(mor.ask(2.0))
            if a is None or m is None:
                stats['skip_%s' % ('ako' if a is None else 'mortal')] += 1
                continue
            stats['total'] += 1
            stats['trig_' + trig] += 1
            if a == m:
                stats['agree'] += 1
                if len(agree_examples) < 3:
                    agree_examples.append((trig, a[0], a[1]))
            else:
                stats['disagree'] += 1
                stats['dis_%s_%s' % (a[0], m[0])] += 1
                if len(diffs) < 14 and trig == 'self_tsumo':
                    diffs.append((gi, trig, a, m))
    ako.kill()
    mor.kill()
    n = stats['total'] or 1
    print('decision points', n,
          'agree %.1f%%' % (100.0 * stats['agree'] / n),
          'disagree %.1f%%' % (100.0 * stats['disagree'] / n))
    print('triggers', {k[5:]: v for k, v in stats.items()
                       if k.startswith('trig_')})
    print('skips', {k[4:]: v for k, v in stats.items()
                    if k.startswith('skip_')})
    pairs = sorted(((k[4:], v) for k, v in stats.items()
                    if k.startswith('dis_')), key=lambda x: -x[1])
    print('type pairs', pairs[:8])
    for gi, trig, a, m in diffs:
        print('  diff game %d %s: ako=%s %s | mortal=%s %s'
              % (gi, trig, a[0], a[1], m[0], m[1]))


if __name__ == '__main__':
    main()

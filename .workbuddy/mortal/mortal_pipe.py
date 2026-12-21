#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'lib'))
sys.path.insert(0, os.path.join(HERE, 'vendored'))

WEIGHTS = os.environ.get('ZSMJ_MORTAL_WEIGHTS') or os.path.join(
    HERE, 'mortal_298k.pth')
DEVICE_ENV = os.environ.get('ZSMJ_MORTAL_DEVICE', '').strip()
AMP = os.environ.get('ZSMJ_MORTAL_AMP', '0') == '1'
CPU_THREADS = int(os.environ.get('ZSMJ_MORTAL_THREADS', '4') or 4)
DEBUG = os.environ.get('ZSMJ_MORTAL_DEBUG', '0') == '1'

HONORS = 'ESWNPFC'
ACTION_SPACE = 46


def _log(msg):
    try:
        sys.stderr.write('[mortal_pipe] %s\n' % msg)
        sys.stderr.flush()
    except Exception:
        pass


def _emit(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False, separators=(',', ':'))
                     + '\n')
    sys.stdout.flush()


def tile_index(pai):
    if pai in ('5mr', '0m'):
        return 34
    if pai in ('5pr', '0p'):
        return 35
    if pai in ('5sr', '0s'):
        return 36
    if pai in HONORS:
        return 27 + HONORS.index(pai)
    try:
        num, suit = int(pai[0]), pai[1]
    except Exception:
        return -1
    return {'m': 0, 'p': 9, 's': 18}.get(suit, 0) + num - 1


def counts_of(state):
    raw = state.tehai
    return [int(x) for x in raw]


def in_hand(state, pai):
    idx = tile_index(pai)
    if idx < 0:
        return False
    c = counts_of(state)
    return 0 <= idx < len(c) and c[idx] > 0


def mirror_update(state, ev):
    """Feeds one normalized event into a PlayerState mirror.

    Returns ('ok'|'healed'|'skip', detail).  A record with a missing self
    draw (collector lost the tsumo event) makes the following dahai illegal;
    that is healed by synthesizing the draw, which is exactly what the game
    state implies.  Everything else is skipped so one glitch cannot poison
    the rest of the hand.
    """
    import json as _json
    line = _json.dumps(ev, ensure_ascii=False)
    try:
        state.update(line)
        return 'ok', ''
    except Exception as e:
        msg = str(e)
        if (ev.get('type') == 'dahai' and _int(ev.get('actor')) == 0
                and 'from void' in msg):
            pai = str(ev.get('pai') or '')
            if not in_hand(state, pai):
                draw = {'type': 'tsumo', 'actor': 0, 'pai': pai}
                try:
                    state.update(_json.dumps(draw))
                    state.update(line)
                    return 'healed', msg
                except Exception as e2:
                    return 'skip', '%s / heal %s' % (msg, e2)
        return 'skip', msg


def _tile_of(idx):
    if idx in (34, 35, 36):
        return {34: '5mr', 35: '5pr', 36: '5sr'}[idx]
    if idx >= 27:
        return HONORS[idx - 27]
    suit, num = divmod(idx, 9)
    return '%d%s' % (num + 1, 'mps'[suit])


def _int(v, default=0):
    try:
        return int(v)
    except Exception:
        return default


def _tiles(v):
    return [str(x) for x in (v or [])]


def parse_ensemble_env(spec):
    parts = str(spec or '').split('|')
    if len(parts) < 2:
        raise ValueError('bad ZSMJ_MORTAL_ENSEMBLE (want mode|w:path;...)')
    mode = parts[0].strip()
    if mode not in ('center', 'zscore', 'logprob'):
        raise ValueError('bad ensemble mode: %s' % mode)
    temp = float(parts[2].strip()) if len(parts) > 2 and parts[2].strip() else 1.0
    models = []
    for item in parts[1].split(';'):
        item = item.strip()
        if not item:
            continue
        if ':' not in item:
            raise ValueError('bad ensemble model item: %s' % item)
        w, p = item.split(':', 1)
        models.append((p.strip(), float(w)))
    if not models:
        raise ValueError('empty ensemble models')
    return mode, temp, models


def normalize(ev, kyoku_first):
    t = ev.get('type')
    if t == 'start_game':
        return {'type': 'start_game'}
    if t == 'start_kyoku':
        bakaze = str(ev.get('bakaze') or 'E')
        kyoku = _int(ev.get('kyoku'), 1)
        tehais = []
        for hand in (ev.get('tehais') or []):
            tehais.append(_tiles(hand))
        while len(tehais) < 4:
            tehais.append(['?'] * 13)
        if ev.get('al') and os.environ.get('ZSMJ_MORTAL_AL_LAST', '0') == '1':
            _h0 = tehais[0] if tehais else []
            _e = sum(1 for x in _h0 if str(x) == 'E')
            _s = sum(1 for x in _h0 if str(x) == 'S')
            if _e < 2 and _s < 2:
                bakaze = 'S'
                kyoku = 4
        return {
            'type': 'start_kyoku',
            'bakaze': bakaze,
            'dora_marker': str(ev.get('dora_marker') or '?'),
            'kyoku': kyoku,
            'honba': _int(ev.get('honba'), 0),
            'kyotaku': _int(ev.get('kyotaku'), 0),
            'oya': _int(ev.get('oya'), 0),
            'scores': [_int(x) for x in (ev.get('scores') or [0, 0, 0, 0])],
            'tehais': tehais[:4],
        }
    if t == 'tsumo':
        return {'type': 'tsumo', 'actor': _int(ev.get('actor')),
                'pai': str(ev.get('pai') or '')}
    if t == 'dahai':
        return {'type': 'dahai', 'actor': _int(ev.get('actor')),
                'pai': str(ev.get('pai') or ''),
                'tsumogiri': bool(ev.get('tsumogiri', False))}
    if t in ('chi', 'pon', 'daiminkan'):
        return {'type': t, 'actor': _int(ev.get('actor')),
                'target': _int(ev.get('target')),
                'pai': str(ev.get('pai') or ''),
                'consumed': _tiles(ev.get('consumed'))}
    if t == 'ankan':
        return {'type': 'ankan', 'actor': _int(ev.get('actor')),
                'consumed': _tiles(ev.get('consumed'))}
    if t == 'kakan':
        return {'type': 'kakan', 'actor': _int(ev.get('actor')),
                'pai': str(ev.get('pai') or ''),
                'consumed': _tiles(ev.get('consumed'))}
    if t == 'dora':
        return {'type': 'dora',
                'dora_marker': str(ev.get('dora_marker') or '?')}
    if t == 'reach':
        return {'type': 'reach', 'actor': _int(ev.get('actor'))}
    if t == 'reach_accepted':
        return {'type': 'reach_accepted', 'actor': _int(ev.get('actor'))}
    if t == 'end_kyoku':
        return {'type': 'end_kyoku'}
    if t == 'end_game':
        return {'type': 'end_game'}
    return None


def load_weights(path):
    import torch
    st = torch.load(path, weights_only=True, map_location='cpu')
    cfg = st.get('config') or {}
    ctl = cfg.get('control') or {}
    rs = cfg.get('resnet') or {}
    ver = ctl.get('version', 4)
    blocks = rs.get('num_blocks', 40)
    ch = rs.get('conv_channels', 192)
    return st, ver, blocks, ch


class MortalPipe:
    _log = staticmethod(_log)

    def __init__(self):
        import torch
        torch.set_num_threads(max(1, CPU_THREADS))
        from model import Brain, DQN
        from engine import MortalEngine
        from libriichi.mjai import Bot

        if DEVICE_ENV:
            device = torch.device(DEVICE_ENV)
        else:
            device = torch.device('cuda' if torch.cuda.is_available()
                                  else 'cpu')
        state, version, num_blocks, conv_channels = load_weights(WEIGHTS)
        ens_env = (os.environ.get('ZSMJ_MORTAL_ENSEMBLE') or '').strip()
        if ens_env:
            sys.path.insert(0, HERE)
            from ensemble_engine import EnsembleMortalEngine, NAME_TO_PATH
            mode, temp, models = parse_ensemble_env(ens_env)
            models = [(NAME_TO_PATH.get(p, p), w) for p, w in models]
            ens_amp = os.environ.get('ZSMJ_MORTAL_AMP', '1') == '1'
            self.engine = EnsembleMortalEngine(
                models, mode=mode, temp=temp, device=device, version=4,
                enable_amp=ens_amp, enable_quick_eval=False,
                enable_rule_based_agari_guard=True, name='mortal_pipe_ens')
            self._log('ready ensemble mode=%s temp=%s models=%s device=%s amp=%s'
                      % (mode, temp, [(os.path.basename(p), w) for p, w in models],
                         device, ens_amp))
        else:
            brain = Brain(version=version,
                          num_blocks=num_blocks,
                          conv_channels=conv_channels).eval()
            dqn = DQN(version=version).eval()
            brain.load_state_dict(state['mortal'])
            dqn.load_state_dict(state['current_dqn'])
            self.engine = MortalEngine(
                brain, dqn, is_oracle=False, version=version, device=device,
                enable_amp=AMP, enable_quick_eval=False,
                enable_rule_based_agari_guard=True, name='mortal_pipe')
            self._log('ready device=%s version=%s amp=%s'
                      % (device, version, AMP))
        self.Bot = Bot
        self.device = device
        from libriichi.state import PlayerState
        self.PlayerState = PlayerState
        self.kyoku_first = 0
        self.fed = []
        self.pending = None
        self.last_tsumo = None
        self.mirror = None
        self.kyoku_open = False
        self._opp_meld_actor = None
        self._opp_drawn_actor = None

    def _bot(self):
        return self.Bot(self.engine, 0)

    def _feed(self, bot, ev, can_act=True):
        return bot.react(json.dumps(ev, ensure_ascii=False), can_act=can_act)

    def reset(self, kyoku_first):
        self.kyoku_first = _int(kyoku_first)
        self.fed = []
        self.pending = None
        self.last_tsumo = None
        self.bot = self._bot()
        self.mirror = self.PlayerState(0)
        self.mirror.update(json.dumps({'type': 'start_game'}))
        self.kyoku_open = False
        self._opp_meld_actor = None
        self._opp_drawn_actor = None
        try:
            self._feed(self.bot, {'type': 'start_game'})
        except Exception as e:
            self._log('start_game failed: %s' % e)
        self._remember({'type': 'start_game'})

    def _remember(self, ev):
        self.fed.append(ev)
        if ev.get('type') == 'tsumo' and _int(ev.get('actor')) == 0:
            self.last_tsumo = str(ev.get('pai') or '')

    def _close_kyoku(self):
        if not self.kyoku_open:
            return
        self.kyoku_open = False
        for obj in ('mirror', 'bot'):
            st = getattr(self, obj, None)
            if st is None:
                continue
            try:
                if obj == 'mirror':
                    mirror_update(self.mirror, {'type': 'end_kyoku'})
                else:
                    self._feed(self.bot, {'type': 'end_kyoku'},
                               can_act=False)
            except Exception:
                pass
        self.fed.append({'type': 'end_kyoku'})

    def _opp_before_action(self, actor):
        if self._opp_drawn_actor != actor and self._opp_meld_actor != actor:
            ev = {'type': 'tsumo', 'actor': actor, 'pai': '?'}
            try:
                mirror_update(self.mirror, ev)
            except Exception:
                pass
            try:
                self._feed(self.bot, ev, can_act=False)
            except Exception:
                pass
            self.fed.append(ev)
            self._opp_drawn_actor = actor

    def on_event(self, ev):
        n = normalize(ev, self.kyoku_first)
        if n is None:
            return
        _t = n.get('type')
        _a = _int(n.get('actor'))
        if _t == 'start_kyoku':
            self._close_kyoku()
            self.kyoku_open = True
        elif _t == 'end_kyoku':
            self._close_kyoku()
        if not hasattr(self, 'bot') or self.bot is None:
            self.reset(0)
        if _t == 'start_kyoku':
            self._opp_meld_actor = None
            self._opp_drawn_actor = None
        elif _t == 'tsumo' and _a != 0:
            self._opp_drawn_actor = _a
            self._opp_meld_actor = None
        elif _t in ('chi', 'pon') and _a != 0:
            self._opp_meld_actor = _a
            self._opp_drawn_actor = None
        elif _t == 'daiminkan' and _a != 0:
            self._opp_meld_actor = None
            self._opp_drawn_actor = None
        elif _t in ('reach', 'dahai', 'ankan', 'kakan') and _a != 0:
            self._opp_before_action(_a)
        t0 = time.time()
        status, detail = mirror_update(self.mirror, n)
        if status == 'healed':
            heal = {'type': 'tsumo', 'actor': 0, 'pai': n.get('pai')}
            self.fed.append(heal)
            self.last_tsumo = str(n.get('pai') or '')
            try:
                self._feed(self.bot, heal)
            except Exception:
                pass
            self._log('healed missing draw before dahai %s (%s)'
                      % (n.get('pai'), detail[-80:]))
        elif status == 'skip':
            self._log('skip %s: %s' % (n.get('type'), detail[-120:]))
            self._remember(n)
            if _t in ('dahai', 'ankan', 'kakan') and _a != 0:
                self._opp_drawn_actor = None
                self._opp_meld_actor = None
            return
        try:
            reaction = self._feed(self.bot, n)
        except Exception as e:
            self._log('feed %s failed: %s' % (ev.get('type'), e))
            reaction = None
        if DEBUG:
            self._log('feed %s %.1fms%s'
                      % (n.get('type'), (time.time() - t0) * 1000.0,
                         ' -> %s' % (reaction or '')[:60] if reaction else ''))
        self._remember(n)
        if _t in ('dahai', 'ankan', 'kakan') and _a != 0:
            self._opp_drawn_actor = None
            self._opp_meld_actor = None
        if reaction:
            try:
                data = json.loads(reaction)
            except Exception:
                data = None
            if isinstance(data, dict):
                self.pending = {'reaction': data, 'log_len': len(self.fed)}
        if n.get('type') == 'start_game':
            pass

    def _recompute(self):
        if not self.fed:
            return None
        kyoku_first = self.kyoku_first
        try:
            bot = self._bot()
            payload = list(self.fed)
            for ev in payload[:-1]:
                self._feed(bot, ev, can_act=False)
            last = payload[-1]
            r = self._feed(bot, last, can_act=True)
            if not r:
                self.pending = {'reaction': None, 'log_len': len(self.fed)}
                return None
            data = json.loads(r)
            self.pending = {'reaction': data, 'log_len': len(self.fed)}
            self.bot = bot
            return data
        except Exception as e:
            self._log('recompute failed: %s' % e)
            return None

    def _current(self):
        p = self.pending
        if p and p.get('log_len') == len(self.fed) and p.get('reaction'):
            return p['reaction']
        if p and p.get('log_len') == len(self.fed):
            return None
        return self._recompute()

    def _reach_discard(self):
        try:
            bot = self._bot()
            for ev in self.fed:
                self._feed(bot, ev, can_act=False)
            r = self._feed(bot, {'type': 'reach', 'actor': 0}, can_act=True)
            if not r:
                return None
            d = json.loads(r)
            if isinstance(d, dict) and d.get('type') == 'dahai':
                return d
        except Exception as e:
            self._log('reach discard failed: %s' % e)
        return None

    def _legal(self, moves):
        try:
            first = moves[0] if moves else None
            if isinstance(first, dict) and first.get('type') not in (
                    'none', 'ryukyoku'):
                self.mirror.validate_reaction(json.dumps(first))
            return True
        except Exception as e:
            self._log('emit rejected %s: %s'
                      % ((moves[0] or {}).get('type') if moves else '?', e))
            return False

    def _moves(self):
        data = self._current()
        if not data:
            return [{'type': 'none', 'actor': 0}]
        _meta = data.get('meta') or {}
        _extra = {}
        if _meta.get('q_values') and _meta.get('mask_bits') is not None:
            try:
                _extra = {'ranked': self._ranked()}
            except Exception:
                _extra = {}
        t = data.get('type')
        body = {k: v for k, v in data.items() if k != 'meta'}
        body.update(_extra)
        if t == 'reach':
            dahai = self._reach_discard()
            if dahai:
                moves = [body, {k: v for k, v in dahai.items()
                                if k != 'meta'}]
                return moves if self._legal(moves) else [
                    {'type': 'none', 'actor': 0}]
            return [body]
        if t in ('dahai', 'pon', 'chi', 'daiminkan', 'ankan', 'kakan',
                 'hora', 'ryukyoku', 'none'):
            moves = [body]
            if t not in ('none',):
                return moves if self._legal(moves) else [
                    {'type': 'none', 'actor': 0}]
            return moves
        return [{'type': 'none', 'actor': 0}]

    def _ranked(self):
        data = self._current()
        if not data:
            return [{'moves': [{'type': 'none', 'actor': 0}], 'score': 0.0}]
        meta = data.get('meta') or {}
        q_values = meta.get('q_values')
        mask_bits = meta.get('mask_bits')
        if not q_values or mask_bits is None:
            return [{'moves': self._moves(), 'score': 0.0}]
        bits = [i for i in range(ACTION_SPACE) if (mask_bits >> i) & 1]
        if len(bits) != len(q_values):
            return [{'moves': self._moves(), 'score': 0.0}]
        real = {k: v for k, v in data.items() if k != 'meta'}
        reach_dahai = None
        out = []
        for aid, q in zip(bits, q_values):
            if aid <= 36:
                pai = _tile_of(aid)
                moves = [{'type': 'dahai', 'actor': 0, 'pai': pai,
                          'tsumogiri': pai == self.last_tsumo}]
            elif aid == 37:
                if reach_dahai is None:
                    reach_dahai = self._reach_discard()
                moves = [{'type': 'reach', 'actor': 0}]
                if reach_dahai:
                    moves.append({k: v for k, v in reach_dahai.items()
                                  if k != 'meta'})
            elif aid in (38, 39, 40):
                moves = [dict(real) if real.get('type') == 'chi'
                         else {'type': 'chi', 'actor': 0}]
            elif aid == 41:
                moves = [dict(real) if real.get('type') == 'pon'
                         else {'type': 'pon', 'actor': 0}]
            elif aid == 42:
                if real.get('type') in ('ankan', 'kakan', 'daiminkan'):
                    moves = [dict(real)]
                else:
                    moves = [{'type': 'kan', 'actor': 0}]
            elif aid == 43:
                moves = [dict(real) if real.get('type') == 'hora'
                         else {'type': 'hora', 'actor': 0}]
            elif aid == 44:
                moves = [{'type': 'ryukyoku'}]
            else:
                moves = [{'type': 'none', 'actor': 0}]
            out.append({'moves': moves, 'score': float(q), 'ev': float(q)})
        out.sort(key=lambda e: -e['score'])
        return out

    def run(self):
        try:
            sys.stdin.reconfigure(encoding='utf-8', errors='replace')
        except Exception:
            pass
        try:
            sys.stdout.reconfigure(encoding='utf-8')
        except Exception:
            pass
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except Exception:
                self._log('bad json line: %r' % line[:80])
                continue
            t = ev.get('type')
            try:
                if t == 'start_game':
                    self.reset(ev.get('kyoku_first', 0))
                elif t == '__ask':
                    _emit(self._moves())
                elif t == '__ask2':
                    _emit(self._ranked())
                else:
                    self.on_event(ev)
            except Exception:
                self._log('handler %s failed:\n%s'
                          % (t, traceback.format_exc()[-800:]))
                if t in ('__ask', '__ask2'):
                    _emit([{'type': 'none', 'actor': 0}])


def main():
    MortalPipe().run()


if __name__ == '__main__':
    main()

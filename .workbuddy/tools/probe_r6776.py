# -*- coding: utf-8 -*-
import importlib.util
import io
import json
import os
import queue
import sys
import time
import types

import numpy as np

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', write_through=True)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MORTAL = os.path.join(ROOT, '.workbuddy', 'mortal')
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(MORTAL, 'lib'))
sys.path.insert(0, os.path.join(MORTAL, 'vendored'))
sys.path.insert(0, MORTAL)

from libriichi.state import PlayerState
import mortal_pipe as mp

FAILS = []


def chk(name, cond, detail=''):
    print('  [%s] %s%s' % ('PASS' if cond else 'FAIL', name,
                           ('  → ' + str(detail)) if detail else ''))
    if not cond:
        FAILS.append(name)


class StateBot:
    def __init__(self, PS):
        self.st = PS(0)
        self.st.update(json.dumps({'type': 'start_game'}))
        self.skips = []

    def react(self, line, can_act=True):
        try:
            self.st.update(line)
        except Exception as e:
            self.skips.append((line[:80], str(e)[:80]))
        return None


def mk_pipe():
    p = object.__new__(mp.MortalPipe)
    p.kyoku_first = 0
    p.fed = []
    p.pending = None
    p.last_tsumo = None
    p.mirror = PlayerState(0)
    p.mirror.update(json.dumps({'type': 'start_game'}))
    p.kyoku_open = False
    p._opp_meld_actor = None
    p._opp_drawn_actor = None
    p.Bot = None
    p.engine = None
    p.device = 'cpu'
    p.PlayerState = PlayerState
    p._log = lambda m: None
    p.bot = StateBot(PlayerState)
    p._bot = lambda: StateBot(PlayerState)
    return p


def ref_events(evs):
    out = []
    drawn = None
    meld = None
    for ev in evs:
        t = ev.get('type')
        a = int(ev.get('actor', 0)) if ev.get('actor') is not None else 0
        if t == 'start_kyoku':
            drawn = None
            meld = None
            out.append(ev)
            continue
        if t == 'tsumo':
            if a != 0:
                drawn = a
                meld = None
            out.append(ev)
            continue
        if t in ('pon', 'chi'):
            if a != 0:
                meld = a
                drawn = None
            out.append(ev)
            continue
        if t == 'daiminkan':
            if a != 0:
                meld = None
                drawn = None
            out.append(ev)
            continue
        if t in ('reach', 'dahai', 'ankan', 'kakan'):
            if a != 0 and drawn != a and meld != a:
                out.append({'type': 'tsumo', 'actor': a, 'pai': '?'})
                drawn = a
            out.append(ev)
            if t in ('dahai', 'ankan', 'kakan') and a != 0:
                drawn = None
                meld = None
            continue
        out.append(ev)
    return out


def sk(oya=1):
    return {'type': 'start_kyoku', 'bakaze': 'E', 'kyoku': 1, 'honba': 0,
            'kyotaku': 0, 'oya': oya, 'scores': [25000] * 4,
            'dora_marker': '1s',
            'tehais': [['1m', '2m', '3m', '4m', '5m', '6m', '7m', '8m',
                        '9m', '1p', '2p', '3p', '4p'],
                       ['?'] * 13, ['?'] * 13, ['?'] * 13]}


def run_seq(evs):
    p = mk_pipe()
    for e in evs:
        p.on_event(e)
    return p


def syn_list(p):
    return [(i, e) for i, e in enumerate(p.fed)
            if e.get('type') == 'tsumo' and int(e.get('actor', 0)) != 0]


def main():
    print('== A. longest 77-dahai record: obs equality (1012 channels) ==')
    rows = [json.loads(l) for l in
            open(os.path.join(ROOT, 'logs', 'ako_record_20261216.jsonl'),
                 encoding='utf-8') if l.strip()]
    best_i, best_n = -1, -1
    for i, r in enumerate(rows):
        evs = r.get('record') or []
        if not evs or evs[0].get('type') != 'start_kyoku':
            continue
        n = sum(1 for e in evs if e.get('type') == 'dahai')
        if n > best_n:
            best_i, best_n = i, n
    chk('A0 longest record has 77 dahai', best_n == 77, 'idx=%d dahai=%d' % (best_i, best_n))
    rec = rows[best_i]['record']
    re_evs = ref_events(rec)

    p = mk_pipe()
    for ev in rec:
        p.on_event(ev)
    obs_p, mask_p = p.mirror.encode_obs(4, False)
    st = PlayerState(0)
    st.update(json.dumps({'type': 'start_game'}))
    for e in re_evs:
        st.update(json.dumps(e, ensure_ascii=False))
    obs_r, mask_r = st.encode_obs(4, False)
    chk('A1 final encode_obs 1012 channels identical',
        obs_p.shape == (1012, 34) and np.array_equal(obs_p, obs_r),
        'maxdiff=%.6g' % float(np.abs(obs_p - obs_r).max()))
    chk('A2 final action mask identical', np.array_equal(mask_p, mask_r))
    obs_b, _ = p.bot.st.encode_obs(4, False)
    chk('A3 bot state identical to reference', np.array_equal(obs_b, obs_r))
    chk('A3b no bot feed skipped on replay', not p.bot.skips, p.bot.skips[:2])
    n_syn = len(syn_list(p))
    chk('A4 synthesized opponent tsumo count = 52', n_syn == 52, n_syn)
    chk('A5 final ch717 == 0 (tiles_left=0)',
        abs(float(obs_p[717].max()) - 0.0) < 1e-6,
        float(obs_p[717].max()))

    cnt = 0
    idx1 = None
    for i, e in enumerate(re_evs):
        if e.get('type') == 'tsumo':
            cnt += 1
            if 70 - cnt == 1:
                idx1 = i
    rec_i = sum(1 for e in re_evs[:idx1 + 1]
                if not (e.get('type') == 'tsumo'
                        and int(e.get('actor', 0)) != 0)) - 1
    p2 = mk_pipe()
    for ev in rec[:rec_i + 1]:
        p2.on_event(ev)
    obs_p2, _ = p2.mirror.encode_obs(4, False)
    st2 = PlayerState(0)
    st2.update(json.dumps({'type': 'start_game'}))
    for e in re_evs[:idx1 + 1]:
        st2.update(json.dumps(e, ensure_ascii=False))
    obs_r2, _ = st2.encode_obs(4, False)
    chk('A6 haitei checkpoint (tiles_left=1) channels identical',
        np.array_equal(obs_p2, obs_r2),
        'maxdiff=%.6g' % float(np.abs(obs_p2 - obs_r2).max()))
    chk('A7 haitei ch717 == 1/69',
        abs(float(obs_p2[717].max()) - 1.0 / 69.0) < 1e-5,
        '%r vs %r' % (float(obs_p2[717].max()), 1.0 / 69.0))
    raw = PlayerState(0)
    raw.update(json.dumps({'type': 'start_game'}))
    for e in rec[:rec_i + 1]:
        raw.update(json.dumps(e, ensure_ascii=False))
    obs_bad, _ = raw.encode_obs(4, False)
    chk('A8 pre-fix baseline ch717 ~= 0.7536 (52/69)',
        abs(float(obs_bad[717].max()) - 52.0 / 69.0) < 1e-4,
        float(obs_bad[717].max()))

    print('== B. boundary cases ==')
    p = run_seq([sk(1), {'type': 'dahai', 'actor': 1, 'pai': 'E',
                         'tsumogiri': False}])
    s = syn_list(p)
    chk('B1 dealer first discard synthesizes 1 tsumo',
        len(s) == 1 and s[0][1]['actor'] == 1
        and [e.get('type') for e in p.fed] == ['start_kyoku', 'tsumo', 'dahai'],
        [e.get('type') for e in p.fed])

    p = run_seq([sk(1),
                 {'type': 'dahai', 'actor': 1, 'pai': 'E', 'tsumogiri': False},
                 {'type': 'pon', 'actor': 2, 'pai': 'E', 'target': 1,
                  'consumed': ['E', 'E']},
                 {'type': 'dahai', 'actor': 2, 'pai': '5m', 'tsumogiri': False},
                 {'type': 'chi', 'actor': 3, 'pai': '5m', 'target': 2,
                  'consumed': ['4m', '6m']},
                 {'type': 'dahai', 'actor': 3, 'pai': 'P', 'tsumogiri': False}])
    s = syn_list(p)
    types = [e.get('type') for e in p.fed]
    chk('B2 pon/chi followed by dahai: no tsumo synthesized',
        len(s) == 1 and s[0][1]['actor'] == 1
        and types == ['start_kyoku', 'tsumo', 'dahai', 'pon', 'dahai', 'chi', 'dahai'],
        types)

    p = run_seq([sk(1),
                 {'type': 'dahai', 'actor': 1, 'pai': 'E', 'tsumogiri': False},
                 {'type': 'dahai', 'actor': 2, 'pai': '5m', 'tsumogiri': False},
                 {'type': 'reach', 'actor': 1},
                 {'type': 'dahai', 'actor': 1, 'pai': 'F', 'tsumogiri': False},
                 {'type': 'reach_accepted', 'actor': 1}])
    s = syn_list(p)
    types = [e.get('type') for e in p.fed]
    chk('B3 reach->dahai synthesizes exactly 1 tsumo',
        [e['actor'] for _, e in s] == [1, 2, 1]
        and types.count('tsumo') == 3
        and types[-2:] == ['dahai', 'reach_accepted'],
        [e['actor'] for _, e in s])

    for ktype, kev in (
        ('ankan', {'type': 'ankan', 'actor': 1,
                   'consumed': ['P', 'P', 'P', 'P']}),
        ('kakan', {'type': 'kakan', 'actor': 1, 'pai': 'P',
                   'consumed': ['P', 'P', 'P']}),
    ):
        p = run_seq([sk(1),
                     {'type': 'dahai', 'actor': 1, 'pai': 'E', 'tsumogiri': False},
                     kev,
                     {'type': 'dora', 'dora_marker': '2s'},
                     {'type': 'dahai', 'actor': 1, 'pai': 'F', 'tsumogiri': False}])
        s = syn_list(p)
        types = [e.get('type') for e in p.fed]
        chk('B4 %s synthesizes normal + rinshan (2 tsumos for actor 1)' % ktype,
            [e['actor'] for _, e in s] == [1, 1, 1]
            and types == ['start_kyoku', 'tsumo', 'dahai', 'tsumo', ktype,
                          'dora', 'tsumo', 'dahai']
            and not p.bot.skips,
            (types, p.bot.skips[:1]))

    p = run_seq([sk(1),
                 {'type': 'dahai', 'actor': 1, 'pai': 'E', 'tsumogiri': False},
                 {'type': 'daiminkan', 'actor': 2, 'pai': '5m', 'target': 1,
                  'consumed': ['5m', '5m', '5m']},
                 {'type': 'dora', 'dora_marker': '2s'},
                 {'type': 'dahai', 'actor': 2, 'pai': 'P', 'tsumogiri': False}])
    s = syn_list(p)
    types = [e.get('type') for e in p.fed]
    chk('B5 daiminkan: no tsumo before, 1 rinshan tsumo before dahai',
        [e['actor'] for _, e in s] == [1, 2]
        and types == ['start_kyoku', 'tsumo', 'dahai', 'daiminkan', 'dora',
                      'tsumo', 'dahai'],
        types)

    p = run_seq([sk(1),
                 {'type': 'tsumo', 'actor': 1, 'pai': '?'},
                 {'type': 'dahai', 'actor': 1, 'pai': 'E', 'tsumogiri': False}])
    types = [e.get('type') for e in p.fed]
    chk('B6 external opponent tsumo not duplicated',
        types == ['start_kyoku', 'tsumo', 'dahai']
        and len([e for e in p.fed if e.get('type') == 'tsumo']) == 1,
        types)

    print('== C. opponent riichi reach_accepted delay ==')
    spec = importlib.util.spec_from_file_location(
        'main_mod_r6776', os.path.join(ROOT, '日麻记牌器增强版.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    G = mod.CompleteMahjongRecordEnhancedGUI

    def mk_gui():
        g = object.__new__(G)
        g._ako_on = True
        g._ako_my_abs = 1
        g._ako_record = []
        g._ako_doras_fed = []
        g._ako_pending = False
        g._ako_answer = None
        g._ako_last_dahai_ts = 0.0
        g._ako_tsumo_ts = 0.0
        g._ako_pending_reach_actor = None
        g._ako_queue = queue.Queue()
        g._ako_pipe_write = lambda ev: True
        g._ako_ensure_pipe = lambda: True
        g._ako_drain_stale = lambda: None
        g._ako_sync_doras = lambda gd: None
        return g

    g = mk_gui()
    g._ako_on_discard({'seat': 2, 'tile': '5m', 'is_liqi': True,
                       'moqie': False})
    rec_types = [e.get('type') for e in g._ako_record]
    chk('C1 opponent riichi: only reach+dahai fed, last_event_kind=dahai',
        rec_types == ['reach', 'dahai']
        and g._ako_last_event_kind == 'dahai'
        and g._ako_last_event_actor == 1
        and g._ako_pending_reach_actor == 1
        and g._ako_last_dahai_ts > 0.0,
        (rec_types, g._ako_last_event_kind, g._ako_pending_reach_actor))
    g._ako_queue.put(json.dumps([
        {'type': 'pon', 'actor': 0, 'pai': '5m', 'consumed': ['5m', '5m']}]))
    pv = g._ako_peek_reaction(1.0)
    chk('C2 opponent riichi declaration: peek_reaction still answers',
        isinstance(pv, dict) and pv.get('type') == 'pon', pv)

    g2 = mk_gui()
    g2._ako_on_discard({'seat': 2, 'tile': '5m', 'is_liqi': True, 'moqie': False})
    g2._ako_on_deal({'seat': 0, 'tile': ''})
    rec_types = [e.get('type') for e in g2._ako_record]
    chk('C3 next deal flushes reach_accepted first',
        rec_types == ['reach', 'dahai', 'reach_accepted']
        and g2._ako_pending_reach_actor is None
        and g2._ako_record[2].get('actor') == 1,
        rec_types)

    g3 = mk_gui()
    g3._ako_on_discard({'seat': 2, 'tile': '5m', 'is_liqi': True, 'moqie': False})
    g3._ako_on_meld({'seat': 1, 'meld_type': 1,
                     'tiles': ['5m', '5m', '5m'], 'froms': [1, 1, 2]})
    rec_types = [e.get('type') for e in g3._ako_record]
    chk('C4 next meld flushes reach_accepted before meld',
        rec_types == ['reach', 'dahai', 'reach_accepted', 'pon']
        and g3._ako_record[2].get('actor') == 1,
        rec_types)

    g4 = mk_gui()
    g4._ako_on_discard({'seat': 2, 'tile': '5m', 'is_liqi': True, 'moqie': False})
    g4._ako_on_discard({'seat': 0, 'tile': '9p', 'moqie': True})
    rec_types = [e.get('type') for e in g4._ako_record]
    chk('C5 next discard flushes reach_accepted before discard',
        rec_types == ['reach', 'dahai', 'reach_accepted', 'dahai']
        and g4._ako_record[2].get('actor') == 1,
        rec_types)

    g5 = mk_gui()
    g5._ako_on_discard({'seat': 2, 'tile': '5m', 'is_liqi': True, 'moqie': False})
    g5._ako_on_gang({'seat': 0, 'tile': '5z', 'meld_type': 3})
    rec_types = [e.get('type') for e in g5._ako_record]
    chk('C6 next gang flushes reach_accepted before ankan',
        rec_types == ['reach', 'dahai', 'reach_accepted', 'ankan'],
        rec_types)

    g6 = mk_gui()
    g6._ako_on_discard({'seat': 1, 'tile': '5m', 'is_liqi': True,
                        'moqie': False})
    rec_types = [e.get('type') for e in g6._ako_record]
    chk('C7 my own riichi still immediate reach/dahai/reach_accepted',
        rec_types == ['reach', 'dahai', 'reach_accepted']
        and g6._ako_pending is False
        and g6._ako_pending_reach_actor is None,
        rec_types)

    g7 = mk_gui()
    g7._ako_on = False
    g7._ako_pending_reach_actor = 2
    g7._ako_round_start_ts = 0
    g7._ako_bakaze = 'E'
    g7._ako_pipe_kf = 0
    g7._is_my_seat_confirmed = lambda: True
    g7._get_my_abs_seat_num = lambda: 1
    g7._ako_dump_record = lambda reason: None
    g7._ako_queue_drain = lambda: None
    g7._ako_kill_pipe = lambda: None
    g7._ako_on_new_round({'tiles': ['1m', '2m', '3m', '4m', '5m', '6m', '7m',
                                    '8m', '9m', '1p', '2p', '3p'],
                          'dealer': 1, 'scores': [25000] * 4,
                          'doras': ['1s'], 'chang': 0, 'ben': 0,
                          'liqibang': 0})
    chk('C8 _ako_on_new_round resets pending reach actor',
        g7._ako_pending_reach_actor is None,
        g7._ako_pending_reach_actor)

    g8 = mk_gui()
    g8._ako_pending_reach_actor = 2
    g8._ako_dora_n = 0
    g8._ako_doras_fed = []
    g8._ako_doras_dirty = False
    g8._ako_disabled = False
    g8._ako_replaying = False
    g8.majsoul_game_state = importlib.import_module('types').SimpleNamespace(
        _last_restore_events=[])
    g8._ako_reset_pipe_for_new_game = lambda: None
    g8._ako_invalidate = lambda reason='': None
    old_live = mod.AKOCHAN_LIVE
    mod.AKOCHAN_LIVE = True
    try:
        g8._ako_on_sync_rebuild()
    finally:
        mod.AKOCHAN_LIVE = old_live
    chk('C9 _ako_on_sync_rebuild resets pending reach actor',
        g8._ako_pending_reach_actor is None,
        g8._ako_pending_reach_actor)

    print('== D. interceptor fetch delay / 1004 backoff ==')
    import threading
    import majsoul_interceptor as mi

    dflt = mi.MajsoulInterceptor.request_game_record_fetch.__defaults__
    chk('D1 request_game_record_fetch default delay = 15.0',
        isinstance(dflt, tuple) and dflt[-1] == 15.0, dflt)

    class FakeTimer:
        made = []

        def __init__(self, interval, function, args=(), kwargs=None):
            FakeTimer.made.append((interval, getattr(function, '__name__', '?')))
            self.daemon = False

        def start(self):
            pass

        def cancel(self):
            pass

    orig_timer = threading.Timer
    ic = object.__new__(mi.MajsoulInterceptor)
    ic._lock = threading.RLock()
    ic._record_fetch_seqs = {}
    ic._log = lambda m, lv='INFO': None
    FakeTimer.made = []
    threading.Timer = FakeTimer
    mi.threading.Timer = FakeTimer
    try:
        ef = b'\x08\xec\x07'
        data = b'\x0a' + bytes([len(ef)]) + ef
        for k in range(4):
            ic._record_fetch_seqs[100 + k] = 'uuid-r6776'
            ic._on_game_record_fetched({'msg_index': 100 + k, 'data': data})
    finally:
        threading.Timer = orig_timer
        mi.threading.Timer = orig_timer
    gaps = [m[0] for m in FakeTimer.made]
    chk('D2 1004 retries use ladder [15, 30, 60], max 3 retries',
        gaps == [15.0, 30.0, 60.0], gaps)
    chk('D3 retry scheduler targets _fire_game_record_fetch',
        all(m[1] == '_fire_game_record_fetch' for m in FakeTimer.made),
        FakeTimer.made)

    if FAILS:
        print('PROBE_R6776: %d FAILED: %s' % (len(FAILS), FAILS))
        sys.exit(1)
    print('PROBE_R6776: ALL PASS')


if __name__ == '__main__':
    main()

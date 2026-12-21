# -*- coding: utf-8 -*-
"""离线考卷：真实对局日志逐手对比 Mortal 与实际出牌，重点看今天点在哪。

数据：
  logs/ako_record_<date>.jsonl        我方视角逐巡 mjai 记录（每行一局）
  logs/replay_<date>*_game_end.json   score_history（含 hule 的分数/座位）

判定点炮：record 的 scores 与某条 hule 的 scores 旋转匹配（找我的绝对座），
我的 delta < 0 且只有一个正项 ⇒ 我被荣和；该局最后一张我方出牌即点炮牌。

用法：python -I .workbuddy/mortal/exam_today.py --date 20261214
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(HERE, 'lib'))
sys.path.insert(0, os.path.join(HERE, 'vendored'))
sys.path.insert(0, HERE)

import mortal_pipe as mp


def norm(pai):
    return {'5mr': '5m', '5pr': '5p', '5sr': '5s',
            '0m': '5m', '0p': '5p', '0s': '5s'}.get(str(pai or ''),
                                                    str(pai or ''))


def load_hules(date):
    out = []
    files = (glob.glob(os.path.join(ROOT, 'logs',
                                    'replay_%s*_game_end.json' % date))
             + glob.glob(os.path.join(ROOT, 'logs',
                                      'mahjong_session_%s*_on_close.json'
                                      % date)))
    for f in files:
        try:
            d = json.load(open(f, encoding='utf-8'))
        except Exception:
            continue
        for r in d.get('score_history') or []:
            if isinstance(r, dict) and r.get('tag') == 'hule' \
                    and isinstance(r.get('scores'), list):
                out.append({'ts': r.get('ts'), 'scores': r['scores'],
                            'delta': r.get('delta') or []})
    return out


def rot_match(rec_scores, hule_scores):
    if not rec_scores or not hule_scores \
            or len(rec_scores) != len(hule_scores):
        return None
    for r in range(4):
        if [hule_scores[(r + i) % 4] for i in range(4)] == list(rec_scores):
            return r
    return None


def engine(weights=None):
    import torch
    torch.set_num_threads(4)
    from model import Brain, DQN
    from engine import MortalEngine
    from libriichi.mjai import Bot
    from libriichi.state import PlayerState
    path = weights or os.path.join(HERE, 'mortal_298k.pth')
    st, ver, num_blocks, conv_channels = mp.load_weights(path)
    b = Brain(version=ver, num_blocks=num_blocks,
              conv_channels=conv_channels).eval()
    d = DQN(version=ver).eval()
    b.load_state_dict(st['mortal'])
    d.load_state_dict(st['current_dqn'])
    dev = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    eng = MortalEngine(b, d, is_oracle=False, version=ver, device=dev,
                       enable_amp=False, enable_quick_eval=False,
                       enable_rule_based_agari_guard=True, name='exam')
    return eng, Bot, PlayerState


def decide(bot, fed, Bot, ev_before):
    r = None
    try:
        r = bot.react(json.dumps(ev_before, ensure_ascii=False))
    except Exception:
        r = None
    return r


def reach_discard(eng, Bot, fed):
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--date', default='20261214')
    ap.add_argument('--weights', default='')
    args = ap.parse_args()
    recs = [json.loads(x) for x in
            open(os.path.join(ROOT, 'logs',
                              'ako_record_%s.jsonl' % args.date),
                 encoding='utf-8') if x.strip()]
    hules = load_hules(args.date)
    eng, Bot, PlayerState = engine(args.weights or None)

    total = agree = 0
    east4 = []
    dealins = []
    for gi, rec in enumerate(recs):
        rec_scores = rec.get('scores') or []
        ts = rec.get('ts')
        tsv = None
        try:
            tsv = time.mktime(time.strptime(ts, '%Y-%m-%d %H:%M:%S'))
        except Exception:
            pass
        dealin = False
        for h in hules:
            r = rot_match(rec_scores, h['scores'])
            if r is None:
                continue
            if tsv is not None and h.get('ts') is not None \
                    and abs(float(h['ts']) - tsv) > 180:
                continue
            dl = h['delta']
            if r < len(dl) and dl[r] is not None and dl[r] < 0:
                if len([v for v in dl if v and v > 0]) == 1:
                    dealin = True
            break

        evs = rec.get('record') or []
        bot = Bot(eng, 0)
        st = PlayerState(0)
        st.update(json.dumps({'type': 'start_game'}))
        bot.react(json.dumps({'type': 'start_game'}))
        fed = [{'type': 'start_game'}]
        pending = None
        kyoku4 = False
        last_decision = None
        last_decision = None
        self_dahais = []
        for ev in evs:
            if ev.get('type') == 'start_kyoku':
                kyoku4 = (str(ev.get('bakaze')) == 'E'
                          and int(ev.get('kyoku') or 0) == 4)
            nev = mp.normalize(ev, 4)
            if nev is None:
                continue
            status, _ = mp.mirror_update(st, nev)
            if status == 'healed':
                heal = {'type': 'tsumo', 'actor': 0, 'pai': nev.get('pai')}
                fed.append(heal)
                try:
                    bot.react(json.dumps(heal))
                except Exception:
                    pass
            elif status == 'skip':
                continue
            try:
                r = bot.react(json.dumps(nev, ensure_ascii=False))
            except Exception:
                r = None
            if r:
                try:
                    pending = json.loads(r)
                except Exception:
                    pending = None
            fed.append(nev)
            if ev.get('type') == 'dahai' and int(ev.get('actor', -1)) == 0:
                self_dahais.append(nev)
                actual = norm(ev.get('pai'))
                if pending and pending.get('type') in ('dahai', 'reach'):
                    if pending.get('type') == 'reach':
                        mt = reach_discard(eng, Bot, fed[:-1])
                        same = False
                    else:
                        mt = norm(pending.get('pai'))
                        same = (mt == actual)
                    total += 1
                    if same:
                        agree += 1
                    if kyoku4:
                        east4.append(same)
                    last_decision = {
                        'gi': gi, 'kyoku4': kyoku4,
                        'actual': actual, 'mortal': mt,
                        'mortal_type': pending.get('type'),
                        'same': same}
                pending = None
        if dealin and last_decision is not None:
            dealins.append(last_decision)

    print('records=%d  hule=%d' % (len(recs), len(hules)))
    print('我方出牌决策=%d  Mortal==实际 %.1f%%'
          % (total, 100.0 * agree / max(1, total)))
    if east4:
        print('东4 切片 n=%d  一致 %.1f%%'
              % (len(east4), 100.0 * sum(east4) / len(east4)))
    print('点炮局（可对齐到 hule 且判定为被荣和）=%d' % len(dealins))
    avoid = sum(1 for d in dealins if not d['same'])
    for d in dealins[:12]:
        print('  局%-3d %s实际=%s  Mortal=%s(%s)  %s'
              % (d['gi'], '东4 ' if d['kyoku4'] else '',
                 d['actual'], d['mortal'] or '-', d['mortal_type'],
                 '不同(可能避开)' if not d['same'] else '同牌'))
    print('点炮点里 Mortal 与实际不同 = %d/%d' % (avoid, len(dealins)))


if __name__ == '__main__':
    main()

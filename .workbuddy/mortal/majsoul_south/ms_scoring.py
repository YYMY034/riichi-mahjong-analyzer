import argparse
import glob
import gzip
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
MORTAL = os.path.dirname(HERE)
for _p in (os.path.join(MORTAL, 'lab', 'arena'), os.path.join(MORTAL, 'vendored'), MORTAL, HERE):
    if _p not in sys.path:
        sys.path.append(_p)

SCHEMES = {
    'jade_h2': [125.0, 60.0, -5.0, -195.0],
    'jade_h3': [125.0, 60.0, -5.0, -210.0],
    'throne_s1': [125.0, 60.0, -5.0, -225.0],
    'tenhou_fm': [90.0, 45.0, 0.0, -135.0],
    'tenhou_fm_rankonly': [90.0, 45.0, 0.0, -135.0],
    'old_pts': [6.0, 4.0, 2.0, 0.0],
}
SPLIT_SEAT = {'a': 0, 'b': 1, 'c': 2, 'd': 3}


def set_below_normal():
    try:
        import ctypes
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)
    except Exception:
        pass


def rank_of(scores):
    order = sorted(range(4), key=lambda i: (-scores[i], i))
    out = [0] * 4
    for pos, seat in enumerate(order):
        out[seat] = pos
    return out


def ms_pt(scheme, rank, final_score):
    u = SCHEMES[scheme]
    if scheme.endswith('_rankonly') or scheme == 'old_pts':
        return float(u[int(rank)])
    return float(u[int(rank)]) + (float(final_score) - 25000.0) / 1000.0


def read_log(path):
    evs = []
    with gzip.open(path, 'rt', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line:
                evs.append(json.loads(line))
    scores = [25000, 25000, 25000, 25000]
    kyotaku = 0
    kyokus = []
    cur = None
    kyotaku_mismatch = 0
    ended = False
    for ev in evs:
        t = ev.get('type')
        if t == 'start_kyoku':
            if cur is not None:
                cur['end_scores'] = list(scores)
                cur['kyotaku_end'] = kyotaku
                kyokus.append(cur)
            sc = [int(x) for x in (ev.get('scores') or [25000] * 4)]
            if len(kyokus) > 0 and int(ev.get('kyotaku', 0)) != kyotaku:
                kyotaku_mismatch += 1
            scores = list(sc)
            kyotaku = int(ev.get('kyotaku', 0))
            cur = {'bakaze': ev.get('bakaze'), 'kyoku': int(ev.get('kyoku') or 1),
                   'honba': int(ev.get('honba') or 0), 'oya': int(ev.get('oya') or 0),
                   'kyotaku_start': kyotaku, 'start_scores': list(sc), 'reaches': 0,
                   'hora': [], 'ryukyoku': None, 'deltas': [0, 0, 0, 0]}
        elif t == 'reach_accepted':
            a = int(ev['actor'])
            scores[a] -= 1000
            kyotaku += 1
            if cur is not None:
                cur['reaches'] += 1
        elif t == 'hora':
            d = [int(x) for x in (ev.get('deltas') or [0, 0, 0, 0])]
            scores = [a + b for a, b in zip(scores, d)]
            if cur is not None:
                cur['hora'].append({'actor': ev.get('actor'), 'target': ev.get('target'), 'deltas': d})
                cur['deltas'] = [a + b for a, b in zip(cur['deltas'], d)]
            kyotaku = 0
        elif t == 'ryukyoku':
            d = [int(x) for x in (ev.get('deltas') or [0, 0, 0, 0])]
            scores = [a + b for a, b in zip(scores, d)]
            if cur is not None:
                cur['ryukyoku'] = {'reason': ev.get('reason'), 'deltas': d}
                cur['deltas'] = [a + b for a, b in zip(cur['deltas'], d)]
        elif t == 'end_game':
            ended = True
    if cur is not None:
        cur['end_scores'] = list(scores)
        cur['kyotaku_end'] = kyotaku
        kyokus.append(cur)
    leftover = 0
    if kyotaku > 0:
        top = max(range(4), key=lambda i: (scores[i], -i))
        scores[top] += 1000 * kyotaku
        leftover = kyotaku
    final_scores = list(scores)
    return {'events': evs, 'kyokus': kyokus, 'final_scores': final_scores,
            'final_rank': rank_of(final_scores), 'tobi': bool(any(s < 0 for s in final_scores)),
            'tie': bool(len(set(final_scores)) < 4), 'sum_ok': bool(sum(final_scores) == 100000),
            'leftover_kyotaku': leftover, 'kyotaku_mismatch': kyotaku_mismatch, 'ended': ended}


def renchan_check(kyokus):
    ok = 0
    bad = 0
    examples = []
    for i in range(len(kyokus) - 1):
        a = kyokus[i]
        b = kyokus[i + 1]
        if b['kyoku'] == 1 and b['bakaze'] != a['bakaze']:
            continue
        oya = int(a['oya'])
        if a['hora']:
            renchan = any(int(h['actor']) == oya for h in a['hora'])
            has_hora = True
        else:
            d = a['ryukyoku']['deltas'] if a['ryukyoku'] else [0, 0, 0, 0]
            pos = sorted(set(x for x in d if x > 0))
            neg = sorted(set(x for x in d if x < 0))
            std = (len(pos) == 1 and len(neg) == 1 and (pos[0], neg[0]) in ((3000, -1000), (1500, -1500), (1000, -3000))
                   and all(x in (pos[0], neg[0]) for x in d))
            if not std:
                continue
            renchan = d[oya] > 0
            has_hora = False
        exp_oya = oya if renchan else (oya + 1) % 4
        exp_honba = int(a['honba']) + 1 if (renchan or not has_hora) else 0
        exp_kyoku = int(a['kyoku']) if renchan else int(a['kyoku']) + 1
        good = (int(b['oya']) == exp_oya and int(b['honba']) == exp_honba and int(b['kyoku']) == exp_kyoku)
        if good:
            ok += 1
        else:
            bad += 1
            if len(examples) < 5:
                examples.append({'prev': {'bakaze': a['bakaze'], 'kyoku': a['kyoku'], 'honba': a['honba'],
                                          'oya': oya, 'hora': len(a['hora']), 'ryukyoku': bool(a['ryukyoku']),
                                          'rd': a['ryukyoku']['deltas'] if a['ryukyoku'] else None},
                                 'next': {'bakaze': b['bakaze'], 'kyoku': b['kyoku'], 'honba': b['honba'], 'oya': b['oya']}})
    return {'ok': ok, 'bad': bad, 'examples': examples}


def verify_rules(paths, out_path, max_games=0):
    n = 0
    tobi = 0
    tobi_ok = 0
    zero_continue = 0
    zero_end = 0
    sum_ok = 0
    sum_bad = 0
    km = 0
    dbl = 0
    dbl_examples = []
    ties = 0
    tie_examples = []
    left = 0
    ren_ok = 0
    ren_bad = 0
    ren_ex = []
    zero_continue_ex = []
    tobi_examples = []
    for p in paths:
        if max_games and n >= max_games:
            break
        try:
            g = read_log(p)
        except BaseException:
            continue
        n += 1
        ks = g['kyokus']
        if g['tobi']:
            tobi += 1
            last = ks[-1]
            if any(s < 0 for s in last['end_scores']):
                tobi_ok += 1
            if len(tobi_examples) < 3:
                tobi_examples.append({'path': os.path.basename(p), 'n_kyoku': len(ks),
                                      'final_scores': g['final_scores'],
                                      'last_deltas': last['deltas'], 'last_hora': last['hora'],
                                      'last_ryukyoku': bool(last['ryukyoku'])})
        if g['sum_ok']:
            sum_ok += 1
        else:
            sum_bad += 1
        km += g['kyotaku_mismatch']
        if g['leftover_kyotaku']:
            left += 1
        for k in ks:
            if len(k['hora']) >= 2:
                dbl += 1
                if len(dbl_examples) < 5:
                    dbl_examples.append({'path': os.path.basename(p), 'bakaze': k['bakaze'], 'kyoku': k['kyoku'],
                                         'hora': k['hora'], 'deltas': k['deltas']})
        for i in range(len(ks) - 1):
            a, b = ks[i], ks[i + 1]
            for s in range(4):
                if a['end_scores'][s] == 0:
                    if b['start_scores'][s] == 0 and b['bakaze'] == a['bakaze'] and b['kyoku'] == a['kyoku'] and b['honba'] == a['honba'] + 1 and not a['hora']:
                        pass
                    zero_continue += 1
                    if len(zero_continue_ex) < 3:
                        zero_continue_ex.append({'path': os.path.basename(p), 'seat': s,
                                                 'after': a['bakaze'], 'kyoku': a['kyoku'],
                                                 'next': (b['bakaze'], b['kyoku'], b['honba'])})
                    break
        if g['final_scores'] and any(s == 0 for s in g['final_scores']):
            zero_end += 1
        if g['tie']:
            ties += 1
            if len(tie_examples) < 5:
                tie_examples.append({'path': os.path.basename(p), 'final_scores': g['final_scores'],
                                     'rank': g['final_rank']})
        rc = renchan_check(ks)
        ren_ok += rc['ok']
        ren_bad += rc['bad']
        if rc['examples'] and len(ren_ex) < 5:
            ren_ex.extend(rc['examples'][:5 - len(ren_ex)])
    res = {'games': n, 'tobi_games': tobi, 'tobi_negative_at_last_kyoku': tobi_ok,
           'tobi_examples': tobi_examples, 'zero_score_continue_samples': zero_continue,
           'zero_continue_examples': zero_continue_ex, 'zero_final_games': zero_end,
           'sum_100000_ok': sum_ok, 'sum_bad': sum_bad, 'kyotaku_field_mismatch': km,
           'games_with_leftover_kyotaku': left, 'double_ron_kyokus': dbl, 'double_ron_examples': dbl_examples,
           'tie_games': ties, 'tie_examples': tie_examples,
           'renchan_transitions_ok': ren_ok, 'renchan_transitions_bad': ren_bad, 'renchan_bad_examples': ren_ex}
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    return res


def load_s42(path, device, name='s42', amp=True, quick=True):
    import torch
    from model import Brain, DQN
    from engine import MortalEngine
    st = torch.load(path, map_location='cpu', weights_only=True)
    cfg = st.get('config') or {}
    ctl = cfg.get('control') or {}
    rs = cfg.get('resnet') or {}
    ver = int(ctl.get('version', 4))
    blocks = int(rs.get('num_blocks', 40))
    ch = int(rs.get('conv_channels', 192))
    brain = Brain(version=ver, num_blocks=blocks, conv_channels=ch)
    dqn = DQN(version=ver)
    brain.load_state_dict(st['mortal'])
    dqn.load_state_dict(st['current_dqn'])
    brain.to(device)
    dqn.to(device)
    return MortalEngine(brain, dqn, is_oracle=False, version=ver, device=device,
                        enable_amp=amp, enable_quick_eval=quick,
                        enable_rule_based_agari_guard=True, name=name)


def arena_check(seeds, seed_start, log_dir, out_path):
    import torch
    from libriichi.arena import OneVsThree
    device = torch.device('cuda')
    os.makedirs(log_dir, exist_ok=True)
    for p in glob.glob(os.path.join(log_dir, '*.json.gz')):
        os.remove(p)
    w = os.path.join(MORTAL, 'weights', 's42-inference.pth')
    chal = load_s42(w, device, 's42_a')
    champ = load_s42(w, device, 's42_b')
    env = OneVsThree(disable_progress_bar=True, log_dir=log_dir, length=8)
    t0 = time.time()
    rankings = env.py_vs_py(challenger=chal, champion=champ,
                            seed_start=(seed_start, 0x5A17), seed_count=seeds)
    elapsed = time.time() - t0
    files = sorted(glob.glob(os.path.join(log_dir, '*.json.gz')))
    paths = []
    tobi = 0
    sum_ok = 0
    km = 0
    n = 0
    for p in files:
        try:
            g = read_log(p)
        except BaseException:
            continue
        paths.append(p)
        n += 1
        tobi += int(g['tobi'])
        sum_ok += int(g['sum_ok'])
        km += g['kyotaku_mismatch']
    res = {'seeds': seeds, 'games': n, 'elapsed_s': round(elapsed, 2),
           'games_per_s': round(n / max(1e-6, elapsed), 3), 'rankings': list(map(int, rankings)),
           'tobi': tobi, 'sum_ok': sum_ok, 'kyotaku_mismatch': km}
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=('verify', 'arena'))
    ap.add_argument('--logs-glob', default='')
    ap.add_argument('--max-games', type=int, default=0)
    ap.add_argument('--out', default=os.path.join(HERE, 'rule_verify.json'))
    ap.add_argument('--seeds', type=int, default=2)
    ap.add_argument('--seed-start', type=int, default=150000)
    ap.add_argument('--log-dir', default=os.path.join(HERE, 'arena_check_logs'))
    args = ap.parse_args()
    if args.cmd == 'verify':
        pats = [args.logs_glob] if args.logs_glob else [
            os.path.join(MORTAL, 'checkpoints', 'grp_rl', 'iter_*', 'gen', 'it*', '*', '*.json.gz'),
            os.path.join(MORTAL, 'lab', 'arena_logs_smoke', '*.json.gz'),
        ]
        paths = []
        for pat in pats:
            paths.extend(sorted(glob.glob(pat)))
        res = verify_rules(paths, args.out, args.max_games)
        print(json.dumps(res, ensure_ascii=False, indent=1)[:3000])
    else:
        res = arena_check(args.seeds, args.seed_start, args.log_dir, args.out)
        print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()

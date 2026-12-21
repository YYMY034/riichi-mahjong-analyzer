import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
MORTAL = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(MORTAL))
for _p in (HERE, MORTAL, os.path.join(MORTAL, 'lab', 'arena'), os.path.join(MORTAL, 'vendored'),
           os.path.join(MORTAL, 'oppnet_search'), os.path.join(MORTAL, 'search_mvp')):
    if _p not in sys.path:
        sys.path.append(_p)

import numpy as np

import ms_scoring as MS
import cf_riichi as CF
import grp_south_net as GN


def log(msg):
    sys.stderr.write('[stage4] %s\n' % msg)
    sys.stderr.flush()


def run(cmd, env=None, timeout=None):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace',
                       env=env, timeout=timeout)
    return r.returncode, r.stdout or '', r.stderr or ''


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def do_eval(challenger, champion, seeds, seed_start, out, log_dir=''):
    cmd = [sys.executable, '-I', os.path.join(HERE, 'eval_1v3_south.py'),
           '--challenger', challenger, '--champion', champion,
           '--seeds', str(seeds), '--seed-start', str(seed_start), '--out', out]
    if log_dir:
        cmd += ['--log-dir', log_dir, '--keep-logs']
    rc, so, se = run(cmd, timeout=7200)
    if rc != 0:
        log('eval failed rc=%d %s' % (rc, se[-400:]))
        return None
    return json.load(open(out, encoding='utf-8'))


def behavior_compare(rt, grpnet, u_raw, roots_raw, cand_path, s42_path, device):
    import torch
    roots = CF.prepare_roots(None, roots_raw, rt, grpnet, u_raw)
    log('behavior roots prepared=%d' % len(roots))
    import base as B
    import search_core as SC
    from libriichi.state import PlayerState
    obs, masks, metas = [], [], []
    for r in roots:
        sts, _ = SC.build_replayed_states(r['hist'], {q: r['hands'][q] for q in range(4)}, PlayerState)
        o, m = sts[r['me']].encode_obs(4, False)
        obs.append(o)
        masks.append(np.asarray(m, dtype=bool))
        metas.append(r)
    from model import Brain, DQN
    from engine import MortalEngine
    def load_q(path):
        st = torch.load(path, map_location='cpu', weights_only=True)
        cfg = st.get('config') or {}
        ver = int((cfg.get('control') or {}).get('version', 4))
        blocks = int((cfg.get('resnet') or {}).get('num_blocks', 40))
        ch = int((cfg.get('resnet') or {}).get('conv_channels', 192))
        br = Brain(version=ver, num_blocks=blocks, conv_channels=ch)
        dq = DQN(version=ver)
        br.load_state_dict(st['mortal'])
        dq.load_state_dict(st['current_dqn'])
        br.to(device).eval()
        dq.to(device).eval()
        return br, dq
    out = {}
    qs = {}
    for tag, path in (('s42', s42_path), ('cand', cand_path)):
        br, dq = load_q(path)
        qlist = []
        for i in range(0, len(obs), 256):
            ob = torch.as_tensor(np.stack(obs[i:i + 256], axis=0), device=device)
            mk = torch.as_tensor(np.stack(masks[i:i + 256], axis=0), device=device).bool()
            with torch.inference_mode():
                phi = br(ob)
                qq = dq(phi, mk).float().cpu().numpy()
            qlist.append(qq)
        qs[tag] = np.concatenate(qlist, axis=0)
        del br, dq
        torch.cuda.empty_cache()
    def top1(qrow, mrow):
        return int(np.argmax(np.where(mrow, qrow, -1e30)))
    rows = []
    for i, r in enumerate(metas):
        t42 = top1(qs['s42'][i], masks[i])
        tc = top1(qs['cand'][i], masks[i])
        rows.append({'id': r['id'], 'game': r['game'], 'meta': r['meta'],
                     's42_riichi': t42 == 37, 'cand_riichi': tc == 37,
                     's42_tile': CF_x(r, t42), 'cand_tile': CF_x(r, tc),
                     'flip_to_mute': (t42 == 37 and tc != 37), 'flip_to_riichi': (t42 != 37 and tc == 37),
                     'other_change': (t42 != 37 and tc != 37 and t42 != tc)})
    n = max(1, len(rows))
    out['n_roots'] = len(rows)
    out['s42_riichi_rate'] = sum(1 for r in rows if r['s42_riichi']) / n
    out['cand_riichi_rate'] = sum(1 for r in rows if r['cand_riichi']) / n
    out['flip_to_mute_rate'] = sum(1 for r in rows if r['flip_to_mute']) / n
    out['flip_to_riichi_rate'] = sum(1 for r in rows if r['flip_to_riichi']) / n
    out['other_change_rate'] = sum(1 for r in rows if r['other_change']) / n
    out['same_top1_rate'] = sum(1 for r in rows if r['s42_tile'] == r['cand_tile']) / n
    sl = {}
    dims = {'yaku': 'yaku', 'mute_pts': 'mute_pts', 'wait_shape': 'wait_shape', 'turn': 'turn_bucket',
            'stage': 'stage_bucket', 'score_state': 'state_bucket', 'opp_riichi': 'opp_riichi'}
    for dname, mkey in dims.items():
        for b in sorted(set(r['meta'][mkey] for r in rows)):
            sub = [r for r in rows if r['meta'][mkey] == b]
            sl['%s:%s' % (dname, b)] = {
                'n': len(sub), 's42_riichi_rate': sum(1 for r in sub if r['s42_riichi']) / max(1, len(sub)),
                'cand_riichi_rate': sum(1 for r in sub if r['cand_riichi']) / max(1, len(sub)),
                'flip_to_mute_rate': sum(1 for r in sub if r['flip_to_mute']) / max(1, len(sub)),
                'flip_to_riichi_rate': sum(1 for r in sub if r['flip_to_riichi']) / max(1, len(sub)),
                'same_tile_rate': sum(1 for r in sub if r['s42_tile'] == r['cand_tile']) / max(1, len(sub))}
    out['slices'] = sl
    out['rows'] = rows
    return out


def CF_x(r, action):
    if action == 37:
        return 'reach'
    return int(action)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cand', required=True)
    ap.add_argument('--cand2', default='')
    ap.add_argument('--s42', default=os.path.join(MORTAL, 'weights', 's42-inference.pth'))
    ap.add_argument('--seeds', type=int, default=1000)
    ap.add_argument('--seed-start', type=int, default=500000)
    ap.add_argument('--tar', default=os.path.join(MORTAL, 'data', 'majsoul-throne-2026.tar'))
    ap.add_argument('--records', default=os.path.join(ROOT, 'logs', 'ako_record_20261214.jsonl'))
    ap.add_argument('--out-dir', default=os.path.join(HERE, 'stage4'))
    ap.add_argument('--rank-games', type=int, default=40)
    ap.add_argument('--accept-games', type=int, default=20)
    ap.add_argument('--grp', default=os.path.join(MORTAL, 'checkpoints', 'grp_south_ms', 'grp_south_net.pth'))
    ap.add_argument('--roots-cache', default=os.path.join(HERE, 'cf_riichi_roots.json'))
    ap.add_argument('--skip-eval', action='store_true')
    ap.add_argument('--skip-behavior', action='store_true')
    args = ap.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)
    MS.set_below_normal()
    t0 = time.time()
    ev1_path = os.path.join(args.out_dir, 'stage4_eval_cand1.json')
    ev1 = None
    if args.skip_eval and os.path.isfile(ev1_path):
        ev1 = json.load(open(ev1_path, encoding='utf-8'))
    else:
        ev1 = do_eval(args.cand, args.s42, args.seeds, args.seed_start, ev1_path)
    if ev1 is None:
        log('final eval failed')
        return
    h3 = ev1['pair_jade_h3']
    gate1 = {'pt_h3': h3['mean'], 'ci95': h3['ci95'], 'p': h3['p'], 'delta_p4': ev1['delta_p4'],
             'delta_p_bust': ev1['delta_p_bust'],
             'pass': bool(h3['mean'] > 0 and h3['ci95'][0] > 0 and h3['p'] < 0.05 and ev1['delta_p4'] < 0)}
    log('gate1 %s h3=%+.4f ci=[%+.4f,%+.4f] p=%.4f dP4=%+.4f' % (
        'PASS' if gate1['pass'] else 'FAIL', h3['mean'], h3['ci95'][0], h3['ci95'][1], h3['p'], ev1['delta_p4']))
    ev2 = None
    ev2_path = os.path.join(args.out_dir, 'stage4_eval_cand2.json')
    if args.cand2 and h3['p'] > 0.10:
        if args.skip_eval and os.path.isfile(ev2_path):
            ev2 = json.load(open(ev2_path, encoding='utf-8'))
            log('cand2 eval loaded from cache')
        elif os.path.isfile(args.cand2):
            ev2 = do_eval(args.cand2, args.s42, args.seeds, args.seed_start, ev2_path)
            log('cand2 eval %s' % ('done' if ev2 else 'failed'))
    rc2, so2, se2 = run([sys.executable, '-I', os.path.join(MORTAL, 'rank_weights.py'),
                         '--tar', args.tar, '--games', str(args.rank_games),
                         '--weights', os.path.abspath(args.cand), os.path.abspath(args.s42)], timeout=3600)
    gate2 = {'rc': rc2, 'pass': False, 'stderr_tail': (se2 or '')[-400:]}
    if rc2 == 0:
        m = [l for l in so2.split('\n') if l.startswith('RESULT ')]
        if m:
            arr = json.loads(m[-1][len('RESULT '):])
            by = {os.path.basename(r['weights']): r for r in arr}
            a_c = by.get(os.path.basename(args.cand))
            a_s = by.get(os.path.basename(args.s42))
            if a_c and a_s:
                drop = a_s['agree_pct'] - a_c['agree_pct']
                gate2 = {'cand': a_c, 's42': a_s, 'drop_pp': drop, 'pass': bool(drop <= 1.5), 'rc': 0}
    log('gate2 %s %s' % ('PASS' if gate2['pass'] else 'FAIL', json.dumps({k: v for k, v in gate2.items() if k != 'cand'})[:300]))
    env = dict(os.environ)
    env['ZSMJ_MORTAL_WEIGHTS'] = os.path.abspath(args.cand)
    rc3, so3, se3 = run([sys.executable, '-I', os.path.join(MORTAL, 'accept_replay.py'),
                         '--records', args.records, '--games', str(args.accept_games),
                         '--python', sys.executable, '--script', os.path.join(MORTAL, 'mortal_pipe.py')],
                        env=env, timeout=3600)
    gate3 = {'rc': rc3, 'pass': False, 'tail': (so3 or '')[-1500:]}
    if rc3 == 0:
        m = re.search(r'errors=(\d+) invalid=(\d+) broken_records=(\d+)', so3)
        res = re.search(r'RESULT (PASS|FAIL)', so3)
        lat = re.search(r'ask\s+n=\d+\s+p50=([\d.]+)ms\s+p90=([\d.]+)ms\s+max=([\d.]+)ms', so3)
        if m:
            gate3['errors'] = int(m.group(1))
            gate3['invalid'] = int(m.group(2))
            gate3['broken'] = int(m.group(3))
        if res:
            gate3['result'] = res.group(1)
        if lat:
            gate3['ask_p50'] = float(lat.group(1))
            gate3['ask_p90'] = float(lat.group(2))
            gate3['ask_max'] = float(lat.group(3))
        gate3['pass'] = bool(res and res.group(1) == 'PASS' and gate3.get('errors') == 0 and gate3.get('invalid') == 0)
    log('gate3 %s %s' % ('PASS' if gate3['pass'] else 'FAIL', json.dumps({k: v for k, v in gate3.items() if k != 'tail'})[:300]))
    all_pass = bool(gate1['pass'] and gate2['pass'] and gate3['pass'])
    frozen = None
    if all_pass:
        dst = os.path.join(MORTAL, 'checkpoints', 'grp_south_ms', 'grp_south_ms_best.pth')
        shutil.copy2(args.cand, dst)
        frozen = {'path': dst, 'sha256': sha256_of(dst)}
        log('FROZEN %s %s' % (dst, frozen['sha256'][:16]))
    behavior = None
    if not args.skip_behavior and os.path.isfile(args.roots_cache):
        import torch
        import base as B
        rt = B.Runtime(torch.device('cuda'))
        grpnet = GN.load_grp_south(args.grp, 'cpu')
        raw = json.load(open(args.roots_cache, encoding='utf-8'))
        behavior = behavior_compare(rt, grpnet, np.asarray(GN.U_H3, dtype=np.float64), raw,
                                    args.cand, args.s42, torch.device('cuda'))
        with open(os.path.join(args.out_dir, 'stage4_behavior.json'), 'w', encoding='utf-8') as f:
            json.dump(behavior, f, ensure_ascii=False, indent=1)
        log('behavior s42_riichi=%.3f cand_riichi=%.3f flip_to_mute=%.3f flip_to_riichi=%.3f same_tile=%.3f' % (
            behavior['s42_riichi_rate'], behavior['cand_riichi_rate'], behavior['flip_to_mute_rate'],
            behavior['flip_to_riichi_rate'], behavior['same_top1_rate']))
    out = {'cand': os.path.abspath(args.cand), 'cand2': os.path.abspath(args.cand2) if args.cand2 else '',
           'eval_cand1': ev1, 'eval_cand2': ev2, 'gate1': gate1, 'gate2': gate2, 'gate3': gate3,
           'all_pass': all_pass, 'frozen': frozen, 'behavior': behavior,
           'elapsed_s': round(time.time() - t0, 1)}
    with open(os.path.join(args.out_dir, 'stage4_gates.json'), 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    log('STAGE4 %s elapsed=%.1fs' % ('PASS' if all_pass else 'FAIL', time.time() - t0))


if __name__ == '__main__':
    main()

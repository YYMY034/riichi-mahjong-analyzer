import argparse
import glob
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
MORTAL = os.path.abspath(os.path.join(HERE, '..'))
EVAL = os.path.join(MORTAL, 'eval_east4_arena.py')
ENS_EVAL = os.path.join(MORTAL, 'eval_ensemble.py')
RANKW = os.path.join(MORTAL, 'rank_weights.py')
AGG = os.path.join(HERE, 'agg_eval.py')
MERGE = os.path.join(HERE, 'merge_ensemble_eval.py')
S42 = os.path.join(MORTAL, 'weights', 's42-inference.pth')
TAR = os.path.join(MORTAL, 'data', 'majsoul-throne-2026.tar')


def set_below_normal():
    try:
        import ctypes
        ctypes.windll.kernel32.SetPriorityClass(
            ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)
    except Exception:
        pass


def log(msg):
    sys.stderr.write('[grpaccept] %s\n' % msg)
    sys.stderr.flush()


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def run(cmd, log_path, timeout=None):
    log('RUN %s' % ' '.join(str(x) for x in cmd))
    with open(log_path, 'w', encoding='utf-8') as f:
        r = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT,
                           timeout=timeout)
    return r.returncode


def pick_run_dir():
    dirs = sorted(glob.glob(os.path.join(MORTAL, 'checkpoints', 'grp_rl', 'iter_*')))
    best = None
    for d in dirs:
        evs = glob.glob(os.path.join(d, 'eval_it*.json'))
        if evs:
            best = d
    if best is None:
        raise SystemExit('no grp_rl run dir with evals')
    return best


def collect_evals(run_dir):
    rows = []
    for p in sorted(glob.glob(os.path.join(run_dir, 'eval_it*.json'))):
        try:
            d = json.load(open(p, encoding='utf-8'))
        except Exception:
            continue
        m = re.search(r'eval_it(\d+)', os.path.basename(p))
        it = int(m.group(1)) if m else 0
        ck = os.path.join(run_dir, 'iter_%04d.pth' % it)
        score = d['pair_diff_pt'] - 20.0 * max(0.0, d['challenger_rank_rates'][3] - 0.25)
        rows.append({'it': it, 'pt': d['pair_diff_pt'], 'p': d['pair_diff_p'],
                     'ci': d.get('pair_diff_ci95'),
                     'fourth': d['challenger_rank_rates'][3],
                     'score': score, 'ckpt': ck,
                     'exists': os.path.isfile(ck)})
    rows.sort(key=lambda x: -x['score'])
    return rows


def parse_rank_weights(text):
    out = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith('{') and 'agree_pct' in line:
            try:
                out.append(json.loads(line))
            except Exception:
                pass
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--force-graph-off', action='store_true')
    args = ap.parse_args()
    set_below_normal()
    report = {'started': time.strftime('%Y-%m-%d %H:%M:%S')}
    run_dir = pick_run_dir()
    report['run_dir'] = run_dir
    rows = collect_evals(run_dir)
    if not rows:
        raise SystemExit('no evals in %s' % run_dir)
    report['eval_history'] = rows
    log('run_dir=%s evals=%d' % (run_dir, len(rows)))
    for r in rows:
        log('  it%04d pt=%+.3f p=%.3f fourth=%.3f score=%.3f ckpt=%s' % (
            r['it'], r['pt'], r['p'], r['fourth'], r['score'], r['exists']))
    cand = [r for r in rows if r['exists']]
    if not cand:
        raise SystemExit('no checkpoint files')
    top = cand[0]
    snapshot = os.path.join(MORTAL, 'checkpoints', 'grp_rl', 'grp_best.pth')
    h = sha256(top['ckpt'])
    if os.path.isfile(snapshot) and sha256(snapshot) == h:
        log('snapshot already frozen %s' % snapshot)
    else:
        if os.path.isfile(snapshot):
            bak = snapshot + '.prev_%s' % time.strftime('%H%M%S')
            shutil.copy(snapshot, bak)
            log('existing snapshot different -> backed up to %s' % bak)
        shutil.copy(top['ckpt'], snapshot)
        try:
            os.chmod(snapshot, 0o444)
        except Exception:
            pass
        log('froze snapshot %s <- it%04d (%s)' % (snapshot, top['it'], h[:16]))
    report['selected'] = {'it': top['it'], 'pt': top['pt'], 'p': top['p'],
                          'score': top['score'], 'source_ckpt': top['ckpt'],
                          'snapshot': snapshot, 'sha256': h}

    print('== task1 final 5000-game eval ==', flush=True)
    chunks = [110000, 110250, 110500, 110750, 111000]
    part_files = []
    for s in chunks:
        out = os.path.join(MORTAL, 'eval', 'grp_final_%d.json' % s)
        part_files.append(out)
        ok = False
        if os.path.isfile(out):
            try:
                d = json.load(open(out, encoding='utf-8'))
                ok = int(d.get('games', 0)) == 1000 and len(d.get('per_seed_diff', [])) == 250
            except Exception:
                ok = False
        if ok:
            log('skip existing %s' % out)
            continue
        cmd = [sys.executable, '-I', EVAL, '--challenger', snapshot,
               '--champion', S42, '--seeds', '250', '--seed-start', str(s),
               '--length', '4', '--out', out]
        if not args.force_graph_off:
            cmd.append('--graph')
        rc = run(cmd, os.path.join(MORTAL, 'eval', 'grp_final_%d.log' % s))
        if rc != 0 and not args.force_graph_off:
            log('graph run rc=%d, retrying without --graph' % rc)
            cmd2 = [c for c in cmd if c != '--graph']
            rc = run(cmd2, os.path.join(MORTAL, 'eval', 'grp_final_%d.log' % s))
        log('chunk %d rc=%d' % (s, rc))
    agg_out = os.path.join(MORTAL, 'eval', 'grp_final_5000.json')
    rc = run([sys.executable, '-I', AGG] + part_files + ['--out', agg_out],
             os.path.join(MORTAL, 'eval', 'grp_final_5000_agg.log'))
    if rc != 0 or not os.path.isfile(agg_out):
        raise SystemExit('agg failed rc=%d' % rc)
    final = json.load(open(agg_out, encoding='utf-8'))
    report['final_5000'] = final
    log('FINAL 5000: pt=%+.4f ci=[%+.4f,%+.4f] p=%.4f games=%s fourth_avoid=%.4f e4_3to4=%.4f agari=%.4f houjuu=%.4f riichi=%.4f fuuro=%.4f' % (
        final['pair_diff_pt'], final['pair_diff_ci95'][0], final['pair_diff_ci95'][1],
        final['pair_diff_p'], final['games'], final['fourth_avoid_rate'],
        final['e4_3rd_to_4th_rate'], final['agari_rate'], final['houjuu_rate'],
        final['riichi_rate'], final['fuuro_rate']))

    print('== throne 40-game agreement ==', flush=True)
    rw_out = os.path.join(MORTAL, 'eval', 'grp_throne_agree.log')
    rc = run([sys.executable, '-I', RANKW, '--tar', TAR, '--games', '40',
              '--weights', S42, snapshot], rw_out)
    rw_text = open(rw_out, encoding='utf-8', errors='replace').read() if os.path.isfile(rw_out) else ''
    rows_rw = parse_rank_weights(rw_text)
    report['throne_agree'] = rows_rw
    s42_agree = None
    grp_agree = None
    for row in rows_rw:
        w = row.get('weights', '')
        if 's42' in w:
            s42_agree = row.get('agree_pct')
        elif 'grp_best' in w:
            grp_agree = row.get('agree_pct')
    report['throne_s42_pct'] = s42_agree
    report['throne_grp_pct'] = grp_agree
    log('throne s42=%s grp_best=%s' % (s42_agree, grp_agree))

    pt = final['pair_diff_pt']
    pval = final['pair_diff_p']
    lo, hi = final['pair_diff_ci95']
    single_sig = (pval < 0.05) and ((lo > 0) or (hi < 0))
    single_pos = single_sig and pt > 0
    throne_ok = (grp_agree is not None and grp_agree >= 75.5)
    ens_eligible = (pt >= -0.05) and throne_ok
    report['single_significant'] = bool(single_sig)
    report['single_positive_significant'] = bool(single_pos)
    report['ensemble_eligible'] = bool(ens_eligible)

    ens_summary = None
    ens_throne = None
    if ens_eligible:
        print('== ensemble test center|0.60:s42;0.40:grp_best on fresh 5000 ==', flush=True)
        spec = 's42=0.60,%s=0.40' % snapshot
        ens_chunks = [115000, 115500, 116000, 116500, 117000]
        ens_parts = []
        for s in ens_chunks:
            out = os.path.join(MORTAL, 'eval', 'grp_ens_%d.json' % s)
            ens_parts.append(out)
            ok = False
            if os.path.isfile(out):
                try:
                    d = json.load(open(out, encoding='utf-8'))
                    ok = int(d.get('games', 0)) == 1000
                except Exception:
                    ok = False
            if ok:
                log('skip existing %s' % out)
                continue
            cmd = [sys.executable, '-I', ENS_EVAL, '--spec', spec, '--mode', 'center',
                   '--length', '4', '--seeds', '500', '--seed-start', str(s),
                   '--tag', 'grp_ens_%d' % s, '--out', out]
            rc = run(cmd, os.path.join(MORTAL, 'eval', 'grp_ens_%d.log' % s))
            log('ens chunk %d rc=%d' % (s, rc))
        ens_out = os.path.join(MORTAL, 'eval', 'grp_ens_5000.json')
        rc = run([sys.executable, '-I', MERGE, '--out', ens_out] + ens_parts,
                 os.path.join(MORTAL, 'eval', 'grp_ens_5000_merge.log'))
        if rc == 0 and os.path.isfile(ens_out):
            ens_summary = json.load(open(ens_out, encoding='utf-8'))
            report['ensemble_5000'] = ens_summary
            log('ENSEMBLE 5000: pt=%+.4f ci=[%+.4f,%+.4f] p=%.4f games=%s fourth_avoid=%.4f' % (
                ens_summary['pair_diff_pt'], ens_summary['pair_diff_ci95'][0],
                ens_summary['pair_diff_ci95'][1], ens_summary['pair_diff_p'],
                ens_summary['games'], ens_summary['fourth_avoid_rate']))
            ens_spec = 'ens:center|0.60:s42;0.40:%s' % snapshot
            rw_out2 = os.path.join(MORTAL, 'eval', 'grp_ens_throne_agree.log')
            run([sys.executable, '-I', RANKW, '--tar', TAR, '--games', '40',
                 '--weights', ens_spec], rw_out2)
            txt2 = open(rw_out2, encoding='utf-8', errors='replace').read() if os.path.isfile(rw_out2) else ''
            ens_throne = parse_rank_weights(txt2)
            report['ensemble_throne_agree'] = ens_throne
            log('ens throne: %s' % ens_throne)
        else:
            report['ensemble_error'] = 'merge failed rc=%d' % rc

    ens_gate = False
    if ens_summary is not None:
        ep = ens_summary['pair_diff_p']
        elo, ehi = ens_summary['pair_diff_ci95']
        ept = ens_summary['pair_diff_pt']
        ens_gate = (ep < 0.05) and ((elo > 0) or (ehi < 0)) and (ept > 0)
    report['ensemble_positive_significant'] = bool(ens_gate)

    deploy_proposals = []
    if single_pos and (grp_agree is not None and grp_agree >= 75.5):
        deploy_proposals.append('single grp_best')
    if ens_gate:
        proposals_ok = True
        if not ens_throne:
            proposals_ok = False
        else:
            for row in ens_throne:
                if row.get('agree_pct') is not None and float(row['agree_pct']) < 75.5:
                    proposals_ok = False
        if proposals_ok:
            deploy_proposals.append('ensemble center s42=0.60 grp_best=0.40')
    report['deploy_proposals'] = deploy_proposals
    report['finished'] = time.strftime('%Y-%m-%d %H:%M:%S')
    outp = os.path.join(MORTAL, 'eval', 'grp_rl_accept_report.json')
    with open(outp, 'w', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    print('== VERDICT ==', flush=True)
    print('single pt=%+.4f p=%.4f ci=[%+.4f,%+.4f] sig=%s throne=%s' % (
        pt, pval, lo, hi, single_pos, grp_agree), flush=True)
    if ens_summary is not None:
        print('ensemble pt=%+.4f p=%.4f ci=[%+.4f,%+.4f] sig=%s' % (
            ens_summary['pair_diff_pt'], ens_summary['pair_diff_p'],
            ens_summary['pair_diff_ci95'][0], ens_summary['pair_diff_ci95'][1], ens_gate), flush=True)
    else:
        print('ensemble skipped (eligible=%s)' % ens_eligible, flush=True)
    print('deploy_proposals=%s (launcher untouched; need user confirm)' % deploy_proposals, flush=True)
    print('report saved', outp, flush=True)


if __name__ == '__main__':
    main()

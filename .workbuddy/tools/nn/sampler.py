# -*- coding: utf-8 -*-
"""采样：N 进程 × 四家 AlgoBrain(melds=True) 自博弈 → 回放缓冲 npz（累积）。

红线对照（logs/训练提示词_简短版.md + 交接规格 第 0 章）：
  · ZSMJ_NO_LOCK=1 在子进程 import 主程序**之前**设置（worker 内部先设再 import）
  · decide() 从后台线程调用 + mainloop 心跳（照抄 bb_train.collect 的模式，
    放进每个子进程的**主线程** —— 所以用 mp.Process 而不是 mp.Pool，
    Pool 的 worker 不是主线程，tkinter mainloop 会挂）
  · 四家共享同一个 BlackBox 实例；每家 decide 返回后立刻读
    _last_candidates（此刻必是本家的候选，bb_train 同款包裹）
  · 四家全部 melds=True（副露默认关，漏了就训出"无人鸣牌"的牌桌）

npz 模式（每 worker 每局增量重写，崩溃只丢当前局）：
  feats  (M,37) 全部候选的 φ（SCORE_TERMS 全序，缺项 0）
  aux    (M,6)  ★v2 新增★ 第 2 层排序键 —— φ 里**没有**这些项，但真实决策
                的选择恰恰由它们决定（好形率分层 / advance 分层 / 危险度闸门）。
                不补这几个特征，网络就看不到决策依据，复现率卡在 69%。
                [gs_good, good_shape_rate, advance_count,
                 shanten_change, danger_score, meld_read]
  ptr    (N+1,) 每决策在 feats 里的边界
  chosen (N,)   实际选中的全局候选下标（**恒为块内第 0 个** —— 不是 bug：
                _last_candidates 是排序后的列表，行序本身就是排序结果）
  R      (N,)   该决策所属座位的本局点数增减
  seat   (N,)   0-3
  seed   (N,)
  turn   (N,)   局内第几个决策（该座位）
  pid    (N,)   采样时的 policy_id（ckpt 代数，0=手写权重）

用法：python sampler.py --minutes 28 --seed0 9000 --procs 4 --round 1
"""
import argparse
import json
import os
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TOPK = 14
STEP_DEDLINE_SLACK = 90          # 单局最长意外耗时，超过按超时记

# ★v2：φ 之外、但决定第 2 层排序的字段★
# 主程序 L9036~9092 的排序键是 gs_good / advance_count / good_shape_rate，
# 闸门用 danger_score / meld_read，向听硬约束用 shanten_change。
# 这些都不在 SCORE_TERMS 里 ⇒ 必须单独导出，否则 NN 看不到决策依据。
AUX_KEYS = ('gs_good', 'good_shape_rate', 'advance_count',
            'shanten_change', 'danger_score', 'meld_read')


def _worker(wid, minutes, seed0, round_tag, out_dir):
    """子进程主线程：环境变量 → import → tkinter 模式跑局 → 增量存 npz。"""
    t0 = time.time()
    os.environ['ZSMJ_NO_LOCK'] = '1'
    os.environ['ZSMJ_NN_POLICY'] = '1'       # 采样永远带 NN 层（无 ckpt=手写权重）
    TOOLS = os.path.dirname(HERE)            # .workbuddy/tools（bb_sim2/bb_selfplay）
    sys.path.insert(0, TOOLS)
    sys.path.insert(0, HERE)
    import numpy as np
    import bb_sim2 as S
    import bb_selfplay as SP

    mod = S.load_mod()
    SP.set_mod(mod)                          # bb_selfplay.simulate_game 需要 _MOD
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    bb = S.BlackBox(mod, GUI)
    import neural_brain as NB
    pid0 = NB.policy_id()
    # 诊断：_MOD 是否在 BlackBox/加载后被重置（历史坑：spawn 子进程 _MOD 变 None）
    _diag = {'after_set_mod': SP._MOD is not None, 'sp_id': id(SP),
             'mod_is_none': mod is None}
    terms = list(mod.SCORE_TERMS)
    nf = len(terms)
    tidx = {k: i for i, k in enumerate(terms)}

    status = {'worker': wid, 'games': 0, 'decisions': 0, 'fallback': 0,
              'decide': 0, 'policy_id': pid0, 'error': None}
    st_path = os.path.join(out_dir, 'status_w%d.json' % wid)
    npz_path = os.path.join(out_dir, 'replay_%s_w%d.npz' % (round_tag, wid))

    def _save(feat_rows, aux_rows, recs):
        M = len(feat_rows)
        N = len(recs)
        ptr = [0]
        chosen, R, seat, seed, turn = [], [], [], [], []
        for d in recs:
            ptr.append(ptr[-1] + len(d['cands']))
            chosen.append(d.get('chosen_i', -1))
            R.append(d['R'])
            seat.append(d.get('seat_i', -1))
            seed.append(d['seed'])
            turn.append(d.get('turn', -1))
        np.savez_compressed(
            npz_path,
            feats=np.asarray(feat_rows, dtype=np.float32).reshape(M, nf),
            aux=np.asarray(aux_rows, dtype=np.float32).reshape(M, len(AUX_KEYS)),
            ptr=np.asarray(ptr, dtype=np.int64),
            chosen=np.asarray(chosen, dtype=np.int64),
            R=np.asarray(R, dtype=np.float32),
            seat=np.asarray(seat, dtype=np.int8),
            seed=np.asarray(seed, dtype=np.int32),
            turn=np.asarray(turn, dtype=np.int16),
            pid=np.asarray([pid0] * N, dtype=np.int32),
            terms=np.asarray(terms),
            aux_keys=np.asarray(AUX_KEYS),
            round=np.asarray([round_tag] * N),
        )

    def run_games():
        feat_rows = []
        aux_rows = []
        recs = []
        cur = []
        brains = {}
        _orig = bb.decide

        def _decide(*a, **kw):
            best, verdict, diag = _orig(*a, **kw)
            cands = getattr(bb.app, '_last_candidates', None) or []
            if cands:
                cur.append({
                    'seat': kw.get('seat'),
                    'chosen': best,
                    # ★注意：cands 已按真实链路排好序，第 0 个就是实际选择★
                    'cands': [[str(c['tile']),
                               {k: float(v) for k, v in
                                (c.get('phi') or {}).items()},
                               [float(c.get(k) or 0.0) for k in AUX_KEYS]]
                              for c in cands[:TOPK]],
                })
            return best, verdict, diag

        bb.decide = _decide
        deadline = t0 + minutes * 60
        gi = 0
        try:
            while time.time() < deadline:
                seed = seed0 + wid + 4 * gi
                cur.clear()
                for s in SP.SEATS:
                    if s not in brains:
                        brains[s] = SP.AlgoBrain(bb, 'P%d' % (SP.SEATS.index(s) + 1),
                                                 melds=True)
                r = SP.simulate_game(
                    seed, {s: brains[s] for s in SP.SEATS})
                # 本局所有决策：补 seat 序号 / R / chosen 下标，摊平 φ + aux
                for j, d in enumerate(cur):
                    d['seed'] = seed
                    si = d['seat']
                    si = SP.SEATS.index(si) if si in SP.SEATS else -1
                    d['seat_i'] = si
                    d['R'] = float(r['seats'][d['seat']]['delta']) \
                        if d['seat'] in r['seats'] else 0.0
                    d['turn'] = j
                    ci = -1
                    base = len(feat_rows)
                    for kk, (tile, phi, aux) in enumerate(d['cands']):
                        if tile == d['chosen']:
                            ci = base + kk
                        feat_rows.append([float(phi.get(t, 0.0)) for t in terms])
                        aux_rows.append(aux)
                    d['chosen_i'] = ci
                    recs.append(d)
                status['games'] += 1
                status['decisions'] = len(recs)
                status['fallback'] = sum(b.n_fallback for b in brains.values())
                status['decide'] = sum(b.n_decide for b in brains.values())
                _save(feat_rows, aux_rows, recs)
                with open(st_path, 'w', encoding='utf-8') as f:
                    json.dump(status, f, ensure_ascii=False)
                gi += 1
        except Exception as e:
            import traceback
            status['error'] = '%s | %s | _MOD_none@catch=%s sp_id=%d' % (
                e, traceback.format_exc()[-400:], SP._MOD is None, id(SP))
        finally:
            bb.decide = _orig
            try:
                _save(feat_rows, aux_rows, recs)  # _save 绝不能带崩 status 写入
            except Exception as e2:
                status['save_error'] = repr(e2)
            with open(st_path, 'w', encoding='utf-8') as f:
                json.dump(status, f, ensure_ascii=False)

    th = threading.Thread(target=run_games, daemon=True)
    th.start()
    bb.app.root.after(200, lambda: None)

    def _watch():
        if th.is_alive():
            bb.app.root.after(150, _watch)
        else:
            bb.app.root.quit()
    bb.app.root.after(150, _watch)
    bb.app.root.mainloop()
    try:
        th.join(timeout=60)
        bb.close()
    except Exception:
        pass
    return status


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--minutes', type=int, default=28)
    ap.add_argument('--seed0', type=int, default=9000,
                    help='采样 seed 起点（评估用 9500 起，绝不重叠）')
    ap.add_argument('--procs', type=int, default=4)
    ap.add_argument('--round', default='r1')
    args = ap.parse_args()

    out_dir = os.path.join(HERE, 'buffer')
    os.makedirs(out_dir, exist_ok=True)
    import multiprocessing as mp
    t0 = time.time()
    procs = []
    for w in range(args.procs):
        p = mp.Process(target=_worker,
                       args=(w, args.minutes, args.seed0, args.round, out_dir))
        p.start()
        procs.append(p)
    for p in procs:
        p.join(timeout=args.minutes * 60 + 300)
        if p.is_alive():
            p.terminate()

    tot_g = tot_d = tot_fb = tot_dc = 0
    errs = []
    for w in range(args.procs):
        sp = os.path.join(out_dir, 'status_w%d.json' % w)
        if os.path.exists(sp):
            with open(sp, encoding='utf-8') as f:
                st = json.load(f)
            tot_g += st['games']
            tot_d += st['decisions']
            tot_fb += st['fallback']
            tot_dc += st['decide']
            if st.get('error'):
                errs.append('w%d: %s' % (w, st['error']))
    print('采样完成：%d 局 / %d 条决策 / %.0fs / fallback=%d decide=%d'
          % (tot_g, tot_d, time.time() - t0, tot_fb, tot_dc))
    for e in errs:
        print('!! %s' % e)
    return 1 if (tot_g == 0 or tot_fb > 0 or errs) else 0


if __name__ == '__main__':
    sys.exit(main())

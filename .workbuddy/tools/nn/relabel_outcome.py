# -*- coding: utf-8 -*-
"""复核「放铳 vs 未放铳 的 Q 损失差异」这个结论。

上一轮我报的是：
    放铳 125 局：2.485   未放铳 295 局：2.098   t=+2.18 p=0.0305 显著

但用严格标签重跑得到的是：
    放铳  48 局：0.950   非放铳 364 局：0.963   t=-0.06 p=0.949  无差异

两处都对不上：局数（125 vs 48）和量级（2.485 vs 0.95）。说明上一轮的
「放铳」标签口径错了。本脚本用**同一份 npz 训练数据**（real_v2.npz，
Q 损失量级 ~0.95 以上）复现，同时并列三种标签口径，定位到底错在哪。

三种标签口径：
  L1 我方放铳     hora.target == 我方 and hora.actor != 我方     ← 正确
  L2 本局有人点炮  hora.target != hora.actor（不管谁点的）        ← 疑似上一轮用的
  L3 本局有人和牌  hora 存在（不管谁和）

seed → 局名 的映射：按 replay_export.py 的导出顺序复现（不需要黑盒，
replay_game 只用 mjai 事件），取「决策点非空」的那些局，与 npz 的 seed 对齐。
"""
import glob
import io
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(TOOLS))
MJAI_DIR = os.path.join(ROOT, 'logs', 'mjai')
REVIEW = os.path.join(ROOT, 'logs', 'engine_review_best.json')
NPZ = os.path.join(HERE, 'buffer', 'real_v2.npz')

sys.path.insert(0, HERE)
from replay_export import detect_layout, iter_game_events, replay_game  # noqa: E402


def welch(a, b):
    na, nb = len(a), len(b)
    if na < 2 or nb < 2:
        return float('nan'), float('nan'), float('nan')
    ma, mb = sum(a) / na, sum(b) / nb
    va = sum((x - ma) ** 2 for x in a) / (na - 1)
    vb = sum((x - mb) ** 2 for x in b) / (nb - 1)
    se = math.sqrt(va / na + vb / nb)
    if se < 1e-12:
        return float('nan'), float('nan'), float('nan')
    t = (ma - mb) / se
    p = math.erfc(abs(t) / math.sqrt(2.0))
    sp = math.sqrt(((na - 1) * va + (nb - 1) * vb) / (na + nb - 2))
    return t, p, (ma - mb) / sp if sp > 1e-12 else float('nan')


def label_of(path, my):
    """返回 {'my_ron':bool,'my_tsumo':bool,'any_ron':bool,'any_hora':bool}"""
    lab = {'my_ron': False, 'my_tsumo': False,
           'any_ron': False, 'any_hora': False}
    for ev in iter_game_events(path):
        if ev.get('type') != 'hora':
            continue
        a, tg = int(ev.get('actor', -1)), int(ev.get('target', -1))
        lab['any_hora'] = True
        if tg != a:
            lab['any_ron'] = True
            if tg == my and a != my:
                lab['my_ron'] = True
        elif a == my:
            lab['my_tsumo'] = True
    return lab


def main():
    import numpy as np
    d = np.load(NPZ, allow_pickle=True)
    q = d['q']
    ptr = d['ptr']
    best = d['best']
    seed = d['seed']
    n_dec = len(seed)
    print('npz: %d 决策 / %d 候选 / %d 局(seed 去重 %d)'
          % (n_dec, len(q), len(seed), len(set(seed.tolist()))))

    # 每决策的 Q 损失
    reg = np.zeros(n_dec, dtype=np.float64)
    for i in range(n_dec):
        s, e = ptr[i], ptr[i + 1]
        blk = q[s:e]
        reg[i] = float(blk.max() - blk[int(best[i]) - s])
    print('  全局 Q 损失 均值 %.3f 中位 %.3f' % (reg.mean(), np.median(reg)))

    # 复现 seed → 局名
    rev = json.load(io.open(REVIEW, encoding='utf-8'))
    files = sorted(glob.glob(os.path.join(MJAI_DIR, '*.mjson')))
    names = []
    for path in files:
        name = os.path.splitext(os.path.basename(path))[0]
        rec = rev.get(name)
        if not rec:
            continue
        try:
            pos_map, my = detect_layout(path, rec)
            pts = replay_game(path, my, rec, pos_map)
        except Exception:
            continue
        if not pts:
            continue
        names.append(name)
    print('  复现导出顺序：%d 局' % len(names))
    if len(names) != len(set(seed.tolist())):
        print('  !! 局数不匹配，映射不可靠')

    # 按 seed 聚合
    by_seed = {}
    for i in range(n_dec):
        by_seed.setdefault(int(seed[i]), []).append(reg[i])

    labs = {}
    for gi, name in enumerate(names):
        path = os.path.join(MJAI_DIR, name + '.mjson')
        rec = rev[name]
        try:
            _pm, my = detect_layout(path, rec)
            labs[gi] = label_of(path, my)
        except Exception:
            labs[gi] = None

    def report(title, key):
        pos = [x for gi, v in by_seed.items() if labs.get(gi) and labs[gi][key]
               for x in [sum(v) / len(v)]]
        neg = [x for gi, v in by_seed.items() if labs.get(gi) and not labs[gi][key]
               for x in [sum(v) / len(v)]]
        t, p, dd = welch(pos, neg)
        print('\n  %s' % title)
        print('    True  n=%3d 均值 %.3f   |   False n=%3d 均值 %.3f'
              % (len(pos), sum(pos) / max(1, len(pos)),
                 len(neg), sum(neg) / max(1, len(neg))))
        print('    差异 t=%+.2f  p=%.4g  d=%+.3f' % (t, p, dd))
        return {'n_pos': len(pos), 'mean_pos': sum(pos) / max(1, len(pos)),
                'n_neg': len(neg), 'mean_neg': sum(neg) / max(1, len(neg)),
                't': t, 'p': p, 'd': dd}

    print('\n=== 三种标签口径下的 Q 损失差异 ===')
    out = {}
    out['L1_my_ron'] = report('L1 我方放铳（正确口径）', 'my_ron')
    out['L2_any_ron'] = report('L2 本局有人点炮（不分谁点的）', 'any_ron')
    out['L3_any_hora'] = report('L3 本局有人和牌', 'any_hora')
    out['my_tsumo'] = report('我方自摸', 'my_tsumo')

    json.dump(out, io.open(os.path.join(ROOT, 'logs', 'outcome_relabel.json'),
                           'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)
    print('\n→ logs/outcome_relabel.json')
    return 0


if __name__ == '__main__':
    sys.exit(main())

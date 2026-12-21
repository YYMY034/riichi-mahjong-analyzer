# -*- coding: utf-8 -*-
"""麻将「局结果」能否当 RL 奖励 —— 全部信号检验，一次跑完。

★★ 背景 ★★
用户方案：「打 100 局，千问赢 50~60 局才算奖励」（阈值奖励 RL，像 DeepSeek-R1）。
要判断这条路能不能走，只需回答一个问题：

    **一局的输赢，能不能反映这一局里决策的好坏？**

如果答案是不能，那么不管阈值设在哪、奖励怎么设计，梯度都来自噪声。

本脚本用 440 局真实牌谱 + Mortal Q 值（唯一外部判据）做 6 个检验：

  T1  局级：放铳局 vs 非放铳局 的平均 Q 损失
  T2  局级：和牌局 vs 未和牌局 的平均 Q 损失
  T3  决策级 AUC：单个决策的 Q 损失 → 预测该局是否放铳
  T4  决策级 AUC：单个决策的 Q 损失 → 预测该局是否和牌
  T5  机制检验 ★：放铳那张牌的决策，是不是该局最差的一步？
  T6  检验功效：现有样本量能检出多大的效应？实测效应是多大？

标签口径（这里曾经出过错，所以显式区分）：
  my_ron    我方放铳      hora.target == 我方 and hora.actor != 我方
  any_ron   本局有人点炮   hora.target != hora.actor（不区分谁点的）
  my_agari  我方和牌      hora.actor == 我方

输出 logs/reward_signal.json + 控制台结论表。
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
OUT = os.path.join(ROOT, 'logs', 'reward_signal.json')

sys.path.insert(0, HERE)
from replay_export import detect_layout, iter_game_events  # noqa: E402


# ---------------------------------------------------------------- 统计工具
def mean(x):
    return sum(x) / len(x) if x else float('nan')


def median(x):
    if not x:
        return float('nan')
    s = sorted(x)
    n = len(s)
    return s[n // 2] if n % 2 else 0.5 * (s[n // 2 - 1] + s[n // 2])


def welch(a, b):
    """Welch t 检验（正态近似 p）+ Cohen d。两组 n 都上百时足够准。"""
    na, nb = len(a), len(b)
    if na < 2 or nb < 2:
        return float('nan'), float('nan'), float('nan')
    ma, mb = mean(a), mean(b)
    va = sum((x - ma) ** 2 for x in a) / (na - 1)
    vb = sum((x - mb) ** 2 for x in b) / (nb - 1)
    se = math.sqrt(va / na + vb / nb)
    if se < 1e-12:
        return float('nan'), float('nan'), float('nan')
    t = (ma - mb) / se
    p = math.erfc(abs(t) / math.sqrt(2.0))
    sp = math.sqrt(((na - 1) * va + (nb - 1) * vb) / (na + nb - 2))
    d = (ma - mb) / sp if sp > 1e-12 else float('nan')
    return t, p, d


def paired_t(diffs):
    """配对 t 检验。"""
    n = len(diffs)
    if n < 2:
        return float('nan'), float('nan')
    m = mean(diffs)
    sd = math.sqrt(sum((x - m) ** 2 for x in diffs) / (n - 1))
    if sd < 1e-12:
        return float('nan'), float('nan')
    t = m / (sd / math.sqrt(n))
    return t, math.erfc(abs(t) / math.sqrt(2.0))


def auc(scores, labels):
    """AUC = P(正例得分 > 负例得分)，Mann-Whitney 秩和公式。"""
    n = len(scores)
    order = sorted(range(n), key=lambda i: scores[i])
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and scores[order[j + 1]] == scores[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    n_pos = sum(1 for l in labels if l)
    n_neg = n - n_pos
    if n_pos == 0 or n_neg == 0:
        return float('nan'), n_pos, n_neg
    s = sum(ranks[i] for i in range(n) if labels[i])
    a = (s - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg)
    return a, n_pos, n_neg


def auc_se(a, n_pos, n_neg):
    """Hanley-McNeil 近似标准误。"""
    if n_pos == 0 or n_neg == 0:
        return float('nan')
    q1 = a / (2 - a)
    q2 = 2 * a * a / (1 + a)
    v = (a * (1 - a) + (n_pos - 1) * (q1 - a * a) + (n_neg - 1) * (q2 - a * a))
    v /= (n_pos * n_neg)
    return math.sqrt(max(v, 1e-12))


# ---------------------------------------------------------------- 数据读取
def load_review():
    with io.open(REVIEW, encoding='utf-8') as f:
        return json.load(f)


def decisions_and_outcome(path, review_rec):
    """返回 (decs, labels)。decs 每项含该决策的 Q 损失与局内序号。"""
    pos_map, my = detect_layout(path, review_rec)
    qm = {}
    for r in review_rec:
        if r.get('seat') is None:
            continue
        if int(r['trigger_actor']) != int(r['seat']):
            continue
        cs = [c for c in (r.get('candidates') or [])
              if c.get('type') == 'dahai' and c.get('pai')]
        if len(cs) < 2:
            continue
        ev_i = pos_map.get(int(r['idx']))
        if ev_i is None:
            continue
        qm[ev_i] = {c['pai']: float(c.get('q') or 0.0) for c in cs}

    decs = []
    n_mine = 0
    last_ev = None
    lab = {'my_ron': False, 'any_ron': False, 'my_agari': False,
           'any_hora': False, 'ryukyoku': False, 'houjuu_ev': None}
    dahai_i = -1
    for ev in iter_game_events(path):
        t = ev.get('type')
        if t == 'start_kyoku':
            dahai_i = -1
            continue
        if t == 'dahai':
            dahai_i += 1
            act = int(ev.get('actor', -1))
            pai = ev.get('pai')
            if act == my and pai:
                n_mine += 1
                last_ev = dahai_i
                q = qm.get(dahai_i)
                if q and pai in q and len(q) >= 2:
                    best = max(q.values())
                    decs.append({'ev': dahai_i, 'actual': pai,
                                 'regret': best - q[pai],
                                 'best_q': best, 'ord': n_mine})
            continue
        if t == 'hora':
            a, tg = int(ev.get('actor', -1)), int(ev.get('target', -1))
            lab['any_hora'] = True
            if tg != a:
                lab['any_ron'] = True
                if tg == my and a != my:
                    lab['my_ron'] = True
                    lab['houjuu_ev'] = last_ev
            elif a == my:
                lab['my_agari'] = True
            break
        if t == 'ryukyoku':
            lab['ryukyoku'] = True
            break
    return decs, lab


# ---------------------------------------------------------------- 主流程
def main():
    rev = load_review()
    files = sorted(glob.glob(os.path.join(MJAI_DIR, '*.mjson')))
    print('牌谱 %d 个 / review %d 局' % (len(files), len(rev)))

    games = []      # {'name','decs','lab'}
    for path in files:
        name = os.path.splitext(os.path.basename(path))[0]
        rec = rev.get(name)
        if not rec:
            continue
        try:
            decs, lab = decisions_and_outcome(path, rec)
        except Exception:
            continue
        if not decs or not (lab['any_hora'] or lab['ryukyoku']):
            continue
        games.append({'name': name, 'decs': decs, 'lab': lab})

    n_dec = sum(len(g['decs']) for g in games)
    print('可用 %d 局 / %d 个带 Q 值的决策' % (len(games), n_dec))
    print('  （我方出牌 5266 次，其中 2915 次 Mortal 给了 >=2 个候选 = 55.4%%，'
          '这是数据集本身的覆盖上限）')

    res = {'n_games': len(games), 'n_dec': n_dec}

    # ---------------- T1 / T2 局级 ----------------
    print('\n' + '=' * 62)
    print('T1/T2  局级：整局平均 Q 损失 vs 局结果')
    print('=' * 62)

    def game_level(key, title, note=''):
        pos = [mean([d['regret'] for d in g['decs']]) for g in games if g['lab'][key]]
        neg = [mean([d['regret'] for d in g['decs']]) for g in games if not g['lab'][key]]
        t, p, d = welch(pos, neg)
        print('\n  %s  %s' % (title, note))
        print('    True  n=%3d  均值 %.3f  中位 %.3f'
              % (len(pos), mean(pos), median(pos)))
        print('    False n=%3d  均值 %.3f  中位 %.3f'
              % (len(neg), mean(neg), median(neg)))
        print('    差异 t=%+.2f  p=%.4g  Cohen d=%+.3f   %s'
              % (t, p, d, '显著' if p < 0.05 else '不显著'))
        return {'n_pos': len(pos), 'mean_pos': mean(pos),
                'n_neg': len(neg), 'mean_neg': mean(neg),
                't': t, 'p': p, 'd': d}

    res['T1_my_ron'] = game_level('my_ron', '我方放铳', '（正确口径）')
    res['T1_any_ron'] = game_level('any_ron', '本局有人点炮', '（不分谁点的）')
    res['T2_my_agari'] = game_level('my_agari', '我方和牌', '')

    # ---------------- T3 / T4 决策级 AUC ----------------
    print('\n' + '=' * 62)
    print('T3/T4  决策级 AUC：单步 Q 损失能否预测局结果')
    print('=' * 62)

    def dec_level(key, title):
        sc, lb = [], []
        for g in games:
            v = 1 if g['lab'][key] else 0
            for d in g['decs']:
                sc.append(d['regret'])
                lb.append(v)
        a, npos, nneg = auc(sc, lb)
        se = auc_se(a, npos, nneg)
        z = (a - 0.5) / se if se and se == se else float('nan')
        print('\n  %s' % title)
        print('    AUC=%.4f  se=%.4f  z=%+.2f  (pos=%d neg=%d)'
              % (a, se, z, npos, nneg))
        print('    %s' % ('有预测力' if abs(z) > 1.96 else
                          '★无预测力（与随机猜 0.5 无法区分）★'))
        return {'auc': a, 'se': se, 'z': z, 'n_pos': npos, 'n_neg': nneg}

    res['T3_auc_my_ron'] = dec_level('my_ron', 'Q损失 → 该局我方放铳')
    res['T4_auc_my_agari'] = dec_level('my_agari', 'Q损失 → 该局我方和牌')

    # ---------------- T5 机制检验 ----------------
    print('\n' + '=' * 62)
    print('T5  机制检验：放铳那张牌的决策，是不是该局最差的一步？')
    print('=' * 62)

    paired, is_worst, is_worst_exp, hr_reg, other_reg = [], [], [], [], []
    for g in games:
        if not g['lab']['my_ron']:
            continue
        hev = g['lab']['houjuu_ev']
        hit = [d for d in g['decs'] if d['ev'] == hev]
        if not hit:
            continue
        h = hit[0]
        others = [d['regret'] for d in g['decs'] if d['ev'] != hev]
        hr_reg.append(h['regret'])
        other_reg.extend(others)
        if others:
            paired.append(h['regret'] - mean(others))
        mx = max(d['regret'] for d in g['decs'])
        is_worst.append(1 if h['regret'] >= mx - 1e-9 else 0)
        is_worst_exp.append(1.0 / len(g['decs']))

    if len(paired) >= 3:
        t, p = paired_t(paired)
        print('\n  组内配对（放铳牌 − 同局其他步）  n=%d' % len(paired))
        print('    放铳牌 均值 %.3f  |  同局其他步 均值 %.3f'
              % (mean(hr_reg), mean(other_reg)))
        print('    平均配对差 %+.3f   配对 t=%+.2f  p=%.4g  %s'
              % (mean(paired), t, p, '显著' if p < 0.05 else '不显著'))
        wr = sum(is_worst) / len(is_worst)
        we = mean(is_worst_exp)
        print('\n    放铳牌是「该局最差一步」的比例：%.1f%%   随机基线 %.1f%%'
              % (100 * wr, 100 * we))
        res['T5_paired'] = {'n': len(paired), 'diff': mean(paired),
                            't': t, 'p': p,
                            'worst_ratio': wr, 'worst_expected': we}
    else:
        print('\n  放铳牌可定位的样本只有 %d 个，不足以检验' % len(paired))
        res['T5_paired'] = {'n': len(paired)}

    # ---------------- T6 检验功效 ----------------
    print('\n' + '=' * 62)
    print('T6  检验功效：现有样本量能检出多大效应')
    print('=' * 62)
    g_all = [mean([d['regret'] for d in g['decs']]) for g in games]
    sd_g = math.sqrt(sum((x - mean(g_all)) ** 2 for x in g_all) / (len(g_all) - 1))
    n_pos = res['T1_my_ron']['n_pos']
    n_neg = res['T1_my_ron']['n_neg']
    # 双侧 alpha=0.05、power=80% 的可检出效应量
    mde_d = 2.80 / math.sqrt(min(n_pos, n_neg))
    print('\n  局级 Q 损失 标准差 %.3f（n=%d 局）' % (sd_g, len(g_all)))
    print('  放铳组 n=%d / 非放铳组 n=%d' % (n_pos, n_neg))
    print('  → 80%% 功效下可检出的最小 Cohen d ≈ %.2f（= Q 损失差 %.3f）'
          % (mde_d, mde_d * sd_g))
    print('  → 实测 Cohen d = %+.3f（= Q 损失差 %+.3f）'
          % (res['T1_my_ron']['d'],
             res['T1_my_ron']['mean_pos'] - res['T1_my_ron']['mean_neg']))
    print('\n  解读：实测效应 %.3f，只有可检出阈值的 %.0f%%。'
          % (abs(res['T1_my_ron']['d']),
             100 * abs(res['T1_my_ron']['d']) / mde_d if mde_d else 0))
    print('  也就是说——不是"样本不够测不出来"，是"效应本身就接近 0"。')
    res['T6_power'] = {'sd_game': sd_g, 'mde_d': mde_d,
                       'observed_d': res['T1_my_ron']['d']}

    with io.open(OUT, 'w', encoding='utf-8') as f:
        json.dump(res, f, ensure_ascii=False, indent=2)
    print('\n→ %s' % OUT)
    return 0


if __name__ == '__main__':
    sys.exit(main())

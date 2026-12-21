# -*- coding: utf-8 -*-
"""防守基线 AUC —— 定量回答"现在的防守到底多不准"。

用户原话："我们预测别人要什么牌和预测听牌的系统接进去……现在的防守太不足了"。
在训任何模型之前，必须先有一个**基线数字**，否则"训好了"没有参照物。

为什么这里能算 AUC（而别的指标不能）：
  模拟器知道每家的**真手牌** ⇒ "这张牌是不是他正在等的"是**确定标签**，
  不是猜的。整个日麻系统里，只有这一处存在真值。
  （实战里对手手牌不可见，"预测准不准"只能靠"有没有被和"这种极窄代理指标。）

测的是什么：
  对每个决策点、每个对手，取 34 张牌：
    分数 = 算法自己的危险度 `_danger_against(tile, prof)`（0~10，就是
           `defense_term` 的输入，也是浮窗读牌区的排序依据）
    标签 = 1 当且仅当 该牌 ∈ 对手听牌集（`wait_tiles(他手牌, 副露数)`）
  然后算 AUC = 随机抽一张"他在等的"和一张"他不要的"，前者分数更高的概率。

  0.5 = 瞎猜；0.7 = 有点用；0.8+ = 相当准；1.0 = 完美。
  ★注意★ AUC 衡量的是**排序**，不是"绝对值准不准"。危险度是 0~10 的
  启发式打分，阈值（读牌区 3/6、守门 8）另有校准问题，不在本探针范围。

三个口径（缺一不可，否则会被单一口径骗）：
  · 全部对手   —— 含未听牌的对手。最贴近实战（我并不知道谁听了）。
  · 仅听牌对手 —— 只算真的听牌了的。这是"预测听牌"的纯精度。
  · 组内 AUC   —— 每个 (决策点, 对手) 单独算再平均。排除"不同对手之间
                  分数尺度差异"带来的虚高，是最严格的口径。

用法：
  <python> bb_defense_auc.py --games 6
  <python> bb_defense_auc.py --games 20 --json _def_auc.json
"""
import argparse
import json
import sys
import threading
import time

import bb_sim2 as S
import bb_selfplay as SP

sys.stdout.reconfigure(encoding='utf-8')

SEATS = SP.SEATS
KINDS = S.KINDS


# ══════════════════════════════════════════════════════════════
# AUC（Mann-Whitney U，带并列处理）
# ══════════════════════════════════════════════════════════════
def auc_of(pairs):
    """pairs = [(score, label), ...]，label ∈ {0,1}。返回 AUC 或 None。"""
    npos = sum(1 for _, y in pairs if y)
    nneg = len(pairs) - npos
    if npos == 0 or nneg == 0:
        return None
    # 按分数升序，并列取平均名次
    order = sorted(range(len(pairs)), key=lambda i: pairs[i][0])
    ranks = [0.0] * len(pairs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and pairs[order[j + 1]][0] == pairs[order[i]][0]:
            j += 1
        avg = (i + j) / 2.0 + 1.0        # 名次从 1 开始
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    rsum = sum(ranks[i] for i in range(len(pairs)) if pairs[i][1])
    return (rsum - npos * (npos + 1) / 2.0) / (npos * nneg)


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return (sum(xs) / len(xs)) if xs else None


# ══════════════════════════════════════════════════════════════
# 采样
# ══════════════════════════════════════════════════════════════
class Collector(object):
    def __init__(self, bb):
        self.bb = bb
        self.rows = []          # 每个 (决策,对手) 一条
        self.n_dec = 0
        self.errs = []
        self.cur_seed = 0       # 供按局切分训练/测试
        self.want_mc = False    # 是否同时记录 MC 路径
        self.n_mc = 0           # 本次决策里 MC 表可用的次数
        self.dec_id = 0

    def hook(self, pl, P, info):
        a = self.bb.app
        me = pl['seat']
        self.n_dec += 1
        self.dec_id += 1
        T = SP._MOD.MahjongTile
        try:
            known = a._build_known_counter()
        except Exception as e:
            self.errs.append('known:%r' % (e,))
            known = None

        # 我能打的牌（决策集）—— 评分只在**这 14 张**里有决策意义
        inhand = set(S.t2i(t) for t in pl['hand'])
        my_disc = set(S.t2i(t) for t in pl['discards'])
        if self.want_mc:
            _c = getattr(a, '_mc_cache', None)
            if _c and (_c.get('tables') or {}):
                self.n_mc += 1

        for o in SEATS:
            if o == me:
                continue
            op = P[o]
            nm = len(op['melds'])
            sh = S.shanten(S.counts_of(op['hand']), nm)
            waits = set()
            if sh == 0:
                waits = set(S.wait_tiles(op['hand'], nm))
                # ★荣和前提是"我打得出去"★ 两类牌他永远荣不了，必须从
                #   正类里剔除，否则等于给算法出一道必错的题：
                #   ① 他自己牌河里的牌 —— 振听，规则上不能荣；
                #   ② 我牌河里的牌   —— 我打过他没荣 ⇒ 他已振听，
                #      而 `_danger_against` 对这类牌直接返回 0（正确行为），
                #      旧口径却把它标成正类 ⇒ 无端扣分。
                waits -= set(S.t2i(t) for t in op['discards'])
                waits -= my_disc
            if not waits:
                continue

            try:
                prof = a._read_opponent_profile(o)
            except Exception as e:
                self.errs.append('prof:%r' % (e,))
                continue

            genbutsu = set(S.t2i(t) for t in op['discards'])
            # ── 公开特征（决策时全部可见，**不含**对手手牌）──
            opp_disc_i = [S.t2i(t) for t in op['discards']]
            opp_suit = {}
            for i in opp_disc_i:
                opp_suit[KINDS[i][0]] = opp_suit.get(KINDS[i][0], 0) + 1
            n_tsumo = sum(1 for x in op['tsumogiri'] if x)
            row = {'me': me, 'opp': o, 'sh': sh, 'nw': len(waits),
                   'seed': self.cur_seed, 'dec': self.dec_id,
                   'turn': info['turn_no'], 'live': info['live'],
                   'opp_melds': nm, 'opp_riichi': 1 if op['riichi'] else 0,
                   'opp_ndisc': len(op['discards']),
                   'opp_tsumogiri': n_tsumo,
                   'opp_suit': [opp_suit.get(s, 0)
                                for s in ('man', 'pin', 'sou', 'honor')],
                   'd': [], 'seen': [], 'gen': [], 'lab': [], 'rank': [],
                   'hand': [], 'feat': [], 'dmc': [],
                   'picked': int(info.get('picked', -1)),
                   'n_riichi': len([s for s in info['riichi_seats']
                                    if s != me])}
            for i in range(34):
                tile = T(*KINDS[i])
                try:
                    d = a._danger_against(tile, prof, known, use_mc=False)
                except Exception as e:
                    self.errs.append('dg:%r' % (e,))
                    d = 0
                if self.want_mc:
                    try:
                        d2 = a._danger_against(tile, prof, known, use_mc=True)
                    except Exception:
                        d2 = d
                else:
                    d2 = d
                row['dmc'].append(int(d2))
                row['d'].append(int(d))
                _seen = int((known or {}).get(tile, 0))
                row['seen'].append(_seen)
                row['gen'].append(1 if i in genbutsu else 0)
                row['lab'].append(1 if i in waits else 0)
                row['rank'].append(_tile_rank(KINDS[i]))
                row['hand'].append(1 if i in inhand else 0)
                row['feat'].append(_pub_feat(KINDS[i], i, _seen, genbutsu,
                                             opp_disc_i, my_disc))
            self.rows.append(row)


def _tile_rank(kind):
    """零上下文基线：只按牌本身的价值打分（中张>边张>字牌）。

    这正是 `_danger_against` 启发式分支里 `base` 的那张表。
    如果完整危险度（15k 行防守栈）的 AUC 跟它差不多，就说明
    **所有上下文信号加起来没贡献** —— 这是本探针最关键的对照。
    """
    suit, v = kind
    if suit == 'honor':
        return 8.0 if v in (5, 6, 7) else 6.0
    if 3 <= v <= 7:
        return 9.0
    if v in (2, 8):
        return 7.0
    return 6.0


def _pub_feat(kind, idx, seen, genbutsu, opp_disc_i, my_disc):
    """单张牌的**公开特征**向量（决策时全部可见，绝不碰对手手牌）。

    给"学出来的防守头"用。刻意只用便宜、可解释的量：
    牌本身 4 维、已见 1 维、现物 2 维、筋 1 维、对手牌河结构 3 维。

    ★`seen` 必须由调用方算好传进来★ —— `_build_known_counter()` 是
    `Counter{MahjongTile: n}`，键是**牌对象**不是整数索引。第一版在这里
    写成 `known.get(idx, 0)`，于是"公开张数"这个最强的单特征恒为 0、
    系数正好 0.0000，等于白丢一个特征还看不出来。
    """
    suit, v = kind
    is_honor = 1.0 if suit == 'honor' else 0.0
    # 筋：对手打过 n±3 中的任一张，则 n 的两面听不成立
    suji = 0.0
    if suit != 'honor':
        for d in (v - 3, v + 3):
            if 1 <= d <= 9:
                for j in opp_disc_i:
                    if KINDS[j] == (suit, d):
                        suji = 1.0
                        break
            if suji:
                break
    # 对手牌河里同花色 / 相邻张的数量（越少 ⇒ 他越可能在这门收牌）
    same_suit = sum(1 for j in opp_disc_i if KINDS[j][0] == suit)
    adj = 0
    if suit != 'honor':
        for d in (v - 2, v - 1, v + 1, v + 2):
            if 1 <= d <= 9:
                adj += sum(1 for j in opp_disc_i if KINDS[j] == (suit, d))
    return [
        1.0 if suit == 'man' else 0.0,
        1.0 if suit == 'pin' else 0.0,
        1.0 if suit == 'sou' else 0.0,
        is_honor,
        (v / 9.0) if suit != 'honor' else (v / 7.0),
        float(seen),
        1.0 if seen >= 3 else 0.0,
        1.0 if idx in genbutsu else 0.0,        # 他的现物
        1.0 if idx in my_disc else 0.0,         # 我的现物（他振听）
        suji,
        same_suit / 6.0,
        adj / 4.0,
    ]


# ══════════════════════════════════════════════════════════════
# 统计
# ══════════════════════════════════════════════════════════════
def _topk_recall(scores, labels, k):
    """并列感知的 Top-k 召回：分数相同的一批牌**按比例**计入。

    ★为什么必须这么做★ 危险度是 0~10 的整数，实测大量牌并列（早期整手
    全是 9 分）。若用 `sorted(range(34), key=-score)`，稳定排序在并列时
    恒取索引最小的（1万2万3万…），于是"Top3"永远是万子前 3 张 ——
    那是排序假象，不是算法的判断。实测第一版就是这样把 Top3 覆盖算成
    6.3%（低于随机的 8.8%），纯属自欺。
    正确做法：把牌按分数降序分层，整层全收；收到第 k 张时若该层放不下，
    按剩余名额比例折算该层的期望命中数。
    """
    npos = sum(labels)
    if npos == 0:
        return None
    levels = {}
    for i, s in enumerate(scores):
        levels.setdefault(s, []).append(i)
    hit = 0.0
    used = 0
    for s in sorted(levels, reverse=True):
        idxs = levels[s]
        take = min(len(idxs), k - used)
        if take <= 0:
            break
        got = sum(labels[i] for i in idxs)
        if take == len(idxs):
            hit += got
        else:
            hit += got * take / float(len(idxs))
        used += take
        if used >= k:
            break
    return hit / npos


def _decision_quality(rows):
    """**决策层**质量：实际打出的那张牌，在危险度排序里排第几？

    ★为什么必须和 AUC 分开测★
    AUC 高只说明"打分能排序"，不说明"决策用上了这个排序"。两者可以
    完全脱节 —— 本项目历史上有过实锤（浮窗写着"下家要 4万"，评分端
    `wait_hit=0` 没罚，4万 照样以 Top1 打出去点炮）。

    口径：把同一决策点、各对手的危险度**逐张取最大**（对谁最危险就是
    多危险），再在我手里能打的牌里排名。
      · 百分位 0%   = 打了手里最安全的那张；
      · 百分位 100% = 打了最危险的那张。
    分三组看：全部 / 有人立直 / 无人立直。立直局才是"该降り"的场合。
    """
    by_dec = {}
    for r in rows:
        by_dec.setdefault(r['dec'], []).append(r)
    out = {}
    for tag, sel in (
            ('all', lambda r: True),
            ('riichi_on', lambda r: r.get('n_riichi', 0) > 0),
            ('no_riichi', lambda r: r.get('n_riichi', 0) == 0)):
        pcts, n_top, n_tot = [], 0, 0
        for _, grp in by_dec.items():
            g0 = grp[0]
            if not sel(g0):
                continue
            pk = g0.get('picked', -1)
            if pk < 0:
                continue
            hand_idx = [i for i in range(34) if g0['hand'][i]]
            if len(hand_idx) < 2:
                continue
            maxd = [max(r['d'][i] for r in grp) for i in range(34)]
            if pk not in hand_idx:
                continue
            # 百分位：比他危险度低的牌占多少（并列算一半）
            mine = maxd[pk]
            lo = sum(1 for i in hand_idx if maxd[i] < mine)
            eq = sum(1 for i in hand_idx if maxd[i] == mine) - 1
            pcts.append((lo + eq * 0.5) / (len(hand_idx) - 1))
            n_tot += 1
            if mine == max(maxd[i] for i in hand_idx):
                n_top += 1
        out[tag] = {
            'n': n_tot,
            'mean_pct': _mean(pcts),
            'pct_worst': (n_top / n_tot) if n_tot else None,
        }
    return out


def report(rows):
    out = {}
    keys = ('danger', 'dmc', 'tile_rank', 'seen_neg', 'genbutsu')

    def score_of(r, k):
        if k == 'danger':
            return r['d']
        if k == 'dmc':
            return r.get('dmc') or r['d']
        if k == 'tile_rank':
            return r['rank']
        if k == 'seen_neg':
            return [-x for x in r['seen']]
        return [-x for x in r['gen']]      # 现物 = 安全 ⇒ 负分

    def block(scope):
        """scope: 'all' = 34 张全算；'hand' = 只算我手里能打的牌。"""
        pooled = {k: [] for k in keys}
        within = {k: [] for k in keys}
        top1 = {k: 0.0 for k in keys}
        top3 = {k: [] for k in keys}
        per_auc = {k: [] for k in keys}     # 配对检验用（同组同序）
        per_t3 = {k: [] for k in keys}
        n_grp = 0
        dens = []
        for r in rows:
            if not any(r['lab']):
                continue
            idxs = [i for i in range(34)
                    if (scope == 'all' or r['hand'][i])]
            lab = [r['lab'][i] for i in idxs]
            if not any(lab):
                continue            # 决策集里没有真待牌 ⇒ 这题无正类
            n_grp += 1
            dens.append(sum(lab) / float(len(idxs)))
            for k in keys:
                full = score_of(r, k)
                sc = [full[i] for i in idxs]
                g = list(zip(sc, lab))
                pooled[k].extend(g)
                a = auc_of(g)
                within[k].append(a)
                per_auc[k].append(a)
                t1 = _topk_recall(sc, lab, 1)
                if t1 is not None:
                    top1[k] += t1
                t3 = _topk_recall(sc, lab, 3)
                if t3 is not None:
                    top3[k].append(t3)
                per_t3[k].append(t3 if t3 is not None else 0.0)
        return {
            'n_group': n_grp,
            'density': _mean(dens),
            'auc_pooled': {k: auc_of(v) for k, v in pooled.items()},
            'auc_within': {k: _mean(v) for k, v in within.items()},
            'top1_recall': {k: (top1[k] / n_grp) if n_grp else None
                            for k in keys},
            'top3_recall': {k: _mean(v) for k, v in top3.items()},
            'per_auc': per_auc,
            'per_t3': per_t3,
        }

    def paired(per, a, b):
        """同组配对差 a-b 的均值与 t 值（组间独立，组内配对）。"""
        xs = [x - y for x, y in zip(per[a], per[b])
              if x is not None and y is not None]
        n = len(xs)
        if n < 5:
            return None
        m = sum(xs) / n
        var = sum((x - m) ** 2 for x in xs) / max(1, n - 1)
        se = (var / n) ** 0.5
        return {'n': n, 'diff': m,
                't': (m / se) if se > 1e-12 else 0.0}

    out['hand'] = block('hand')
    out['all34'] = block('all')

    # 配对检验：算法 vs 各基线（同一批组内比较，排除运气）
    cmp = {}
    for scope in ('hand', 'all34'):
        b = out[scope]
        cmp[scope] = {}
        for k in ('dmc', 'tile_rank', 'seen_neg', 'genbutsu'):
            cmp[scope][k] = {
                'auc': paired(b['per_auc'], 'danger', k),
                'top3': paired(b['per_t3'], 'danger', k),
            }
    out['paired'] = cmp

    # 全部对手（含未听牌）—— 只能作为参考：未听牌对手一张都不会荣和，
    # 给所有牌贴 0 标签，等于往负类里灌大量"送分"样本，AUC 虚高。
    pooled2 = []
    for r in rows:
        for i in range(34):
            pooled2.append((r['d'][i], r['lab'][i]))
    out['all_opp_ref'] = {'n_row': len(rows), 'auc_danger': auc_of(pooled2)}

    out['n_rows'] = len(rows)
    out['decision_quality'] = _decision_quality(rows)
    out['wait_density'] = _mean(
        [r['nw'] / 34.0 for r in rows if r['sh'] == 0])
    out['mean_distinct_scores'] = _mean(
        [len(set(r['d'])) for r in rows if any(r['lab'])])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--games', type=int, default=6)
    ap.add_argument('--seed0', type=int, default=9500)
    ap.add_argument('--maxdec', type=int, default=0,
                    help='每局最多采多少个决策点（0=不限）')
    ap.add_argument('--json', default='_def_auc.json')
    ap.add_argument('--save-rows', default='',
                    help='把原始行落盘（供 bb_defense_learn.py 训练防守头）')
    ap.add_argument('--mc', action='store_true',
                    help='同时记录 MC 路径的危险度（慢，约 1.2s/决策）')
    args = ap.parse_args()

    mod = SP.set_mod(S.load_mod())
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    bb = S.BlackBox(mod, GUI)
    col = Collector(bb)
    col.want_mc = args.mc

    t0 = time.time()

    def run():
        # ★必须在后台线程里跑整局★
        # `BlackBox.decide()` 开头就断言"不许主线程调用"（主线程拿不到
        # MC 表、且会卡 UI）。第一版把对局放在主线程 ⇒ decide() 抛异常被
        # 吞成 `EXC:` ⇒ `AlgoBrain` 静默回落纯牌效（实测 fallback=1/1）。
        # 表面上对局照跑、数字照出，实际测的是"牌效机器人的牌桌"。
        for i in range(args.games):
            seed = args.seed0 + i
            col.cur_seed = seed
            seat_of = {p: SEATS[(p + i) % 4] for p in range(4)}
            brains = {seat_of[p]: SP.AlgoBrain(bb, 'P%d' % (p + 1),
                                               melds=False)
                      for p in range(4)}
            hook = col.hook
            if args.maxdec:
                _n = [0]

                def hook(pl, P, info, _n=_n):
                    if _n[0] >= args.maxdec * 4:
                        return
                    _n[0] += 1
                    col.hook(pl, P, info)
            r = SP.simulate_game(seed, brains, dealer=SEATS[0],
                                 on_decide=hook)
            el = time.time() - t0
            nfb = sum(b.n_fallback for b in brains.values())
            print('  局%02d seed=%d 结果=%-8s 决策点=%d 累计样本=%d '
                  '回落=%d  %.0fs'
                  % (i + 1, seed, r['result'], col.n_dec, len(col.rows),
                     nfb, el))
            if r.get('probe_err'):
                print('    ⚠️ 回调异常 %d 次: %s'
                      % (len(r['probe_err']), r['probe_err'][:3]))
            if nfb:
                print('    ⚠️ 有 %d 次决策回落纯牌效（算法没给出可落地的牌）'
                      % nfb)

    th = threading.Thread(target=run, daemon=True)
    th.start()
    bb.app.root.after(200, lambda: None)

    def _watch():
        if th.is_alive():
            bb.app.root.after(150, _watch)
        else:
            bb.app.root.quit()
    bb.app.root.after(150, _watch)
    bb.app.root.mainloop()
    th.join(timeout=120)

    rep = report(col.rows)
    rep['elapsed'] = round(time.time() - t0, 1)
    rep['n_decisions'] = col.n_dec
    rep['n_err'] = len(col.errs)
    rep['n_mc_ready'] = col.n_mc
    rep['n_decisions'] = col.n_dec
    if col.errs:
        rep['err_sample'] = col.errs[:5]

    print('\n' + '=' * 74)
    print('样本：%d 个决策点 / %d 组(决策,对手)，其中有真待牌的组 %d'
          % (rep['n_decisions'], rep['n_rows'], rep['hand']['n_group']))
    if rep['wait_density']:
        print('听牌对手的平均待牌密度 %.1f%%（34 张里约 %.1f 张）'
              % (rep['wait_density'] * 100, rep['wait_density'] * 34))
    if rep.get('n_mc_ready'):
        print('MC 表可用 %d/%d 个决策点（其余回落启发式）'
              % (rep['n_mc_ready'], rep['n_decisions']))
    else:
        print('MC 表全程不可用 —— 下面 "MC危险度" 一行等同启发式')
    if rep['mean_distinct_scores']:
        print('危险度平均只有 %.1f 个不同取值 / 34 张（越少 = 打分越粗）'
              % rep['mean_distinct_scores'])

    names = (('danger', '启发式危险度'), ('dmc', 'MC危险度(实况)'),
             ('tile_rank', '纯中张优先'),
             ('seen_neg', '公开张数'), ('genbutsu', '对手现物'))
    for scope, title in (('hand', '★决策集：只算我手里能打的 14 张★'),
                         ('all34', '全 34 张（含打不出去的牌，仅参考）')):
        b = rep[scope]
        if not b['n_group']:
            continue
        d = b['density'] or 0
        print('\n── %s  n=%d  待牌密度 %.1f%% ──' % (title, b['n_group'], d * 100))
        print('  %-12s %8s %8s %8s %8s' % ('方案', 'AUC合并', 'AUC组内',
                                           'Top1召回', 'Top3召回'))
        for k, cn in names:
            p, w = b['auc_pooled'][k], b['auc_within'][k]
            t1, t3 = b['top1_recall'][k], b['top3_recall'][k]
            print('  %-12s %8s %8s %7s%% %7s%%'
                  % (cn,
                     ('%.3f' % p) if p is not None else '  -  ',
                     ('%.3f' % w) if w is not None else '  -  ',
                     ('%.1f' % (t1 * 100)) if t1 is not None else ' - ',
                     ('%.1f' % (t3 * 100)) if t3 is not None else ' - '))
        print('  （随机基线：Top1≈%.1f%%  Top3≈%.1f%%）'
              % (d * 100, min(100.0, 3 * d * 100)))
        # 配对检验
        cm = rep['paired'][scope]
        print('  配对检验（算法 − 基线，同组比较）：')
        for k, cn in names[1:]:
            ca, ct = cm[k]['auc'], cm[k]['top3']
            if not ca:
                continue
            print('    %-10s AUC差 %+.3f (t=%+.2f)   Top3差 %+.1fpt (t=%+.2f)'
                  % (cn, ca['diff'], ca['t'],
                     ct['diff'] * 100, ct['t']))

    r2 = rep['all_opp_ref']
    print('\n[参考] 把未听牌对手也算进去：AUC=%.3f（%d 组）'
          '  ← 大量安全牌灌进负类，虚高，不代表判断力'
          % (r2['auc_danger'] or 0, r2['n_row']))

    dq = rep.get('decision_quality') or {}
    if dq:
        print('\n── 决策层：实际打出的牌在危险度排序里的位置 ──')
        print('  （0%% = 打了手里最安全的，100%% = 打了最危险的）')
        for tag, cn in (('all', '全部决策'), ('riichi_on', '有人立直'),
                        ('no_riichi', '无人立直')):
            b = dq.get(tag) or {}
            if not b.get('n'):
                continue
            print('  %-8s n=%-5d 平均百分位 %5.1f%%   打了最危险那张 %.1f%%'
                  % (cn, b['n'], (b['mean_pct'] or 0) * 100,
                     (b['pct_worst'] or 0) * 100))
    print('\n耗时 %.0fs   异常 %d' % (rep['elapsed'], rep['n_err']))
    print('=' * 74)

    with open(args.json, 'w', encoding='utf-8') as f:
        slim = dict(rep)
        for sc in ('hand', 'all34'):
            if sc in slim:
                slim[sc] = {k: v for k, v in slim[sc].items()
                            if k not in ('per_auc', 'per_t3')}
        json.dump(slim, f, ensure_ascii=False, indent=1)
    print('已写 %s' % args.json)

    if args.save_rows:
        # 每行只留训练要用的字段，压掉 34×7 的冗余
        keep = ('sh', 'nw', 'turn', 'live', 'opp_melds', 'opp_riichi',
                'opp_ndisc', 'opp_tsumogiri', 'opp_suit', 'd', 'dmc',
                'seen', 'gen', 'lab', 'hand', 'feat', 'seed')
        rows = [{k: r[k] for k in keep if k in r} for r in col.rows]
        with open(args.save_rows, 'w', encoding='utf-8') as f:
            json.dump(rows, f, ensure_ascii=False)
        print('已写 %s（%d 行）' % (args.save_rows, len(rows)))


if __name__ == '__main__':
    main()

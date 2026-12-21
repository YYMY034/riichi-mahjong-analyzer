# -*- coding: utf-8 -*-
"""逐项拆 `total_score`：同一决策点，`PROBE_OPPMELD=off` vs `on` 的字段级 diff

为什么需要它：
    `diag_early_regress.py` 已证明 1-6 巡的 regret 位移**不是整体平移**
    （未换牌的 2184 点 Δ 恒为 0），而是 303 个「换了 Top1」的点里
    60.7% 变差造成的。所以问题不是「某个权重系统性偏了」，而是
    **副露修正通过哪条通道把这几百个点的排序翻了**。

    候选通道（都源于 `player_melds[对手]` 从空变成非空）：
      A `_get_known_used_counter`  L15473  → all_known_counter 变小
                                            → base_ukeire / new_ukeire 变小
      B `_meld_profiles`            L6735   → meld_read_score 从 0 变正
                                            → defense_term 加 +5.0*meld_read
      C 同上                        L7875   → 走进 `elif _meld_profiles` 分支
                                            → defense_term 换公式（含 w_safety 变化）
      D `dead_shape_pen`            ——       搭子待牌被判「全绝」→ 该拆
      E `early_danger_push`         ——       副露花色的危险牌趁早处理
      F `_mc_state_key`             L10504  → MC 表换种子（已单独证伪）

用法：
    python diag_field_diff.py --game mjai_20261022_12555_g47
    python diag_field_diff.py --game ... --junme 3 --detail
"""
import argparse
import importlib
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# 参与 diff 的字段（按「可能被副露影响」排序）
FIELDS = [
    'shanten_change', 'base_ukeire', 'new_ukeire', 'ukeire_change',
    'advance_count', 'good_shape_rate', 'gs_good',
    # ---- 合成后的评分项（2026-10-26 起主程序落盘）----
    'defense_term', 'w_safety', 'other_meld_count', 'safety_score',
    'meld_read', 'meld_read_score', 'dead_shape_pen', 'ukeire_abs_guard',
    'noyaku_guard', 'route_kill_guard', 'read_guard', 'wait_hit',
    'danger_score', 'danger_honor_meld',
    'call_keep', 'dead_swap',
    'kana_score', 'improvement', 'yaku_impact', 'big_yaku', 'han_est',
    'type_value', 'float_value', 'pair_struct', 'five_block', 'compound',
    'dora_value', 'dora_route', 'block_eff', 'block_quality_eff',
    'early_suit_focus', 'early_float_potential', 'early_danger_push',
    'yaku_reach_term', 'craft_term', 'kok_delta',
    'ren4_break_penalty', 'shuntsu_break_penalty', 'triplet_break_penalty',
    'pon_listen_protect', 'bloat_redundant_bonus', 'kana_ankan_protect',
    'total_score',
]


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def run(mode, game):
    os.environ['PROBE_OPPMELD'] = mode
    os.environ['PROBE_MC'] = 'off'
    import offline_discard_probe as P
    importlib.reload(P)
    P._init()
    pr = P._PROBE
    path = P.MJAI_DIR / game
    if not path.suffix:
        path = path.with_suffix('.mjson')
    seat, pts = P.replay_game(path)
    out = {}
    lastk = object()
    for p in pts:
        if len(p['hand']) < 2:
            continue
        if p['kyoku'] != lastk:
            pr.new_kyoku()
            lastk = p['kyoku']
        pr.set_state(p)
        pr.analyse()
        rows = pr.g._last_discard_results or []
        if not rows:
            continue
        rec = {'junme': p['junme'],
               'n_meld_me': len(p.get('melds') or []),
               'n_meld_opp': sum(len(v) for k, v in
                                 (p.get('melds_by_pos') or {}).items()
                                 if k != p.get('my_pos')),
               'rows': {}}
        for r in rows:
            t = r.get('tile')
            if t is None:
                continue
            key = str(t)
            rec['rows'][key] = {f: r.get(f) for f in FIELDS}
            rec['rows'][key]['_rank'] = len(rec['rows'])
        out[p['junme']] = rec
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--game', required=True)
    ap.add_argument('--junme', type=int, default=0)
    ap.add_argument('--detail', action='store_true', help='打印全部候选')
    args = ap.parse_args()

    a = run('off', args.game)
    b = run('on', args.game)

    for j in sorted(set(a) & set(b)):
        if args.junme and j != args.junme:
            continue
        ra, rb = a[j], b[j]
        ta = [k for k, v in sorted(ra['rows'].items(), key=lambda kv: kv[1]['_rank'])]
        tb = [k for k, v in sorted(rb['rows'].items(), key=lambda kv: kv[1]['_rank'])]
        if not ta or not tb:
            continue
        top_a, top_b = ta[0], tb[0]
        flag = 'CHANGED' if top_a != top_b else ''
        print('=' * 100)
        print('junme=%-3d 我方副露 %d / 对手副露 %d  |  off Top1=%s  on Top1=%s  %s'
              % (j, rb['n_meld_me'], rb['n_meld_opp'], top_a, top_b, flag))
        print('-' * 100)

        # 只看「旧 Top1」和「新 Top1」这两张牌在各模式下的字段
        show = [top_a] if top_a == top_b else [top_a, top_b]
        for t in show:
            fa = ra['rows'].get(t) or {}
            fb = rb['rows'].get(t) or {}
            if not fa or not fb:
                print('  %-5s 仅在一侧存在（候选集变了！） off=%s on=%s'
                      % (t, bool(fa), bool(fb)))
                continue
            print('  牌 %-5s  rank off=%d on=%d' % (t, fa['_rank'], fb['_rank']))
            for f in FIELDS:
                x, y = _num(fa.get(f)), _num(fb.get(f))
                if x is None and y is None:
                    continue
                if x is not None and y is not None and abs(x - y) < 1e-9:
                    continue
                if x is None or y is None:
                    print('      %-24s %s → %s' % (f, fa.get(f), fb.get(f)))
                else:
                    print('      %-24s %10.3f → %10.3f   Δ=%+9.3f'
                          % (f, x, y, y - x))
            if args.detail:
                for line in (fb.get('reasons') or [])[:0]:
                    print('        · ' + str(line))
        if args.detail:
            print('  --- 候选顺序 off: %s' % ' '.join(ta))
            print('  --- 候选顺序 on : %s' % ' '.join(tb))


if __name__ == '__main__':
    main()

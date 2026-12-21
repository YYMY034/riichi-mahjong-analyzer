# -*- coding: utf-8 -*-
"""量化「MC 口径」对 离线≡在线 一致率的影响

背景（2026-10-26 定位）：
    `_smart_discard_analysis_core` 里 L6482 调 `self._mc_get_tables()`。
    线上该方法跑在**后台线程**，会真算蒙特卡洛暗手采样表；
    探针跑在**主线程**，命中 L10548 的
        `if current_thread() is main_thread() and not force: return None`
    ⇒ 探针的危险度整层回落启发式。

    更狠的是两处守卫以"MC 缓存有效"为开关：
      · L8509 `_mc_live` ⇒ 极端危险档 `_ext_ids` 规则
      · L8689 `_mc_live_v` ⇒ `_apply_veto_guard` 危险牌否决
    探针里两者**静默关闭**。

本脚本对同一批决策点跑三种口径，比较与线上推荐的一致率：
    off    —— 摘掉 MC（探针历史行为，等价于线上降级路径）
    force  —— 强制算 MC（等价于线上正常路径）
    base   —— 直接读已有探针产物（用于校验 force 是否真的生效）

指标不止 Top1：同时给 Top3 命中率与"线上推荐在探针候选里的名次分布"。
Top1 对近失极敏感，单看它会把"1 名之差"和"完全错"混为一谈。

用法：
    python diag_mc_effect.py --games ../tmp/_mc12.txt --mode force
"""
import argparse
import collections
import difflib
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import diag_offline_vs_online as D  # noqa: E402


def run(games, mode):
    os.environ['PROBE_MC'] = mode
    import importlib
    import offline_discard_probe as P
    importlib.reload(P)
    P._init()
    pr = P._PROBE
    out = {}
    for n, name in enumerate(games):
        f = P.MJAI_DIR / (name + '.mjson')
        if not f.exists():
            continue
        try:
            seat, pts = P.replay_game(f)
        except Exception as ex:
            print('  %-28s replay ERR %s' % (name, ex), flush=True)
            continue
        recs = []
        last_k = object()
        for p in pts:
            if len(p['hand']) < 2:
                continue
            if p['kyoku'] != last_k:
                pr.new_kyoku()
                last_k = p['kyoku']
            pr.set_state(p)
            rows, cw = pr.analyse()
            if not rows:
                recs.append({'empty': True, 'hand': ''.join(
                    sorted(P.tile2tok(t) for t in p['hand']))})
                continue
            recs.append({
                'empty': False,
                'my_top1': rows[0]['pai'],
                'my_rank': [r['pai'] for r in rows],
                'hand': ''.join(sorted(P.tile2tok(t) for t in p['hand'])),
            })
        out[name] = recs
        print('  [%d/%d] %-28s %2d 点' % (n + 1, len(games), name, len(recs)),
              flush=True)
    return out


def score(probe, label):
    cache = {}
    hist = collections.Counter()
    tot = miss = top3 = 0
    for name in sorted(probe):
        mp = os.path.join(D.MJAI, name + '.meta.json')
        if not os.path.exists(mp):
            continue
        meta = json.load(io.open(mp, encoding='utf-8'))
        src = meta.get('source')
        if not src:
            continue
        live = D.load_session(src, cache)
        if not live:
            continue
        lk = [D.canon(r['hand']) for r in live]
        recs = [r for r in probe[name]
                if isinstance(r, dict) and not r.get('empty') and r.get('hand')]
        if not recs:
            continue
        mine = [D.canon(D.parse_handstr(r['hand'])) for r in recs]
        sm = difflib.SequenceMatcher(a=lk, b=mine, autojunk=False)
        for blk in sm.get_matching_blocks():
            for k in range(blk.size):
                lr, mr = live[blk.a + k], recs[blk.b + k]
                if not lr.get('rec'):
                    continue
                tot += 1
                rk = mr.get('my_rank') or []
                if lr['rec'] in rk[:3]:
                    top3 += 1
                if lr['rec'] in rk:
                    hist[rk.index(lr['rec'])] += 1
                else:
                    miss += 1
    if not tot:
        print('%s: 无对拍点' % label)
        return None
    print('%-8s 对拍点 %4d | Top1 %5.1f%% | Top3 %5.1f%% | 不在候选 %4.1f%%'
          % (label, tot, hist[0] / tot * 100, top3 / tot * 100, miss / tot * 100))
    r2 = (hist[0] + hist[1]) / tot * 100
    print('%-8s   Top2 累计 %5.1f%%   rank分布 %s'
          % ('', r2, dict((i + 1, hist[i]) for i in range(4))))
    return tot, hist[0], top3, miss


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--games', required=True)
    ap.add_argument('--mode', default='force', choices=['off', 'force'])
    ap.add_argument('--base', default='../tmp/probe_b440_v2.json',
                    help='已有探针产物（基线，MC 关闭口径）')
    args = ap.parse_args()

    games = [x.strip() for x in io.open(args.games, encoding='utf-8') if x.strip()]
    print('=' * 74)
    print('MC 口径对「离线 ≡ 在线」的影响 —— %d 局' % len(games))
    print('=' * 74)

    if args.base and os.path.exists(args.base):
        base = json.load(io.open(args.base, encoding='utf-8'))
        sub = {k: base[k] for k in games if k in base}
        if sub:
            score(sub, 'base')

    got = run(games, args.mode)
    score(got, args.mode)
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       '../tmp/probe_mc_%s.json' % args.mode)
    json.dump(got, io.open(out, 'w', encoding='utf-8'), ensure_ascii=False)
    print('-> %s' % out)


if __name__ == '__main__':
    main()

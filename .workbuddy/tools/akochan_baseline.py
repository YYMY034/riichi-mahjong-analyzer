# -*- coding: utf-8 -*-
"""口径 (a) 基线：akochan vs 实战切牌（不需要探针，纯统计）

口径 (a) = 拿实战切牌当我方代理。它回答的是「人的决策离 akochan 最优有多远」，
不是我方算法的水平 —— 但它是三方对比里唯一零成本的基线，也是 (b) 的对照组。

纪律：
  · 只统计 tsumo 决策点；配对用其后我方第一条 dahai（不是 trigger_pai）
  · 默认只取 coverage==1.0 的局（outputs>triggers 的局对齐会错位）
  · 牌面归一化 5mr -> 5m
"""
import argparse
import io
import json
import statistics as st


def norm(t):
    return t[:-1] if t and t.endswith('r') else t


def actual_after(events, seat):
    """给每个 tsumo 事件，配其后我方第一条 dahai 的牌"""
    out = []
    pending = None
    for e in events:
        t = e.get('type')
        if t == 'start_kyoku':
            pending = None
        elif t == 'tsumo' and e.get('actor') == seat:
            pending = e
        elif t == 'dahai' and e.get('actor') == seat and pending is not None:
            out.append((pending, e.get('pai')))
            pending = None
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ako', required=True)
    ap.add_argument('--status', required=True)
    ap.add_argument('--mjai-dir', default='logs/mjai')
    ap.add_argument('--all', action='store_true')
    args = ap.parse_args()

    ako = json.load(io.open(args.ako, encoding='utf-8'))
    status = json.load(io.open(args.status, encoding='utf-8'))

    n = 0
    a1 = a3 = 0
    reg = []
    unrated = 0
    games = 0
    for g, decs in ako.items():
        if not isinstance(decs, list) or not decs:
            continue
        if not args.all:
            cov = (status.get(g) or {}).get('coverage')
            if cov is None or abs(cov - 1.0) > 1e-6:
                continue
        try:
            events = [json.loads(l) for l in
                      io.open('%s/%s.mjson' % (args.mjai_dir, g), encoding='utf-8')
                      if l.strip()]
        except Exception:
            continue
        seat = decs[0].get('seat')
        if seat is None:
            continue
        pairs = actual_after(events, seat)
        # tsumo 决策点按事件序 = 该局 tsumo 触发序列的子集；
        # 用 junme 序号对齐（决策表 idx 含对手 dahai，不能直接索引）
        tsu = [d for d in decs if d.get('trigger_type') == 'tsumo']
        m = min(len(tsu), len(pairs))
        games += 1
        for i in range(m):
            d = tsu[i]
            act = norm(pairs[i][1])
            cands = [c for c in (d.get('candidates') or []) if c.get('pai')]
            if not act or not cands:
                continue
            qmap = {}
            for c in cands:
                qmap.setdefault(norm(c['pai']), c.get('q') or 0.0)
            rank = [norm(c['pai']) for c in cands]
            best = max(qmap.values())
            n += 1
            a1 += (rank[0] == act)
            a3 += (act in rank[:3])
            if act in qmap:
                reg.append(best - qmap[act])
            else:
                unrated += 1

    srt = sorted(reg)
    print('口径(a) 基线 · akochan vs 实战切牌')
    print('  局数 %d / tsumo 决策点 %d' % (games, n))
    print('  akochan Top1 == 实战 : %d/%d = %.1f%%' % (a1, n, a1 / n * 100))
    print('  akochan Top3 含实战  : %d/%d = %.1f%%' % (a3, n, a3 / n * 100))
    print('  q-regret 实战 均值 %.4f / 中位 %.4f / p90 %.4f'
          % (sum(reg) / len(reg), st.median(reg), srt[int(len(srt) * .9)]))
    print('  实战切牌未入候选: %d (%.1f%%)' % (unrated, unrated / n * 100))


if __name__ == '__main__':
    main()

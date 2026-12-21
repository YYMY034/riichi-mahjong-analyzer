# -*- coding: utf-8 -*-
"""2026-10-22 实盘多局量化：把"推荐/危险度/副露裁决"抽成可统计样本

产出：
  A. 推荐牌为危险牌的频次（按局、按危险度分档）
  B. 非我方回合仍产出推荐的频次
  C. 副露裁决四档分布 + "向听变差仍推荐"的频次
  D. 和牌/被铳结果

只读。不改业务代码。
"""
import json
import re
import os
import glob
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LOGS = os.path.join(ROOT, 'logs')

FILES = sorted(glob.glob(os.path.join(LOGS, 'replay_2026102*_game_end.json')))
# 只取 2026-10-22 当天
FILES = [f for f in FILES if '20261022' in os.path.basename(f)]


def load(f):
    d = json.load(open(f, encoding='utf-8'))
    return [(e['timestamp'], (e.get('details') or {}).get('message', '')) for e in d['events']]


def analyse(path):
    name = os.path.basename(path)
    msgs = load(path)
    r = dict(name=name, n=len(msgs))

    # ---- A/B: 时序 ----
    last_turn = None
    rec_danger = []      # (ts, rec, who, lvl)
    turn_true = turn_false = 0
    for ts, m in msgs:
        mm = re.search(r'手牌更新:.*?\(回合=(\w+)\)', m)
        if mm:
            last_turn = mm.group(1)
        if '智能分析完成' in m:
            if last_turn == 'True':
                turn_true += 1
            elif last_turn == 'False':
                turn_false += 1
            dm = re.search(r'🚨\s*危险[：:]\s*(\S+?)\s*正等这张（危险度(\d+)/10）', m)
            if dm:
                recm = re.search(r'推荐:\s*([^｜|]+)', m)
                rec_danger.append((ts[11:19],
                                   recm.group(1).strip() if recm else '?',
                                   dm.group(1), int(dm.group(2)),
                                   last_turn))
    r['turn_true'] = turn_true
    r['turn_false'] = turn_false
    r['rec_danger'] = rec_danger

    # ---- C: 副露裁决 ----
    verd = Counter()
    worse_ok = []       # 向听变差却 ✅推荐
    for ts, m in msgs:
        if '碰杠吃机会' not in m:
            continue
        tag = '未分类'
        head = m[:140]
        for k in ['✅推荐', '⚠️谨慎', '❌不推荐', '⚠️不推荐(仅提醒)']:
            if k in head:
                tag = k
                break
        verd[tag] += 1
        # 拆成单个动作块（用 🔔 分割）
        for blk in re.split(r'(?=🔔\s)', m):
            if '✅推荐' not in blk[:40]:
                continue
            if '向听变差' in blk:
                worse_ok.append((ts[11:19], blk[:110]))
    r['verdicts'] = verd
    r['worse_ok'] = worse_ok

    # ---- D: 结果 ----
    r['win'] = [m[:120] for t, m in msgs
                if any(k in m for k in ['🎉 我自摸', '🎉 玩家', '🎉 庄家'])]
    r['ron_us'] = [m[:150] for t, m in msgs if '被铳' in m or '放铳' in m or '荣和' in m and '玩家0' not in m]
    return r


def main():
    print('=' * 78)
    print('实盘日志量化（2026-10-22 全部 replay）')
    print('=' * 78)
    all_r = []
    for f in FILES:
        try:
            all_r.append(analyse(f))
        except Exception as e:
            print('  跳过', os.path.basename(f), '→', e)

    print()
    print('【A】推荐牌被判为危险牌 —— 这是"推荐与危险度打架"的直接证据')
    print('-' * 78)
    tot_rd = 0
    lvl_hist = Counter()
    high_rd = []
    for r in all_r:
        print(f"  {r['name'][:40]:42s} 危险推荐 {len(r['rec_danger']):3d} 次  {[(x[3],x[4]) for x in r['rec_danger']][:8]}")
        tot_rd += len(r['rec_danger'])
        for x in r['rec_danger']:
            lvl_hist[x[3]] += 1
            if x[3] >= 8:
                high_rd.append((r['name'][:28],) + x)
    print()
    print(f'  合计 {tot_rd} 次；危险度分布 {dict(sorted(lvl_hist.items()))}')
    print(f'  ★ 危险度>=8（极端档）却仍被推荐：{len(high_rd)} 次')
    for h in high_rd:
        print(f'     {h[0]} {h[1]} 推荐[{h[2]}] {h[3]}正等(危险度{h[4]}) 我方回合={h[5]}')

    print()
    print('【B】非我方回合仍在产出推荐（噪音，且会污染危险度读数）')
    print('-' * 78)
    for r in all_r:
        tot = r['turn_true'] + r['turn_false']
        pct = (r['turn_false'] / tot * 100) if tot else 0
        print(f"  {r['name'][:40]:42s} 我方 {r['turn_true']:4d} / 非我方 {r['turn_false']:4d}  ({pct:.1f}% 是噪音)")
    tt = sum(r['turn_true'] for r in all_r)
    tf = sum(r['turn_false'] for r in all_r)
    print(f'  ★ 合计非我方回合噪音占比：{tf/(tt+tf)*100:.1f}%（{tf}/{tt+tf}）')

    print()
    print('【C】副露裁决四档 + "向听变差仍 ✅推荐"')
    print('-' * 78)
    agg = Counter()
    for r in all_r:
        agg.update(r['verdicts'])
    for k, v in agg.most_common():
        print(f'  [{k}] {v} 条')
    print()
    n_worse = sum(len(r['worse_ok']) for r in all_r)
    print(f'  ★ "向听变差（速度吃亏）却仍判 ✅推荐"：{n_worse} 次')
    for r in all_r:
        for ts, blk in r['worse_ok']:
            print(f'     {r["name"][:26]} {ts} {blk}')

    print()
    print('【D】和牌结果（正向样本：可用来验证打点/役种推断）')
    print('-' * 78)
    for r in all_r:
        for w in r['win']:
            print(f'  {r["name"][:26]} {w}')


if __name__ == '__main__':
    main()

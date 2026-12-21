# -*- coding: utf-8 -*-
"""_audit_net_points.py —— 「和了率占优」与「顺位 2.59」的矛盾对账。

背景（r57.66）
------------
`result_metrics.py` 全量 2367 局给出：
  我方和了率 24.88% vs 他家均值 22.05%（+2.83pp）
  我方放铳率 11.32% vs 他家均值 12.18%（-0.86pp）
  和了-放铳净差 +321 局 = +13.56pp
  ⇒ 事件级估算 E ≈ **+681 点/局**、**+3593 点/场**
但同一批数据里：**平均顺位 2.59**（1=最好），1位 22% / 4位 24%。

+3593 点/场 与 顺位 2.59 **不可能同时成立**。本脚本把两个口径放在
**同一批场**（报了 final_scores 的场）上逐场对账，回答：
  A. 真实净点（final_scores - 25000）到底是多少？ vs 事件级估算
  B. 缺口有多大、按局摊到哪去（立直棒 / 流局罚符 / 本场 / 其他）
  C. 顺位 2.59 与「事件级和了率」在同一批场上是否自相矛盾

口径纪律
--------
* 一个 replay 文件可能含多场（MATCH_START 多次），但 `final_scores` /
  `final_point` / `my_seat_no` 只是**顶层标量** ⇒ 只描述**最后一场**。
  因此本脚本只取「最后一个 MATCH_START 之后」的局，与 final_* 配对。
* 起始点数默认 25000（东风战/半庄战同为 25000）。
* `score_history.delta` 已判定不守恒，本脚本**不使用**。

用法
----
  python _audit_net_points.py            # 汇总
  python _audit_net_points.py --detail   # 逐场
"""
from __future__ import annotations

import glob
import json
import os
import re
import sys
from collections import Counter

sys.stdout.reconfigure(encoding='utf-8')

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
LOGS_DIR = os.path.join(ROOT, 'logs')

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import result_metrics as RM  # noqa: E402  —— 正则口径必须与主统计脚本完全一致

MATCH_START = 'NotifyMatchGameStart -> match_start'
NEWROUND = 'ActionNewRound -> new_round'
HULE = 'ActionHule -> hule'
NOTILE = 'ActionNoTile -> notile'
LIUJU = 'ActionLiuJu -> liuju'
# ★只用「我」的和了才有番符点；他家一律「役种信息缺失」★
RE_HORA_NEW = RM.RE_HORA_NEW
RE_HORA_OLD = RM.RE_HORA_OLD
RE_DISCARD = RM.RE_DISCARD
RE_DRAW_ME = RM.RE_DRAW_ME
RE_HAND14 = RM.RE_HAND14
RE_RIICHI_ME = re.compile(r'立直')
START_POINTS = 25000


def _msg(e):
    if e.get('type') == 'system_log':
        return (e.get('details') or {}).get('message') or ''
    return ''


def scan_last_match(path):
    """取该文件**最后一场**的局序列 + 顶层 final_* 结果。"""
    with open(path, encoding='utf-8') as f:
        d = json.load(f)
    ev = d.get('events') or []
    # 找最后一个 match_start 的下标
    last_ms = -1
    for i, e in enumerate(ev):
        if MATCH_START in _msg(e):
            last_ms = i
    if last_ms < 0:
        return None
    kyokus = []
    cur = None
    for e in ev[last_ms:]:
        m = _msg(e)
        if not m:
            continue
        if NEWROUND in m:
            if cur is not None:
                kyokus.append(cur)
            cur = {'term': None, 'hora': None, 'tsumo': False, 'pts': None,
                   'last_discard': None, 'anchor_votes': Counter(), 'armed': False,
                   'riichi': False}
            continue
        if cur is None:
            continue
        if HULE in m and cur['term'] is None:
            cur['term'] = 'hule'
        elif NOTILE in m and cur['term'] is None:
            cur['term'] = 'notile'
        elif LIUJU in m and cur['term'] is None:
            cur['term'] = 'liuju'
        mn = RE_HORA_NEW.search(m)
        mo = RE_HORA_OLD.search(m)
        if (mn or mo) and cur['hora'] is None:
            mm = mn or mo
            cur['hora'] = ('ME' if mm.group(1) == '我' else int(mm.group(2)))
            cur['tsumo'] = (mm.group(3) == '自摸')
            if mn:
                cur['pts'] = int(mn.group(6))
        md = RE_DISCARD.search(m)
        if md:
            seat = int(md.group(1) or md.group(2))
            cur['last_discard'] = seat
            if cur['armed']:
                cur['anchor_votes'][seat] += 1
                cur['armed'] = False
        if RE_DRAW_ME.search(m) or RE_HAND14.search(m):
            cur['armed'] = True
        if RE_RIICHI_ME.search(m):
            cur['riichi'] = True
    if cur is not None:
        kyokus.append(cur)

    def anchor(k):
        v = k['anchor_votes']
        if not v:
            return None
        seat, n = v.most_common(1)[0]
        tot = sum(v.values())
        return seat if (n >= 3 and n >= 0.6 * tot) else None

    for k in kyokus:
        k['my_seat'] = anchor(k)

    return {
        'file': os.path.basename(path),
        'kyokus': kyokus,
        'final_point': d.get('final_point'),
        'final_scores': d.get('final_scores'),
        'my_seat_no': d.get('my_seat_no'),
        'final_rank': d.get('final_rank'),
        'final_order': d.get('final_order'),
        'n_match_starts': sum(1 for e in ev if MATCH_START in _msg(e)),
        'n_rounds_all': sum(1 for e in ev if NEWROUND in _msg(e)),
    }


def main():
    detail = '--detail' in sys.argv
    files = sorted(glob.glob(os.path.join(LOGS_DIR, 'replay_*_game_end.json')))
    recs = []
    for p in files:
        try:
            r = scan_last_match(p)
        except Exception as ex:                       # noqa: BLE001
            print(f'[skip] {os.path.basename(p)}: {ex}')
            continue
        if r:
            recs.append(r)

    usable = []
    for r in recs:
        if not r['kyokus']:
            continue
        if r['final_point'] is None or r['final_scores'] is None:
            continue
        fs = r['final_scores']
        if not isinstance(fs, list) or len(fs) != 4:
            continue
        ms = r['my_seat_no']
        if not isinstance(ms, int) or not (0 <= ms < 4):
            continue
        r['true_net'] = r['final_point'] - START_POINTS
        r['true_net_by_seat'] = fs[ms] - START_POINTS
        usable.append(r)

    print('=' * 100)
    print('A. 覆盖率')
    print('=' * 100)
    print(f'  replay 文件              : {len(recs)}')
    print(f'  有 final_scores/my_seat  : {len(usable)}')
    print(f'  这些文件总场次（MATCH_START 合计）: {sum(r["n_match_starts"] for r in usable)}')
    print(f'  其中本脚本取到「最后一场」局数  : {sum(len(r["kyokus"]) for r in usable)}')
    print(f'  全库局数                        : {sum(r["n_rounds_all"] for r in recs)}')
    # 一致性：final_point 是否 == final_scores[my_seat_no]
    bad = [r for r in usable if r['true_net'] != r['true_net_by_seat']]
    print(f'  final_point vs final_scores[my_seat_no] 不一致 : {len(bad)}/{len(usable)}')
    if bad:
        for r in bad[:5]:
            print(f'    {r["file"]}  pt={r["final_point"]}  fs[{r["my_seat_no"]}]={r["final_scores"][r["my_seat_no"]]}')

    print()
    print('=' * 100)
    print('B. ★核心对账：同一批场，事件级估算 vs 真实净点★')
    print('=' * 100)
    tot_true = 0
    tot_est = 0
    tot_n = 0
    n_match = 0
    n_hora = n_dealin = n_tsumo_other = 0
    est_win = est_dealin = est_pay_other_tsumo = 0
    riichi_unwon = 0
    ryukyoku = 0
    rows = []
    for r in usable:
        n = len(r['kyokus'])
        if n == 0:
            continue
        n_match += 1
        tot_n += n
        tot_true += r['true_net']
        e_w = e_d = e_p = 0
        h = di = ot = 0
        ru = 0
        for k in r['kyokus']:
            if k['term'] in ('notile', 'liuju'):
                ryukyoku += 1
                ru += 1
                continue
            if k['hora'] is None:
                continue
            if k['hora'] == 'ME':
                h += 1
                if k['pts']:
                    e_w += k['pts']
            elif k['tsumo']:
                ot += 1
                if k['pts']:
                    e_p += k['pts'] / 3.0
            else:
                if k['my_seat'] is not None and k['last_discard'] == k['my_seat']:
                    di += 1
                    if k['pts']:
                        e_d += k['pts']
        n_hora += h
        n_dealin += di
        n_tsumo_other += ot
        est_win += e_w
        est_dealin += e_d
        est_pay_other_tsumo += e_p
        n_ri = sum(1 for k in r['kyokus'] if k['riichi'])
        riichi_unwon += n_ri
        est = e_w - e_d - e_p
        tot_est += est
        rows.append({'file': r['file'], 'n': n, 'true': r['true_net'], 'est': est,
                     'h': h, 'di': di, 'ot': ot, 'ru': ru, 'ri': n_ri})

    print(f'  场数                : {n_match}')
    print(f'  局数                : {tot_n}   ({tot_n/max(1,n_match):.2f} 局/场)')
    print(f'  真实净点合计        : {tot_true:+d}')
    print(f'  真实净点/场         : {tot_true/max(1,n_match):+.1f}')
    print(f'  真实净点/局         : {tot_true/max(1,tot_n):+.1f}')
    print()
    print(f'  事件级估算净点合计  : {tot_est:+.0f}   (和了收 {est_win:.0f} − 放铳付 {est_dealin:.0f} − 他家自摸付 {est_pay_other_tsumo:.0f})')
    print(f'  事件级估算/场       : {tot_est/max(1,n_match):+.1f}')
    print(f'  事件级估算/局       : {tot_est/max(1,tot_n):+.1f}')
    print()
    gap = tot_true - tot_est
    print(f'  ★缺口（真实−估算） : {gap:+.0f} 点 = {gap/max(1,n_match):+.1f} 点/场 = {gap/max(1,tot_n):+.1f} 点/局★')
    print()
    print(f'  我和了 {n_hora} / 放铳 {n_dealin} / 他家自摸 {n_tsumo_other} / 流局 {ryukyoku}  （共 {tot_n} 局）')
    print(f'  我方立直局数（文本命中）: {riichi_unwon}  ⇒ 若全部未和，立直棒损失 ≈ {riichi_unwon*1000} 点'
          f'（摊 {riichi_unwon*1000/max(1,tot_n):+.0f} 点/局）')

    print()
    print('=' * 100)
    print('C. 顺位 vs 和了率（同一批场）')
    print('=' * 100)
    ranks = Counter(r['final_rank'] for r in usable if r['final_rank'])
    print(f'  顺位分布: {dict(sorted(ranks.items()))}')
    print(f'  平均顺位: {sum(k*v for k,v in ranks.items())/max(1,sum(ranks.values())):.2f}')
    print(f'  这批场的和了率: {100.0*n_hora/max(1,tot_n):.2f}%  放铳率: {100.0*n_dealin/max(1,tot_n):.2f}%  '
          f'流局率: {100.0*ryukyoku/max(1,tot_n):.2f}%')

    if detail:
        print()
        print('=' * 100)
        print('D. 逐场明细（真实 vs 估算）')
        print('=' * 100)
        print(f'{"file":>40s} {"局":>3s} {"和":>3s} {"铳":>3s} {"他家摸":>5s} {"流":>3s} {"立":>3s} '
              f'{"真实":>8s} {"估算":>8s} {"差":>8s}')
        for x in rows:
            print(f'{x["file"]:>40s} {x["n"]:>3d} {x["h"]:>3d} {x["di"]:>3d} {x["ot"]:>5d} {x["ru"]:>3d} {x["ri"]:>3d} '
                  f'{x["true"]:>+8d} {x["est"]:>+8.0f} {x["true"]-x["est"]:>+8.0f}')


if __name__ == '__main__':
    main()

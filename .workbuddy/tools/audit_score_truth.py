# -*- coding: utf-8 -*-
"""audit_score_truth.py —— 零假设逐局账本（r57.66 v3）。

数据源与三个已证的坑
--------------------
1) `final_scores` / `final_point` / `final_rank` / `my_seat_no` **滞后一个文件**。
   实证：`replay_..._171112` 的 final_scores == `replay_..._165451` 的最后一条
   score_history 快照（逐条比对 6 例全中）。⇒ 这四个字段不能对账当前文件，不使用。
2) `score_history`（10/26 起落盘）逐局给四家**绝对分数**；`hule`/`liuju` 有终止
   快照，**荒牌(notile) 没有**。⇒ 荒牌局的结束分用「下一局 new_round 的起始分」，
   这也自动含入听牌罚符与供托。
3) `scores` 之和 = 100000 − 1000×桌上立直棒数（实测 871/30/5/6），供托单列，
   账本自洽。

★关键实现纪律★
---------------
逐局 delta 必须**只在同一场内**取「本局起始分 → 本局结束分」。
第一版把「本场末局」的结束分错取成**下一场的 25000 起始分**，
于是每场末局都凭空多一笔 −25000 级差额，逐场净点全废（p50 恰好 = 0 是症状）。
本版改为：先按 score_history 条目顺序推出每局的 (start, end)，
再与事件流逐局 zip；**取不到 end 的局直接丢弃**，绝不跨场。

我的座位（不依赖任何座位字段）
--------------------------
同场内所有「🎉 我荣和/自摸」对应的 `hules[0].seat` 取众数。
无我方和了的场回落协议锚点（摸牌后第一个出牌人）。
两者会互相比对，一致率就是锚点的可信度证据。

用法：python audit_score_truth.py [--detail]
"""
from __future__ import annotations

import glob
import json
import os
import re
import sys
from collections import Counter, defaultdict

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import result_metrics as RM  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
LOGS_DIR = os.path.join(ROOT, 'logs')
START = 25000
# 版本边界（由「新日志行型首次出现」实证：`我的座位=待定（起手张数与庄家座位矛盾…）`
# 在此之后消失、`🎯 打点潜力` / `🔄 死待换听` 在此之前几乎不出现）
CUT = '2026-10-26T19:28'
RE_HORA = RM.RE_HORA_MSG
RE_DISCARD = RM.RE_DISCARD
RE_DRAW_ME = RM.RE_DRAW_ME
RE_HAND14 = RM.RE_HAND14


def day_of(p):
    m = re.search(r'replay_(\d{8})_', os.path.basename(p))
    return m.group(1) if m else '?'


def parse_events(d):
    rounds = []
    cur = None
    for e in d.get('events') or []:
        m = ((e.get('details') or {}).get('message') or '')
        if not m:
            continue
        if 'ActionNewRound -> new_round' in m:
            cur = {'hora': None, 'tsumo': False, 'term': None,
                   'votes': Counter(), 'armed': False,
                   'ts': e.get('timestamp') or ''}
            rounds.append(cur)
            continue
        if cur is None:
            continue
        if 'ActionHule -> hule' in m:
            if cur['term'] is None:
                cur['term'] = 'hule'
        elif 'ActionNoTile -> notile' in m:
            if cur['term'] is None:
                cur['term'] = 'notile'
        elif 'ActionLiuJu -> liuju' in m:
            if cur['term'] is None:
                cur['term'] = 'liuju'
        mm = RE_HORA.search(m)
        if mm and cur['hora'] is None:
            cur['hora'] = 'ME' if mm.group(1) == '我' else int(mm.group(2))
            cur['tsumo'] = (mm.group(3) == '自摸')
        md = RE_DISCARD.search(m)
        if md:
            if cur['armed']:
                cur['votes'][int(md.group(1))] += 1
                cur['armed'] = False
        if RE_DRAW_ME.search(m) or RE_HAND14.search(m):
            cur['armed'] = True
    return rounds


def parse_sh(d):
    """按 score_history 条目顺序推出每局 (start, end, end_src, kyoku 信息)。

    ★绝不跨场★：end 只能来自本局自己的终止快照，或本场下一局的起始分。
    遇到「下一局 = 新场起始分（全 25000 且 kyoku/chang/honba 归零）」⇒ 说明本局
    没有终止快照，丢弃这一局。
    """
    sh = d.get('score_history') or []
    items = []          # 原始条目（含 tag/scores/kyoku/chang/honba）
    for x in sh:
        s = x.get('scores')
        if isinstance(s, list) and len(s) == 4:
            items.append(x)
    out = []
    cur = None
    for x in items:
        tag = x.get('tag')
        s = x['scores']
        if tag == 'new_round':
            if cur is not None:
                # 上一局没有终止快照 —— 只有当它不是新场起点时才能当结束分
                is_new_match = (x.get('kyoku') == 0 and x.get('honba') == 0
                                and x.get('chang') == 0 and all(v == START for v in s))
                if not is_new_match:
                    out.append({'start': cur['scores'], 'end': s, 'end_src': 'next_nr',
                                'kyoku': cur['kyoku'], 'honba': cur['honba'],
                                'chang': cur['chang'], 'new_match': cur['new_match']})
                cur = {'scores': s, 'kyoku': x.get('kyoku'), 'honba': x.get('honba'),
                       'chang': x.get('chang'),
                       'new_match': (x.get('kyoku') == 0 and x.get('honba') == 0
                                     and x.get('chang') == 0 and all(v == START for v in s))}
            else:
                cur = {'scores': s, 'kyoku': x.get('kyoku'), 'honba': x.get('honba'),
                       'chang': x.get('chang'),
                       'new_match': (x.get('kyoku') == 0 and x.get('honba') == 0
                                     and x.get('chang') == 0 and all(v == START for v in s))}
        elif tag in ('hule', 'liuju', 'notile'):
            if cur is None:
                continue
            out.append({'start': cur['scores'], 'end': s, 'end_src': tag,
                        'kyoku': cur['kyoku'], 'honba': cur['honba'],
                        'chang': cur['chang'], 'new_match': cur['new_match'],
                        'hules': x.get('hules') or []})
            cur = None
        elif tag == 'game_end':
            if cur is not None:
                out.append({'start': cur['scores'], 'end': s, 'end_src': 'game_end',
                            'kyoku': cur['kyoku'], 'honba': cur['honba'],
                            'chang': cur['chang'], 'new_match': cur['new_match'],
                            'hules': []})
                cur = None
    return out


def anchor_seat(r):
    v = r['votes']
    if not v:
        return None
    seat, n = v.most_common(1)[0]
    tot = sum(v.values())
    return seat if (n >= 3 and n >= 0.6 * tot) else None


def main():
    detail = '--detail' in sys.argv
    files = sorted(glob.glob(os.path.join(LOGS_DIR, 'replay_*_game_end.json')))
    stat = Counter()
    per_day = defaultdict(Counter)
    pts = defaultdict(list)
    match_rows = []
    seat_cmp = Counter()
    seg_rows = []

    for p in files:
        day = day_of(p)
        try:
            d = json.load(open(p, encoding='utf-8'))
        except Exception as ex:                        # noqa: BLE001
            print(f'[skip] {os.path.basename(p)}: {ex}')
            continue
        sh_rounds = parse_sh(d)
        if not sh_rounds:
            stat['no_sh'] += 1
            continue
        stat['files'] += 1
        ev = parse_events(d)
        # ★右对齐★：score_history 可能比事件流晚开始（前面几局没采到），
        # 也可能少一局（末局无终止快照）。左对齐会整体错位一格，右对齐才对。
        if len(ev) != len(sh_rounds):
            stat['round_count_mismatch'] += 1
            k = min(len(ev), len(sh_rounds))
            if k == 0:
                continue
            ev = ev[-k:]
            sh_rounds = sh_rounds[-k:]
            stat['right_aligned'] += 1
        else:
            stat['round_count_ok'] += 1

        # 场片段
        mid = -1
        for i, r in enumerate(sh_rounds):
            if r['new_match']:
                mid += 1
            r['match'] = mid

        # 每场：用「我方和了」的和了者座位反推 my_seat
        votes = defaultdict(list)
        for r, e in zip(sh_rounds, ev):
            if r['end_src'] == 'hule' and e['hora'] == 'ME' and e['tsumo'] is not None:
                h = r.get('hules') or []
                s = h[0].get('seat') if h else None
                if isinstance(s, int):
                    votes[r['match']].append(s)

        for r, e in zip(sh_rounds, ev):
            mi = r['match']
            if mi not in votes:
                votes[mi] = votes.get(mi, [])

        # 计算
        my_of = {}
        for mi in sorted(set(x['match'] for x in sh_rounds)):
            v = votes.get(mi) or []
            if v:
                my = Counter(v).most_common(1)[0][0]
                my_of[mi] = my
                seat_cmp['from_text'] += 1
                if len(set(v)) > 1:
                    seat_cmp['from_text_conflict'] += 1
            else:
                # ★无我方和了的场：用「不可能值最少」反推座位★
                # 约束（只看账本形状，不看任何座位字段）：
                #   · 他家荣和且付款者不是我 ⇒ 我的 delta 只能是 0 或 −1000(我的立直棒)
                #   · 他家自摸 ⇒ 我的 delta 必须 <= 0
                #   · 荒牌 ⇒ 我的 delta 不应 > +3000
                def viol(seat):
                    v = 0
                    for x, e in zip(sh_rounds, ev):
                        if x['match'] != mi:
                            continue
                        s, en = x['start'], x['end']
                        d = en[seat] - s[seat]
                        if e['hora'] == 'ME':
                            if d <= 0:
                                v += 1
                        elif e['term'] in ('notile', 'liuju'):
                            if d > 3000:
                                v += 1
                        elif isinstance(e['hora'], int) and e['tsumo']:
                            if d > 0 or d < -20000:
                                v += 1
                        elif isinstance(e['hora'], int):
                            cand = [i for i in range(4) if i != e['hora']]
                            payer = min(cand, key=lambda i: en[i] - s[i])
                            if payer == seat:
                                if d >= 0:
                                    v += 1
                            else:
                                if d < -1000 or d > 0:
                                    v += 1
                    return v
                sc = {s: viol(s) for s in range(4)}
                best = min(sc.values())
                win = [s for s in range(4) if sc[s] == best]
                anc = [anchor_seat(e) for x, e in zip(sh_rounds, ev) if x['match'] == mi]
                anc = [a for a in anc if a is not None]
                a = Counter(anc).most_common(1)[0][0] if anc else None
                if a in win:
                    my = a
                    seat_cmp['from_shape+anchor'] += 1
                else:
                    my = win[0]
                    seat_cmp['from_shape'] += 1
                my_of[mi] = my
                seat_cmp['shape_best_viol_%d' % best] += 1

        # 锚点 vs 文本 交叉验证（在有文本的场里也看锚点说了什么）
        for mi in sorted(set(x['match'] for x in sh_rounds)):
            if (votes.get(mi)):
                anc = [anchor_seat(e) for x, e in zip(sh_rounds, ev) if x['match'] == mi]
                anc = [a for a in anc if a is not None]
                if anc:
                    a = Counter(anc).most_common(1)[0][0]
                    if a == my_of[mi]:
                        seat_cmp['anchor_agrees'] += 1
                    else:
                        seat_cmp['anchor_disagrees'] += 1

        msum = defaultdict(int)
        mcnt = defaultdict(int)
        mlast = {}
        for r, e in zip(sh_rounds, ev):
            mi = r['match']
            my = my_of.get(mi)
            if my is None:
                stat['seat_unknown_round'] += 1
                continue
            s, en = r['start'], r['end']
            delta = en[my] - s[my]
            msum[mi] += delta
            mcnt[mi] += 1
            mlast[mi] = en
            c = per_day[day]
            c['n'] += 1
            c['net'] += delta
            kind = 'other'
            if e['hora'] == 'ME':
                kind = 'me_tsumo' if e['tsumo'] else 'me_ron'
                pts[('me', 'tsumo' if e['tsumo'] else 'ron')].append(delta)
                c['me_win'] += 1
                c['me_win_pts'] += delta
                if e['tsumo']:
                    c['me_tsumo'] += 1
            elif e['term'] in ('notile', 'liuju'):
                kind = 'ryukyoku'
                pts[('ryukyoku', 'any')].append(delta)
                c['ryukyoku'] += 1
                c['ryukyoku_pts'] += delta
            elif e['term'] == 'hule' and isinstance(e['hora'], int):
                # ★荣和的付款者 = 除和了者外亏得最多的那一家★
                # 不能写成「所有 delta<0 的座位」：我自己押了立直也会是负的，
                # 那会把我误判成付款者（第一版就栽在这，他家互和桶被塞进 −198,400 点）。
                cand = [i for i in range(4) if i != e['hora']]
                payer = min(cand, key=lambda i: en[i] - s[i])
                if e['tsumo']:
                    kind = 'other_tsumo'
                    pts[('other_tsumo', 'pay')].append(delta)
                    c['other_tsumo'] += 1
                    c['pay_other_tsumo'] += delta
                elif payer == my:
                    kind = 'me_dealin'
                    pts[('deal_in', 'ron')].append(delta)
                    c['me_dealin'] += 1
                    c['me_dealin_pts'] += delta
                else:
                    kind = 'other_ron'
                    c['other_ron'] += 1
                    c['other_ron_pts'] += delta
                    pts[('other_ron', 'idle')].append(delta)
            else:
                kind = 'other'
                c['other'] += 1

        for mi in sorted(msum):
            fin = mlast.get(mi)
            rank = None
            if fin is not None and mi in my_of:
                rank = 1 + sum(1 for i in range(4)
                               if i != my_of[mi] and fin[i] > fin[my_of[mi]])
            first_ts = next((e['ts'] for x, e in zip(sh_rounds, ev)
                             if x['match'] == mi and e.get('ts')), '')
            match_rows.append({'day': day, 'file': os.path.basename(p), 'match': mi,
                               'n': mcnt[mi], 'net': msum[mi], 'my': my_of.get(mi),
                               'rank': rank, 'fin': fin, 'ts': first_ts})
            seg_rows.append({'seg': ('前' if first_ts < CUT else '后'),
                             'net': msum[mi], 'n': mcnt[mi]})

    print('=' * 100)
    print('A. 数据源与对齐')
    print('=' * 100)
    print(f'  有 score_history 的文件            : {stat["files"]}')
    print(f'  事件局数 == score_history 局数      : 一致 {stat["round_count_ok"]} 文件 / 不一致 {stat["round_count_mismatch"]}')
    print(f'  我方座位来源                       : {dict(seat_cmp)}')
    print(f'  座位未知被丢弃的局                  : {stat["seat_unknown_round"]}')

    tot = Counter()
    for c in per_day.values():
        tot.update(c)
    n = tot['n']
    if n == 0:
        print('无数据'); return

    def pc(x):
        return f'{100.0*x/n:6.2f}%'
    print()
    print('=' * 100)
    print('B. ★零假设结果级指标（相邻快照差，全部同场内，不含任何文本猜测）★')
    print('=' * 100)
    print(f'  局数              {n}')
    print(f'  我方和了          {tot["me_win"]:>5d}  {pc(tot["me_win"])}  （自摸 {tot["me_tsumo"]} / 荣和 {tot["me_win"]-tot["me_tsumo"]}）')
    print(f'  我方放铳          {tot["me_dealin"]:>5d}  {pc(tot["me_dealin"])}')
    print(f'  他家自摸（我付）  {tot["other_tsumo"]:>5d}  {pc(tot["other_tsumo"])}')
    print(f'  他家互和（不付）  {tot["other_ron"]:>5d}  {pc(tot["other_ron"])}')
    print(f'  荒牌/流局         {tot["ryukyoku"]:>5d}  {pc(tot["ryukyoku"])}')
    print(f'  未分类            {tot["other"]:>5d}  {pc(tot["other"])}')
    print(f'  净点合计          {tot["net"]:+d}  = {tot["net"]/n:+.1f} 点/局')
    print(f'    和了收          {tot["me_win_pts"]:+d}  ({tot["me_win_pts"]/max(1,tot["me_win"]):+.0f}/次)')
    print(f'    放铳付          {tot["me_dealin_pts"]:+d}  ({tot["me_dealin_pts"]/max(1,tot["me_dealin"]):+.0f}/次)')
    print(f'    他家自摸付      {tot["pay_other_tsumo"]:+d}  ({tot["pay_other_tsumo"]/max(1,tot["other_tsumo"]):+.0f}/次)')
    print(f'    荒牌净点        {tot["ryukyoku_pts"]:+d}  ({tot["ryukyoku_pts"]/max(1,tot["ryukyoku"]):+.0f}/次)')

    print()
    print('=' * 100)
    print('C. ★点数分布：小和大铳验证★')
    print('=' * 100)
    for k in sorted(pts, key=lambda x: (x[0], x[1])):
        v = sorted(pts[k])
        if not v:
            continue
        print(f'  {k[0]:>12s}/{k[1]:<8s} n={len(v):>4d}  均 {sum(v)/len(v):>+8.0f}  '
              f'中位 {v[len(v)//2]:>+7.0f}  区间 [{v[0]:+d}, {v[-1]:+d}]')
    a = pts.get(('me', 'ron'), [])
    b = pts.get(('deal_in', 'ron'), [])
    if a and b:
        ma = sum(a) / len(a)
        mb = -sum(b) / len(b)
        print(f'  ⇒ 我荣和均 {ma:+.0f} / 我放铳均 {mb:.0f} ⇒ 放铳/和了 = {mb/ma:.2f}'
              f'   （>1.2 即「小和大铳」成立）')

    print()
    print('=' * 100)
    print('D. ★真实每场收支分布★')
    print('=' * 100)
    mn = [m['net'] for m in match_rows]
    if mn:
        mu = sum(mn) / len(mn)
        var = sum((x - mu) ** 2 for x in mn) / max(1, len(mn) - 1)
        se = (var / len(mn)) ** 0.5
        print(f'  场数 {len(mn)}   总净点 {sum(mn):+d}   均值 {mu:+.1f} 点/场   SD {var**0.5:.0f}   SE {se:.0f}')
        print(f'  95%CI [{mu-1.96*se:+.0f}, {mu+1.96*se:+.0f}]   t={mu/se if se else 0:+.2f}')
        pos = sum(1 for x in mn if x > 0)
        neg = sum(1 for x in mn if x < 0)
        print(f'  赢 {pos} 场 / 平 {len(mn)-pos-neg} / 输 {neg} 场   胜率 {100.0*pos/len(mn):.1f}%')
        ks = sorted(mn)
        print(f'  分位 p10 {ks[len(ks)//10]:+d} / p25 {ks[len(ks)//4]:+d} / '
              f'p50 {ks[len(ks)//2]:+d} / p75 {ks[3*len(ks)//4]:+d} / p90 {ks[9*len(ks)//10]:+d}')

    # ★真实平均顺位（用每场末局结束分为最终分，无需 final_rank）★
    rk = [m['rank'] for m in match_rows if m['rank']]
    if rk:
        mu = sum(rk) / len(rk)
        var = sum((x - mu) ** 2 for x in rk) / max(1, len(rk) - 1)
        se = (var / len(rk)) ** 0.5
        print(f'  真实平均顺位 {mu:.3f}   SE {se:.3f}   t(vs 2.5)={abs(mu-2.5)/se if se else 0:.2f}'
              f'   （n={len(rk)} 场；1=最好）')
        cnt = Counter(rk)
        print(f'  顺位分布 ' + '  '.join(f'{k}位 {cnt[k]}({100.0*cnt[k]/len(rk):.0f}%)' for k in sorted(cnt)))

    print()
    print('=' * 100)
    print('D2. ★同局对照：他家平均（真实账本口径）★')
    print('=' * 100)
    me_ron_cnt = tot['me_win'] - tot['me_tsumo']
    other_hora = tot['other_tsumo'] + tot['other_ron']
    # 荣和总计 = 我荣和 + 他家荣和；付款方 = 我(my_dealin 次) + 他家(其余)
    other_deal_cnt = (tot['other_ron'] - tot['me_dealin']) + me_ron_cnt
    print(f'  我方和了率 {100.0*tot["me_win"]/n:6.2f}%   | 他家均值 '
          f'{100.0*other_hora/3.0/n:6.2f}%   差值 '
          f'{100.0*(tot["me_win"]/n - other_hora/3.0/n):+6.2f}pp')
    print(f'  我方放铳率 {100.0*tot["me_dealin"]/n:6.2f}%   | 他家均值 '
          f'{100.0*other_deal_cnt/3.0/n:6.2f}%   差值 '
          f'{100.0*(tot["me_dealin"]/n - other_deal_cnt/3.0/n):+6.2f}pp')
    print(f'  计数核对：我和了 {tot["me_win"]}（自摸 {tot["me_tsumo"]}/荣和 {me_ron_cnt}），'
          f'他家自摸 {tot["other_tsumo"]}，他家荣和 {tot["other_ron"]}')
    print(f'             我放铳 {tot["me_dealin"]}，他家放铳 {other_deal_cnt}'
          f'（含我荣和时付款的 {me_ron_cnt}）')
    print(f'  点数对比：我荣和均 {pts.get(("me","ron"),[0]) and sum(pts[("me","ron")])/len(pts[("me","ron")]):+.0f}'
          f' / 我放铳均 {pts.get(("deal_in","ron"),[0]) and sum(pts[("deal_in","ron")])/len(pts[("deal_in","ron")]):+.0f}')

    print()
    print('=' * 100)
    print('E. 逐日')
    print('=' * 100)
    print(f'{"日期":>10s} {"局":>5s} {"和":>4s} {"铳":>4s} {"他家摸":>6s} {"荒":>4s} '
          f'{"和了率":>7s} {"放铳率":>7s} {"净点":>10s} {"点/局":>8s}')
    for day in sorted(per_day):
        c = per_day[day]
        m = c['n']
        print(f'{day:>10s} {m:>5d} {c["me_win"]:>4d} {c["me_dealin"]:>4d} {c["other_tsumo"]:>6d} '
              f'{c["ryukyoku"]:>4d} {100.0*c["me_win"]/m:>6.2f}% {100.0*c["me_dealin"]/m:>6.2f}% '
              f'{c["net"]:>+10d} {c["net"]/m:>+8.1f}')

    if detail:
        print()
        print('=' * 100)
        print('F. 逐场')
        print('=' * 100)
        print(f'{"file":>42s} {"场":>3s} {"局":>3s} {"座":>2s} {"净点":>9s}')
        for m in match_rows:
            print(f'{m["file"]:>42s} {m["match"]:>3d} {m["n"]:>3d} {str(m["my"]):>2s} {m["net"]:>+9d}')

    print()
    print('=' * 100)
    print(f'G. ★按版本边界 {CUT} 切两段（账本口径）★')
    print('=' * 100)
    for s in ('前', '后'):
        g = [x for x in seg_rows if x['seg'] == s]
        if not g:
            continue
        nn = sum(x['n'] for x in g)
        tot_net = sum(x['net'] for x in g)
        mu = tot_net / len(g)
        var = sum((x['net'] - mu) ** 2 for x in g) / max(1, len(g) - 1)
        se = (var / len(g)) ** 0.5
        print(f'  {s}（{CUT}）: {len(g):>3d} 场 / {nn:>4d} 局   '
              f'净点 {tot_net:>+8d}   {mu:>+8.1f} 点/场   {tot_net/max(1,nn):>+7.1f} 点/局   '
              f'SE {se:>6.0f}   t={mu/se if se else 0:+.2f}')


if __name__ == '__main__':
    main()

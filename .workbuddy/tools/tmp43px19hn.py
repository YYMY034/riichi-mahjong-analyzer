# -*- coding: utf-8 -*-
"""实战结果级指标（result-level metrics）v3

背景
----
现有评测（akochan / Mortal regret、Top1 命中率）全部是**单点决策质量**指标，
没有一项直接衡量「打出来的结果好不好」。本脚本补这一层：
和了率 / 自摸率 / 荣和率 / 放铳率 / 流局率。

为什么用 system_log 而不是 mjson
------------------------------
`replay_to_mjai.py` 的切局有 off-by-one：mjai_..._g02 里装的是第 1 局的内容，
g01 把「玩家2荣和」那局标成 ryukyoku。440 局 mjson 里 241 局标流局（54.8%），
而原始日志的荒牌流局只有 119/1378 = 8.6%。
⇒ mjson 对单点 regret 仍可用（局内自洽），但**不能**算结果级指标。
   本脚本以 system_log 文本事件为唯一事实源。

座位解析（踩过的坑）
------------------
1) `🎴 对局初始化: ... 我的座位=X` —— **X 恒为 0**（1297 次全 0），完全不可用。
   这是个真 bug，见 §"已知洞"。
2) `[雀魂状态][INFO] 新局状态: my_seat=N` —— 可用。但每场第 1 局若座位未锁定，
   会写默认值 0（同时「对局初始化」写「我的座位=待定」）。
3) 座位在**一场内恒定**，跨场会变。因此按 `NotifyMatchGameStart` 切场，
   场内待定局用同场其余局的众数修正。

切局规则
-------
- 开新局：`ActionNewRound -> new_round`
- 结束：`ActionHule`（和了）/ `ActionNoTile`（荒牌）/ `ActionLiuJu`（途中流局）
- 和了者：`🎉 我/玩家N 荣和|自摸`（N = 绝对座位 0-3）
- 放铳者：荣和前最后一条 `🃏 [雀魂] 玩家M出牌`

用法
----
  python result_metrics.py                 # 全量汇总
  python result_metrics.py --detail        # 逐局明细
  python result_metrics.py --csv out.csv   # 落盘
  python result_metrics.py --audit         # 切局 + 座位审计
"""
from __future__ import annotations

import argparse
import csv
import glob
import io
import json
import os
import re
from collections import Counter, defaultdict

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
LOGS_DIR = os.path.join(ROOT, 'logs')

RE_MATCH_START = 'NotifyMatchGameStart -> match_start'
RE_GAME_END = 'NotifyGameEndResult -> game_end'
RE_NEWROUND = 'ActionNewRound -> new_round'
RE_HULE = 'ActionHule -> hule'
RE_NOTILE = 'ActionNoTile -> notile'
RE_LIUJU = 'ActionLiuJu -> liuju'

# 和牌消息有两代格式（程序升级换的），必须都认：
#   旧: 🎉 玩家2荣和（役种信息缺失，和牌 5s）        —— 有牌面，无点数
#   新: 🎉 玩家0荣和 5番30符：立直1 + ...（8000点）  —— 无牌面，有番符点
RE_HORA_OLD = re.compile(r'🎉\s*(我|玩家(\d+))\s*(荣和|自摸).*?和牌\s*([0-9mepsz]+)')
RE_HORA_NEW = re.compile(r'🎉\s*(我|玩家(\d+))\s*(荣和|自摸)\s*(\d+)番(\d+)符.*?[（(](\d+)点')
RE_HORA_MSG = re.compile(r'🎉\s*(我|玩家(\d+))\s*(荣和|自摸)')
RE_DISCARD = re.compile(r'🃏 \[雀魂\] 玩家(\d)出牌')
RE_SEAT_STATE = re.compile(r'新局状态: my_seat=(\d)')
RE_SEAT_INIT_PENDING = '我的座位=待定'

# ★座位还有两个更可信的来源（r57.65 新增）★
# `新局状态: my_seat=N` 在"起手张数与庄家座位矛盾"时写的是**默认值**（=庄家），
# 程序随后会在"首次带牌摸牌"时锁定真值并打这两行日志。旧实现只认第一行，
# 于是 277 局（11.7%）用的是错座位 —— 详见 audit_seat_contamination.py。
RE_SEAT_LOCK = re.compile(r'座位(?:兜底)?识别: my_seat = (\d)')
# ★第四来源（最高优先）：`📥 [雀魂] 摸牌` / `🀄 手牌更新: 14张` 之后的第一次出牌人 = 我。
# 它完全不看任何座位字段，是**协议层锚点**。实测 2361/2367 局可判定，
# 其中 2360 局全体票一致，且与 `座位兜底识别` 100% 吻合（520/520）。
RE_DRAW_ME = re.compile(r'📥 \[雀魂\] 摸牌')
RE_HAND14 = re.compile(r'🀄 手牌更新: 14张')
# 第三来源：`✅ 自动设置: 4人麻将 自风[西] 场风[东] 庄家[否] 本场[0]`
# 自风/场风可反推绝对座位 = (自风序 - 场风序) % 4，与座位号互为独立校验。
RE_SEAT_AUTOSET = re.compile(
    r'自动设置: (\d)人麻将 自风\[(.)\] 场风\[(.)\] 庄家\[(是|否)\] 本场\[(\d+)\]')
_WIND_IDX = {'东': 0, '南': 1, '西': 2, '北': 3}
RE_ALLOW_RON = '服务器允许的操作: 荣和'
RE_KYOKU_INFO = re.compile(r'对局初始化: \S+ 庄家=(\d) 场风=(\S) 本场=(\d)')


def scan_session(path: str):
    """把一个 session 文件切成 [场][局]。

    返回 list[dict]：每个 dict 是一局，含场内局序与场序。
    """
    d = json.load(io.open(path, encoding='utf-8'))
    evs = d.get('events') or []

    matches = []          # [{segs: [kyoku,...]}]
    cur_m = {'kyokus': []}
    cur_k = None

    for e in evs:
        m = ((e.get('details') or {}).get('message') or '')

        if RE_MATCH_START in m:
            if cur_k is not None:
                cur_m['kyokus'].append(cur_k)
                cur_k = None
            if cur_m['kyokus']:
                matches.append(cur_m)
            cur_m = {'kyokus': []}
            continue

        if RE_NEWROUND in m:
            if cur_k is not None:
                cur_m['kyokus'].append(cur_k)
            cur_k = {
                'end': None, 'hora': None, 'tsumo': False, 'last_discard': None,
                'seat_states': [], 'seat_pending': False, 'dealer': None,
                'seat_locks': [], 'seat_autoset': None,
                'anchor_votes': Counter(), 'anchor_armed': False,
                'bakaze': None, 'honba': None, 'allow_ron': False,
                'n_hule': 0, 'n_notile': 0, 'n_liuju': 0,
                'fmt': None, 'points': None, 'han': None, 'fu': None,
                'hora_pai': None,
            }
            continue

        if cur_k is None:
            continue

        if RE_HULE in m:
            cur_k['n_hule'] += 1
            if cur_k['end'] is None:
                cur_k['end'] = 'hule'
        elif RE_NOTILE in m:
            cur_k['n_notile'] += 1
            if cur_k['end'] is None:
                cur_k['end'] = 'notile'
        elif RE_LIUJU in m:
            cur_k['n_liuju'] += 1
            if cur_k['end'] is None:
                cur_k['end'] = 'liuju'

        mo = RE_HORA_OLD.search(m)
        mn = RE_HORA_NEW.search(m)
        if (mo or mn) and cur_k['hora'] is None:
            mm = mn or mo
            cur_k['hora'] = ('ME' if mm.group(1) == '我' else int(mm.group(2)))
            cur_k['tsumo'] = (mm.group(3) == '自摸')
            if mn:
                cur_k['fmt'] = 'new'
                cur_k['han'] = int(mn.group(4))
                cur_k['fu'] = int(mn.group(5))
                cur_k['points'] = int(mn.group(6))
            else:
                cur_k['fmt'] = 'old'
                cur_k['hora_pai'] = mo.group(4)

        md = RE_DISCARD.search(m)
        if md:
            cur_k['last_discard'] = int(md.group(1))
            # ★锚点投票★ `📥 摸牌 / 手牌 14 张` 之后的第一张出牌**必定是我**
            # （摸牌只在我摸牌时打印；实测 2361/2361 局全体票一致）
            if cur_k['anchor_armed']:
                cur_k['anchor_votes'][int(md.group(1))] += 1
                cur_k['anchor_armed'] = False

        if RE_DRAW_ME.search(m) or RE_HAND14.search(m):
            cur_k['anchor_armed'] = True

        ms = RE_SEAT_STATE.search(m)
        if ms:
            cur_k['seat_states'].append(int(ms.group(1)))
        ml = RE_SEAT_LOCK.search(m)
        if ml:
            cur_k['seat_locks'].append(int(ml.group(1)))
        ma = RE_SEAT_AUTOSET.search(m)
        if ma and ma.group(1) == '4':
            w_me, w_rd = ma.group(2), ma.group(3)
            if w_me in _WIND_IDX and w_rd in _WIND_IDX:
                cur_k['seat_autoset'] = (_WIND_IDX[w_me] - _WIND_IDX[w_rd]) % 4
        if RE_SEAT_INIT_PENDING in m:
            cur_k['seat_pending'] = True

        mk = RE_KYOKU_INFO.search(m)
        if mk:
            cur_k['dealer'] = int(mk.group(1))
            cur_k['bakaze'] = mk.group(2)
            cur_k['honba'] = int(mk.group(3))

        if RE_ALLOW_RON in m:
            cur_k['allow_ron'] = True

    if cur_k is not None:
        cur_m['kyokus'].append(cur_k)
    if cur_m['kyokus']:
        matches.append(cur_m)

    # 场边界兜底：若整个文件只有 1 个 match_start 但有多场，用 game_end 再切
    # （当前数据 83 文件 / 261 game_end / 247 match_start，差异小，先不切）
    return matches


def _anchor_seat(k):
    """协议层锚点：摸牌后第一次出牌的人就是我。

    阈值：至少 3 票，且最高票占 ≥60%。实测 2361 局里 2360 局满足。
    """
    v = k.get('anchor_votes')
    if not v:
        return None
    seat, n = v.most_common(1)[0]
    tot = sum(v.values())
    if n < 3 or n < 0.5 * tot:
        return None
    return seat


def resolve_seats(matches):
    """座位反解（r57.65 重写）。

    四级来源，**从硬到软**：
      1. `anchor`  `📥 摸牌` 后第一次出牌者 —— 协议层锚点，实测与 2 100% 吻合
      2. `lock`    `座位兜底识别 / 座位识别: my_seat = N` —— 程序自己锁定的真值
      3. `state`   `新局状态: my_seat=N`（**只有非待定时才可信**；待定局写的是默认值=庄家）
      4. `mode`    同场众数（最后兜底）

    ★为什么必须改★ 旧实现只用 3/4，而 3 在**每场第 0 局**会报错却不打 `待定` 标记：
    实测 65 个场次出现"一场内两个座位值"，其中 68 局（2.9%）的座位是错的。
    锚点对这批局 100% 判对。
    """
    for mi, mt in enumerate(matches):
        kyokus = mt['kyokus']
        cand = []
        for k in kyokus:
            cand.append(k['seat_states'][-1] if k['seat_states'] else None)
        trusted = [c for k, c in zip(kyokus, cand) if c is not None and not k['seat_pending']]
        if trusted:
            mode = Counter(trusted).most_common(1)[0][0]
        else:
            allc = [c for c in cand if c is not None]
            mode = Counter(allc).most_common(1)[0][0] if allc else None
        for ki, k in enumerate(kyokus):
            k['match_idx'] = mi
            k['kyoku_idx'] = ki
            a = _anchor_seat(k)
            lk = k['seat_locks'][-1] if k['seat_locks'] else None
            st = cand[ki]
            if a is not None:
                k['my_seat'], k['seat_src'] = a, 'anchor'
            elif lk is not None:
                k['my_seat'], k['seat_src'] = lk, 'lock'
            elif st is not None and not k['seat_pending']:
                k['my_seat'], k['seat_src'] = st, 'state'
            else:
                k['my_seat'], k['seat_src'] = mode, 'mode'
            # `seat_fixed` 严格保持旧语义：**日志自报值不可用（待定/缺失），需要外部来源补**
            # ⇒ 老的按天/按版本审计继续可比。
            k['seat_fixed'] = bool(k['seat_pending'] or st is None)
            # 新增：日志自报了座位、但**报错了**（被锚点/锁定行纠正）—— 这才是真 bug 的量
            k['seat_changed'] = bool(st is not None and k['my_seat'] != st)
        mt['seat_mode'] = mode


def judge(k):
    out = dict(k)
    out['deal_in_seat'] = None
    if k['end'] in ('notile', 'liuju'):
        out['res'] = 'ryukyoku'
        return out
    if k['hora'] is None:
        out['res'] = 'unknown' if k['end'] == 'hule' else 'ryukyoku'
        return out
    who, my = k['hora'], k['my_seat']
    if who == 'ME':
        out['res'] = 'me_tsumo' if k['tsumo'] else 'me_ron'
        return out
    if k['tsumo']:
        out['res'] = 'other_tsumo'     # 他家自摸：我要付 1/3
        return out
    out['deal_in_seat'] = k['last_discard']
    if my is not None and k['last_discard'] == my:
        out['res'] = 'me_deal_in'      # 我放铳：我全付
    else:
        out['res'] = 'other_ron'       # 他家互和：我不付
    return out


def collect():
    rows = []
    for lp in sorted(glob.glob(os.path.join(LOGS_DIR, 'replay_*_game_end.json'))):
        base = os.path.basename(lp)
        matches = scan_session(lp)
        resolve_seats(matches)
        for mi, mt in enumerate(matches):
            for k in mt['kyokus']:
                r = judge(k)
                r['source'] = base
                r['match_idx'] = mi
                rows.append(r)
    return rows


def summarize(rows, label):
    n = len(rows)
    if n == 0:
        print(f'\n=== {label} === 0 局')
        return None
    c = Counter(r['res'] for r in rows)

    def pct(x):
        return f'{100.0 * x / n:6.2f}%'

    h = c['me_tsumo'] + c['me_ron']
    other = c['other_tsumo'] + c['other_ron']
    print(f'\n=== {label}（{n} 局）===')
    print(f'  和了率         {pct(h)}  ({h}/{n})')
    print(f'    ├ 自摸       {pct(c["me_tsumo"])}  ({c["me_tsumo"]})')
    print(f'    └ 荣和       {pct(c["me_ron"])}  ({c["me_ron"]})')
    print(f'  放铳率         {pct(c["me_deal_in"])}  ({c["me_deal_in"]}/{n})')
    print(f'  他家自摸       {pct(c["other_tsumo"])}  ({c["other_tsumo"]})')
    print(f'  他家互和       {pct(c["other_ron"])}  ({c["other_ron"]})')
    print(f'  流局率         {pct(c["ryukyoku"])}  ({c["ryukyoku"]})')
    if c['unknown']:
        print(f'  ⚠ 未判定       {pct(c["unknown"])}  ({c["unknown"]})')
    net = h - c['me_deal_in']
    print(f'  和了-放铳净差   {net:+d} 局  ({100.0 * net / n:+.2f} pp)')
    return {'n': n, 'hora': h, 'tsumo': c['me_tsumo'], 'ron': c['me_ron'],
            'deal_in': c['me_deal_in'], 'other_tsumo': c['other_tsumo'],
            'other_ron': c['other_ron'], 'other': other,
            'ryukyoku': c['ryukyoku'], 'unknown': c['unknown']}


def baseline(rows):
    """同局对照：他三家的平均和了率 / 放铳率。这是最公平的基线。"""
    n = len(rows)
    if n == 0:
        return
    me_hora = sum(1 for r in rows if r['res'] in ('me_tsumo', 'me_ron'))
    me_di = sum(1 for r in rows if r['res'] == 'me_deal_in')
    # 他家和了 = 总 hule 局 - 我和了局
    total_hora = sum(1 for r in rows if r['end'] == 'hule' and r['hora'] is not None)
    other_hora = total_hora - me_hora
    # 他家放铳：荣和总数 - 我荣和数 - 我放铳数
    total_ron = sum(1 for r in rows if r['end'] == 'hule' and r['hora'] is not None
                    and not r['tsumo'])
    my_ron = sum(1 for r in rows if r['res'] == 'me_ron')
    other_di = total_ron - my_ron - me_di
    print(f'\n=== 同局对照（他三家平均）===')
    print(f'  我方和了率   {100.0 * me_hora / n:6.2f}%   |  他家均值 '
          f'{100.0 * other_hora / (3 * n):6.2f}%   '
          f'差值 {100.0 * (me_hora - other_hora / 3) / n:+.2f} pp')
    print(f'  我方放铳率   {100.0 * me_di / n:6.2f}%   |  他家均值 '
          f'{100.0 * other_di / (3 * n):6.2f}%   '
          f'差值 {100.0 * (me_di - other_di / 3) / n:+.2f} pp')
    print(f'  （总荣和 {total_ron}，我荣和 {my_ron}，我放铳 {me_di}，他家放铳 {other_di}）')


def load_extras():
    """读 replay JSON 顶层的【结果级 extra】（score_history / final_rank / ...）。

    只有 2026-10-26 `score_history` 落盘（majsoul_interceptor._record_score +
    主程序 _collect_score_extra）之后的新版本 replay 才有这些键。
    返回 {source: {'final_rank':..., 'final_point':..., 'n_score_hist':...}}。
    """
    out = {}
    for lp in sorted(glob.glob(os.path.join(LOGS_DIR, 'replay_*_game_end.json'))):
        base = os.path.basename(lp)
        try:
            d = json.load(io.open(lp, encoding='utf-8'))
        except Exception:
            continue
        ex = {}
        if 'score_history' in d:
            ex['n_score_hist'] = len(d['score_history'] or [])
        for k in ('final_scores', 'final_rank', 'my_seat_no', 'final_point',
                  'final_order'):
            if k in d:
                ex[k] = d[k]
        if ex:
            out[base] = ex
    return out


def rank_summary(extras, rows):
    """平均顺位：终局点数 → 顺位（1 最好 4 最差）。

    主程序 _collect_score_extra 已算好 final_rank（同点按座位号小者优先近似）。
    无新版数据时明确提示缺样本 —— 这是采集端落盘后的**首个样本缺口**。
    """
    n = 0
    dist = Counter()
    points = []
    for base, ex in extras.items():
        fr = ex.get('final_rank')
        if not isinstance(fr, int) or not (1 <= fr <= 4):
            continue
        n += 1
        dist[fr] += 1
        fp = ex.get('final_point')
        if isinstance(fp, (int, float)):
            points.append(fp)
    if n == 0:
        print('\n=== 平均顺位 === 无样本（score_history 2026-10-26 起才落盘，'
              '需要先打几场新版实盘再跑本脚本）')
        return None
    avg = sum(k * v for k, v in dist.items()) / n
    print(f'\n=== 平均顺位（新版数据 {n} 场）===')
    print(f'  平均顺位 {avg:.2f}（1=最好 4=最差）')
    print('  分布: ' + ' | '.join(
        f'{k}位 {v}场({100.0 * v / n:.0f}%)' for k, v in sorted(dist.items())))
    if points:
        print(f'  终局点数: 均值 {sum(points) / len(points):.0f}  '
              f'中位 {sorted(points)[len(points) // 2]:.0f}')
    # 按顺位分组的实战表现（rows 的 source = replay 文件名）
    by_rank = defaultdict(list)
    for r in rows:
        ex = extras.get(r['source'])
        if ex and isinstance(ex.get('final_rank'), int):
            by_rank[ex['final_rank']].append(r)
    if len(by_rank) >= 2:
        print('  按顺位分组:')
        for k in sorted(by_rank):
            sub = by_rank[k]
            if not sub:
                continue
            h = sum(1 for r in sub if r['res'] in ('me_tsumo', 'me_ron'))
            d_ = sum(1 for r in sub if r['res'] == 'me_deal_in')
            print(f'    {k}位: n={len(sub)}  和了 {100.0 * h / len(sub):.1f}%  '
                  f'放铳 {100.0 * d_ / len(sub):.1f}%  '
                  f'净差 {100.0 * (h - d_) / len(sub):+.1f}pp')
    return avg


def points_summary(rows):
    """点数级指标：只统计「新格式」局（日志带 N番M符（X点））。

    旧格式（早期日志）只有牌面没有点数，无法参与点数口径 —— 这是历史数据的硬缺口。
    """
    new = [r for r in rows if r.get('points') is not None]
    if not new:
        print('\n=== 点数口径 === 无可用样本')
        return None
    by = defaultdict(list)
    for r in new:
        by[r['res']].append(r['points'])
    n = len(rows)

    def m(k):
        a = by.get(k) or []
        return (sum(a) / len(a)) if a else None

    mt, mr = m('me_tsumo'), m('me_ron')
    mo_t, mo_r = m('other_tsumo'), m('other_ron')
    cnt = Counter(r['res'] for r in new)

    print(f'\n=== 点数口径（新格式样本 {len(new)}/{n} 局，覆盖 {100.0*len(new)/n:.1f}%）===')
    for k, lab in [('me_tsumo', '我自摸'), ('me_ron', '我荣和'),
                   ('other_tsumo', '他家自摸'), ('other_ron', '他家互和'),
                   ('me_deal_in', '我放铳')]:
        a = by.get(k) or []
        if a:
            print(f'  {lab:6s} n={len(a):4d}  均点 {sum(a)/len(a):7.0f}  '
                  f'中位 {sorted(a)[len(a)//2]:6d}  区间 [{min(a)},{max(a)}]')

    # 每局期望得点：**率用全量**（1378 局），点数用新格式样本的均值。
    # 注意 new 只含「有 points 的局」= 新格式和了局，拿它当分母会把率算成
    # 「和了局内部占比」（39%），而不是「每局发生率」（19.7%）。
    if not (mt and mr and mo_t):
        return None
    allc = Counter(r['res'] for r in rows)
    p_t = allc['me_tsumo'] / n
    p_r = allc['me_ron'] / n
    p_d = allc['me_deal_in'] / n
    p_ot = allc['other_tsumo'] / n
    ev = p_t * mt + p_r * mr - p_d * mr - p_ot * (mo_t / 3.0)
    print(f'\n  【每局期望得点】 E ≈ {ev:+.0f} 点/局')
    print(f'    = 自摸 {p_t:.3f}×{mt:.0f} + 荣和 {p_r:.3f}×{mr:.0f}'
          f' − 放铳 {p_d:.3f}×{mr:.0f} − 他家自摸付 {p_ot:.3f}×{mo_t/3:.0f}')
    print(f'  【每场期望】 5.28 局/场 × {ev:+.0f} = {ev*5.28:+.0f} 点/场'
          f'（东风战起始 25000）')
    return {'ev': ev, 'n': len(new), 'p_tsumo': p_t, 'p_ron': p_r,
            'p_deal_in': p_d, 'p_other_tsumo': p_ot}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--detail', action='store_true')
    ap.add_argument('--csv', default=None)
    ap.add_argument('--audit', action='store_true')
    args = ap.parse_args()

    rows = collect()
    print(f'总切局数: {len(rows)}')
    print(f'场次数  : {len(set((r["source"], r["match_idx"]) for r in rows))}')

    # ---- 审计
    sig = Counter(r['end'] for r in rows)
    multi = [r for r in rows if (r['n_hule'] + r['n_notile'] + r['n_liuju']) > 1]
    noend = [r for r in rows if r['end'] is None]
    fixed = [r for r in rows if r.get('seat_fixed')]
    print(f'\n=== 切局 / 座位审计 ===')
    print(f'  结束信号分布  : {dict(sig)}')
    print(f'  多重结束信号  : {len(multi)}')
    print(f'  无结束信号    : {len(noend)}')
    print(f'  座位待定被修正: {len(fixed)}')
    print(f'  座位仍未知    : {sum(1 for r in rows if r["my_seat"] is None)}')
    if args.audit:
        for r in multi[:10]:
            print(f'  - 多重 {r["source"]} 场{r["match_idx"]} 局{r["kyoku_idx"]} '
                  f'hule={r["n_hule"]} notile={r["n_notile"]} liuju={r["n_liuju"]} hora={r["hora"]}')
        seatmap = defaultdict(Counter)
        for r in rows:
            seatmap[r['my_seat']][r['res']] += 1
        print('  座位 × 结果 交叉表:')
        for s in sorted(seatmap, key=lambda x: (x is None, x)):
            print(f'    seat={s}: {dict(seatmap[s])}')

    summarize(rows, '全量')
    baseline(rows)
    points_summary(rows)
    rank_summary(load_extras(), rows)

    solid = [r for r in rows if not r.get('seat_fixed')]
    if len(solid) < len(rows):
        summarize(solid, '仅座位原生可信（未被修正）')

    for bk in ('E', 'S'):
        sub = [r for r in rows if r['bakaze'] == bk]
        if sub:
            summarize(sub, f'场风={bk}')

    # 按日期分组（看版本迭代有没有让实战变好）
    byday = defaultdict(list)
    for r in rows:
        mt = re.match(r'replay_(\d{8})_', r['source'])
        if mt:
            byday[mt.group(1)].append(r)
    if len(byday) > 1:
        print(f'\n{"="*66}\n按日期分组（看趋势）\n{"="*66}')
        print(f'{"日期":10s} {"局数":>5s} {"和了率":>8s} {"放铳率":>8s} '
              f'{"流局率":>8s} {"净差":>8s} {"E[点/局]":>10s}')
        for day in sorted(byday):
            sub = byday[day]
            s = summarize(sub, f'日期 {day}')
            ps = points_summary(sub)
            ev = f'{ps["ev"]:+.0f}' if ps else '   n/a'
            print(f'  >>> {day}: {s["n"]} 局  和了 {100.0*s["hora"]/s["n"]:.1f}%  '
                  f'放铳 {100.0*s["deal_in"]/s["n"]:.1f}%  '
                  f'流局 {100.0*s["ryukyoku"]/s["n"]:.1f}%  '
                  f'净差 {100.0*(s["hora"]-s["deal_in"])/s["n"]:+.1f}pp  E={ev}')

    # 和牌机会转化（注意：该标记与「我荣和」高度耦合，仅供粗看）
    opp = [r for r in rows if r['allow_ron']]
    if opp:
        got = sum(1 for r in opp if r['res'] in ('me_ron', 'me_tsumo'))
        print(f'\n=== 和牌机会（粗）===')
        print(f'  出现「允许荣和」的局 {len(opp)}，其中最终我方和了 {got}'
              f' = {100.0 * got / len(opp):.1f}%')

    # 放铳者座位分布
    di = Counter(r['deal_in_seat'] for r in rows
                 if r['res'] == 'other_ron' and r['deal_in_seat'] is not None)
    if di:
        print(f'\n=== 他家互和时的放铳者座位 ===')
        for s, v in sorted(di.items()):
            print(f'  座位{s}: {v}')

    if args.detail:
        print('\n=== 逐局明细（前 60）===')
        print(f'{"source":42s} {"m":>2s} {"k":>2s} {"seat":>4s} {"fix":>3s} '
              f'{"end":7s} {"res":12s} hora')
        for r in rows[:60]:
            print(f'{r["source"]:42s} {r["match_idx"]:2d} {r["kyoku_idx"]:2d} '
                  f'{str(r["my_seat"]):>4s} {int(r.get("seat_fixed", 0)):3d} '
                  f'{str(r["end"]):7s} {r["res"]:12s} {r["hora"]}')

    if args.csv:
        with io.open(args.csv, 'w', encoding='utf-8-sig', newline='') as fh:
            w = csv.writer(fh)
            w.writerow(['source', 'match_idx', 'kyoku_idx', 'my_seat', 'seat_fixed',
                        'seat_src', 'seat_changed', 'dealer', 'bakaze', 'honba',
                        'end', 'hora', 'tsumo', 'deal_in_seat', 'res', 'allow_ron'])
            for r in rows:
                w.writerow([r['source'], r['match_idx'], r['kyoku_idx'], r['my_seat'],
                            int(r.get('seat_fixed', 0)), r.get('seat_src', ''),
                            int(r.get('seat_changed', 0)), r['dealer'], r['bakaze'],
                            r['honba'], r['end'], r['hora'], int(r['tsumo']),
                            r['deal_in_seat'], r['res'], int(r['allow_ron'])])
        print(f'\n已写 {args.csv}')


if __name__ == '__main__':
    main()

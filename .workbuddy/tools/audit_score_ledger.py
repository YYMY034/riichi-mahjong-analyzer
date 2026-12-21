# -*- coding: utf-8 -*-
"""audit_score_ledger.py —— 真实点数额账本（唯一不靠推断的"输赢"口径）

为什么必须做这一步
------------------
前面 6 轮审计全部在数**事件**（听没听牌、和没和、活张几张）。
但用户的问题是"为什么一直输" —— 那是**点数**问题。
而且 r57.38 的"和牌率 15.5%"是 116 局小样本，本轮 mjson 444 局复算是 23.4%，
两者差 8 个点，必须先定死到底哪个对。

三个数据源（各有各的边界，不许混用）
------------------------------------
  ① `logs/result_metrics.csv` —— 1378 局 / 83 会话，逐局有
     结局分类（me_ron / me_tsumo / other_ron / other_tsumo / me_deal_in /
     ryukyoku）和 `my_seat`。**分母最大、结局最可靠**，但没有点数。
  ② `replay_*_game_end.json` 的 `score_history` —— 每局四家真实 `delta`。
     配合日志行 `🎴 [雀魂] 对局初始化: … 我的座位=N` 逐局对齐（按出现顺序）。
     **只有 25 个会话对齐得上**，但这是唯一的点数真相。
  ③ 日志行 `🏁 … 终局点数 A / B / C / D（我 N 点，第 N 名）` —— 顺位真相。

★结果侧事实：mjson 的 `start_kyoku.scores` 444/444 都是 `[25000]*4`★
   —— 导出器把它写死成常量了，**不能用它算收支**（本轮一开始就踩了这个坑：
   20 秒内算出"累计 delta +0 点"，全部 353 局都是 0）。真分数只存在于 ②。

口径
----
  * 和了/放铳判定不猜：①用 CSV 的 `res`；②用 delta 的形状
    （3 负 1 正 = 自摸，1 负 1 正 = 荣和），和 §① 的结论互相校验。
  * 和了得点 = 赢家自己那一格 delta，**含**本场/供託收入，和雀魂结算一致。
  * 番数**拿不到**：mjson / game_end / auto_debug / 工作日志全无 han/fu 字段
    （已逐一验证，工作日志里明确写着"役种信息缺失"）。所以用**点数**代替番数。
    ★不要在任何地方编造"平均番数"★
"""
import bisect
import csv
import datetime
import glob
import io
import json
import os
import re
import sys
from collections import Counter, OrderedDict

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LOGS = os.path.join(ROOT, 'logs')

RE_INIT = re.compile(r'我的座位=(\d)')
RE_CONF = re.compile(r'座位确认: my_seat = (\d)')
RE_FALL = re.compile(r'座位兜底识别: my_seat = (\d)')
RE_DISC = re.compile(r'玩家(\d)出牌')
RE_FINAL = re.compile(
    r'终局点数\s*([\d]+)\s*/\s*([\d]+)\s*/\s*([\d]+)\s*/\s*([\d]+)'
    r'\s*（我\s*(\d+)\s*点，第\s*(\d+)\s*名）')
# 和了行：三种形态都要覆盖
#   🎉 我荣和 3番30符：立直1 + 平和1（本地推断）（7700点）
#   🎉 玩家2自摸（役种信息缺失，和牌 5m）
RE_HORA = re.compile(r'🎉\s*(我|玩家(\d))\s*(自摸|荣和)(.*)$')
RE_HAN = re.compile(r'(\d+)番(\d+)符')
RE_PT = re.compile(r'（(\d+)点）')

BUCKETS = [(0, 1999, '<2000'), (2000, 2999, '2000-2900'),
           (3000, 3999, '3000-3900'), (4000, 7999, '4000-7900'),
           (8000, 11999, '8000-11900'), (12000, 10 ** 9, '12000+')]


def bucket(v):
    for lo, hi, name in BUCKETS:
        if lo <= v <= hi:
            return name
    return '?'


def med(xs):
    if not xs:
        return 0.0
    s = sorted(xs)
    n = len(s)
    return float(s[n // 2]) if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2.0


def avg(xs):
    return (sum(xs) / float(len(xs))) if xs else 0.0


def pct(a, b):
    return 100.0 * a / b if b else 0.0


# --------------------------------------------------------------------------
# ① result_metrics.csv
# --------------------------------------------------------------------------
def part1():
    path = os.path.join(LOGS, 'result_metrics.csv')
    if not os.path.exists(path):
        print('  [skip] result_metrics.csv 不存在')
        return
    rows = list(csv.DictReader(io.open(path, encoding='utf-8-sig')))
    print('① result_metrics.csv —— %d 局 / %d 会话'
          % (len(rows), len(set(r['source'] for r in rows))))
    res = Counter(r['res'] for r in rows)
    N = len(rows)
    order = ['me_ron', 'me_tsumo', 'other_ron', 'other_tsumo',
             'me_deal_in', 'ryukyoku']
    name = {'me_ron': '我荣和', 'me_tsumo': '我自摸', 'other_ron': '别家荣和',
            'other_tsumo': '别家自摸', 'me_deal_in': '我放铳',
            'ryukyoku': '流局'}
    for k in order:
        if res.get(k):
            print('   %-8s %5d  %5.1f%%'
                  % (name[k], res[k], pct(res[k], N)))
    win = res['me_ron'] + res['me_tsumo']
    print('   ── 我方和了 %d = %.1f%% ｜ 我方放铳 %d = %.1f%% ｜ 流局 %.1f%%'
          % (win, pct(win, N), res['me_deal_in'], pct(res['me_deal_in'], N),
             pct(res['ryukyoku'], N)))
    print('   ── 我方和了里：荣和 %d (%.1f%%) / 自摸 %d (%.1f%%)'
          % (res['me_ron'], pct(res['me_ron'], win),
             res['me_tsumo'], pct(res['me_tsumo'], win)))
    print('   ── 别家和了里：荣和 %d / 自摸 %d'
          % (res['other_ron'], res['other_tsumo']))
    # 按座位
    print('   按我的座位：')
    for s in '0123':
        sub = [r for r in rows if r['my_seat'] == s]
        if not sub:
            continue
        w = sum(1 for r in sub if r['res'] in ('me_ron', 'me_tsumo'))
        d = sum(1 for r in sub if r['res'] == 'me_deal_in')
        print('     座位%s  %4d 局  和 %5.1f%%  放铳 %5.1f%%'
              % (s, len(sub), pct(w, len(sub)), pct(d, len(sub))))
    # 按场风
    print('   按场风：')
    bk = Counter(r['bakaze'] for r in rows)
    for k, v in bk.most_common():
        sub = [r for r in rows if r['bakaze'] == k]
        w = sum(1 for r in sub if r['res'] in ('me_ron', 'me_tsumo'))
        d = sum(1 for r in sub if r['res'] == 'me_deal_in')
        print('     %s  %4d 局  和 %5.1f%%  放铳 %5.1f%%'
              % (k, v, pct(w, v), pct(d, v)))


# --------------------------------------------------------------------------
# ② score_history + 逐局座位
# --------------------------------------------------------------------------
def pick_sessions():
    """按 session_start 去重：优先选带 score_history 的、其次事件最多的。"""
    cands = (sorted(glob.glob(os.path.join(LOGS, 'replay_*_game_end.json')))
             + sorted(glob.glob(
                 os.path.join(LOGS, 'mahjong_session_*_on_close.json'))))
    best = {}
    for p in cands:
        try:
            with open(p, 'r', encoding='utf-8') as f:
                d = json.load(f)
        except Exception:
            continue
        ss = d.get('session_start')
        if not ss:
            continue
        nh = sum(1 for h in (d.get('score_history') or [])
                 if h.get('tag') in ('hule', 'liuju'))
        key = (1 if nh else 0, d.get('total_events') or 0, nh)
        if ss not in best or key > best[ss][0]:
            best[ss] = (key, p)
    return [(ss, v[1]) for ss, v in sorted(best.items(), key=lambda x: x[1][1])]


def part2():
    sess = pick_sessions()
    print('')
    print('② score_history 真实点数账（去重后 %d 会话）' % len(sess))
    st = {
        'kyoku': 0, 'sess_ok': 0, 'sess_bad': 0,
        'oc': Counter(), 'oc_sum': Counter(), 'oc_pts': {},
        'my_d': [], 'win_pts': [], 'opp_win_pts': [], 'deal_pts': [],
        'bucket_me': Counter(), 'bucket_opp': Counter(),
        'tsumo_me': 0, 'ron_me': 0, 'tsumo_opp': 0, 'ron_opp': 0,
        'chk_same': 0, 'chk_diff': 0,
    }
    for ss, p in sess:
        with open(p, 'r', encoding='utf-8') as f:
            d = json.load(f)
        events = d.get('events') or []
        # ---- 时间戳索引：score_history 的 ts 与 events 的 timestamp 同源，
        #      实测最近事件误差 < 0.01 秒 ⇒ 逐 round 精确对齐座位。
        ts_list, msg_list = [], []
        for e in events:
            t = e.get('timestamp')
            if not t:
                continue
            try:
                ts_list.append(datetime.datetime.fromisoformat(t).timestamp())
            except Exception:
                continue
            msg_list.append((e.get('details') or {}).get('message') or '')
        if not ts_list:
            st['sess_bad'] += 1
            continue
        # ★座位唯一可靠源★：`已排队出牌请求` 之后 12 条事件内必有
        #   `🃏 [雀魂] 玩家N出牌` —— 那是我自己的舍牌，N 就是我的座位。
        #   实测覆盖 8714/8734 = 100%（`对局初始化` 常有"我的座位=待定"，
        #   `座位确认` 一个半庄只出现一次，都不够用）。
        anchors = []
        for i, m in enumerate(msg_list):
            if '已排队出牌请求' not in m:
                continue
            for j in range(i + 1, min(i + 12, len(msg_list))):
                mm = RE_DISC.search(msg_list[j])
                if mm:
                    anchors.append((j, int(mm.group(1))))
                    break
        a_idx = [a[0] for a in anchors]
        # 文件内自标注的和次数（"🎉 我…"），用来校验座位推断
        n_self_win = sum(1 for m in msg_list
                         if m.startswith('🎉 我'))

        def seat_at(k):
            """离事件 k 最近的座位锚点：优先取 k 之后第一个（同局内），
            没有则退回 k 之前最后一个。"""
            if not anchors:
                return None
            p = bisect.bisect_left(a_idx, k)
            if p < len(anchors) and a_idx[p] - k <= 300:
                return anchors[p][1]
            if p > 0:
                return anchors[p - 1][1]
            return None

        sh_raw = d.get('score_history') or []
        cur = [25000] * 4
        seat = None            # 当前半庄的座位
        ok_any = False
        ky = []                # 逐局缓冲：只有校验通过的会话才并入全局
        for h in sh_raw:
            tag = h.get('tag')
            ts = h.get('ts')
            if tag == 'new_round':
                sc = h.get('scores') or []
                if len(sc) == 4 and all(x == 25000 for x in sc):
                    seat = None      # 新半庄，座位重认
                if ts is not None and ts_list:
                    i = bisect.bisect_left(ts_list, ts)
                    k = min(range(max(0, i - 2), min(len(ts_list), i + 3)),
                            key=lambda x: abs(ts_list[x] - ts))
                    s = seat_at(k)
                    if s is not None:
                        seat = s
                    else:
                        mm = RE_INIT.search(msg_list[k])
                        if mm:
                            seat = int(mm.group(1))
                continue
            if tag not in ('hule', 'liuju'):
                continue
            new = h.get('scores')
            if seat is None and ts is not None and ts_list:
                i = bisect.bisect_left(ts_list, ts)
                k = min(range(max(0, i - 2), min(len(ts_list), i + 3)),
                        key=lambda x: abs(ts_list[x] - ts))
                seat = seat_at(k)
            if seat is None or not new or len(new) != 4:
                continue
            me = seat
            delta = h.get('delta')
            if not delta or len(delta) != 4:
                delta = [new[k] - cur[k] for k in range(4)]
            cur = list(new)
            ok_any = True
            my = delta[me]
            neg = [k for k in range(4) if delta[k] < 0]
            pos = [k for k in range(4) if delta[k] > 0]
            oppd = None
            # ★必须先用 tag 分流★ 流局的听牌罚是「3 负 1 正」，
            # 形状和自摸一模一样 —— 只看 delta 会把流局全算成自摸。
            if tag == 'liuju':
                oc = '流局'
            elif len(pos) == 1 and len(neg) == 3:
                oc = '我和(自摸)' if pos[0] == me else '别家自摸'
                if pos[0] != me:
                    oppd = delta[pos[0]]
            elif pos:
                w = max(range(4), key=lambda k: delta[k])
                if w == me:
                    oc = '我和(荣和)'
                elif me in neg:
                    oc = '我放铳'
                else:
                    oc = '别家荣和'
                if w != me:
                    oppd = delta[w]
            else:
                oc = '未知'
            ky.append((oc, my, oppd))
        if not ok_any:
            st['sess_bad'] += 1
            continue
        # ★座位校验★ 账本数出的「我和」次数必须等于文件里「🎉 我…」的自标注次数
        # （±1 容忍双响）。不过就**整段丢弃**，不能把错座位的局混进均值。
        n_win = sum(1 for oc, _, _ in ky if oc.startswith('我和'))
        if n_self_win and abs(n_win - n_self_win) > 1:
            st['chk_diff'] += 1
            if st['chk_diff'] <= 6:
                print('   [drop] %-44s 账本我和 %d ≠ 自标注 %d'
                      % (os.path.basename(p)[:44], n_win, n_self_win))
            continue
        if n_self_win:
            st['chk_same'] += 1
        st['sess_ok'] += 1
        for oc, my, oppd in ky:
            st['kyoku'] += 1
            st['my_d'].append(my)
            if oc == '我和(自摸)':
                st['tsumo_me'] += 1
            elif oc == '我和(荣和)':
                st['ron_me'] += 1
            elif oc == '别家自摸':
                st['tsumo_opp'] += 1
            elif oc == '别家荣和':
                st['ron_opp'] += 1
            st['oc'][oc] += 1
            st['oc_sum'][oc] += my
            st['oc_pts'].setdefault(oc, []).append(my)
            if oc.startswith('我和'):
                st['win_pts'].append(my)
                st['bucket_me'][bucket(my)] += 1
            elif oc == '我放铳':
                st['deal_pts'].append(my)
            if oppd is not None:
                st['opp_win_pts'].append(oppd)
                st['bucket_opp'][bucket(oppd)] += 1

    if not st['kyoku']:
        print('  [skip] 没有任何一局对齐成功')
        return
    print('   对齐成功 %d 会话 / 失败 %d；可结算 %d 局'
          % (st['sess_ok'], st['sess_bad'], st['kyoku']))
    md = st['my_d']
    print('')
    print('   ★A. 总账★')
    print('   我方累计 delta      : %+d 点' % sum(md))
    print('   每局均值 / 中位     : %+.1f / %+.0f 点'
          % (avg(md), med(md)))
    print('   最好 / 最差单局     : %+d / %+d' % (max(md), min(md)))
    print('   正局 / 负局 / 持平  : %d / %d / %d'
          % (sum(1 for x in md if x > 0), sum(1 for x in md if x < 0),
             sum(1 for x in md if x == 0)))
    print('')
    print('   B. 按结局拆')
    for oc, c in st['oc'].most_common():
        pts = st['oc_pts'].get(oc) or [0]
        print('     %-10s %5d 局 %5.1f%%   合计 %+8d   均值 %+8.1f'
              % (oc, c, pct(c, st['kyoku']), st['oc_sum'][oc], avg(pts)))
    print('     自摸/荣和 —— 我方：自摸 %d / 荣和 %d ｜ 别家：自摸 %d / 荣和 %d'
          % (st['tsumo_me'], st['ron_me'], st['tsumo_opp'], st['ron_opp']))
    print('')
    print('   ★C. 和了点数分布：我方 vs 别家★')
    ta = sum(st['bucket_me'].values()) or 1
    tb = sum(st['bucket_opp'].values()) or 1
    print('     %-12s %12s %12s' % ('和了点数', '我方', '别家'))
    for lo, hi, nm in BUCKETS:
        a = st['bucket_me'].get(nm, 0)
        b = st['bucket_opp'].get(nm, 0)
        print('     %-12s %4d %5.1f%%   %4d %5.1f%%'
              % (nm, a, pct(a, ta), b, pct(b, tb)))
    print('     我方和了均值 %+.1f 点（n=%d）/ 中位 %+.0f'
          % (avg(st['win_pts']), len(st['win_pts']), med(st['win_pts'])))
    print('     别家和了均值 %+.1f 点（n=%d）/ 中位 %+.0f'
          % (avg(st['opp_win_pts']), len(st['opp_win_pts']),
             med(st['opp_win_pts'])))
    if st['win_pts'] and st['opp_win_pts']:
        gap = avg(st['opp_win_pts']) - avg(st['win_pts'])
        print('     ⇒ 单次和了打点差 %+.1f 点' % gap)
    if st['deal_pts']:
        print('     我方放铳均值 %+.1f 点（n=%d）'
              % (avg(st['deal_pts']), len(st['deal_pts'])))
    print('   座位校验：账本「我和」次数 与 日志「🎉 我…」自标注次数 一致 %d 会话 /'
          ' 不一致 %d 会话' % (st['chk_same'], st['chk_diff']))


# --------------------------------------------------------------------------
# ③ 终局点数 / 名次
# --------------------------------------------------------------------------
def part3():
    sess = pick_sessions()
    ranks = []
    pts = []
    for ss, p in sess:
        try:
            with open(p, 'r', encoding='utf-8') as f:
                d = json.load(f)
        except Exception:
            continue
        for e in d.get('events') or []:
            m = (e.get('details') or {}).get('message') or ''
            mm = RE_FINAL.search(m)
            if mm:
                ranks.append(int(mm.group(6)))
                pts.append(int(mm.group(5)))
    print('')
    print('③ 终局点数/名次 —— %d 场（每场 = 一个半庄）' % len(ranks))
    if not ranks:
        print('  [skip] 没有匹配到')
        return
    c = Counter(ranks)
    for r in (1, 2, 3, 4):
        print('   %d 位  %4d 场  %5.1f%%'
              % (r, c.get(r, 0), pct(c.get(r, 0), len(ranks))))
    print('   ★平均顺位 %.3f★（2.5 = 四人平均）' % (sum(ranks) / float(len(ranks))))
    print('   终局点数 均值 %+.1f / 中位 %+.0f / 最好 %d / 最差 %d'
          % (avg(pts), med(pts), max(pts), min(pts)))
    print('   ⇒ 折算成"每场相对 25000 的收支" %+.1f 点'
          % avg([x - 25000 for x in pts]))


def main():
    print('=' * 78)
    print('真实点数额账本')
    print('=' * 78)
    part1()
    part2()
    part3()
    print('=' * 78)


if __name__ == '__main__':
    main()

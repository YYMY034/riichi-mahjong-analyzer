# -*- coding: utf-8 -*-
"""待牌牌种体检：引擎到底把听牌引到了哪些牌上

问题（用户 2026-10-28 原话）
────────────────────────────
「你反复听的都是 4、5、6、7 这几个数的牌，这些牌别人肯定都要啊，打出的概率
是很小的……听的如果是要来凑对子的牌，也总是留着 4567 这种牌来听，不能换个
大家会出的牌听吗」

这是可量化的：Akagi 和率表（`_AKAGI_AGARI`）本身就是**按牌种分档**的经验表——
同样剩 4 枚：

    无筋幺九 54.0%   无筋2/8 42.0%   无筋3/7 36.8%   无筋4/6 31.0%   无筋5 31.0%

即「听幺九」的和率是「听中张5」的 **1.74 倍**。所以问题变成：
**引擎在同样保持听牌的若干打法里，是按"枚数/结构"选，还是按"和率"选？**

本脚本做三件事
──────────────
1. 从 replay 重建我们每一次「14 张 → 打一张 → 13 张听牌」的选择；
2. 对这手 14 张，枚举**所有仍能保持听牌**的打法，算各自的 Akagi 和率；
3. 对比「实际选的」与「和率最高的」差多少，并统计实际待牌的牌种分布。

★口径★
· 只统计**门清**回合（手牌 14 张 ⇒ 天然排除副露/暗杠手，因为那时暗手是 11/8 张）；
· 待牌计算用生产代码 `_find_winning_tiles`，和率用 `_akagi_agari_rate`，
  不自己重写 —— 要体检的就是引擎自己的口径；
· `known_ct` **不含我方手牌**（`_akagi_agari_rate` 内部 `left = 4 - seen` 的约定）；
· 同一局会出现在多份累积快照里 ⇒ 按「新局开始」时间戳全局去重。

用法
────
  python diag_r5753_waits.py                 # 全量
  python diag_r5753_waits.py --since 20261026
  python diag_r5753_waits.py --show 25       # 打印 25 条「选错」现场
"""
import os
import re
import sys
import glob
import json
import importlib
import argparse
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
LOG_DIR = os.path.join(ROOT, 'logs')
sys.path.insert(0, ROOT)

M = importlib.import_module('日麻记牌器增强版')
CLS = M.CompleteMahjongRecordEnhancedGUI
T = M.MahjongTile
OBJ = CLS.__new__(CLS)

SUIT_CN = {'man': '万', 'pin': '筒', 'sou': '条'}
SUIT_OF = {'m': 'man', 'p': 'pin', 's': 'sou', 'z': 'honor'}
HONOR_CN = {1: '东', 2: '南', 3: '西', 4: '北', 5: '白', 6: '发', 7: '中'}

RE_TS = re.compile(r'^\[(\d{2}):(\d{2}):(\d{2})')
RE_HAND = re.compile(r'手牌更新: (\d+)张 ([0-9mpsz ]+?)\s*\(回合=(True|False)\)')
RE_DISC = re.compile(r'🃏 \[雀魂\] 玩家(\d)出牌: (\S+)')
RE_MELD = re.compile(r'🀄 \[雀魂\] 玩家(\d)副露: (\S+)')
RE_INJ = re.compile(r'🤖 自动出牌：(\S+?)(?:（摸切）)?\s*已注入')
RE_DORA = re.compile(r'Dora指示牌[:：]\s*(\S+)')
RE_NEW = '新局开始'


def parse_spec(spec):
    """'469m 2p 2257z' → [MahjongTile, ...]（0 视为赤5，归一到 5）"""
    out = []
    for part in (spec or '').split():
        if len(part) < 2:
            continue
        s = part[-1]
        if s not in SUIT_OF:
            continue
        suit = SUIT_OF[s]
        for d in part[:-1]:
            if not d.isdigit():
                continue
            v = int(d)
            if v == 0:
                v = 5
            out.append(T(suit, v))
    return out


def parse_one_tile(txt):
    txt = (txt or '').strip()
    if not txt:
        return None
    for ch, suit in (('万', 'man'), ('筒', 'pin'), ('条', 'sou')):
        if txt.endswith(ch) and txt[:-1].isdigit():
            v = int(txt[:-1])
            return T(suit, 5 if v == 0 else v)
    for v, ch in HONOR_CN.items():
        if txt == ch:
            return T('honor', v)
    return None


def tile_key(t):
    return (t.suit, 5 if t.value == 0 else t.value)


def wait_profile(waits):
    """待牌牌种分类"""
    buckets = Counter()
    for t in waits:
        if t.suit == 'honor':
            buckets['字牌'] += 1
            continue
        v = int(t.value)
        if v in (1, 9):
            buckets['幺九'] += 1
        elif v in (2, 8):
            buckets['2/8'] += 1
        elif v in (3, 7):
            buckets['3/7'] += 1
        elif v in (4, 6):
            buckets['4/6'] += 1
        else:
            buckets['5'] += 1
    return buckets


def agari(waits, known_ct, my_river):
    try:
        return float(OBJ._akagi_agari_rate(
            list(waits), known_ct=known_ct, my_river=list(my_river),
            is_furiten=False) or 0.0)
    except Exception:
        return 0.0


def scan_rounds(files):
    """返回 [{start, hands:[(t, hand14, hand13_next)], rivers, melds, ...}]"""
    rounds = {}
    for p in files:
        try:
            with open(p, 'r', encoding='utf-8', errors='replace') as f:
                d = json.load(f)
        except Exception:
            continue
        evs = []
        for e in d.get('events') or []:
            evs.append((e.get('session_time') or 0.0, e.get('timestamp') or '',
                        (e.get('details') or {}).get('message') or ''))
        evs.sort(key=lambda x: x[0])
        cur = None
        pend = None
        myseat = None
        for _, ts, m in evs:
            if RE_NEW in m:
                cur = ts[:19]
                r = rounds.setdefault(cur, {'hands': [], 'river': defaultdict(list),
                                            'meld': defaultdict(list),
                                            'dora': [], 'seen': set()})
                pend = None
                myseat = None
                continue
            if cur is None:
                continue
            r = rounds[cur]
            # 去重：同一局多快照 ⇒ 用 (时间,消息) 唯一化
            sig = (ts[:19], m[:40])
            if sig in r['seen']:
                continue
            r['seen'].add(sig)

            mi = RE_INJ.search(m)
            if mi:
                pend = mi.group(1)
                continue
            md = RE_DISC.search(m)
            if md:
                who, txt = int(md.group(1)), md.group(2)
                t = parse_one_tile(txt)
                if t is not None:
                    r['river'][who].append(t)
                if pend is not None and txt == pend:
                    myseat = who
                    pend = None
                continue
            mm = RE_MELD.search(m)
            if mm:
                who = int(mm.group(1))
                tl = parse_spec(mm.group(2))
                if tl:
                    r['meld'][who].extend(tl)
                continue
            md2 = RE_DORA.search(m)
            if md2:
                t = parse_one_tile(md2.group(1))
                if t is not None:
                    r['dora'].append(t)
                continue
            mh = RE_HAND.search(m)
            if mh:
                n = int(mh.group(1))
                hand = parse_spec(mh.group(2))
                if len(hand) == n:
                    r['hands'].append((ts[:19], n, hand, myseat))
    return rounds


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--since', default='')
    ap.add_argument('--show', type=int, default=0)
    a = ap.parse_args()

    files = sorted(glob.glob(os.path.join(LOG_DIR, 'replay_*_game_end.json')))
    if a.since:
        files = [f for f in files if os.path.basename(f) >= 'replay_' + a.since]
    rounds = scan_rounds(files)

    prof_all = Counter()
    n_tenpai = 0
    gaps = []
    detail = []
    n_choice = 0
    better_exist = 0

    for start in sorted(rounds):
        r = rounds[start]
        hs = r['hands']
        for i, (ts, n, hand, myseat) in enumerate(hs):
            if n != 14:
                continue
            # 副露手排除：暗手 14 张天然只在门清时出现（副露后暗手是 11/8 张），
            # 但仍兜一层：本局已知我方座位且有副露 ⇒ 跳过。
            if myseat is not None and r['meld'].get(myseat):
                continue
            # 实际打出的牌 = 下一条 13 张手牌差集
            nxt = None
            for j in range(i + 1, min(i + 8, len(hs))):
                if hs[j][1] == 13:
                    nxt = hs[j][2]
                    break
            if nxt is None:
                continue
            c14 = Counter(tile_key(t) for t in hand)
            c13 = Counter(tile_key(t) for t in nxt)
            if sum(c14.values()) - sum(c13.values()) != 1:
                continue
            diff = c14 - c13
            if len(diff) != 1:
                continue
            actual_key = list(diff)[0]

            # known：四家河 + 副露 + dora（★与生产 `all_known_counter` 同口径，
            # 刻意不含我方手牌 —— 要复现的正是引擎当时看到的那张表★）
            known = Counter()
            for who, tiles in r['river'].items():
                for t in tiles:
                    known[t] += 1
            for who, tiles in r['meld'].items():
                for t in tiles:
                    known[t] += 1
            for t in r['dora']:
                known[t] += 1

            # 枚举所有「仍保持听牌」的打法
            cands = []
            for k in sorted(set(c14)):
                if c14[k] <= 0:
                    continue
                sim = []
                dropped = False
                for t in hand:
                    if not dropped and tile_key(t) == k:
                        dropped = True
                        continue
                    sim.append(t)
                if len(sim) != 13:
                    continue
                ws = OBJ._find_winning_tiles(sim)
                if not ws:
                    continue
                kinds = {tile_key(x) for x in ws}
                cnt = sum(max(0, 4 - int(known.get(T(kk[0], kk[1]), 0)))
                          for kk in kinds)
                cands.append((k, ws, agari(ws, known,
                                           r['river'].get(myseat) or []), cnt))
            if not cands:
                continue
            # 实际的
            act = [c for c in cands if c[0] == actual_key]
            if not act:
                continue
            n_tenpai += 1
            n_choice += 1
            prof_all.update(wait_profile(act[0][1]))
            best = max(cands, key=lambda c: c[2])
            gap = best[2] - act[0][2]
            gaps.append(gap)
            if len({tile_key(x) for x in best[1]} - {tile_key(x) for x in act[0][1]}):
                better_exist += 1
            detail.append((start, act[0], best, gap, len(cands)))

    print('== 样本 ==')
    print('  门清听牌选择点 %d 个（同一局多快照已去重）' % n_tenpai)
    if not n_tenpai:
        return 0
    print()
    print('== 实际待牌的牌种分布 ==')
    tot = sum(prof_all.values())
    order = ['字牌', '幺九', '2/8', '3/7', '4/6', '5']
    for k in order:
        v = prof_all.get(k, 0)
        print('  %-4s %5d / %5d = %5.1f%%' % (k, v, tot, 100.0 * v / max(1, tot)))
    mid = prof_all.get('4/6', 0) + prof_all.get('5', 0)
    print('  ── 中张(4/5/6) 合计 %5.1f%% ；幺九+字牌 合计 %5.1f%%'
          % (100.0 * mid / max(1, tot),
             100.0 * (prof_all.get('幺九', 0) + prof_all.get('字牌', 0)) / max(1, tot)))
    print()
    print('== 实际选择 vs 同手最优和率打法 ==')
    gaps.sort()
    n = len(gaps)
    avg = sum(gaps) / n
    print('  平均和率损失 %.2f 个百分点（实际 %.2f%% vs 最优 %.2f%%）'
          % (avg, 0, 0))
    print('  中位损失 %.2f pp   P90 %.2f pp   最大 %.2f pp'
          % (gaps[n // 2], gaps[int(n * 0.9)], gaps[-1]))
    print('  损失 > 5pp 的决策 %d 个 = %.1f%%'
          % (sum(1 for g in gaps if g > 5), 100.0 * sum(1 for g in gaps if g > 5) / n))
    print('  存在"换一种听法"可选项的决策 %d 个 = %.1f%%'
          % (better_exist, 100.0 * better_exist / n))
    print()
    if a.show:
        def tname(k):
            return (HONOR_CN.get(k[1], '?') if k[0] == 'honor'
                    else '%d%s' % (k[1], SUIT_CN.get(k[0], '?')))

        def fa(ws):
            return '·'.join(tname(tile_key(t)) for t in ws)

        print('== 和率损失最大的 %d 个现场 ==' % a.show)
        for start, act, best, gap, nc in sorted(detail, key=lambda x: -x[3])[:a.show]:
            print('  %s 候选%d | 实打 %-3s 听 %-12s %5.1f%% | 最优 打%-3s 听 %-12s %5.1f%% | 差 %5.1fpp'
                  % (start.replace('T', ' '), nc,
                     tname(act[0]), fa(act[1]), act[2],
                     tname(best[0]), fa(best[1]), best[2], gap))
    return 0


if __name__ == '__main__':
    sys.exit(main())

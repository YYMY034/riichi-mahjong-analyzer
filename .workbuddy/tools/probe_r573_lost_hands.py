# -*- coding: utf-8 -*-
"""探针：重放 13:17:58 / 13:20:38 两个放铳点，取出完整候选评分表

目的：验证 `_keep2_safe` 改用 `_apply`（守门阈值 6/8）而非 `_EXTREME_DANGER`(9)
之后，Top1 会不会换成一张真正安全的牌 —— 而不是换成另一张危险的。

做法：包装 `_apply_danger_guard`，在它被调用时抓走当时已算完的 `results`
（那一刻每个候选都已带 danger_score / opp_danger / total_score / shanten_change）。
不修改任何算法，纯观测。
"""
import sys
import os
import json
import io

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

import importlib.util

SPEC = importlib.util.spec_from_file_location(
    'mj', os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))), '日麻记牌器增强版.py'))
M = importlib.util.module_from_spec(SPEC)
sys.modules['mj'] = M
SPEC.loader.exec_module(M)

MT = M.MahjongTile
GUI = M.CompleteMahjongRecordEnhancedGUI

CAPTURE = []


def _wrap():
    orig = GUI._apply_danger_guard

    def patched(results, riichi_now, fold_sort, base_shanten, tiles_left=0):
        ret = orig(results, riichi_now, fold_sort, base_shanten,
                   tiles_left=tiles_left)
        # 抓快照（此刻 results 已被守门分区过，但 we 要的是每个候选的完整字段）
        snap = []
        for r in results:
            try:
                dv = GUI._danger_of_result(r, riichi_now)
            except Exception:
                dv = r.get('danger_score', 0)
            snap.append({
                'tile': str(r.get('tile')),
                'danger': dv,
                'danger_score': r.get('danger_score', 0),
                'opp_danger': dict(r.get('opp_danger') or {}),
                'shanten_change': r.get('shanten_change', 0),
                'total_score': round(float(r.get('total_score', 0) or 0), 2),
                'new_ukeire': r.get('new_ukeire', 0),
                'base_ukeire': r.get('base_ukeire', 0),
                'safety_score': r.get('safety_score', 0),
            })
        CAPTURE.append({
            'thr': ret,
            'riichi_now': bool(riichi_now),
            'fold_sort': bool(fold_sort),
            'base_shanten': base_shanten,
            'tiles_left': tiles_left,
            'cands': snap,
        })
        return ret

    GUI._apply_danger_guard = staticmethod(patched)


_wrap()


# ---------------- 从 mjson 重建状态并逐点分析 ----------------
CN2SUIT = {'m': '万', 'p': '筒', 's': '条'}
HONOR = {'E': '东', 'S': '南', 'W': '西', 'N': '北',
         'P': '白', 'F': '发', 'C': '中'}


def mjai_to_tile(s):
    """'5s' → MahjongTile；'E' → 东；'5sr' → 赤5条"""
    s = str(s)
    red = s.endswith('r')
    core = s[:-1] if red else s
    if core in HONOR:
        return MT('honor', list(HONOR).index(core) + 1)
    num = int(core[0])
    suit = {'m': 'man', 'p': 'pin', 's': 'sou'}[core[1]]
    t = MT(suit, num)
    if red:
        try:
            t.is_red = True
        except Exception:
            pass
    return t


def analyze_mjson(fp):
    evs = [json.loads(l) for l in open(fp, encoding='utf-8') if l.strip()]

    # 找 start_kyoku 确定座位（用可见牌最多者）
    seat = None
    for e in evs:
        if e.get('type') == 'start_kyoku':
            best, bs = -1, 0
            for pid, th in enumerate(e.get('tehais') or []):
                v = sum(1 for x in th if x != '?')
                if v > best:
                    best, bs = v, pid
            seat = bs
            break
    if seat is None:
        return

    # 建一个最小 GUI 实例（不建 Tk 窗口）
    g = GUI.__new__(GUI)
    g.player_hands = {s: [] for s in range(4)}
    g.player_melds = {s: [] for s in range(4)}
    g.public_discards = {s: [] for s in range(4)}
    g.tiles_left = 70
    g.round_wind_var = None
    g.player_wind_var = None
    g.is_dealer_var = None

    hands = {s: [] for s in range(4)}
    melds = {s: [] for s in range(4)}
    discards = {s: [] for s in range(4)}
    dora = []
    junme = 0

    for e in evs:
        t = e.get('type')
        if t == 'start_kyoku':
            for pid in range(4):
                hands[pid] = [mjai_to_tile(x) for x in
                              (e.get('tehais') or [[]])[pid]
                              if x != '?']
            dm = e.get('dora_marker')
            if dm:
                dora = [mjai_to_tile(dm)]
        elif t == 'tsumo':
            a = e.get('actor')
            p = mjai_to_tile(e.get('pai'))
            if a is not None and p is not None:
                hands[a].append(p)
            if a == seat:
                # 决策点：此刻 14 张
                if len(hands[seat]) % 3 != 2:
                    continue
                CAPTURE.clear()
                try:
                    g.player_hands = {s: list(hands[s]) for s in range(4)}
                    g.player_melds = {s: [dict(m) for m in melds[s]]
                                      for s in range(4)}
                    g.public_discards = {s: list(discards[s])
                                         for s in range(4)}
                    g.tiles_left = 70 - junme * 4
                    g._current_dora = list(dora)
                    g._my_junme = junme
                    g._smart_discard_analysis_core()
                except Exception as ex:
                    print('  [skip] %s: %s' % (e.get('pai'), ex))
                    continue
                if CAPTURE:
                    cap = CAPTURE[-1]
                    print()
                    print('  ── 决策点 摸=%s (巡%d, 牌山剩~%d) ──'
                          % (e.get('pai'), junme, 70 - junme * 4))
                    print('     守门阈值=%s 立直=%s 弃和=%s 向听=%s'
                          % (cap['thr'], cap['riichi_now'],
                             cap['fold_sort'], cap['base_shanten']))
                    print('     %-6s %7s %7s %8s %-24s'
                          % ('牌', 'danger', '总分', '向听Δ', 'opp_danger'))
                    for c in cap['cands'][:8]:
                        od = '/'.join('%s:%s' % (k[:2], v)
                                      for k, v in c['opp_danger'].items())
                        print('     %-6s %7s %7s %8s %-24s'
                              % (c['tile'], c['danger'], c['total_score'],
                                 c['shanten_change'], od[:24]))
        elif t == 'dahai':
            a = e.get('actor')
            p = e.get('pai')
            if a is None or p is None:
                continue
            try:
                tile = mjai_to_tile(p)
            except Exception:
                continue
            if a == seat:
                for i, x in enumerate(hands[a]):
                    if x.suit == tile.suit and x.value == tile.value:
                        hands[a].pop(i)
                        break
                discards[a].append(p)
                junme += 1
            else:
                discards[a].append(p)
        elif t in ('chi', 'pon', 'daiminkan', 'ankan', 'kakan'):
            a = e.get('actor')
            if t == 'chi':
                m = e.get('consumed') or []
                tiles = [mjai_to_tile(x) for x in m] + [mjai_to_tile(e.get('pai'))]
                if a == seat:
                    for x in tiles:
                        for i, y in enumerate(hands[a]):
                            if y.suit == x.suit and y.value == x.value:
                                hands[a].pop(i)
                                break
                melds[a].append({'type': 'chi', 'tiles': tiles})
            elif t == 'pon':
                p = e.get('pai')
                tiles = [mjai_to_tile(p)] * 3
                if a == seat:
                    for _ in range(2):
                        for i, y in enumerate(hands[a]):
                            if y.suit == tiles[0].suit and y.value == tiles[0].value:
                                hands[a].pop(i)
                                break
                melds[a].append({'type': 'pon', 'tiles': tiles})
        elif t == 'dora':
            d = e.get('dora_marker')
            if d:
                dora.append(mjai_to_tile(d))


import glob
print('=' * 84)
print('重放最新一局（13:24）的两个放铳决策点')
print('=' * 84)
for fp in sorted(glob.glob('logs/mjai/*20261027_13242*.mjson')):
    print()
    print('▓ %s' % os.path.basename(fp))
    analyze_mjson(fp)

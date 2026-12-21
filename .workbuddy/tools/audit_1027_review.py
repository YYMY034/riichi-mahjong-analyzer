# -*- coding: utf-8 -*-
"""audit_1027_review.py —— 10/27 塌方日的白盒复盘（用户点名的最高优先项）

为什么必须做
------------
10/27 一天 **−79,600 点 / 115 局**，同时满足两个"不该同时发生"的条件：
  · 和了 16.5%（全期最好日也有 25%+）
  · 放铳 19.4%（正常 12~14%）
和了低 + 放铳高，说明当天不是在"打法偏保守"也不是"打法偏激进"，
而是**两头都漏**。光看总数答不出原因，必须逐局拆。

要回答的三问（用户原话拆出来的）
--------------------------------
  Q1 放铳里多少是**守门漏判**（明明有危险信号还打出去）
     —— 判据：放铳那一打，场上是否已有人**宣告立直**。
        有 = 守门/危险度环节漏了；无（默听/dama）= 数据上不可知，不算漏判。
  Q2 和了 16.5% 是"**没听牌**"还是"**听了没和**"
     —— 判据：逐局用主程序**精确向听引擎**（不是 mahjong_analyzer 那个
        粗略版 `8 - 种类 - 对子`）算我每一打前的向听，取该局最小值。
  Q3 当天有没有**代码改动**（要排除"改了代码才崩"）
     —— 判据：`logs/` 下当天时间戳的文件 + 日志里的版本/常量痕迹。

数据源与边界
------------
  · `logs/mjai/*20261027*.mjson` —— 事件流真相（我摸到什么、打了什么、谁和了）
    ★别人摸牌是 `?`，但**别人打的牌都是真的**；我自己摸的牌也是真的★
  · `*.meta.json` 的 `my_mjai_pos` —— 我是哪个 mjai 座位（4 候选回放反解过）
  · `logs/auto_debug_20261027.log` —— 当天决策痕迹（tag 计数、DEFENSE 行）
  · `logs/replay_20261027*_game_end.json` 的 `score_history[].hules[]`
    —— 输赢点数与绝对座位（座位判定的唯一无歧义来源）

口径纪律
--------
  ① 向听一律走 `_locked_shanten_core`（有副露）/ `_calc_standard_shanten_exact`
     （门清），与主程序同源，**不用** mahjong_analyzer 的粗略估算。
  ② `hora` 的 `target == me` 才算我放铳；`target != me` 是别人互相点炮。
  ③ 立直状态只认 `reach_accepted`（`reach` 是宣告、可能被吃碰打断）。
  ④ **不猜番数**（数据里没有）。

用法：python audit_1027_review.py [20261027]
"""
import glob
import importlib.util
import json
import os
import re
import sys
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.chdir(ROOT)

DAY = sys.argv[1] if len(sys.argv) > 1 else '20261027'

# ---------------------------------------------------------------- 加载主程序
_spec = importlib.util.spec_from_file_location(
    'MK', os.path.join(ROOT, '日麻记牌器增强版.py'))
MK = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(MK)
_G = MK.CompleteMahjongRecordEnhancedGUI
SELF = _G.__new__(_G)          # 只借纯数学方法，不建 Tk

# mjai 牌名 -> counts 下标（0-8 万 / 9-17 筒 / 18-26 索 / 27-33 字）
_HONORS = {'E': 27, 'S': 28, 'W': 29, 'N': 30, 'P': 31, 'F': 32, 'C': 33}
_SUIT_BASE = {'m': 0, 'p': 9, 's': 18}


def tidx(pai):
    """mjai 牌名 -> 0..33；赤 5（5mr/5pr/5sr）归一成普通 5"""
    if pai in _HONORS:
        return _HONORS[pai]
    d = pai[0]
    s = pai[1]
    if s == 'r':                      # 5mr 之类，第二位是 r 说明是赤宝写法
        s = pai[2]
    return _SUIT_BASE[s] + int(d) - 1


def counts_of(tiles):
    c = [0] * 34
    for t in tiles:
        c[tidx(t)] += 1
    return c


def shanten(tiles, n_meld=0):
    """与主程序同源的精确向听：-1 和了 / 0 听牌 / 1..向听"""
    if not tiles:
        return 6
    c = counts_of(tiles)
    n = len(tiles)
    if n_meld:
        return SELF._locked_shanten_core(c, n_meld)
    best = SELF._calc_standard_shanten_exact(c)
    if n >= 13:
        pairs = sum(1 for x in c if x >= 2)
        kinds = sum(1 for x in c if x >= 1)
        best = min(best, 6 - pairs + max(0, 7 - kinds))
        best = min(best, SELF._calc_kokushi_shanten(c, n))
    return best


# ---------------------------------------------------------------- 逐局解析
def parse_kyoku(events, me):
    """返回这一局的结构化记录。events 是**单局**事件列表（已按 start_kyoku 切开）"""
    rec = {
        'my_hand': [], 'my_melds': [], 'reach': [False] * 4,
        'reach_turn': {}, 'turns': 0,
        'min_shanten': 6, 'tenpai_turns': 0, 'first_tenpai_turn': None,
        'outcome': 'unknown', 'winner': None, 'loser': None,
        'dealin': None,          # 我放铳时的细节
        'discards': [],          # 我每一打 (turn, pai, shanten_before, n_reach, reach_seats)
        'riichi_mine': False,
    }
    for e in events:
        t = e.get('type')
        if t == 'start_kyoku':
            te = e.get('tehais') or []
            rec['my_hand'] = [x for x in (te[me] if len(te) > me else []) if x != '?']
        elif t == 'tsumo':
            if e.get('actor') == me:
                p = e.get('pai')
                if p and p != '?':
                    rec['my_hand'].append(p)
                rec['turns'] += 1
                s = shanten(rec['my_hand'], len(rec['my_melds']))
                if s < rec['min_shanten']:
                    rec['min_shanten'] = s
                if s <= 0:
                    rec['tenpai_turns'] += 1
                    if rec['first_tenpai_turn'] is None:
                        rec['first_tenpai_turn'] = rec['turns']
        elif t == 'dahai':
            if e.get('actor') == me:
                p = e.get('pai')
                # 用"打之前的 14 张态"算向听，这是决策时看到的形态
                s_before = shanten(rec['my_hand'], len(rec['my_melds']))
                n_reach = sum(1 for i in range(4) if i != me and rec['reach'][i])
                seats = [i for i in range(4) if i != me and rec['reach'][i]]
                rec['discards'].append((rec['turns'], p, s_before, n_reach, seats))
                if p in rec['my_hand']:
                    rec['my_hand'].remove(p)
        elif t in ('pon', 'chi', 'daiminkan', 'kakan', 'ankan'):
            if e.get('actor') == me:
                p = e.get('pai')
                cons = list(e.get('consumed') or [])
                for x in cons:
                    if x in rec['my_hand']:
                        rec['my_hand'].remove(x)
                if t == 'ankan':
                    # 暗杠：consumed 是 4 张，副露数 +1 但只算 1 组
                    rec['my_melds'].append(list(cons))
                elif t == 'kakan':
                    pass
                else:
                    rec['my_melds'].append([p] + cons)
        elif t == 'reach_accepted':
            a = e.get('actor')
            if 0 <= a < 4:
                rec['reach'][a] = True
                rec['reach_turn'][a] = rec['turns']
                if a == me:
                    rec['riichi_mine'] = True
        elif t == 'hora':
            a = e.get('actor')
            tg = e.get('target')
            if a == me:
                rec['outcome'] = 'me_tsumo' if tg == me else 'me_ron'
                rec['winner'] = me
            elif tg == me:
                rec['outcome'] = 'dealin'
                rec['winner'] = a
                rec['loser'] = me
                if rec['discards']:
                    tn, p, s, nr, seats = rec['discards'][-1]
                    rec['dealin'] = {'turn': tn, 'pai': p, 'shanten': s,
                                     'n_reach': nr, 'reach_seats': seats,
                                     'winner': a,
                                     'winner_riichi': bool(rec['reach'][a])}
            else:
                rec['outcome'] = 'other_ron'
                rec['winner'] = a
        elif t == 'ryukyoku':
            rec['outcome'] = 'draw'
    return rec


def load_rounds(day):
    """返回 [(file, kyoku_idx, rec)]"""
    out = []
    files = sorted(glob.glob('logs/mjai/*%s*.mjson' % day))
    for fp in files:
        mp = fp[:-len('.mjson')] + '.meta.json'
        me = 0
        if os.path.exists(mp):
            try:
                me = int(json.load(open(mp, encoding='utf-8')).get('my_mjai_pos') or 0)
            except Exception:
                me = 0
        try:
            lines = [json.loads(l) for l in open(fp, encoding='utf-8') if l.strip()]
        except Exception:
            continue
        cur = None
        ki = 0
        for e in lines:
            if e.get('type') == 'start_kyoku':
                if cur is not None:
                    out.append((fp, ki, parse_kyoku(cur, me)))
                cur = [e]
                ki += 1
            elif cur is not None:
                cur.append(e)
        if cur:
            out.append((fp, ki, parse_kyoku(cur, me)))
    return out


# ---------------------------------------------------------------- 主流程
def main():
    print('=' * 78)
    print('10/27 塌方日复盘  (day=%s)' % DAY)
    print('=' * 78)

    # --- 0. 向听引擎自检（避免"引擎错了整份报告都错"）
    print('\n【0】向听引擎自检（与主程序同源）')
    cases = [
        (['1m', '2m', '3m', '4m', '5m', '6m', '7m', '8m', '9m', '1p', '1p', '1p', '2s', '2s'], 0, -1),
        (['1m', '2m', '3m', '4m', '5m', '6m', '7m', '8m', '9m', '1p', '1p', '1p', '2s', '3s'], 0, 0),
        (['1m', '2m', '3m', '4m', '5m', '6m', '7m', '8m', '9m', '1p', '1p', '2p', '2s', '4s'], 0, 0),
        (['1m', '4m', '7m', '1p', '4p', '7p', '1s', '4s', '7s', 'E', 'S', 'W', 'N', 'C'], 0, 3),
        (['1m', '2m', '3m', '1p', '2p', '3p', '1s', '2s', '3s', 'E', 'E', 'E'], 1, 0),
    ]
    ok = 0
    for tiles, nm, exp in cases:
        got = shanten(tiles, nm)
        flag = 'PASS' if got == exp else 'FAIL'
        ok += (got == exp)
        print('  %s  期望 %+d 实得 %+d  %s' % (flag, exp, got, ''.join(tiles)))
    print('  自检 %d/%d' % (ok, len(cases)))
    if ok != len(cases):
        print('  ★自检没过，下面所有向听数字都不可信★')

    rounds = load_rounds(DAY)
    print('\n【1】样本')
    print('  文件 %d / 局数 %d' % (len(set(f for f, _, _ in rounds)), len(rounds)))

    # --- 2. 结局分布
    out_c = Counter(r['outcome'] for _, _, r in rounds)
    n = float(len(rounds)) or 1.0
    print('\n【2】结局分布（每局 = 一次和了/流局）')
    label = {'me_tsumo': '我自摸', 'me_ron': '我荣和', 'dealin': '我放铳',
             'other_ron': '别家互点/别家自摸', 'draw': '流局', 'unknown': '未收尾'}
    for k in ('me_tsumo', 'me_ron', 'dealin', 'other_ron', 'draw', 'unknown'):
        if out_c.get(k):
            print('  %-14s %4d  %5.1f%%' % (label[k], out_c[k], 100.0 * out_c[k] / n))
    my_win = out_c.get('me_tsumo', 0) + out_c.get('me_ron', 0)
    print('  ----')
    print('  我和了率  %4d / %d = %.1f%%' % (my_win, len(rounds), 100.0 * my_win / n))
    print('  我放铳率  %4d / %d = %.1f%%' % (out_c.get('dealin', 0), len(rounds),
                                              100.0 * out_c.get('dealin', 0) / n))

    # --- 3. Q2：没听牌 vs 听了没和
    tenpai_rounds = [r for _, _, r in rounds if r['min_shanten'] <= 0]
    noten = [r for _, _, r in rounds if r['min_shanten'] > 0]
    print('\n【3】Q2：和了 16.5% 是"没听牌"还是"听了没和"')
    print('  曾听牌局数 %d / %d = %.1f%%' % (len(tenpai_rounds), len(rounds),
                                              100.0 * len(tenpai_rounds) / n))
    if tenpai_rounds:
        tw = sum(1 for r in tenpai_rounds if r['outcome'] in ('me_tsumo', 'me_ron'))
        print('    其中和了 %d = %.1f%% ★这是"听牌后转化率"★'
              % (tw, 100.0 * tw / len(tenpai_rounds)))
        td = Counter(r['outcome'] for r in tenpai_rounds)
        for k, v in td.most_common():
            print('      %-14s %4d  %5.1f%%' % (label.get(k, k), v, 100.0 * v / len(tenpai_rounds)))
    if noten:
        print('  从未听牌 %d 局，结局：' % len(noten))
        nd = Counter(r['outcome'] for r in noten)
        for k, v in nd.most_common():
            print('      %-14s %4d  %5.1f%%' % (label.get(k, k), v, 100.0 * v / len(noten)))
        print('  从未听牌局的向听分布：', dict(Counter(r['min_shanten'] for r in noten).most_common()))
    ms = Counter(r['min_shanten'] for _, _, r in rounds)
    print('  全局最小向听分布：', dict(sorted(ms.items())))
    ft = [r['first_tenpai_turn'] for r in tenpai_rounds if r['first_tenpai_turn']]
    if ft:
        print('  首次听牌巡目：均值 %.2f / 中位 %.0f（目标 8.5）'
              % (sum(ft) / float(len(ft)), sorted(ft)[len(ft) // 2]))

    # --- 4. Q1：放铳里多少是守门漏判
    dl = [r['dealin'] for _, _, r in rounds if r.get('dealin')]
    print('\n【4】Q1：放铳 %d 次，多少是守门漏判' % len(dl))
    rich = [d for d in dl if d['winner_riichi']]
    dama = [d for d in dl if not d['winner_riichi']]
    print('  ① 点到**已宣告立直**的家  %3d  %5.1f%%  ← 有明确信号，属守门/危险度环节'
          % (len(rich), 100.0 * len(rich) / max(1, len(dl))))
    print('  ② 点到**默听/无立直**的家    %3d  %5.1f%%  ← 数据上无信号，不可归责'
          % (len(dama), 100.0 * len(dama) / max(1, len(dl))))
    print('  放铳时我的向听分布：', dict(sorted(Counter(d['shanten'] for d in dl).items())))
    push = [d for d in dl if d['shanten'] <= 1]
    fold = [d for d in dl if d['shanten'] >= 2]
    print('    听牌/一向听还打危险牌（进攻性放铳）%d = %.1f%%'
          % (len(push), 100.0 * len(push) / max(1, len(dl))))
    print('    两向听以上还打危险牌（该弃和没弃）%d = %.1f%%'
          % (len(fold), 100.0 * len(fold) / max(1, len(dl))))
    if rich:
        print('  点到立直家的那一打，我的向听分布：',
              dict(sorted(Counter(d['shanten'] for d in rich).items())))
        multi = [d for d in rich if d['n_reach'] >= 2]
        print('    其中场上有 2 家以上立直还打出去：%d' % len(multi))
    print('  我自己的立直次数（在 %d 局里）：%d = %.1f%%'
          % (len(rounds), sum(1 for _, _, r in rounds if r['riichi_mine']),
             100.0 * sum(1 for _, _, r in rounds if r['riichi_mine']) / n))

    # --- 5. 回合数：打得太快/太慢
    turns = [r['turns'] for _, _, r in rounds if r['turns']]
    if turns:
        print('\n【5】节奏')
        print('  我平均摸牌回数 %.2f（越快越可能"早巡就结束"）'
              % (sum(turns) / float(len(turns))))

    # --- 6. Q3：当天有没有代码改动
    print('\n【6】Q3：当天有没有代码改动（排除"改代码才崩"）')
    import datetime
    src = os.path.join(ROOT, '日麻记牌器增强版.py')
    mt = datetime.datetime.fromtimestamp(os.path.getmtime(src))
    print('  主程序 mtime: %s' % mt.strftime('%Y-%m-%d %H:%M:%S'))
    day_dt = datetime.datetime.strptime(DAY, '%Y%m%d')
    changed = day_dt <= mt < day_dt + datetime.timedelta(days=1)
    print('  ⇒ %s' % ('★当天改过主程序★' if changed else '当天**没有**改过主程序（mtime 不在当天）'))
    logp = 'logs/auto_debug_%s.log' % DAY
    if os.path.exists(logp):
        raw = open(logp, encoding='utf-8', errors='replace').read().splitlines()
        tag = Counter()
        for l in raw:
            m = re.match(r'\[[0-9:.]+\] \[([A-Z_]+)\]', l)
            if m:
                tag[m.group(1)] += 1
        print('  当天日志 %d 行，tag: %s' % (len(raw), dict(tag.most_common())))
        guards = [l for l in raw if 'GUARD' in l]
        print('  含 GUARD 的行：%d  %s' % (len(guards), guards[:2]))
        hon = [l for l in raw if re.search(r'我放铳|我荣和|我自摸|🏁', l)]
        print('  含结局标记的行：%d  %s' % (len(hon), hon[:2]))
        ver = Counter(re.findall(r'r57\.\d+', '\n'.join(raw)))
        print('  日志里出现的版本号：%s' % dict(ver.most_common(6)))

    print('\n' + '=' * 78)


if __name__ == '__main__':
    main()

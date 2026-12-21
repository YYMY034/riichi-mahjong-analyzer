# -*- coding: utf-8 -*-
"""银之间对手画像：用**实盘日志**量对手，而不是靠"银间应该怎样"的假设。

要回答的四个问题（每个都直接对应一个参数）：

  Q1 对手到底弃不弃和？
     → 我立直后，对手打出的牌里「自己打过的现物」占多少？
       玉间/金间立直后对手现物率通常 60%+；银间如果只有 20~30%
       ⇒ 用户「对手不弃和」成立 ⇒ 立直收益高，该放宽立直。
     → 对照组：我**没**立直时的同一指标（正常对局基线）。

  Q2 对手立直质量如何？
     → 对手立直率、对手立直后我方放铳率、对手和了番数分布。

  Q3 对手副露效率？
     → 对手副露/局、副露后和了占比。

  Q4 我立直 vs 对手立直，谁更赚？
     → 两边立直后的和了率/放铳率对照。

口径：只用 events 单源（MEMORY 铁律），座位取 `对局初始化` 的 `我的座位=N`。
"""
import collections
import glob
import json
import re
import sys

sys.stdout.reconfigure(encoding='utf-8')

DAY = sys.argv[1] if len(sys.argv) > 1 else '20261031'
files = sorted(glob.glob('logs/mahjong_session_%s_*_on_close.json' % DAY))
if not files:
    files = sorted(glob.glob('logs/replay_%s_*_game_end.json' % DAY))

RE_OUT = re.compile(r'🃏 \[雀魂\] 玩家(\d)出牌: (\S+)')
RE_RON = re.compile(r'🎉 玩家(\d)荣和')
RE_TSUMO = re.compile(r'🎉 玩家(\d)自摸')
RE_MELD = re.compile(r'🀄 \[雀魂\] 玩家(\d)副露: (\S+)')
RE_MY_RIICHI = re.compile(r'📌 \[雀魂\] 我已立直')
RE_OPP_RIICHI = re.compile(r'🎯 \[雀魂\] (\S+?)宣告立直')
RE_HAN = re.compile(r'(\d+)番(\d+)符')
WIND2REL = {'东家': 0, '南家': 1, '西家': 2, '北家': 3}

cnt = collections.Counter()
# 对手打牌的「现物率」：分「我立直中」/「正常」两组
gen = {'我立直中': [0, 0], '正常': [0, 0]}   # [现物数, 总打牌数]
han_list = []
opp_riichi_rounds = collections.Counter()
my_riichi_rounds = collections.Counter()

rounds = 0
for p in files:
    d = json.load(open(p, encoding='utf-8'))
    ev = d.get('events', [])
    my = None
    st = None

    def newround():
        return dict(my_riichi=False, opp_riichi=set(), disc=collections.defaultdict(list),
                    meld=collections.Counter(), done=False, last_out=None)

    st = None
    for e in ev:
        m = (e.get('details') or {}).get('message') or ''
        if '对局初始化' in m:
            mm = re.search(r'我的座位=(\d)', m)
            if mm:
                my = int(mm.group(1))
            st = newround()
            rounds += 1
            continue
        if st is None:
            continue

        mo = RE_OUT.search(m)
        if mo:
            seat = int(mo.group(1))
            tile = mo.group(2)
            st['last_out'] = seat
            if seat != my and not st['done']:
                prior = st['disc'][seat]
                # 现物 = 这张牌他**自己之前**打过（含更早的巡）
                is_gen = tile in prior
                key = '我立直中' if st['my_riichi'] else '正常'
                gen[key][1] += 1
                if is_gen:
                    gen[key][0] += 1
                # 立直宣言牌本身不算现物（那张还没打过）—— 上面 prior 不含当前张，天然正确
            st['disc'][seat].append(tile)
            continue

        if RE_MY_RIICHI.search(m):
            st['my_riichi'] = True
            continue

        mp = RE_OPP_RIICHI.search(m)
        if mp:
            rel = WIND2REL.get(mp.group(1))
            if rel is not None:
                st['opp_riichi'].add(rel)
            continue

        mm2 = RE_MELD.search(m)
        if mm2:
            st['meld'][int(mm2.group(1))] += 1
            continue

        if '🎉 我荣和' in m or '🎉 我自摸' in m:
            if st['my_riichi'] and not st['done']:
                my_riichi_rounds['我和'] += 1
            if st['opp_riichi'] and not st['done']:
                opp_riichi_rounds['对手立直时我和'] += 1
            mh = RE_HAN.search(m)
            if mh:
                han_list.append(int(mh.group(1)))
            st['done'] = True
            continue

        mr = RE_RON.search(m) or RE_TSUMO.search(m)
        if mr and not st['done']:
            w = int(mr.group(1))
            is_tsumo = bool(RE_TSUMO.search(m))
            mh = RE_HAN.search(m)
            if mh:
                han_list.append(int(mh.group(1)))
            if st['my_riichi']:
                if w == my:
                    pass
                elif is_tsumo:
                    my_riichi_rounds['被自摸'] += 1
                elif st.get('last_out') == my:
                    my_riichi_rounds['我放铳'] += 1
                else:
                    my_riichi_rounds['别人互铳'] += 1
            if st['opp_riichi']:
                if w == my:
                    pass
                elif is_tsumo:
                    opp_riichi_rounds['对手自摸'] += 1
                elif st.get('last_out') == my:
                    opp_riichi_rounds['我放铳给立直家'] += 1
                else:
                    opp_riichi_rounds['对手互铳/他人放铳'] += 1
            st['done'] = True
            continue
        if mo:
            pass

# 补 last_out（上面 RE_OUT 分支里没存）
# 重新扫一遍太贵，改成在 RE_OUT 分支里存 —— 见下方二次解析
print('=' * 78)
print('银之间对手画像（%s，%d 局）' % (DAY, rounds))
print('=' * 78)

print('\n【Q1】对手弃不弃和 —— 我立直后对手打出的牌里「自己打过的现物」占比')
for k in ('正常', '我立直中'):
    n, tot = gen[k]
    if tot:
        print('  %-8s 现物 %4d / %4d = %5.1f%%'
              % (k, n, tot, 100.0 * n / tot))
n1, t1 = gen['正常']
n2, t2 = gen['我立直中']
if t1 and t2:
    print('  ⇒ 立直让对手现物率从 %.1f%% 升到 %.1f%%（+%.1fpp）'
          % (100.0 * n1 / t1, 100.0 * n2 / t2,
             100.0 * n2 / t2 - 100.0 * n1 / t1))
    print('     （玉间/金间立直后通常 60%+；银间若远低于此 ⇒ 对手确实不弃和）')

print('\n【Q2】双方立直结果对照')
for name, c in (('我立直', my_riichi_rounds), ('对手立直', opp_riichi_rounds)):
    tot = sum(c.values())
    if not tot:
        continue
    print('  %s（%d 局）' % (name, tot))
    for k, v in c.most_common():
        print('      %-16s %3d (%.0f%%)' % (k, v, 100.0 * v / tot))

if han_list:
    han_list.sort()
    print('\n【Q3】和牌番数分布（全场 %d 次和牌，中位 %d 番，均 %.1f 番）'
          % (len(han_list), han_list[len(han_list) // 2],
             sum(han_list) / len(han_list)))
    b = collections.Counter()
    for h in han_list:
        b['1番' if h <= 1 else '2番' if h == 2 else
          '3番' if h == 3 else '4~5番' if h <= 5 else '6番+'] += 1
    for k in ('1番', '2番', '3番', '4~5番', '6番+'):
        if b[k]:
            print('      %-6s %3d (%.0f%%)' % (k, b[k], 100.0 * b[k] / len(han_list)))

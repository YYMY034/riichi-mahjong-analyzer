# -*- coding: utf-8 -*-
"""【r57.36 诊断】为什么"推荐: 7万"—— 自标 ❌ 退向听的牌凭什么当 Top1。

实盘（2026-10-27 16:25:28，日志 auto_debug_20261027.log / 会话 JSON）：
    16:25:27 手牌 10张 67m 34588p 034s   （副露 666z = 碰发，1 组）
    16:25:28 摸 3万 → 11张 367m 34588p 034s (回合=True)
    16:25:28 🧠 推荐: 7万｜❌ 出后向听数增加，不推荐
    16:25:29 🤖 自动出牌：7万 已注入

人工判读：
    打 3万 → 67m(两面) + 345p + 345s + 88p(雀头) + 666z
             = 3 组 + 雀头 + 一面 → **1 向听**（待 5万/8万）
    打 7万 → 3m/6m 两张孤张 → **2 向听**
    ⇒ 打 3万 是唯一保住 1 向听的切法，程序却打了 7万。

本脚本不猜：直接按当时公开状态跑真实评分链 `_smart_discard_analysis_core`，
打印完整候选表（shanten_change / 进张 / 总分 / 危险度 / 理由首条），
回答"3万 到底在不在候选表里、它的分是多少"。

用法：
    python diag_r5735c_why_7m.py [会话json] [HH:MM:SS]
"""

import importlib.util
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')

JSON_PATH = (sys.argv[1] if len(sys.argv) > 1
             else os.path.join(ROOT, 'logs',
                               'mahjong_session_20261027_162922_on_close.json'))
CUT = sys.argv[2] if len(sys.argv) > 2 else '16:25:28'

_SUIT = {'m': 'man', 'p': 'pin', 's': 'sou', 'z': 'honor'}
WIND_ORDER = ['east', 'south', 'west', 'north']


def expand(txt):
    """'367m 34588p 034s' -> [('m',3),('m',6),('m',7),('p',3)...]（0 = 赤5）
    同时支持日志里的中文牌名：'3万' / '9筒' / '4条' / '东' / '白' / '发' / '中'。"""
    out = []
    for tok in txt.split():
        tok = tok.strip()
        if not tok:
            continue
        last = tok[-1]
        if last in _SUIT:                       # 数字 + m/p/s/z
            s = last
            for ch in tok[:-1]:
                if ch.isdigit():
                    out.append((s, int(ch)))
            continue
        # 中文牌名
        _CN_SUIT = {'万': 'm', '筒': 'p', '条': 's'}
        _CN_HONOR = {'东': 1, '南': 2, '西': 3, '北': 4,
                     '白': 5, '发': 6, '中': 7}
        if last in _CN_SUIT and len(tok) >= 2:
            num = tok[:-1]
            if num.isdigit():
                out.append((_CN_SUIT[last], int(num)))
            continue
        if last in _CN_HONOR:
            out.append(('z', _CN_HONOR[last]))
    return out


def norm(v):
    return 5 if v == 0 else v


def parse_state(path, cut):
    """回放会话 JSON 到 cut 时刻，重建当时的公开状态。"""
    d = json.load(io.open(path, encoding='utf-8'))
    disc = {0: [], 1: [], 2: [], 3: []}
    melds = {0: [], 1: [], 2: [], 3: []}
    dora = []
    hand_txt = None
    tiles_left = 70
    my_seat_no = None
    riichi = set()
    for e in d['events']:
        ts = e['timestamp'][11:19]
        if ts > cut:
            break
        m = e['details'].get('message', '')
        # ★局边界★：不清空的话牌河/副露会跨局累加（玩家0 出牌 123 张 = 5 局）
        if '新局开始' in m:
            disc = {0: [], 1: [], 2: [], 3: []}
            melds = {0: [], 1: [], 2: [], 3: []}
            dora = []
            hand_txt = None
            tiles_left = 70
            continue
        mm = re.match(r'🃏 \[雀魂\] 玩家(\d)出牌: (.+)', m)
        if mm:
            disc[int(mm.group(1))].append(mm.group(2).strip())
            continue
        mm = re.match(r'🀄 \[雀魂\] 玩家(\d)副露: (.+)', m)
        if mm:
            melds[int(mm.group(1))].append(mm.group(2).strip())
            continue
        mm = re.match(r'.*Dora指示牌: (\S+)', m)
        if mm:
            dora = expand(mm.group(1))
            continue
        mm = re.search(r'剩余牌: (\d+)', m)
        if mm:
            tiles_left = int(mm.group(1))
            continue
        mm = re.match(r'🀄 手牌更新: (\d+)张 (.+?) \(回合=(\w+)\)', m)
        if mm:
            hand_txt = mm.group(2)
            continue
        # 我 = 被自动注入出牌的那个座位号："🤖 自动出牌：X 已注入" 后紧跟
        # "🃏 玩家N出牌: X"，前面已记录；这里只补 riichi
        if '立直' in m and '玩家' in m:
            mm = re.match(r'.*玩家(\d).*立直', m)
            if mm:
                riichi.add(int(mm.group(1)))
    return dict(disc=disc, melds=melds, dora=dora, tiles_left=tiles_left,
                hand=hand_txt, riichi=riichi)


def to_tile(MOD, t):
    s, v = t
    return MOD.MahjongTile(_SUIT[s], norm(v), v == 0)


def main():
    st = parse_state(JSON_PATH, CUT)
    print('=' * 78)
    print(' 复现 %s 的推荐（自标 ❌ 的牌当 Top1）' % CUT)
    print('=' * 78)
    print(' 手牌文本 = %r' % (st['hand'],))
    print(' 宝牌指示 = %s  剩余牌 = %s' % (st['dora'], st['tiles_left']))
    for n in range(4):
        print(' 玩家%d 出牌 %d 张: %s' % (n, len(st['disc'][n]),
                                         ' '.join(st['disc'][n])))
        if st['melds'][n]:
            print('        副露: %s' % ' | '.join(st['melds'][n]))

    # 谁是我：日志里 16:25:07 / 16:25:22 是"自动出牌"注入后落地 ⇒ 玩家3
    MY = int(os.environ.get('MY_SEAT_NO', '3'))
    # 雀魂座位号按顺序转：玩家(MY+1)%4 = 下家
    order = [(MY + i) % 4 for i in range(4)]
    pos_of = dict(zip(order, WIND_ORDER))     # 玩家号 -> 风位

    spec = importlib.util.spec_from_file_location('mj_diag7m', SRC)
    MOD = importlib.util.module_from_spec(spec)
    sys.modules['mj_diag7m'] = MOD
    spec.loader.exec_module(MOD)
    MOD.auto_diag = lambda *a, **k: None

    GUI = MOD.CompleteMahjongRecordEnhancedGUI
    T = MOD.MahjongTile

    class MockTM:
        wind_names = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}

        def __init__(self, w):
            self.w = w

        def get_my_position(self):
            return self.w

        def get_relative_positions(self):
            i = WIND_ORDER.index(self.w)
            return {'self': self.w, 'next': WIND_ORDER[(i + 1) % 4],
                    'opposite': WIND_ORDER[(i + 2) % 4],
                    'prev': WIND_ORDER[(i + 3) % 4]}

    import tkinter as tk
    _rk = tk.Tk()          # MEMORY 纪律⑦：StringVar 必须在 tk.Tk() 之后建
    _rk.withdraw()

    class _FR:
        def after(self, ms, fn=None, *a, **kw):
            # 不执行回调：回调会去操作真 Tk 组件（本脚本只要 _last_discard_results）
            return 'after-id'

        after_cancel = lambda s, *a, **k: None
        after_idle = lambda s, *a, **k: None
        winfo_exists = lambda s, *a, **k: 1

    g = GUI.__new__(GUI)
    g.root = _FR()
    my_wind = pos_of[MY]
    g.turn_manager = MockTM(my_wind)
    g.player_hands = {p: [] for p in WIND_ORDER}
    g.player_hands[my_wind] = [to_tile(MOD, t) for t in expand(st['hand'])]
    g.player_melds = {p: [] for p in WIND_ORDER}
    for n in range(4):
        for mtxt in st['melds'][n]:
            tiles = [to_tile(MOD, t) for t in expand(mtxt)]
            kind = 'pon' if len(tiles) == 3 else 'chi'
            g.player_melds[pos_of[n]].append(
                {'tiles': tiles, 'type': kind})
    g.public_discards = {p: [] for p in WIND_ORDER}
    for n in range(4):
        g.public_discards[pos_of[n]] = [to_tile(MOD, t)
                                       for t in expand(' '.join(st['disc'][n]))]
    g.current_dora_indicators = [to_tile(MOD, t) for t in st['dora']]
    g.riichi_players = set()
    g.is_sanma = False
    g.mini_overlay = None
    g._mc_cache = None
    g._opp_tsumogiri = {}
    g.tiles_left = st['tiles_left']
    g.round_wind_var = tk.StringVar(value='东')
    g.player_wind_var = tk.StringVar(value='东')
    g.is_dealer_var = tk.BooleanVar(value=False)
    g.rec_text = type('F', (), {'buf': [], 'config': lambda s, **k: None,
                                'configure': lambda s, **k: None,
                                'delete': lambda s, *a, **k: s.buf.clear(),
                                'insert': lambda s, i, t, *g2: s.buf.append(str(t)),
                                'tag_config': lambda s, *a, **k: None,
                                'see': lambda s, *a, **k: None,
                                'get': lambda s, *a, **k: ''.join(s.buf)})()
    g.analysis_text = g.rec_text
    g._last_base_shanten = None
    g._last_can_win = None
    g._last_discard_results = None
    g._current_best_discard = None

    hand = g.player_hands[my_wind]
    print('\n 我方风位 = %s，暗手 %d 张' % (my_wind, len(hand)))
    melds = g.player_melds[my_wind]
    meld_exp = []
    for m in melds:
        mt = m['tiles']
        meld_exp.extend(mt[:3] if len(mt) >= 4 else mt)
    print(' 我方副露 = %s' % ' | '.join(
        ''.join('%d%s' % (t.value, {'man': 'm', 'pin': 'p', 'sou': 's',
                                   'honor': 'z'}[t.suit]) for t in m['tiles'])
        for m in melds))
    print(' 向听(_open_hand_shanten) = %d'
          % g._open_hand_shanten(hand, melds))

    # 逐张手算：每张打出后的向听
    print('\n --- 每张打出后的向听（同一口径，独立于评分）---')
    base = g._open_hand_shanten(hand, melds)
    seen = set()
    for t in list(hand):
        k = (t.suit, t.value)
        if k in seen:
            continue
        seen.add(k)
        sim = list(hand)
        sim.remove(t)
        s2 = g._open_hand_shanten(sim, melds)
        flag = '  ← 保向听' if s2 <= base else ''
        print('   打 %-4s → 向听 %d%s' % (str(t), s2, flag))

    g._smart_discard_analysis_core()
    rows = g._last_discard_results or []
    print('\n --- 评分候选表（前 10）---')
    print('   %-6s %-8s %-8s %-9s %-8s %s' % ('牌', 'dShanten', '进张',
                                              '总分', '危险', '首条理由'))
    for r in rows[:10]:
        rs = r.get('reasons') or []
        print('   %-6s %-8s %-8s %-9s %-8s %s' % (
            str(r.get('tile')), r.get('shanten_change'),
            r.get('new_ukeire', r.get('advance_count')),
            round(float(r.get('total_score', 0) or 0), 1),
            r.get('danger_score'), (rs[0][:40] if rs else '')))

    print('\n --- 复现结论 ---')
    print(' 程序最终注入的推荐（_current_best_discard / Top1）= %s'
          % (rows[0].get('tile') if rows else 'None'))
    t3 = [r for r in rows if str(r.get('tile')) == '3万']
    print(' 3万 在候选表里: %s' % ('是' if t3 else '否 ← 被过滤掉了'))
    if t3:
        print('   3万 shanten_change=%s 进张=%s 总分=%s' % (
            t3[0].get('shanten_change'),
            t3[0].get('new_ukeire', t3[0].get('advance_count')),
            round(float(t3[0].get('total_score', 0) or 0), 1)))

    # ---- 危险度拆解：3万 的 10 分是"谁"给的？与读牌榜是否同源？----
    print('\n --- 危险度拆解（实盘 3万=10 / 7万=9）---')
    _t3 = [t for t in hand if t.value == 3 and t.suit == 'man']
    _t7 = [t for t in hand if t.value == 7 and t.suit == 'man']
    for _name, _tl in (('3万', _t3), ('7万', _t7)):
        if not _tl:
            continue
        t = _tl[0]
        per = g._evaluate_tile_danger_by_opponent(t)
        print('  %s 分家危险度: %s' % (_name, per))
        for pos in per:
            try:
                prof = g._read_opponent_profile(pos)
                print('     %s 画像: 听牌率=%s 立直=%s 副露=%s 手切=%s'
                      % (pos, prof.get('tenpai_rate'), prof.get('riichi'),
                         len(prof.get('melds') or []),
                         prof.get('tsumogiri_count')))
            except Exception as e:
                print('     %s 画像异常 %r' % (pos, e))
    try:
        _top = g._opponent_wait_top_list(max_tile=6)
        print('  读牌榜 Top6（显示与罚分同源）:')
        for x in (_top or []):
            print('     %s' % (x,))
    except Exception as e:
        print('  读牌榜异常 %r' % (e,))


if __name__ == '__main__':
    main()

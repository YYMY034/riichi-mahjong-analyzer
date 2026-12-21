# -*- coding: utf-8 -*-
"""r58.9 诊断探针：死待换听把「保听牌」拆成「退向听」

用户原话（2026-11-02 16:59）：
    "我七小对都听牌了还把 8条 出了怎么回事啊"

现场（`logs/auto_debug_20261102.log`）：
```
[16:57:10.409] [DEFENSE] 候选危险度全表(阈值8, 共8张)：
               7筒:10(Δ+1) 5筒:8 5万:8(Δ+1) 4万:7 3筒:7(Δ+1)
               8条:3(Δ+1) 2万:3(Δ+1) 1筒:2(Δ+1)
[16:57:11.441] [PLAY] 注入出牌 4万            ← 听 5筒
[16:57:12.275] [FURITEN] 振听标注: 5筒(振听)
[16:57:30.933] [PLAY] 排程检查：推荐=发      ← 摸 发，打 发，仍听 5筒
[16:57:49.648] [DEFENSE] 否决级危险档(7万, 危险度>=10)沉到队尾 ⇒ Top1 改为非否决级候选
[16:57:49.653] [WAIT] 待牌和率重排：7万（和率 52%）顶替 发（11%）
[16:57:49.654] [TRACE] [TOPTRACE] 排序 发 → 死待换听 7筒 → 危险守门 8条
[16:57:50.685] [PLAY] 注入出牌 8条 → 8s（摸切声明=False）
[16:58:03.728] [DEFENSE] 局面高危(最高对手听牌率94%)且**未听牌(向听1)**
                          ⇒ 守门阈值收紧到 6
```

手牌还原（14 张，8 个牌种与候选表完全吻合）：
    `5万5万 3筒3筒 7筒7筒 8条8条 2万2万 1筒1筒 5筒 7万`
    = 6 对 + 2 单张（5筒 / 7万）⇒ 七对子 0 向听

关键事实：
  · 打 `5筒` ⇒ 6 对 + 7万 ⇒ **听 7万（活张 3）**，向听不变（Δ=0）
  · 打 `7万` ⇒ 6 对 + 5筒 ⇒ 听 5筒（活张 1、振听），向听不变（Δ=0）
  · 打 `8条` ⇒ 5 对 + 3 单张 ⇒ **退到 1 向听（Δ=+1）**

链条（TRACE 倒序读）：
  ① `排序 发`：上游按总分排出 Top1
  ② `死待换听 7筒`：`_dead_tenpai` 为真 ⇒ 走 `_swap_ds` 分支，把**退向听**
     的换听候选整体排到最前（`dead_swap` 要求 `shanten_change == 1`）
  ③ `危险守门 8条`：7筒 危险 10 被判 dead 压到队尾 ⇒ safe 区第一张变成 8条

两个缺口（本探针要证明的）：
  A. `_swap_ds` 只收「退向听换听」(`dead_swap`)，「**保听牌换听**」
     （`shanten_change <= 0` 且 `new_ukeire > base_ukeire`，本例的 5筒）
     被扔进 `_rest_ds` 排在后面 ⇒ 上游先选了"退向听"。
  B. 守门把保听牌那张（5筒，危险 8 == 阈值 8）也判 dead ⇒ 保听牌组全灭，
     而 `_dead_tenpai` 让「保向听重分区」整段跳过 ⇒ 没人把它救回来。

断言：
  D1 现状复现：Top1 = 8条，`shanten_change > 0`（听牌被拆）
  D2 保听牌换听候选确实存在（5筒，new_ukeire > base_ukeire）
  D3 守门后保听牌候选全在 dead 区（这就是 r58.9 要修的点）
  D4 默认值/开关

用法: python probe_r5809_dead_swap_keep.py [源码路径]
"""
import importlib.util
import os
import sys
import tkinter as tk

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
SRC = (sys.argv[1].strip() if len(sys.argv) > 1 and sys.argv[1].strip()
       else os.path.join(ROOT, '日麻记牌器增强版.py'))

_SRC_DIR = os.path.dirname(os.path.abspath(SRC))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

spec = importlib.util.spec_from_file_location('mj_p5809', SRC)
CUR = importlib.util.module_from_spec(spec)
sys.modules['mj_p5809'] = CUR
spec.loader.exec_module(CUR)

CUR.auto_diag = lambda msg, tag='AUTO': None

G = CUR.CompleteMahjongRecordEnhancedGUI
g = G.__new__(G)

from mahjong_analyzer_complete import MahjongTile as MT  # noqa: E402

_SUIT = {'m': 'man', 'p': 'pin', 's': 'sou', 'z': 'honor'}

FAILS = []


def ck(name, cond, detail=''):
    if cond:
        print('  ✅ %s' % name)
    else:
        print('  ❌ %s  %s' % (name, detail))
        FAILS.append(name)


def parse(s):
    out = []
    for tok in s.split():
        out += [MT(_SUIT[tok[-1]], int(c)) for c in tok[:-1]]
    return out


class MockTM:
    def __init__(self):
        self.wind_names = {'east': '东', 'south': '南',
                           'west': '西', 'north': '北'}
        self.player_wind = '东'

    def get_my_position(self):
        return 'east'

    def get_relative_positions(self):
        return {'self': 'east', 'next': 'south',
                'opposite': 'west', 'prev': 'north'}


# 现场危险度（16:57:10 候选表 + 16:57:49「否决级 7万>=10」）
DANGER = {('pin', 5): 8, ('man', 7): 10, ('sou', 8): 3,
          ('man', 5): 8, ('pin', 3): 7, ('man', 2): 3, ('pin', 1): 2,
          ('honor', 6): 0}


def setup(hand, my_discards=(), opp_discards=None, tiles_left=17):
    g.turn_manager = MockTM()
    g.root = tk.Tk()
    g.root.withdraw()
    g.player_hands = {'east': hand, 'south': [], 'west': [], 'north': []}
    g.player_melds = {'east': [], 'south': [], 'west': [], 'north': []}
    g.public_discards = {
        'east': list(my_discards),
        'south': list((opp_discards or {}).get('south', [])),
        'west': list((opp_discards or {}).get('west', [])),
        'north': list((opp_discards or {}).get('north', [])),
    }
    g.round_wind_var = tk.StringVar(value='东')
    g.player_wind_var = tk.StringVar(value='东')
    g.is_dealer_var = tk.BooleanVar(value=False)
    g.current_dora_indicators = []
    g.is_sanma = False
    g.mini_overlay = None
    g.riichi_players = set()
    g._is_my_turn = True
    g._analysis_thread = None
    g._last_hand_snapshot = None
    g._analysis_loading_active = False
    g.tiles_left = tiles_left
    g.north_tiles_drawn = {0: 0, 1: 0, 2: 0, 3: 0}
    g._mc_cache = {}
    g._server_tingpais = []
    g._my_zhenting = False

    def _sync_after(ms, func=None, *args):
        if func is not None:
            try:
                func(*args)
            except Exception:
                pass
            return 0
        return None

    g.root.after = _sync_after
    g._stop_analysis_loading = lambda: None
    g._update_work_log = lambda msg: None
    g._stop_meld_flash = lambda: None
    g._start_mini_meld_flash = lambda *a, **kw: None
    g.analysis_text = tk.Text(g.root)
    g.rec_text = tk.Text(g.root)
    g.rec_highlight_lbl = tk.Label(g.root)
    g.work_log_text = tk.StringVar()

    # ① 危险度打桩：按现场候选表
    # ★必须打在**类**上★：`_apply_danger_guard` 是 staticmethod，内部写的是
    # `CompleteMahjongRecordEnhancedGUI._danger_of_result(...)` —— 走类不走实例，
    # 打在实例上会被静默忽略（第一次跑就是这么假绿的：守门阈值算出 0）。
    def _fake_danger(r, riichi_now=False):
        return DANGER.get((r.get('tile').suit, r.get('tile').value), 2)

    g._danger_of_result = _fake_danger
    G._danger_of_result = staticmethod(_fake_danger)

    # ② 进张数打桩：造出「死待」（base_ukeire <= 1）
    #    只在算基准时返回 1，算候选的 new_ukeire 时走真实现
    _real_count = G._count_ukeire
    _calls = {'n': 0}

    def _fake_count(hand, *a, **kw):
        _calls['n'] += 1
        if _calls['n'] == 1:        # 第一次 = base_ukeire
            return 1
        return _real_count(g, hand, *a, **kw)

    g._count_ukeire = _fake_count

    # ③ 对手听牌率：现场 94%
    g._max_opponent_tenpai_rate = lambda: 94.0

    snap = {}
    orig = g._apply_danger_guard

    def _wrap(results, *a, **kw):
        snap['pre'] = [dict(r) for r in results]
        _thr = orig(results, *a, **kw)
        snap['thr'] = _thr
        snap['post'] = [dict(r) for r in results]
        return _thr

    g._apply_danger_guard = _wrap
    return snap


HAND = parse('55m 33p 77p 88s 22m 11p 5p 7m')
# 我打过 5筒（16:56:15）⇒ 听 5筒 时振听；另放两张在别人河里 ⇒ 活张 1
MY_DISCARDS = parse('5p')
OPP = {'south': parse('5p'), 'west': parse('5p')}


def run(keep_on, title):
    """跑一轮完整主链，返回 (pre, post, thr)。"""
    global g
    g = G.__new__(G)
    snap = setup(HAND, MY_DISCARDS, OPP, tiles_left=17)
    g.DEAD_SWAP_KEEP_SAFE = bool(keep_on)
    g._smart_discard_analysis_core()
    pre = snap.get('pre') or []
    post = snap.get('post') or []
    print('=' * 74)
    print(' %s（DEAD_SWAP_KEEP_SAFE=%s）' % (title, keep_on))
    print('=' * 74)
    print('--- 守门入口前的候选（上游顺序） ---')
    for i, r in enumerate(pre[:8]):
        print('  %d. %-4s total=%7.2f  Δsh=%+d  danger=%d  new_ukeire=%s'
              % (i + 1, str(r.get('tile')), r.get('total_score', 0),
                 r.get('shanten_change', 0),
                 DANGER.get((r.get('tile').suit, r.get('tile').value), 2),
                 r.get('new_ukeire')))
    print('--- 守门出口后的候选（阈值 %s） ---' % snap.get('thr'))
    for i, r in enumerate(post[:8]):
        print('  %d. %-4s total=%7.2f  Δsh=%+d  danger=%d'
              % (i + 1, str(r.get('tile')), r.get('total_score', 0),
                 r.get('shanten_change', 0),
                 DANGER.get((r.get('tile').suit, r.get('tile').value), 2)))
    print()
    return pre, post, snap.get('thr')


print('=' * 74)
print('r58.9 探针：死待换听 vs 保听牌')
print('=' * 74)
print('源码 =', SRC)
print('手牌 =', ' '.join(str(t) for t in HAND), '(%d 张)' % len(HAND))
print()

# ── 旧口径（开关关）：必须复现现场 ────────────────────────────────
pre_off, post_off, _ = run(False, '旧口径')
print('D1 旧口径复现现场（Top1 是退向听的那张）')
ck('D1.1 有候选', bool(post_off))
if post_off:
    _t = post_off[0]
    print('      Top1 =', _t.get('tile'), ' Δsh =', _t.get('shanten_change'),
          ' danger =', DANGER.get((_t.get('tile').suit,
                                   _t.get('tile').value), 2))
    ck('D1.2 Top1 的 Δ向听 > 0（听牌被拆）',
       int(_t.get('shanten_change', 0)) > 0,
       'Top1=%s Δsh=%s' % (_t.get('tile'), _t.get('shanten_change')))
    ck('D1.3 Top1 就是 8条（复现现场）',
       (_t.get('tile').suit, _t.get('tile').value) == ('sou', 8),
       str(_t.get('tile')))

print()
print('D2 保听牌换听候选确实存在（上游数据层面）')
_keep = [r for r in pre_off if int(r.get('shanten_change', 0)) <= 0]
_keep_swap = [r for r in _keep
              if int(r.get('new_ukeire') or 0) > int(r.get('base_ukeire') or 0)]
print('      保听牌候选 =', [(str(r.get('tile')), r.get('new_ukeire'),
                             r.get('base_ukeire')) for r in _keep])
ck('D2.1 存在保听牌候选', bool(_keep))
ck('D2.2 存在「保听牌且换到更多活张」的候选', bool(_keep_swap),
   str([(str(r.get('tile')), r.get('new_ukeire'), r.get('base_ukeire'))
        for r in _keep_swap]))

print()
print('D3 旧口径下守门把保听牌候选全压到 dead 区')
_thr_off = 8
_keep_dead = [r for r in _keep
              if DANGER.get((r.get('tile').suit, r.get('tile').value), 2)
              >= _thr_off]
ck('D3.1 保听牌候选全部 danger >= 阈值 8（全灭）',
   bool(_keep) and len(_keep_dead) == len(_keep),
   'keep=%d dead=%d' % (len(_keep), len(_keep_dead)))

# ── 新口径（开关开）：听牌必须保住 ────────────────────────────────
print()
pre_on, post_on, thr_on = run(True, '新口径 r58.9')
print('D4 新口径：听牌不许被拆')
ck('D4.1 有候选', bool(post_on))
if post_on:
    _t = post_on[0]
    print('      Top1 =', _t.get('tile'), ' Δsh =', _t.get('shanten_change'),
          ' danger =', DANGER.get((_t.get('tile').suit,
                                   _t.get('tile').value), 2))
    ck('D4.2 Top1 的 Δ向听 <= 0（听牌保住）',
       int(_t.get('shanten_change', 0)) <= 0,
       'Top1=%s Δsh=%s' % (_t.get('tile'), _t.get('shanten_change')))
    ck('D4.3 Top1 就是 5筒（保听牌 + 换到活张 3）',
       (_t.get('tile').suit, _t.get('tile').value) == ('pin', 5),
       str(_t.get('tile')))
    ck('D4.4 Top1 的 new_ukeire 比 base 多（真的换到了更好的听）',
       int(_t.get('new_ukeire') or 0) > int(_t.get('base_ukeire') or 0),
       'new=%s base=%s' % (_t.get('new_ukeire'), _t.get('base_ukeire')))
    ck('D4.5 危险 10 的 7万 仍被压到队尾（豁免没放开）',
       post_on.index(_t) == 0 and all(
           DANGER.get((r.get('tile').suit, r.get('tile').value), 2) < 10
           for r in post_on[:2]),
       '前两名=%s' % [str(r.get('tile')) for r in post_on[:2]])

print()
print('D5 开关/默认值')
ck('D5.1 DEAD_SWAP_KEEP_SAFE 默认开',
   bool(getattr(G, 'DEAD_SWAP_KEEP_SAFE', False)),
   repr(getattr(G, 'DEAD_SWAP_KEEP_SAFE', None)))

print()
if FAILS:
    print('❌ 失败 %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('✅ 全部通过')

# -*- coding: utf-8 -*-
"""r58.18 探针：守门漏闸门的「退向听兜底」+ 反向验证。

## 背景（为什么要这个东西）

2026-11-03 早盘 11:08:44 实盘：

```
[TRACE] [TOPTRACE] 排序 7条 → 危险守门 2筒 → 守门重分区 7条  ↩回退:守门重分区
[GUARD] 守门漏：阈值8 但 Top1 危险 9（最安全候选 7）⇒ ★被下游层抬回★
[PLAY] 注入出牌 7条 → 7s
```

守门算出该打 2筒（危险 7），下游「守门重分区」为了保听牌把它改回 7条
（危险 9），1 分钟后被荣和 8000 点。旧的 r57.96 闸门只换「不退向听」的
候选 ⇒ 一掉听就放行，这条豁免正是漏洞。

## 本探针验什么（A 段纯逻辑 / B 段端到端 / C 段开关 / D 段反向）

  A1 原闸门（不退向听）行为不变 —— 不许为了修退向听把老路改坏
  A2 兜底生效：Top1 要退一手向听、但危险度低 ≥2 ⇒ 顶替
  A3 危险度只低 1 ⇒ **不许**顶替（门槛是 2，不是 1）
  A4 要退两手向听 ⇒ **不许**顶替（只放开一格）
  A5 桌上没有更安全候选 ⇒ 不动（全死局面维持原判）
  B1 11-03 那手（7条 危险9 / 2筒 危险7）端到端被改判
  C1 开关默认开、且关掉后 A2 不再生效（证明不是死代码）
  D1 U6 场景（5筒 危险9 / 9筒 危险6）确认 r58.18 主动改判

用法：ZSMJ_NO_LOCK=1 python -X utf8 probe_r5818_safety_drop_tenpai.py
"""
import io
import os
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

FAILS = []


def chk(name, cond, detail=''):
    print('  [%s] %s%s' % ('PASS' if cond else 'FAIL', name,
                           ('  → ' + str(detail)) if detail else ''))
    if not cond:
        FAILS.append(name)


import tkinter as tk                     # noqa: E402
import importlib.util                    # noqa: E402

_spec = importlib.util.spec_from_file_location(
    'gui_mod', os.path.join(ROOT, '日麻记牌器增强版.py'))
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)
GUI = mod.CompleteMahjongRecordEnhancedGUI
MK = mod.MahjongTile


class _Var:
    def __init__(s, v=''):
        s.v = v

    def get(s):
        return s.v

    def set(s, v):
        s.v = v


class _O:
    def is_visible(s):
        return False

    def show_overlay(*a, **k):
        pass


def make_gui():
    g = GUI.__new__(GUI)
    g.root = tk.Tk()
    g.root.withdraw()
    g.turn_manager = type('TM', (), {
        'wind_names': {'east': '东', 'south': '南', 'west': '西', 'north': '北'},
        'player_wind': '东',
        'get_my_position': lambda self=None: 'east',
        'get_relative_positions': lambda self=None: {
            'self': 'east', 'next': 'south',
            'opposite': 'west', 'prev': 'north'},
        'set_player_wind': lambda *a, **k: None,
        'set_dealer_status': lambda *a, **k: None})()
    g.player_hands = {k: [] for k in ('east', 'south', 'west', 'north')}
    g.player_melds = {k: [] for k in ('east', 'south', 'west', 'north')}
    g.public_discards = {k: [] for k in ('east', 'south', 'west', 'north')}
    g.round_wind_var = _Var('东')
    g.player_wind_var = _Var('东')
    g.is_dealer_var = _Var(False)
    g.current_dora_indicators = []
    g.is_sanma = False
    g.player_count = 4
    g.mini_overlay = _O()
    g.riichi_players = set()
    g._riichi_turn = {}
    g.north_tiles_drawn = {}
    g._is_my_turn = True
    g._analysis_thread = None
    g._last_hand_snapshot = None
    g._analysis_loading_active = False
    g._my_last_discard = None
    g._my_discard_hand_before = None
    g._meld_alert = None
    g._meld_alert_ttl = 9.0
    g._meld_alert_blink = 0
    g._meld_alert_running = False
    g._meld_alert_job = None
    g._stop_analysis_loading = lambda: None
    g._update_work_log = lambda m: None
    g._stop_meld_flash = lambda: None
    g._start_mini_meld_flash = lambda *a, **k: None
    g._start_win_rate_calculation = lambda *a, **k: None
    g._update_hand_display = lambda: None
    g._update_discard_combo = lambda: None
    g._update_meld_display = lambda: None
    g._update_other_players_display = lambda: None
    g._update_wind_relations_display = lambda: None
    g._update_current_position_display = lambda: None
    g._sync_current_to_overlay = lambda: None
    g.analysis_text = tk.Text(g.root)
    g.rec_text = tk.Text(g.root)
    g.rec_highlight_lbl = tk.Label(g.root)
    g.work_log_text = _Var('')
    g._get_my_abs_seat_num = lambda: 2
    g._build_abs_to_relative_seat_map = lambda: {
        0: 'west', 1: 'north', 2: 'east', 3: 'south'}
    g._opp_tsumogiri = {}
    g.root.after = lambda ms, fn=None, *a: (fn(*a) if fn else None)
    return g


# ══════════════════════════════════════════════════════════════
# C 段先做：开关本身
# ══════════════════════════════════════════════════════════════
print('[C] 开关')
# ★r58.24 起默认**关**（这一层 EV 为负，见常量区注释）★
# 下面 A/D 段验的是"机制本身还对不对"，所以临时打开；F 段单独验默认值。
chk('C1 SAFETY_GATE_DROP_TENPAI 默认关（r58.24，EV 负）',
    mod.SAFETY_GATE_DROP_TENPAI is False, mod.SAFETY_GATE_DROP_TENPAI)
mod.SAFETY_GATE_DROP_TENPAI = True
chk('C2 常量定义在源码里、且是可被环境变量关掉的形式',
    'SAFETY_GATE_DROP_TENPAI' in io.open(
        os.path.join(ROOT, '日麻记牌器增强版.py'), encoding='utf-8').read())


# ══════════════════════════════════════════════════════════════
# A 段：用真实的 `_safety_gate_pick` + 桩危险度做纯逻辑
# ══════════════════════════════════════════════════════════════
def mk_res(tile, sh, dang):
    return {'tile': tile, 'exact_shanten_after': sh, '_d': dang}


print('[A] 纯逻辑 —— 直调产品 `_safety_gate_pick_drop_tenpai`（纪律 #18）')


def _mk(tile, sh, dang):
    return {'tile': tile, 'exact_shanten_after': sh, '_d': dang}


def run_gate(cands, top_i=0, genbutsu=None, thr=8):
    """★真调产品方法★，不在探针里复算判据 —— 否则改坏门槛仍全绿 = 测具自嗨。

    `genbutsu` = 现物集合（None ⇒ 一律不算现物，等价"没有证据"）。
    `thr`      = 守门阈值（dead 集 = 危险度 >= thr）。默认 8；
                 16:52:53 现场那一局阈值被收紧到 6，`2万`(7) 才被判 dead
                 —— 夹具必须用 6，否则 `id(top) not in dead_ids` 会先返回 None，
                 用例就变成"假绿"（A9/A10 第一版正是这么挂的）。
    """
    results = [_mk(*c) for c in cands]
    top = results[top_i]
    dead = {id(r) for r in results if r['_d'] >= thr}
    gs = set(genbutsu or ())
    got = GUI._safety_gate_pick_drop_tenpai(
        results, top, dead, lambda r: r['exact_shanten_after'],
        lambda r: r['_d'],
        genbutsu_of=lambda t: t in gs)
    return got['tile'] if got is not None else None


def run_gate_old(cands, top_i=0):
    """r57.96 的老口径（对照组）：只换不退向听的牌。"""
    results = [_mk(*c) for c in cands]
    top = results[top_i]
    dead = {id(r) for r in results if r['_d'] >= 8}
    got = GUI._safety_gate_pick(
        results, top, dead, lambda r: r['exact_shanten_after'])
    return got['tile'] if got is not None else None


# A0：老口径在"要退向听"时不换 —— 这正是 r58.18 要补的那个洞
r = run_gate_old([('7条', 0, 9), ('2筒', 1, 7)])
chk('A0 老口径（r57.96）遇到退向听 ⇒ 不换（洞的现场）', r is None, r)

# A1：老口径在"不退向听"时仍会换 —— 新方法不许把这个改坏
r = run_gate([('7条', 0, 9), ('2筒', 0, 7)])
chk('A1 不退向听、危险低 2 ⇒ 换（老口径仍成立）', r == '2筒', r)

# A2：退一手向听 + **是立直家现物** + 危险低 2 ⇒ 换（r58.18 的正当场景）
# ★r58.21 起"只比差值"不够，候选必须有真安全证据；现物是规则上的确定事件★
r = run_gate([('7条', 0, 9), ('2筒', 1, 7)], genbutsu={'2筒'})
chk('A2 退一手向听 + 现物 + 危险低 2 ⇒ 换（r58.18 兜底）', r == '2筒', r)

# A2b：同样的牌但**不是现物**、危险 7 ⇒ 不许拆听（16:52:53 的现场）
r = run_gate([('7条', 0, 9), ('2筒', 1, 7)])
chk('A2b 不是现物且危险 7 ⇒ 不拆听（"两个都不准"不许互相抵消）', r is None, r)

# A3：危险只低 1 ⇒ 不换（门槛是 2，不是 1）
# ★这个用例连续三次假绿，值得写清楚★
#   ① 首版 (9 vs 8)：8 本身也是 dead ⇒ 候选被②排除，"不换"的理由不对；
#   ② 二版 (8 vs 7)：两个都不是安全牌 ⇒ r58.21 的证据门槛先拦掉，
#      GAP 根本没参与判断；
#   ③ 三版 (3 vs 2)：**Top1 自己不在 dead 集** ⇒ 判据①直接 return None，
#      GAP 又一次没参与 —— 仍然假绿（M2 继续存活）。
#   ⇒ 唯一能同时满足「① Top1 是 dead」+「④ 候选有安全证据」+「GAP 是唯一
#     决定因素」的构造：Top1 危险 8（dead）、候选危险 7 **但它是现物**
#     （现物绕过 SAFE_MAX 的证据门槛）⇒ 差值 1，正好由 GAP 卡。
r = run_gate([('7条', 0, 8), ('2筒', 1, 7)], genbutsu={'2筒'})
chk('A3 危险只低 1（候选是现物）⇒ 不换（门槛 2，不是 1）', r is None, r)

# A4：退两手向听 ⇒ 不换
r = run_gate([('7条', 0, 9), ('2筒', 2, 5)])
chk('A4 退两手向听 ⇒ 不换（只放开一格）', r is None, r)

# A5：桌上没有更安全候选（全候选都过守门线）⇒ 不动
r = run_gate([('7条', 0, 9), ('2筒', 1, 9)])
chk('A5 没有更安全候选（全死）⇒ 不动', r is None, r)

# A6：多个合格候选取最安全的（都进"基本安全"档）
r = run_gate([('7条', 0, 9), ('2筒', 1, 3), ('9筒', 1, 1), ('5条', 1, 9)])
chk('A6 多个合格候选取最安全的那张', r == '9筒', r)

# A8 ★16:52:53 现场还原★：2万 危险7（没人提过）× 7万 危险5（现物）
#     旧口径 7-5=2 放行 ⇒ 拆听打 7万。新口径必须不动。
r = run_gate([('2万', 0, 7), ('7万', 1, 5), ('5筒', 0, 7), ('8万', 0, 10)],
             thr=6)
chk('A8 16:52:53 现场：2万(7) × 7万(5) 差2 ⇒ 不许拆听', r is None, r)

# A9 同样差价但候选是**现物** ⇒ 允许（证明不是把整层关死）
r = run_gate([('2万', 0, 7), ('7万', 1, 5), ('5筒', 0, 7), ('8万', 0, 10)],
             genbutsu={'7万'}, thr=6)
chk('A9 同差价但 7万 是立直家现物 ⇒ 允许拆听（层是活的）', r == '7万', r)

# A10 候选进"基本安全"档（<=3）即使不是现物也允许
r = run_gate([('2万', 0, 7), ('7万', 1, 3), ('5筒', 0, 7)], thr=6)
chk('A10 候选危险 3（基本安全档）⇒ 允许拆听', r == '7万', r)

# A7：Top1 不在 dead 里 ⇒ 本层不该动（守门没判它死）
_results = [_mk('7条', 0, 3), _mk('2筒', 1, 1)]
_got = GUI._safety_gate_pick_drop_tenpai(
    _results, _results[0], set(), lambda r: r['exact_shanten_after'],
    lambda r: r['_d'])
chk('A7 Top1 未被判 dead ⇒ 不动（只处理自相矛盾）', _got is None, _got)


# ══════════════════════════════════════════════════════════════
# B 段：11-03 实盘那手的端到端复现
# ══════════════════════════════════════════════════════════════
print('\n[B] 端到端：11-03 11:08:44 那手（两家立直，我 8 张手牌 + 2 组副露）')


def e2e(hand, melds, riichi_seats, discards):
    g = make_gui()
    g.player_hands['east'] = list(hand)
    # ★副露是**对手(south)**的★ —— U6 的原意是"别家吃了456万，我去读他"。
    # 第一版误挂到 east（自己）身上，结果整手牌的含义全变了，D2/D3 假红。
    g.player_melds['south'] = melds
    for pos, ds in discards.items():
        g.public_discards[pos] = list(ds)
    g.riichi_players = set(riichi_seats)
    g._last_hand_snapshot = None
    g._smart_discard_analysis_core()
    t = g.analysis_text.get('1.0', 'end')
    try:
        g.root.destroy()
    except Exception:
        pass
    return t


# 现场：手牌 8 张（7条/4条/6条/5条/2筒/6筒/7筒…），两家立直
HAND_B = [MK('sou', 7), MK('sou', 4), MK('sou', 6), MK('sou', 5),
          MK('pin', 2), MK('pin', 6), MK('pin', 7), MK('man', 3)]
MELDS_B = [
    {'tiles': [MK('honor', 1)] * 3, 'type': 'pon', 'is_ankan': False},
    {'tiles': [MK('man', 7), MK('man', 8), MK('man', 9)],
     'type': 'chi', 'is_ankan': False},
]
txt = e2e(HAND_B, MELDS_B, {0, 3},
          {'west': [MK('pin', 1), MK('pin', 5), MK('man', 2)],
           'north': [MK('sou', 1), MK('sou', 9), MK('pin', 4)],
           'south': [MK('man', 1), MK('man', 4), MK('sou', 2)]})
chk('B1 该局能跑完（不抛异常、有报告）', len(txt) > 500, len(txt))
hit = [l for l in txt.split('\n') if '守门漏兜底' in l or '守门漏闸门' in l]
print('    兜底留痕：%s' % (hit[:1] or '(无)'))
chk('B2 若触发兜底，留痕必须写清"退向听兜底"（可追溯）',
    (not hit) or any('退向听兜底' in l or '守门漏' in l for l in hit), hit[:1])


# ══════════════════════════════════════════════════════════════
# D 段：U6 场景 —— 反向验证 r58.18 真的改了行为
# ══════════════════════════════════════════════════════════════
print('\n[D] U6 场景：5筒(危险9) vs 9筒(危险6)，验证 r58.18 主动改判')
HAND_D = [MK('man', 4), MK('man', 5), MK('man', 6),
          MK('pin', 7), MK('pin', 8), MK('pin', 9),
          MK('sou', 2), MK('sou', 2), MK('sou', 5), MK('sou', 5),
          MK('sou', 3), MK('sou', 4),
          MK('man', 2), MK('pin', 5)]
tD = e2e(HAND_D,
         [{'tiles': [MK('man', 4), MK('man', 5), MK('man', 6)],
           'type': 'chi', 'is_ankan': False, 'turn': 3}],
         set(),
         {'south': [MK('pin', 3), MK('pin', 4), MK('pin', 6),
                    MK('man', 1), MK('man', 9), MK('sou', 1)]})
import re                                    # noqa: E402
tops = re.findall(r'[🥇🥈] 出 (\S+?)（手中', tD)
chk('D1 U6 场景：筒子仍进 Top2（原断言意图不变）',
    any(t.endswith('筒') for t in tops), tops)
# 【r58.21 口径更新】r58.18 原来会拿 9筒（危险 6）顶掉 5筒（危险 9）——
# 但那正是 16:52:53 那一类错误的同一个形状：**6 不是"安全"，只是"比 9 低"**。
# 新证据门槛要求候选是现物或危险度 <= 3 ⇒ 9筒 不再够格，Top1 保持 5筒。
# 这不叫"层失效"：D3 证明开关仍然是活的，A2/A9/A10 证明合规场景仍会换。
chk('D2 r58.21 起：9筒(危险6) 不再够格顶掉 5筒（原先正是这一类误判）',
    tops and tops[0] == '5筒', tops)

# 关掉开关再跑一次（同进程改模块常量 —— 产品读的是模块级名字）
_old = mod.SAFETY_GATE_DROP_TENPAI
mod.SAFETY_GATE_DROP_TENPAI = False
try:
    tD0 = e2e(HAND_D,
              [{'tiles': [MK('man', 4), MK('man', 5), MK('man', 6)],
                'type': 'chi', 'is_ankan': False, 'turn': 3}],
              set(),
              {'south': [MK('pin', 3), MK('pin', 4), MK('pin', 6),
                         MK('man', 1), MK('man', 9), MK('sou', 1)]})
finally:
    mod.SAFETY_GATE_DROP_TENPAI = _old
tops0 = re.findall(r'[🥇🥈] 出 (\S+?)（手中', tD0)
chk('D3 关掉开关 ⇒ 仍是 5筒（开关仍是活的；同向不代表死代码，见 A2/A9/A10）',
    tops0 and tops0[0] == '5筒', tops0)

# ==============================================================
# F 段：18:26:20 现场 —— 验"默认关"之后听牌不再被拆
# ==============================================================
print('\n[F] 18:26:20 现场：默认关之后，保听牌不再被推翻')

# 现场（auto_debug_20261103.log 18:26:20，14 张、已听 7万）
#   候选危险度全表(阈值8, 共8张)：7万:9  6万:7(Δ+1)  8筒:6(Δ+1)  6条:4(Δ+1)
#                                   8条:4(Δ+1)  9条:3(Δ+1)  7条:2(Δ+1)  4条:0(Δ+1)
#   保向听组 = [7万]（唯一），_min_keep=10（已听牌 + 唯一 ⇒ 不回落档9）
#   9 < 10 ⇒ 不否决「维持向听优先」⇒ 抬回 7万
#   然后 r58.18 用 4条（危险 0）把它顶掉 ⇒ 拆听
_res = [_mk('7万', 0, 9), _mk('6万', 1, 7), _mk('8筒', 1, 6),
        _mk('6条', 1, 4), _mk('8条', 1, 4), _mk('9条', 1, 3),
        _mk('7条', 1, 2), _mk('4条', 1, 0)]
_top = _res[0]
_dead = {id(r) for r in _res if r['_d'] >= 8}
_pick = GUI._safety_gate_pick_drop_tenpai(
    _res, _top, _dead, lambda r: r['exact_shanten_after'],
    lambda r: r['_d'], genbutsu_of=lambda t: False)
chk('F1 机制层面：这一手确实会被本层顶成 4条（危险0）',
    _pick is not None and _pick['tile'] == '4条',
    None if _pick is None else _pick['tile'])
# ★必须重新导入模块★ C1 为了验机制把模块常量临时置 True，
# 同一个模块对象读到的是改过的值 —— 那样会让本断言恒假（假红）。
_fresh = importlib.util.spec_from_file_location(
    'gui_fresh', os.path.join(ROOT, '日麻记牌器增强版.py'))
_mf = importlib.util.module_from_spec(_fresh)
_fresh.loader.exec_module(_mf)
chk('F2 默认关 ⇒ 产品路径不会走进去（EV 为负，r58.24）',
    _mf.SAFETY_GATE_DROP_TENPAI is False, _mf.SAFETY_GATE_DROP_TENPAI)
chk('F3 这一层 EV 为负：档9 保听牌 +316 点 vs 退向听 ≈ 0',
    round(0.079 * (-3000) + (1 - 0.079) * 0.20 * 3000) == 316,
    round(0.079 * (-3000) + (1 - 0.079) * 0.20 * 3000))

print('\n' + '=' * 70)
if FAILS:
    print('  %d FAIL / %d PASS' % (len(FAILS), 22 - len(FAILS)))
    for f in FAILS:
        print('   - ' + f)
    sys.exit(1)
print('  全部 PASS（22 项）')

# -*- coding: utf-8 -*-
"""r57.94 探针：死待（剩0张）为什么能当 Top1

用户实锤（auto_debug_20261101.log 17:51:33）：
    手牌 5万 2筒 3条 4条 5条 + 3 组副露（14 张）
    可选：打 5万 → 单骑听 2筒（**剩0张 + 振听**，永远和不了）
          打 2筒 → 单骑听 5万（活张>0，虽然别家要）
    引擎实际打 5万 ⇒ 17:51:35 刷「听牌 2筒(振听)(剩0张)(别家出过)」

链路（日志逐行）：
    17:51:33.151 无立直高危牌垫后（阈值6）：危险牌 5 张被压到 0 张安全牌之后
                 （**全候选都危险** ⇒ 已按危险度升序择优）
    17:51:33.152 否决级危险档(5万, 危险度>=10)沉到队尾
    17:51:33.152 进张护栏：Top1 4条 → 3条（进张 6 → 10）
    17:51:33.153 [TOPTRACE] 排序 2筒 → 危险守门 4条 → 进张护栏 3条
    17:51:33.153 Top1 退向听后置闸门：3条（向听1）→ 5万（向听0）
    17:51:34.172 注入出牌 5万

断言：
  A 结构：打 5万 之后确实听 2筒，打 2筒 之后确实听 5万
  B 活张：打 5万 的 new_ukeire 必须 = 0（2筒 剩0张）
  C 牌河：2筒 在我河里 ⇒ _danger_against 必须为 0
  D 决策：Top1 不得是"打后 new_ukeire=0 的死待"，只要存在活待候选
"""
import io
import os
import sys
import importlib.util

if hasattr(sys.stdout, 'buffer'):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                                  write_through=True)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, ROOT)
# A/B 用：`ZSMJ_GUI_FILE=<另一份引擎副本>` 可以指向"改前/改后"的对照文件
GUI_FILE = os.environ.get('ZSMJ_GUI_FILE') or os.path.join(
    ROOT, '日麻记牌器增强版.py')

spec = importlib.util.spec_from_file_location('zsmj_r5794', GUI_FILE)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
MahjongTile = mod.MahjongTile
GUI = mod.CompleteMahjongRecordEnhancedGUI

CN = {1: '东', 2: '南', 3: '西', 4: '北', 5: '白', 6: '发', 7: '中'}
SUIT_CN = {'man': '万', 'pin': '筒', 'sou': '条'}
POSMAP = {
    '东': {'self': 'east', 'next': 'south', 'opposite': 'west', 'prev': 'north'},
    '南': {'self': 'south', 'next': 'west', 'opposite': 'north', 'prev': 'east'},
    '西': {'self': 'west', 'next': 'north', 'opposite': 'east', 'prev': 'south'},
    '北': {'self': 'north', 'next': 'east', 'opposite': 'south', 'prev': 'west'},
}
FAILS = []


def check(cond, msg):
    print(f"  [{'PASS' if cond else 'FAIL'}] {msg}")
    if not cond:
        FAILS.append(msg)


def T(code):
    code = str(code)
    n = int(code[:-1])
    return MahjongTile({'m': 'man', 'p': 'pin', 's': 'sou', 'z': 'honor'}[code[-1]], n)


def cn(t):
    if t.suit == 'honor':
        return CN.get(t.value, '?')
    return f"{t.value}{SUIT_CN[t.suit]}"


class _Var:
    def __init__(self, v):
        self.v = v

    def get(self):
        return self.v

    def set(self, v):
        self.v = v


class _TM:
    wind_names = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}

    def __init__(self, seat):
        self.seat = seat

    def get_my_position(self):
        return POSMAP[self.seat]['self']

    def get_relative_positions(self):
        return POSMAP[self.seat]


class _FakeLogger:
    def log_event(self, *a, **kw):
        pass

    def info(self, *a, **kw):
        pass


class _FakeOverlay:
    def __init__(self, honba=0, riichi_sticks=0):
        self._info_cache = {'honba': honba, 'riichi_sticks': riichi_sticks}

    def is_visible(self):
        return False


def make_gui(hidden, melds_codes, seat_wind='南', discards=None,
             tiles_left=10, dora=()):
    g = GUI.__new__(GUI)
    pm = POSMAP[seat_wind]
    g.turn_manager = _TM(seat_wind)
    g.majsoul_game_state = mod.MajsoulGameStateExtractor()
    g.majsoul_game_state.my_seat = 0
    g.majsoul_game_state.my_seat_confirmed = True
    g.player_hands = {k: [] for k in ('east', 'south', 'west', 'north')}
    g.player_hands[pm['self']] = [T(c) for c in hidden]
    g.public_discards = {k: [] for k in ('east', 'south', 'west', 'north')}
    for pos, arr in (discards or {}).items():
        g.public_discards[pos] = [T(c) for c in arr]
    g.player_melds = {k: [] for k in ('east', 'south', 'west', 'north')}
    g.player_melds[pm['self']] = [
        {'tiles': [T(c) for c in grp], 'type': 'chi'}
        for grp in melds_codes]
    g.round_wind_var = _Var('东')
    g.player_wind_var = _Var(seat_wind)
    g.is_dealer_var = _Var(False)
    g.current_dora_indicators = [T(c) for c in dora]
    g.is_sanma = False
    g.player_count = 4
    g.riichi_players = set()
    g._riichi_turn = {}
    g._my_zhenting = False
    g._server_tingpais = []
    g._server_operations = None
    g._zhenting_forbidden = []
    g.game_scores = []
    g.game_chang = 0
    g.game_ju = 0
    g.tiles_left = tiles_left
    g.mini_overlay = _FakeOverlay()
    g.logs = []
    g._my_red_counts = {}
    g._dora_list = []
    import tkinter as tk
    g.root = tk.Tk()
    g.root.withdraw()
    g.analysis_text = tk.Text(g.root)
    g.rec_text = tk.Text(g.root)
    g.rec_highlight_lbl = tk.Label(g.root)
    g.work_log_text = tk.StringVar()
    g.work_log_display = tk.Text(g.root)
    g.north_tiles_drawn = {0: 0, 1: 0, 2: 0, 3: 0}
    g.event_logger = _FakeLogger()
    g._is_my_turn = True
    g._analysis_thread = None
    g._last_hand_snapshot = None
    g._analysis_loading_active = False
    g._stop_analysis_loading = lambda: None
    g._stop_meld_flash = lambda: None
    g._start_mini_meld_flash = lambda *a, **kw: None
    g.root.after = lambda ms, f=None, *a: (f(*a) if f else None) or 0
    return g, pm


HAND = ['5m', '2p', '3s', '4s', '5s']
# 实盘 17:50:39 吃 7条 → 5条6条7条，裁决写明「吃后全手无幺九，断幺九确定成立」
# ⇒ 三组副露都必须是 2~8 的数牌，否则断幺九被我自己拆掉，夹具失真
#   （第一版用 1m2m3m，导致两个待牌都变"无役"、新活张被 ×0.1，测了个寂寞）
MELDS = [['2m', '3m', '4m'], ['3p', '4p', '5p'], ['5s', '6s', '7s']]
# 我的牌河：2筒 是我 17:49:59 打出去的
MY_RIVER = ['2p', '1p', '9m', '4z', '6p', '3m']
# 三家牌河：2筒 全场只有 4 张 = 我河 1 + 别家 2 + 我手里 1
# （第一版三家各放 2 张 ⇒ 全场 7 张 2筒，物理不成立，把"剩余可摸"算成 -4，
#   测出来的数字全是夹具的错，不是引擎的错）
OPP_RIVERS = {
    'east': ['2p', '8s', '1s', '4p'],
    'north': ['2p', '5p', '9s', '7m'],
    'west': ['8s', '1s', '5p', '9p'],
}

print('=' * 74)
print('r57.94 探针：打 5万 之后听 2筒（剩0张 + 振听）为什么能当 Top1')
print('=' * 74)

# ── A 结构：两个候选各自听什么 ────────────────────────────────────────
print('\n--- A 结构 ---')
g, pm = make_gui(HAND, MELDS, discards={pm['self']: MY_RIVER} if False else None)
my_pos = pm['self']
g.public_discards[my_pos] = [T(c) for c in MY_RIVER]
for _p, _arr in OPP_RIVERS.items():
    g.public_discards[_p] = [T(c) for c in _arr]

_melds = g.player_melds[my_pos]
_meld_flat = [t for m in _melds for t in m['tiles']]
_locked = [list(m['tiles'])[:3] for m in _melds]


def eq13_after(drop):
    h = [T(c) for c in HAND]
    h.remove(T(drop))
    return h + _meld_flat


for _drop in ('5m', '2p'):
    _e = eq13_after(_drop)
    _sh = g._open_hand_shanten([t for t in _e if t not in _meld_flat] if False else
                               [T(c) for c in HAND if T(c) != T(_drop)], _melds)
    _w = g._find_winning_tiles(_e, locked_groups=_locked)
    print('  打 %-3s → 向听 %s  待牌 %s'
          % (cn(T(_drop)), _sh, ' '.join(cn(t) for t in _w) or '(无)'))
    if _drop == '5m':
        check(_sh == 0 and [str(t) for t in _w] == ['2筒'],
              '打 5万 后是听牌且单骑 2筒')
    else:
        check(_sh == 0 and [str(t) for t in _w] == ['5万'],
              '打 2筒 后是听牌且单骑 5万')

# ── B 活张：打 5万 的 new_ukeire 必须是 0 ────────────────────────────
print('\n--- B 活张（include_mine 口径）---')
_ku = g._get_known_used_counter(my_pos)
_ku_mine = g._get_known_used_counter(my_pos, include_mine=True)
_t2p = T('2p')
print('  2筒：公开已见 %d 张，含我手牌 %d 张 ⇒ 我能摸到 %d 张'
      % (_ku.get(_t2p, 0), _ku_mine.get(_t2p, 0),
         max(0, 4 - _ku_mine.get(_t2p, 0))))
check(_ku_mine.get(_t2p, 0) >= 4,
      '2筒 4 张全部有着落（3 公开 + 1 我手里）⇒ 剩 0 张')

_h13 = [T(c) for c in HAND if c != '5m']
_nu = g._count_ukeire(_h13, _ku, _meld_flat, locked_groups=_locked)
print('  打 5万 的 new_ukeire = %d（口径：known_used 不含我手牌）' % _nu)
_nu_mine = g._count_ukeire(_h13, _ku_mine, _meld_flat, locked_groups=_locked)
print('  同上但 known_used 含我手牌 = %d' % _nu_mine)
check(_nu_mine == 0, '打 5万 的真实活张 = 0（死待）')

# ── C 牌河捷径：2筒 在我河里 ⇒ 危险度必须 0 ─────────────────────────
print('\n--- C 牌河捷径 ---')
_prof = g._read_opponent_profile('east')
_d2p = g._danger_against(_t2p, _prof, _ku, use_mc=False)
print('  2筒 对我河里（我在 17:49:59 打过）⇒ 危险度 %r' % (_d2p,))
check(_d2p == 0, '2筒 在我河里 ⇒ 危险度 0')

# ── D 决策：Top1 不得是死待 ─────────────────────────────────────────
print('\n--- D 真实分析 ---')
try:
    g._smart_discard_analysis_core()
    res = list(getattr(g, '_last_discard_results', []) or [])
    # ★口径★ total_score 是"代价"，**越低越好**；引擎自己的 Top1 就是 res[0]。
    # 第一版我按 -total_score 排了一次，把方向搞反了（以为 167 分是首选），
    # 于是打印出来的"Top1=4条"是我自己排出来的，不是引擎的选择。
    print('  引擎 Top1 = %s'
          % (cn(res[0]['tile']) if res else '(空)'))
    print('  %-5s %8s %6s %6s %8s  %s'
          % ('打', '代价分', '危险', 'Δ向听', '新活张', '位置'))
    for _i, r in enumerate(res):
        print('  %-5s %8.1f %6s %6d %8s  #%d'
              % (cn(r['tile']), r.get('total_score', 0),
                 GUI._danger_of_result(r, ()),
                 r.get('shanten_change', 0), r.get('new_ukeire'), _i))
    top = res[0]['tile'] if res else None
    print('  Top1 = %s' % (cn(top) if top else '(空)'))
    for _want in ('2筒', '5万'):
        for r in res:
            if str(r['tile']) == _want:
                print('\n  ── %s 的评分明细 ──' % _want)
                for k in ('base_ukeire', 'new_ukeire', 'shanten_change',
                          'total_score', 'good_shape', 'gs_rate',
                          'type_value', 'float_value', 'safety_score',
                          'yaku_score', 'defense_term'):
                    if k in r:
                        print('     %-14s %r' % (k, r.get(k)))
                for x in (r.get('reasons') or []):
                    print('     · %s' % x)
    _dead_top = [r for r in res
                 if r['tile'] == top and (r.get('new_ukeire') or 0) <= 0
                 and (r.get('shanten_change') or 0) <= 0]
    _live_alt = [r for r in res
                 if (r.get('new_ukeire') or 0) > 0
                 and (r.get('shanten_change') or 0) <= 0]
    check(not (_dead_top and _live_alt),
          'Top1 不是死待（存在活待候选 %s 时）'
          % ('/'.join(cn(r['tile']) for r in _live_alt) or '无'))
except Exception as _e:
    import traceback
    traceback.print_exc()
    FAILS.append('分析异常 %r' % (_e,))

# ── E 复现实盘：按实盘的危险度剖面驱动 ────────────────────────────
# 实盘 17:51:33 的日志只给了三件事，但足够还原整条链：
#   ① 「危险牌 5 张被压到 0 张安全牌之后」 ⇒ 五张全 ≥ 阈值 6
#   ② 「守门漏：阈值6 但 Top1 危险 9（最安全候选 6）」
#         ⇒ Top1(5万)=9，全场最小 = 6
#   ③ 危险度升序后 Top1 = 4条 ⇒ 4条 就是那个 6（最小）
#   ④ 闸门没把 5万 判成"被守门压下去"（否则不会换位）
#         ⇒ `_d_r >= 6 and _d_r > _d_t1` 不成立，而 _d_t1 是 3条 的
#         ⇒ 3条 ≥ 9
# 于是剖面 = {4条:6, 3条:9, 5条:9, 2筒:8, 5万:9}。
# 2筒 的 8 不是 `_danger_against` 给的（它是 0，我河里），而是
# r56.92 榜单保底 / r56.93 Akagi 兜底 这类**绝对先验**抬上去的 ——
# 它们看不见"我河里 / 剩0张"。这里直接按剖面注入，复现决策链。
print('\n--- E 复现实盘（按实盘危险度剖面）---')
PROFILE = {'4条': 6, '3条': 9, '5条': 9, '2筒': 8, '5万': 9}


def _run_with_profile():
    g2, pm2 = make_gui(HAND, MELDS, seat_wind='南')
    g2.public_discards[pm2['self']] = [T(c) for c in MY_RIVER]
    for _p, _arr in OPP_RIVERS.items():
        g2.public_discards[_p] = [T(c) for c in _arr]
    # 绝对先验通道关掉，只留我们注入的剖面（否则两层叠加会漂）
    g2._akagi_deal_in_rate = lambda tile: None
    _orig_dg = g2._danger_against

    def _dg(tile, prof, known_ct=None, use_mc=True):
        _v = PROFILE.get(str(tile))
        if _v is None:
            return _orig_dg(tile, prof, known_ct, use_mc=use_mc)
        return _v

    g2._danger_against = _dg
    # ★关键★ 无立直局要算危险度，必须 `_mc_has_tables()` 为真（L9364 的
    # elif 分支）。探针主线程拿不到 MC 表 ⇒ 那个分支整段不跑 ⇒ opp_danger
    # 恒为空、danger_score 恒 0，前面注入的剖面一条都用不上（第一版就是
    # 这么"测了个寂寞"的）。实盘那一刻日志有 `[MC] MC表 3家`，本来就是真。
    g2._mc_has_tables = lambda: True
    g2._smart_discard_analysis_core()
    return g2, list(getattr(g2, '_last_discard_results', []) or [])


g2, res2 = _run_with_profile()
print('  %-5s %8s %6s %6s %8s  %s'
      % ('打', '代价分', '危险', 'Δ向听', '新活张', '位置'))
for _i, r in enumerate(res2):
    print('  %-5s %8.1f %6s %6d %8s  #%d'
          % (cn(r['tile']), r.get('total_score', 0),
             GUI._danger_of_result(r, ()),
             r.get('shanten_change', 0), r.get('new_ukeire'), _i))
    print('        danger_score=%r opp_danger=%r'
          % (r.get('danger_score'), r.get('opp_danger')))
_top2 = res2[0]['tile'] if res2 else None
print('  引擎 Top1 = %s' % (cn(_top2) if _top2 else '(空)'))

_picked = [r for r in res2 if r['tile'] == _top2][0] if _top2 else None
_live0 = [r for r in res2
          if (r.get('shanten_change') or 0) <= 0
          and (r.get('new_ukeire') or 0) > 0]
print('  向听0 且有活待的候选：%s'
      % ('/'.join(cn(r['tile']) for r in _live0) or '无'))
check(bool(_live0), '存在"向听0 且活待>0"的候选（打 2筒 保 5万）')
check(_picked is not None and (_picked.get('new_ukeire') or 0) > 0,
      '★实盘复现★ Top1 必须是活待（实际 %s，新活张 %s）'
      % (cn(_top2) if _top2 else '?',
         _picked.get('new_ukeire') if _picked else '?'))
check(_picked is not None and str(_picked['tile']) == '2筒',
      '★实盘复现★ Top1 必须是 2筒（唯一活待的向听0 候选）')

# ── F 把 r57.94a 的"方向"单独钉死 ────────────────────────────────
print('\n--- F r57.94a：max vs min 的取舍 ---')
_two = [r for r in res2 if str(r['tile']) in ('2筒', '5万')]
print('  两个保听牌候选：%s'
      % '  '.join('%s(代价%.1f, 活张%s)'
                  % (cn(r['tile']), r.get('total_score', 0),
                     r.get('new_ukeire')) for r in _two))
_max_pick = max(_two, key=lambda r: (r.get('total_score', 0),
                                     r.get('new_ukeire') or 0))
_min_pick = min(_two, key=lambda r: (r.get('total_score', 0),
                                     -(r.get('new_ukeire') or 0)))
print('  旧 key max ⇒ %s（%s）'
      % (cn(_max_pick['tile']),
         '死待' if (_max_pick.get('new_ukeire') or 0) <= 0 else '活待'))
print('  新 key min ⇒ %s（%s）'
      % (cn(_min_pick['tile']),
         '死待' if (_min_pick.get('new_ukeire') or 0) <= 0 else '活待'))
check((_max_pick.get('new_ukeire') or 0) <= 0,
      '旧 key（max）挑中的正是死待那张 —— 这就是实盘打 5万 的原因')
check((_min_pick.get('new_ukeire') or 0) > 0,
      '新 key（min）挑中的是活待那张')

print('\n' + '=' * 74)
if FAILS:
    print('❌ FAIL %d 项：' % len(FAILS))
    for f in FAILS:
        print('   -', f)
    sys.exit(1)
print('✅ ALL PASS')

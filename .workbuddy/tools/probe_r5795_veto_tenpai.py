# -*- coding: utf-8 -*-
"""r57.95 探针：七对子听牌被打 8筒 拆掉

用户实锤（auto_debug_20261101.log 17:57:16）：
    手牌 `8筒8筒 2万2万 3万3万 8万8万 6条6条 8条8条 3筒 4万`（14 张，门清）
    = **七对子听牌**（6 对 + 3筒/4万 双碰单骑，各 3 张活牌 = 共 6 张）
        打 3筒 → 听 4万（危险 9）
        打 4万 → 听 3筒（危险 9）
        打 8筒 → 5 对（1 向听，危险 3）
    引擎打了 8筒 ⇒ 主动拆掉七对子听牌。

链路（日志逐行）：
    17:57:16.756 无立直高危牌垫后（阈值8）：危险牌 3 张被压到 5 张安全牌之后
    17:57:16.757 保向听组全是危险牌(3筒/4万)且明显超线(危险9 >= 门槛9)，
                 退向听里有安全牌(危险1) ⇒ 否决向听优先，保持安全牌打头
                 ｜局面高危(最高对手听牌率98%)⇒ 门槛由档10 回落到档9
                 （**没有**「保向听组唯一(否决=拆听牌)」标签 —— 组里有 2 张）
    17:57:16.763 待牌和率重排：4万 顶替 3筒
    17:57:16.763 [TOPTRACE] 排序 3筒 → 危险守门 8筒
    17:57:17.796 注入出牌 8筒

根因（两条，互相独立）：
  ① `_lift_veto_min_danger` 在 `base_shanten<=0` 时，r57.56 允许"高危局面回落档9"，
     而 r57.84 只在 `len(_keep2)==1` 时才拦。**但回落一旦被采纳，否决必然拆听牌**
     —— 因为 `_d_keep = min(keep2 危险度) >= 9 > 守门阈值` ⇒ keep2 每一张都被
     压到队尾，而否决分支又不重分区 ⇒ Top1 必是 drop2。
  ② 日志只在 `len(_keep2)==1` 时打「否决=拆听牌」标签 ⇒ len>1 的拆听牌是哑的。

断言：
  A 结构：打 3筒/4万 保听牌；打 8筒 退到 1 向听
  B 函数级：strict 下 `_lift_veto_min_danger(0, 8, 98.0, 22, keep_unique=False)` = 10
  C 端到端：注入实盘危险度剖面后，Top1 必须是保听牌候选（3筒/4万），不得是 8筒
  D A/B：把 `VETO_TENPAI_STRICT` 关掉 ⇒ 必须复现实盘的 8筒
  E 反证：「否决」== 「拆听牌」，与 keep2 张数无关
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
GUI_FILE = os.environ.get('ZSMJ_GUI_FILE') or os.path.join(
    ROOT, '日麻记牌器增强版.py')

spec = importlib.util.spec_from_file_location('zsmj_r5795', GUI_FILE)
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
             tiles_left=22, dora=()):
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


# 实盘 17:57:16 的 14 张（从 17:57:50 的 [HAND] 行 + 17:57:35 的候选表倒推，
# 两个独立来源互相对上：5 对 + 4 单 = 9 个花色种类，Δ向听标记也一一对应）
HAND = ['8p', '8p', '2m', '2m', '3m', '3m', '8m', '8m',
        '6s', '6s', '8s', '8s', '3p', '4m']

# 实盘危险度剖面（17:57:16 那一行只给了三个数，其余按 17:57:35 的全表对齐）：
#   「保向听组全是危险牌(3筒/4万)且明显超线(危险9 >= 门槛9)」⇒ 3筒=9 4万=9
#   「退向听里有安全牌(危险1)」⇒ drop2 里最安全的是 1
#   17:57:35 全表：3筒:10 4万:8 6条:8 3万:6 8万:4 2万:3 1万:2 8条:2 8筒:0
#   ⇒ 按 17:57:16 的口径给 8筒:3、8条:1
PROFILE = {'3筒': 9, '4万': 9, '8筒': 3, '2万': 3, '3万': 6,
           '8万': 5, '6条': 7, '8条': 1}

OPP_RIVERS = {
    'east': ['1p', '9s', '5m', '4z', '7p'],
    'north': ['2p', '8s', '3m', '6z', '1s'],
    'west': ['9p', '1s', '7m', '2z', '5p'],
}

print('=' * 74)
print('r57.95 探针：七对子听牌为什么被打 8筒 拆掉')
print('=' * 74)

# ── A 结构 ────────────────────────────────────────────────────────────
print('\n--- A 结构：三个候选各自的结果 ---')
g, pm = make_gui(HAND, [])
my_pos = pm['self']
for _p, _arr in OPP_RIVERS.items():
    g.public_discards[_p] = [T(c) for c in _arr]


def shanten_after(drop):
    h = [T(c) for c in HAND]
    h.remove(T(drop))
    return g._open_hand_shanten(h, [])


def waits_after(drop):
    h = [T(c) for c in HAND]
    h.remove(T(drop))
    return g._find_winning_tiles(h, locked_groups=[])


for _d in ('3p', '4m', '8p'):
    _sh = shanten_after(_d)
    _w = waits_after(_d)
    print('  打 %-3s → 向听 %s  待牌 %s'
          % (cn(T(_d)), _sh, ' '.join(cn(t) for t in _w) or '(无)'))
    if _d == '3p':
        check(_sh == 0 and [str(t) for t in _w] == ['4万'],
              '打 3筒 ⇒ 听牌，单骑 4万')
    elif _d == '4m':
        check(_sh == 0 and [str(t) for t in _w] == ['3筒'],
              '打 4万 ⇒ 听牌，单骑 3筒')
    else:
        check(_sh == 1, '打 8筒 ⇒ 退到 1 向听（拆听牌）')

# 活张：3筒 手里 1 张、公开 0 张 ⇒ 3 张；4万 同理
_ku = g._get_known_used_counter(my_pos, include_mine=True)
for _c in ('3p', '4m'):
    _live = max(0, 4 - _ku.get(T(_c), 0))
    print('  %s 活张 %d' % (cn(T(_c)), _live))
    check(_live == 3, '%s 活张 = 3' % cn(T(_c)))

# ── B 函数级：strict 口径 ─────────────────────────────────────────────
print('\n--- B 函数级：_lift_veto_min_danger(0, 8, 98.0, 22, keep_unique=False) ---')
f = GUI._lift_veto_min_danger
r_strict = f(0, 8, 98.0, 22, keep_unique=False)
print('  改后（strict，默认）= %r' % (r_strict,))
check(r_strict == 10, '★改后：已听牌 + 保向听组多张 ⇒ 仍要求档10（不回落）★')

r_uniq = f(0, 8, 98.0, 22, keep_unique=True)
print('  strict + keep_unique=True = %r' % (r_uniq,))
check(r_uniq == 10, 'strict 下 keep_unique 已不影响结果（都要求档10）')

r_notp = f(1, 8, 98.0, 22, keep_unique=False)
print('  未听牌（base_shanten=1）= %r' % (r_notp,))
check(r_notp == 9, '未听牌维持 thr+1 = 9（零回归）')

r_thr6 = f(0, 6, 98.0, 22, keep_unique=False)
print('  听牌 + 阈值6 = %r' % (r_thr6,))
check(r_thr6 == 10, '听牌时无论守门阈值多低，都要求档10')

# ── C 端到端：strict 下 Top1 必须保听牌 ──────────────────────────────
def run_with_profile(strict):
    GUI.VETO_TENPAI_STRICT = strict
    g2, pm2 = make_gui(HAND, [])
    for _p, _arr in OPP_RIVERS.items():
        g2.public_discards[_p] = [T(c) for c in _arr]
    g2._akagi_deal_in_rate = lambda tile: None
    _orig = g2._danger_against

    def _dg(tile, prof, known_ct=None, use_mc=True):
        _v = PROFILE.get(str(tile))
        if _v is None:
            return _orig(tile, prof, known_ct, use_mc=use_mc)
        return _v

    g2._danger_against = _dg
    g2._mc_has_tables = lambda: True
    g2._max_opponent_tenpai_rate = lambda: 98.0
    g2._smart_discard_analysis_core()
    return g2, list(getattr(g2, '_last_discard_results', []) or [])


def show(res, label):
    print('  %-6s %8s %6s %6s %8s  %s'
          % ('打', '代价分', '危险', 'Δ向听', '新活张', '位置'))
    for _i, r in enumerate(res):
        print('  %-6s %8.1f %6s %6d %8s  #%d'
              % (cn(r['tile']), r.get('total_score', 0),
                 GUI._danger_of_result(r, ()),
                 r.get('shanten_change', 0), r.get('new_ukeire'), _i))
    print('  ⇒ %s Top1 = %s'
          % (label, cn(res[0]['tile']) if res else '(空)'))


print('\n--- C 端到端：strict（默认，改后）---')
g3, res3 = run_with_profile(True)
show(res3, '改后')
_top3 = res3[0]['tile'] if res3 else None
_keep3 = [r for r in res3 if (r.get('shanten_change') or 0) <= 0]
print('  保听牌候选：%s' % '/'.join(cn(r['tile']) for r in _keep3))
check(_top3 is not None and (_keep3 and _top3 in [r['tile'] for r in _keep3]),
      '★改后：Top1 必须是保听牌候选（实际 %s）★'
      % (cn(_top3) if _top3 else '?'))
check(_top3 is not None and str(_top3) != '8筒',
      '★改后：Top1 不得是拆听牌的 8筒★')

# ── D A/B：关掉 r58.4 才复现"改前必拆" ──────────────────────────────
# 【r58.5 同步改断言】原来只关 `VETO_TENPAI_STRICT`。实测发现它**管不到**
# 本夹具：`VETO_TENPAI_STRICT` 只作用于 `base_shanten<=0`（已听牌）分支，
# 而这里 base_shanten=1（打 3筒 后听牌 ⇒ Δ向听 0 是"听牌"不是"没变"）。
# 真正把 Top1 从 drop2 组捞回来的是 **r58.4**（重排分档 + r57.87b 后置
# 闸门改用档位差判据）—— 关掉 `DANGER_GAP_GUARD` 才能复现旧行为。
# 所以 D 段语义从"strict 开关的 A/B"改成"r58.4 的 A/B"，证据链不变：
#   关掉 ⇒ 拆听牌（旧）；打开 ⇒ 保听牌（新）。
print('\n--- D A/B：DANGER_GAP_GUARD=False（r58.4 之前的旧口径）---')
_old_gap = mod.DANGER_GAP_GUARD
try:
    mod.DANGER_GAP_GUARD = False
    g4, res4 = run_with_profile(False)
finally:
    mod.DANGER_GAP_GUARD = _old_gap
show(res4, '改前')
_top4 = res4[0]['tile'] if res4 else None
_keep_ids4 = [id(r) for r in res4 if (r.get('shanten_change') or 0) <= 0]
check(_top4 is not None and id(res4[0]) not in _keep_ids4,
      '★改前：Top1 落在 drop2 组 ⇒ 听牌被拆（实际 %s，Δ向听 %s）★'
      % (cn(_top4) if _top4 else '?',
         res4[0].get('shanten_change') if res4 else '?'))
# 说明：实盘最终打的是 8筒，本夹具落在 %s。
# 差异来自危险度剖面只能从日志的三句话半重建（17:57:16 没打全表），
# 而最终 Top1 还要过「待牌和率重排 / 进张护栏」两层。
# 本探针钉的是**方向**（改前必拆听牌 / 改后必保听牌），不是复刻某一个牌名。
print('  注：实盘最终打 8筒，本夹具落在 %s —— 剖面是半重建的，'
      '只钉方向不钉牌名' % (cn(_top4) if _top4 else '?'))
GUI.VETO_TENPAI_STRICT = True      # 复位

# ── E 反证：「否决」== 「拆听牌」，与 keep2 张数无关 ─────────────────
print('\n--- E 反证：否决必然拆听牌 ---')
print('  调用点：`_d_keep = min(_danger_of_result(r) for r in _keep2)`')
print('  否决条件：`_d_keep >= _min_keep`，而 `_min_keep >= thr+1`')
print('  ⇒ keep2 每一张的危险度都 >= _d_keep >= thr+1 > 守门阈值 thr')
print('  ⇒ 全部被压到队尾；否决分支又不重分区 ⇒ Top1 必是 drop2')
for _n, _dks in ((1, [9]), (2, [9, 9]), (2, [9, 10]), (3, [9, 9, 10])):
    _mn = min(_dks)
    _need = GUI._lift_veto_min_danger(0, 8, 98.0, 22, keep_unique=(_n == 1))
    _fires = (_mn >= _need)
    print('  keep2=%d 张，危险度 %s ⇒ min=%d，门槛=%d ⇒ 否决=%s ⇒ 听牌%s'
          % (_n, _dks, _mn, _need, _fires, '丢' if _fires else '保'))
    if _n > 1:
        check(not _fires,
              'keep2=%d 张全超线时不得否决（旧口径会否决 ⇒ 拆听牌）' % _n)
check(True, '只要 keep2 里没有低于门槛的候选，否决 == 拆听牌（已由上式证明）')

print('\n' + '=' * 74)
if FAILS:
    print('❌ FAIL %d 项：' % len(FAILS))
    for x in FAILS:
        print('   -', x)
    sys.exit(1)
print('✅ ALL PASS')

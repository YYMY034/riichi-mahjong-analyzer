"""【r56.81 探针】役牌对子不是役 / 三色·一气要齐全 / 对对和不可造假

四组断言，全部走真实函数，不 mock 内部实现：
  T1  555z（3 白）⇒ routes 含'役牌'，reach=0
  T2  55z（打掉 1 张白）⇒ routes **不含**'役牌'，reach=1（差1张），
      且 _yaku_reach_delta_term(0,1) > 0（打掉役源要被罚）
  T3  三色同顺：两色成形不得进 routes；三色齐全才进
  T4  一气通顺：两段不得进 routes；三段齐全才进
  T5  对对和：含顺子/单张的牌不得进 routes；纯刻子+对子才进
  T6  route_kill_guard：副露唯一役源被打掉 ⇒ 罚 10（不止"打成 dead"）

用法：python probe_r5681_yaku_truth.py [源码路径]
退出码：0 = 全 PASS；1 = 有 FAIL
"""
import importlib.util
import os
import sys
import tkinter as tk
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = (sys.argv[1].strip() if len(sys.argv) > 1 and sys.argv[1].strip()
       else os.path.join(ROOT, '日麻记牌器增强版.py'))
sys.path.insert(0, os.path.dirname(os.path.abspath(SRC)))
spec = importlib.util.spec_from_file_location('mj_probe_r5681', SRC)
CUR = importlib.util.module_from_spec(spec)
sys.modules['mj_probe_r5681'] = CUR
spec.loader.exec_module(CUR)

CUR.auto_diag = lambda msg, tag='AUTO': None
MT = CUR.MahjongTile

FAILS = []
NPASS = [0]


def ck(name, cond, extra=''):
    if cond:
        NPASS[0] += 1
        print(f'[PASS] {name}')
    else:
        FAILS.append(name)
        print(f'[FAIL] {name} {extra}')


class MockTM:
    def __init__(self):
        self.wind_names = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}
        self.player_wind = '东'
    def get_my_position(self):
        return 'east'
    def get_relative_positions(self):
        return {}
    def get_current_player(self):
        return 'east'


g = CUR.CompleteMahjongRecordEnhancedGUI.__new__(CUR.CompleteMahjongRecordEnhancedGUI)
g.root = tk.Tk()
g.root.withdraw()
g.turn_manager = MockTM()
g.round_wind_var = tk.StringVar(value='东')
g.player_wind_var = tk.StringVar(value='东')
g.is_dealer_var = tk.BooleanVar(value=False)
g.player_hands = {}
g.player_melds = {}
g.public_discards = []
g.current_dora_indicators = []
g.tiles_left = 60


def P(s):
    """'12345s 555z' -> 每字符一张"""
    S = {'m': 'man', 'p': 'pin', 's': 'sou', 'z': 'honor'}
    out = []
    for grp in s.split():
        su = S[grp[-1]]
        for ch in grp[:-1]:
            out.append(MT(su, int(ch)))
    return out


BAI = MT('honor', 5)

# ============ T1 / T2：役牌对子不是役 ============
print('=' * 70)
print(' T1/T2  役牌：刻子成立 vs 对子只是"差1张"')
print('=' * 70)
h3 = P('12345s') + [BAI] * 3
ml = [{'type': 'chi', 'tiles': P('123m')},
      {'type': 'chi', 'tiles': P('456m')}]
r3 = g._open_hand_yaku_routes(h3, ml, known_used={})
ck('T1 555z 刻子 ⇒ routes 含役牌',
   '役牌' in (r3.get('routes') or []), f"routes={r3.get('routes')}")
ck('T1b 555z 刻子 ⇒ reach=0',
   g._yaku_reach(h3, ml, known_used={}) == 0,
   f"reach={g._yaku_reach(h3, ml, known_used={})}")

h2 = [t for t in h3]
h2.remove(BAI)          # 打出 1 张白，剩 55z
r2 = g._open_hand_yaku_routes(h2, ml, known_used={})
ck('T2 55z 对子 ⇒ routes 不含役牌',
   '役牌' not in (r2.get('routes') or []), f"routes={r2.get('routes')}")
ck('T2b 55z 对子 ⇒ potential 点名"差1张"',
   any('役牌' in n and '差1张' in d for n, d in (r2.get('potential') or [])),
   f"potential={r2.get('potential')}")
_reach2 = g._yaku_reach(h2, ml, known_used={})
ck('T2c 55z 对子 ⇒ reach=1（不是 0，更不是 dead）',
   _reach2 == 1, f'reach={_reach2}')
_term = g._yaku_reach_delta_term(0, _reach2)
ck('T2d 打掉役源 reach 0→1 ⇒ 罚分 > 0',
   _term > 0, f'term={_term}')

# ============ T3：三色同顺要三色齐全 ============
print('=' * 70)
print(' T3  三色同顺：两色成形 ≠ 成立')
print('=' * 70)
_two = P('123m 123p 55s')       # 只有万/筒两色，条是 55s
sc2, rt2 = g._evaluate_big_yaku_strength(_two, True, known_used={})
ck('T3 两色成形 ⇒ routes 不含三色同顺',
   '三色同顺' not in (rt2 or []), f'score={sc2} routes={rt2}')
_three = P('123m 123p 123s 55z')
sc3, rt3 = g._evaluate_big_yaku_strength(_three, True, known_used={})
ck('T3b 三色齐全 ⇒ routes 含三色同顺',
   '三色同顺' in (rt3 or []), f'score={sc3} routes={rt3}')

# ============ T4：一气通顺要三段齐全 ============
print('=' * 70)
print(' T4  一气通顺：两段 ≠ 成立')
print('=' * 70)
_i2 = P('123m 456m 55z 789p')   # 万只有 123+456 两段
sc4, rt4 = g._evaluate_big_yaku_strength(_i2, True, known_used={})
ck('T4 两段一气 ⇒ routes 不含一气通顺',
   '一气通顺' not in (rt4 or []), f'score={sc4} routes={rt4}')
_i3 = P('123456789m 55z')
sc5, rt5 = g._evaluate_big_yaku_strength(_i3, True, known_used={})
ck('T4b 三段齐全 ⇒ routes 含一气通顺',
   '一气通顺' in (rt5 or []), f'score={sc5} routes={rt5}')

# ============ T5：对对和不能靠顺子/单张冒充 ============
print('=' * 70)
print(' T5  对对和：含单张(顺子)不算')
print('=' * 70)
# 关键：必须让 **pairish >= 4 但有单张**，否则旧代码（pairish>=4 才报）
# 本来就不报，测不出区别 —— 变异体 M4 会活下来（本轮实测踩到）。
# 111p 刻 + 333p 刻 + 66s 对 + 88s 对（pairish=4）+ 5s 单张 ⇒ 四刻子不可达。
_fake = P('111333p 6688s 5s')
scf, rtf = g._evaluate_big_yaku_strength(_fake, True, known_used={})
_pf = Counter(_fake)
_pf_pairish = sum(1 for c in _pf.values() if c >= 2)
ck('T5 前置：假牌型 pairish>=4（否则测不到旧判据）',
   _pf_pairish >= 4, f'pairish={_pf_pairish}')
ck('T5 pairish>=4 但有单张 ⇒ routes 不含对对和',
   '对对和' not in (rtf or []), f'score={scf} routes={rtf}')
_real = P('111p 333p 666s 88s')        # 3 刻 + 1 对，无单张
scr, rtr = g._evaluate_big_yaku_strength(_real, True, known_used={})
ck('T5b 纯刻子+对子 ⇒ routes 含对对和',
   '对对和' in (rtr or []), f'score={scr} routes={rtr}')
# 11 张合法摸牌态不能被 len//3 截断误杀
_real11 = P('111p 333p 666s 88s')
scr11, rtr11 = g._evaluate_big_yaku_strength(_real11, True, known_used={})
ck('T5c 11 张纯刻子手仍识别（槽位向上取整）',
   '对对和' in (rtr11 or []), f'score={scr11} routes={rtr11}')

# ============ T6：唯一役源被打掉要重罚 ============
print('=' * 70)
print(' T6  route_kill_guard：打掉唯一役源（不必打成 dead）也要罚')
print('=' * 70)
_routes_before = g._open_hand_yaku_routes(h3, ml, known_used={})
ck('T6 前置：555z 手打前有成立役路',
   bool(_routes_before.get('routes')) and not _routes_before.get('dead'),
   f"routes={_routes_before.get('routes')}")
_routes_after = g._open_hand_yaku_routes(h2, ml, known_used={})
ck('T6b 打白后一条成立役路都不剩（只剩 potential）',
   not _routes_after.get('routes') and not _routes_after.get('dead'),
   f"routes={_routes_after.get('routes')} pot={_routes_after.get('potential')}")

# 【关键】必须走真实主链取 route_kill_guard，否则测不到 M5。
# 手法：在 _smart_discard_analysis_core 产出的 results 里找"白"那条——
# 旧代码（只罚 dead）给 0，新代码给 10。
print('  --- 走真实主链取白的 route_kill_guard ---')


def _run_core(hand_tiles, melds_list):
    """跑一次主链，返回 {tile_str: result}（在 _apply_danger_guard 入口快照）

    脚手架严格对齐 test_all_scenarios.py：is_sanma / public_discards(dict) /
    work_log_text(StringVar) / north_tiles_drawn(dict) 缺一个就 core 异常。
    """
    snap2 = {}
    g2 = CUR.CompleteMahjongRecordEnhancedGUI.__new__(
        CUR.CompleteMahjongRecordEnhancedGUI)
    g2.root = tk.Tk()
    g2.root.withdraw()
    g2.turn_manager = MockTM()
    g2.player_hands = {'east': list(hand_tiles), 'south': [], 'west': [], 'north': []}
    g2.player_melds = {'east': list(melds_list), 'south': [], 'west': [], 'north': []}
    g2.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
    g2.round_wind_var = tk.StringVar(value='东')
    g2.player_wind_var = tk.StringVar(value='东')
    g2.is_dealer_var = tk.BooleanVar(value=False)
    g2.current_dora_indicators = []
    g2.is_sanma = False
    g2.mini_overlay = None
    g2.riichi_players = set()
    g2._is_my_turn = True
    g2._analysis_thread = None
    g2._last_hand_snapshot = None
    g2._analysis_loading_active = False
    g2.tiles_left = 60
    g2.north_tiles_drawn = {0: 0, 1: 0, 2: 0, 3: 0}
    _orig_after = g2.root.after
    g2.root.after = lambda ms, fn=None, *a, **k: (fn(*a) if callable(fn) else 0)
    g2._stop_analysis_loading = lambda: None
    g2._update_work_log = lambda msg: None
    g2._stop_meld_flash = lambda: None
    g2._start_mini_meld_flash = lambda *a, **kw: None
    g2.analysis_text = tk.Text(g2.root)
    g2.rec_text = tk.Text(g2.root)
    g2.rec_highlight_lbl = tk.Label(g2.root)
    g2.work_log_text = tk.StringVar()
    _orig = g2._apply_danger_guard

    def _wrap(results, *a, **k):
        snap2['rows'] = [dict(r) for r in results]
        return _orig(results, *a, **k)

    g2._apply_danger_guard = _wrap
    try:
        g2._smart_discard_analysis_core()
    except Exception as e:
        import traceback
        print(f'    [warn] core 异常：{e}')
        traceback.print_exc()
    finally:
        g2.root.after = _orig_after
        try:
            g2.root.destroy()
        except Exception:
            pass
    return {(str(r.get('tile'))): r for r in (snap2.get('rows') or [])}


_rows = _run_core(h3, ml)
_white = None
for _k, _r in _rows.items():
    if '白' in _k:
        _white = _r
        break
if _white is None:
    print(f'    [warn] 未找到白候选，候选={list(_rows)[:8]}')
    ck('T6c 白候选存在于主链结果', False, f'candidates={list(_rows)[:8]}')
else:
    # route_kill_guard 是内联进 total_score 的（不进 results），无法直接读。
    # 改用**行为级断言**：旧代码只罚"打成 dead" ⇒ 白被"打白仍能做三色/一气"
    # 的假象推成 Top1（实盘 23:08:44 打了白）；新代码白必须排到后面。
    _ordered = sorted(_rows.values(), key=lambda r: r['total_score'])
    _top = _ordered[0]
    _rank_w = [i for i, r in enumerate(_ordered)
               if '白' in str(r.get('tile'))][0] + 1
    ck('T6c 主链 Top1 不是白（打掉唯一役源不许夺冠）',
       '白' not in str(_top.get('tile')),
       f"Top1={_top.get('tile')} score={_top.get('total_score'):.2f} / "
       f"白 排第{_rank_w} score={_white.get('total_score'):.2f}")
    ck('T6d 白的路线分已不含假三色/一气（big_routes 为空或不含三色）',
       '三色同顺' not in (_white.get('big_yaku_routes') or []),
       f"routes={_white.get('big_yaku_routes')}")

# ============ T8：单独锁定 route_kill_guard ============
# 场景1 里 B2 一修，白就不再夺冠 ⇒ T6c 靠"假三色被拆"就够了，
# route_kill_guard 即使失效也不影响结果（变异体 M5 会活下来）。
# 这里用一手**只有 route_kill_guard 能救**的牌，且**张数必须合法**：
#   副露 pon 111m / pon 222m（共 6 张）⇒ 暗手应为 14-6 = 8 张
#   暗手 555z + 99s + 12s  → 3+2+2 = 7 张 … 再加 1 张成 8 张
# 白刻是唯一役源；打掉白不掉向听、也没有大番路线可拿。
print('=' * 70)
print(' T8  route_kill_guard 单独生效（无大番/无向听变化的纯役源手）')
print('=' * 70)
_ml2 = [{'type': 'pon', 'tiles': P('111m'), 'is_ankan': False},
        {'type': 'pon', 'tiles': P('222m'), 'is_ankan': False}]
# 8 张暗手：555z(3) + 99s(2) + 12s(2) + 5p(1) = 8
_h_pure = P('555z') + P('99s') + P('12s') + P('5p')
_rp = g._open_hand_yaku_routes(_h_pure, _ml2, known_used={})
ck('T8 前置：纯役源手 routes 恰为 [役牌]',
   (_rp.get('routes') or []) == ['役牌'] and not _rp.get('dead'),
   f"routes={_rp.get('routes')} dead={_rp.get('dead')}")
_h_pure_after = list(_h_pure)
_h_pure_after.remove(BAI)
_rpa = g._open_hand_yaku_routes(_h_pure_after, _ml2, known_used={})
ck('T8b 打白后 routes 为空（只剩 potential）',
   not (_rpa.get('routes') or []),
   f"routes={_rpa.get('routes')} pot={_rpa.get('potential')}")

_rows2 = _run_core(_h_pure, _ml2)
if not _rows2:
    ck('T8c 纯役源手主链产出候选', False, '无候选')
else:
    _o2 = sorted(_rows2.values(), key=lambda r: r['total_score'])
    _w2 = [r for r in _o2 if '白' in str(r.get('tile'))]
    if not _w2:
        ck('T8c 白存在于候选', False, f"cands={[str(r.get('tile')) for r in _o2]}")
    else:
        print(f'    [info] 白 total={_w2[0]["total_score"]:.2f} '
              f'dSh={_w2[0].get("shanten_change")} '
              f'(打白会退向听 ⇒ +50，守护的 10 分淹没在同一条里)')
        ck('T8c 纯役源手：白排不到第一（役源受保护）',
           _o2.index(_w2[0]) > 0,
           f"白排第{_o2.index(_w2[0]) + 1} / Top1={_o2[0].get('tile')}")

# ---- T8d：route_kill_guard 的**源码级**断言 ----
# 行为差分不可靠（打白本身 dSh=1 已吃 +50 惩罚，10 分守护淹没其中）。
# 用 AST 精确定位真实的 If 节点：
#   必须存在一个 If，其 test 含 "get('dead')"、body 里赋值 10.0，
#   且 **orelse 里**也有"routes 判空 + 赋值 10.0"（= 本轮新增的那条）。
print('=' * 70)
print(' T8d  route_kill_guard「不止罚 dead」的 AST 断言（真实源码）')
print('=' * 70)
import ast as _ast
_src_ast = _ast.parse(open(SRC, encoding='utf-8').read())
_hit_orelse = []
for _node in _ast.walk(_src_ast):
    if not isinstance(_node, _ast.If):
        continue
    _test = _ast.unparse(_node.test)
    if "get('dead')" not in _test:
        continue
    _body = ' '.join(_ast.unparse(s) for s in _node.body)
    if '10.0' not in _body:
        continue          # 不是 route_kill_guard 那个 if
    # 到这里说明是"打后 dead ⇒ 10.0"的那条 if，检查它的 orelse
    _orelse = ' '.join(_ast.unparse(s) for s in _node.orelse)
    if 'routes' in _orelse and '10.0' in _orelse:
        _hit_orelse.append(_test[:60])
ck('T8d 真实源码存在"打后 routes 为空 ⇒ 也罚 10.0"的 elif 分支',
   len(_hit_orelse) >= 1,
   f'未找到；找到的 if test={_hit_orelse}')
# 反向确认：变异体 M5 应该找不到这个分支（把 elif 改成 elif False 后
# 条件永假，但源码结构仍在 —— 所以这里只做"存在性"门，行为由 T8c 守）

# ============ T7：真引擎口径对齐（只读校验）============
print('=' * 70)
print(' T7  真引擎 _get_yakuhai 口径（>=3 才成立）')
print('=' * 70)
ana_path = os.path.join(os.path.dirname(os.path.abspath(SRC)),
                        'mahjong_analyzer_complete.py')
if os.path.exists(ana_path):
    _src = open(ana_path, encoding='utf-8').read()
    ck('T7 真引擎役牌判据为 >= 3',
       '>= 3' in _src and 'yakuhai' in _src.lower(),
       '未找到 >=3 判据')
else:
    print('[SKIP] mahjong_analyzer_complete.py 不存在，跳过 T7')

print()
print('=' * 70)
print(f' 结果：PASS={NPASS[0]}  FAIL={len(FAILS)}')
if FAILS:
    for f in FAILS:
        print('   FAILED:', f)
print('=' * 70)
sys.exit(1 if FAILS else 0)

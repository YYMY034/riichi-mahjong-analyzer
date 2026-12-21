# -*- coding: utf-8 -*-
"""【r57.8 真值探针】七对子保护 + 降格扩面（Q3 复盘实锤）。

覆盖：
  A 源码结构: 七对子保护在 _meld_yaku_tips 内、出口降格扩面到位、verdict 含闸门
  B 主场景: 场风南 + 4+ 对门清 + 碰南(用掉对子) ⇒ ⚠️ 拦住
  C 降格扩面: 源码出口段同时覆盖"可做【"和"确定有役"两条 ✅ 行
  D 七对子闸门: verdict 里确实检查"七对子路线作废"关键词
  E 6 对听牌型碰任意牌 ⇒ ⚠️ 拦住 (硬证据: Q3 复盘 4 对都拦了, 6 对更该拦)

用法: python probe_r578_chiitoi_protect.py [源码路径]
退出码: 0 = 全 PASS
纪律: 导入后立即隔离 _update_work_log / auto_diag
"""
import io, os, sys, ast, importlib.util

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SRC = (sys.argv[1].strip() if len(sys.argv) > 1 and sys.argv[1].strip()
       else os.path.join(ROOT, '日麻记牌器增强版.py'))
sys.path.insert(0, ROOT)

spec = importlib.util.spec_from_file_location('zsmj_probe78', SRC)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI = mod.CompleteMahjongRecordEnhancedGUI
MahjongTile = mod.MahjongTile
from collections import Counter

GUI._update_work_log = lambda self, *a, **k: None
try: mod.auto_diag = lambda *a, **k: None
except Exception: pass

FAILS = []
NCHECK = [0]

def check(name, cond, extra=''):
    NCHECK[0] += 1
    if cond:
        print(f'  [PASS] {name}')
    else:
        print(f'  [FAIL] {name}  -> {extra}')
        FAILS.append(name)

def mk(s, v):
    return MahjongTile(s, v)

class _Var:
    def __init__(self, v='东'): self.v = v
    def get(self): return self.v

class _TM:
    wind_names = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}
    def get_my_position(self): return 'east'
    def get_relative_positions(self): return {'self': 'east', 'next': 'south',
                                               'opposite': 'west', 'prev': 'north'}

def make_g(round_wind='南', seat_wind='西', riichi=None, tiles_left=None, field=None):
    g = GUI.__new__(GUI)
    g.turn_manager = _TM()
    g.root = None
    g.round_wind_var = _Var(round_wind)
    g.player_wind_var = _Var(seat_wind)
    g.player_hands = {'east': [], 'south': [], 'west': [], 'north': []}
    g.player_melds = {'east': [], 'south': [], 'west': [], 'north': []}
    g.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
    g.player_count = 4
    g.is_sanma = False
    g.current_dora_indicators = [mk('man', 1)]
    g._get_my_abs_seat_num = lambda: 2
    g._build_abs_to_relative_seat_map = (
        lambda: {0: 'west', 1: 'north', 2: 'east', 3: 'south'})
    g.riichi_players = [riichi] if riichi else []
    g.tiles_left = tiles_left if tiles_left is not None else 40
    g._get_field_status = (lambda: field or {})
    return g


# ============================================================
print('\n=== A 源码结构验证 ===')
src_txt = open(SRC, encoding='utf-8').read()
tree = ast.parse(src_txt)
_tips_fn = _verdict_fn = None
for node in ast.walk(tree):
    if isinstance(node, ast.ClassDef) and node.name == 'CompleteMahjongRecordEnhancedGUI':
        for m in node.body:
            if isinstance(m, ast.FunctionDef):
                if m.name == '_meld_yaku_tips': _tips_fn = m
                if m.name == '_meld_verdict': _verdict_fn = m
_tips_body = ast.get_source_segment(src_txt, _tips_fn) or ''
_verdict_body = ast.get_source_segment(src_txt, _verdict_fn) or ''

check('A1 _meld_yaku_tips 是宿主类方法', _tips_fn is not None)
check('A2 _meld_verdict 是宿主类方法', _verdict_fn is not None)
check('A3 七对子标记 _chiitoi_voided 在 tips 函数体内', '_chiitoi_voided' in _tips_body)
check('A4 出口降格段含 "确定有役" 扩面',
      any('if _protect_demote:' in src_txt[i:i+800] and '确定有役' in src_txt[i:i+800]
          for i in range(len(src_txt) - 800)),
      '降格段未同时包含两处')
check('A5 _meld_verdict 含七对子闸门',
      '七对子路线作废' in _verdict_body)


# ============================================================
print('\n=== B 主场景: 6 对门清 + 碰南(场风) ⇒ ⚠️ 拦住 ===')
hand_b = [mk('man',1), mk('man',1), mk('man',2), mk('man',2),
          mk('pin',5), mk('pin',5), mk('pin',6), mk('pin',6),
          mk('sou',7), mk('sou',7), mk('sou',7),
          mk('honor',2), mk('honor',2)]
_ct_b = Counter((t.suit, t.value) for t in hand_b)
_n_pairs_b = sum(1 for c in _ct_b.values() if c >= 2)
print(f'     手牌{len(hand_b)}张, 对子数={_n_pairs_b}, 各牌={dict(_ct_b)}')
check('B0 手牌>=4 对门清', _n_pairs_b >= 4)
g_b = make_g(round_wind='南', seat_wind='西', tiles_left=30)
g_b.player_hands['east'] = list(hand_b)
tips_b = g_b._meld_yaku_tips(hand_b, [], mk('honor', 2), 'pon')
v_b = g_b._meld_verdict(tips_b, 'pon')
print(f'     tips: {tips_b}')
print(f'     verdict: {v_b!r}')
check('B1 tips 含七对子作废 ⚠️',
      any('七对子路线作废' in t for t in tips_b))
check('B2 verdict 落 ⚠️谨慎 (自动链不代)',
      v_b == '⚠️谨慎 ')
check('B3 "✅ 场风/自风役牌，碰后确定有役！" 被降到 📌',
      any(t.startswith('📌') and '确定有役' in t for t in tips_b),
      str(tips_b)[:200])


# ============================================================
print('\n=== C 降格扩面: 源码出口段同时覆盖"可做【"和"确定有役" ===')
_protect_pat = src_txt.find('if _protect_demote:')
_demote_seg = src_txt[_protect_pat:_protect_pat + 800]
print(f'     降格段 (前 400 字):\n{_demote_seg[:400]}')
check('C1 降格段含 "可做【"', '可做【' in _demote_seg)
check('C2 降格段含 "确定有役"', '确定有役' in _demote_seg)
check('C3 降格段同时覆盖两关键词',
      '可做【' in _demote_seg and '确定有役' in _demote_seg)


# ============================================================
print('\n=== D 6 对听牌型碰任意牌 ⇒ 强制 ⚠️ ===')
hand_d = [mk('man',1), mk('man',1),
          mk('pin',2), mk('pin',2),
          mk('sou',3), mk('sou',3),
          mk('man',4), mk('man',4),
          mk('pin',5), mk('pin',5),
          mk('sou',6), mk('sou',6),
          mk('honor',1)]  # 6 对 + 东孤
_ct_d = Counter((t.suit,t.value) for t in hand_d)
_n_pairs_d = sum(1 for c in _ct_d.values() if c >= 2)
print(f'     手牌{len(hand_d)}张, 对子数={_n_pairs_d}')
check('D0 手牌 6 对 (>=4)', _n_pairs_d >= 4)
g_d = make_g(round_wind='东', seat_wind='东', tiles_left=50)
g_d.player_hands['east'] = list(hand_d)
tips_d = g_d._meld_yaku_tips(hand_d, [], mk('honor', 1), 'pon')
v_d = g_d._meld_verdict(tips_d, 'pon')
print(f'     tips: {tips_d}')
print(f'     verdict: {v_d!r}')
check('D1 tips 含七对子作废 ⚠️',
      any('七对子路线作废' in t for t in tips_d))
check('D2 verdict 落 ⚠️谨慎',
      v_d == '⚠️谨慎 ')


# ============================================================
print(f'\n{"="*60}')
print(f'总检查 {NCHECK[0]} 项, FAIL {len(FAILS)} 项')
if FAILS:
    print('失败项:', FAILS)
    sys.exit(1)
else:
    print('全部通过 ✓')
    sys.exit(0)

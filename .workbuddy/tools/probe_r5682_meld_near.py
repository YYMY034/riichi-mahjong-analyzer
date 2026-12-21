# -*- coding: utf-8 -*-
"""【r56.82 真值探针】役牌对子一步近路 + 对对和差一步精确口径。

覆盖 r56.82 三处修复(旧探针 probe_r5681 不含裁决链):
  1 `_near_yakuhai_ok`:役牌对子(差1张成刻)+ 副露后听牌 ⇒ 吃/碰放行 ✅
     (修 R6/R8:此前被"张数守门"卡成 ❌);
  2 `_meld_verdict` strong_ok 认 "内定役" 关键词;
  3 对对和 potential 精确判据 m+t==3 且对子>=2(旧 `_n_tt==4` 误报
     "1 刻 + 3 对",r56.81 的 `_singles==0` 又把真差一步一并挡死)。

用法:python probe_r5682_meld_near.py [源码路径]
退出码:0 = 全 PASS;1 = 有 FAIL(变异体被判"被杀")
纪律:导入源码后立刻隔离(替换 _update_work_log),避免真程序副作用。
"""
import io
import os
import re
import sys
import ast
import importlib.util

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              errors='replace')

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SRC = (sys.argv[1].strip() if len(sys.argv) > 1 and sys.argv[1].strip()
       else os.path.join(ROOT, '日麻记牌器增强版.py'))
sys.path.insert(0, ROOT)

spec = importlib.util.spec_from_file_location('zsmj_probe62', SRC)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI = mod.CompleteMahjongRecordEnhancedGUI
MahjongTile = mod.MahjongTile
from collections import Counter

# 导入后立刻隔离:禁掉真程序副作用(工作日志 / 自动诊断)
GUI._update_work_log = lambda self, *a, **k: None
try:
    mod.auto_diag = lambda *a, **k: None
except Exception:
    pass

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
    def __init__(self, v='东'):
        self.v = v

    def get(self):
        return self.v


class _TM:
    wind_names = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}
    player_wind = '西'

    def get_my_position(self):
        return 'east'

    def get_relative_positions(self):
        return {'self': 'east', 'next': 'south',
                'opposite': 'west', 'prev': 'north'}


def make_g(round_wind='东', seat_wind='西'):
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
    g.riichi_players = []
    g.tiles_left = 40
    g._get_field_status = lambda: {'rank': 2, 'gap_above': 0, 'gap_leader': 0}
    return g


g = make_g()

# ============================================================
print('\n=== A 源码级(R6 事故的直接防线:赋值顺序 + 关键词)==')
src_txt = open(SRC, encoding='utf-8').read()
try:
    tree = ast.parse(src_txt)
except SyntaxError as e:
    check('A0 源码可解析', False, repr(e))
    tree = None

_near_line = None
_furiten_line = None
_strong_in_verdict = False
if tree is not None:
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == '_meld_yaku_tips':
            for sub in ast.walk(node):
                if (isinstance(sub, ast.Assign) and sub.targets
                        and isinstance(sub.targets[0], ast.Name)):
                    nm = sub.targets[0].id
                    if nm == '_near_yakuhai_ok' and _near_line is None:
                        _near_line = sub.lineno
                    if nm == '_full_furiten_after' and _furiten_line is None:
                        _furiten_line = sub.lineno
        if isinstance(node, ast.FunctionDef) and node.name == '_meld_verdict':
            seg = ast.get_source_segment(src_txt, node) or ''
            if "'内定役' in t" in seg:
                _strong_in_verdict = True

check('A1 _meld_yakuhai_ok 在 _meld_yaku_tips 内且晚于 _full_furiten_after 赋值',
      _near_line is not None and _furiten_line is not None
      and _near_line > _furiten_line,
      f'near={_near_line} furiten={_furiten_line}')
check('A2 _meld_verdict 的 strong_ok 认 "内定役" 关键词',
      _strong_in_verdict)

# ============================================================
print('\n=== B R6/R8:吃嵌张 + 役牌对子一步近路 ⇒ ✅推荐 ===')
H_R5 = [mk('man', 2), mk('man', 3), mk('man', 5), mk('man', 6),
        mk('pin', 7), mk('pin', 8), mk('sou', 2), mk('sou', 3),
        mk('sou', 4), mk('sou', 5), mk('sou', 5), mk('pin', 9),
        mk('honor', 1), mk('honor', 1)]
try:
    t6 = g._meld_yaku_tips(H_R5, [], mk('man', 4), 'chi',
                           [mk('man', 3), mk('man', 5)])
    v6 = g._meld_verdict(t6, 'chi').strip()
except Exception as e:
    t6, v6 = [], 'EXC:%r' % (e,)
check('B1 吃嵌张后裁决 = ✅推荐(役牌对子 1 张内定役)', v6 == '✅推荐', v6)
check('B2 文案保留"嵌张"成本提示', any('嵌张' in t for t in t6), f'{t6}')
check('B3 文案点明"1 张内定役"', any('内定役' in t for t in t6), f'{t6}')
check('B4 风险照报:⚠️ 只剩【役牌】一条役路',
      any(t.startswith('⚠️') and '只剩【役牌】' in t for t in t6), f'{t6}')

# ============================================================
print('\n=== C 碰丢立直 + 役牌对子一步近路 ⇒ 不落 ⚠️/❌ ===')
# 门清 33m 1z1z 456m 789m 99p 5p;碰 3m 丢立直,副露后听牌 + 1z1z 差1张成刻
H_P = [mk('man', 3), mk('man', 3), mk('honor', 1), mk('honor', 1),
       mk('man', 4), mk('man', 5), mk('man', 6), mk('man', 7),
       mk('man', 8), mk('man', 9), mk('pin', 9), mk('pin', 9), mk('pin', 5)]
try:
    tp = g._meld_yaku_tips(H_P, [], mk('man', 3), 'pon')
    vp = g._meld_verdict(tp, 'pon').strip()
except Exception as e:
    tp, vp = [], 'EXC:%r' % (e,)
check('C1 碰后听牌 + 役牌对子差1张 ⇒ ✅推荐(不被"废立直"摁住)',
      vp == '✅推荐', f'{vp} | {tp}')

# ============================================================
print('\n=== D 对对和差一步:精确口径(S1b 误报 / 真差一步)==')
# D1 S1b:1 刻 + 3 对(碰 3m 后 333m + 55p/77s/东东 + 散张)⇒ 不许报"差一步"
H_A = [mk('man', 3), mk('man', 3), mk('pin', 5), mk('pin', 5),
       mk('sou', 7), mk('sou', 7), mk('honor', 1), mk('honor', 1),
       mk('man', 2), mk('man', 4), mk('man', 6), mk('pin', 8), mk('pin', 9)]
try:
    ha = list(H_A)
    ha.remove(mk('man', 3))
    ha.remove(mk('man', 3))
    mel_a = [{'tiles': [mk('man', 3)] * 3, 'type': 'pon', 'from': 'west'}]
    ra = g._open_hand_yaku_routes(ha, mel_a)
    pot_names = [n for n, _ in (ra.get('potential') or [])]
    ms_a = g._analyze_meld_suggestions(list(H_A), Counter(H_A), False)
except Exception as e:
    ra, pot_names, ms_a = {}, ['EXC:%r' % (e,)], []
check('D1 1 刻 + 3 对(333m+55p/77s/东东)不报对子和差一步',
      '对对和' not in pot_names, f'{pot_names}')
check('D2 S1b 全链不再假报"再碰/摸一组刻子"',
      not any('再碰/摸一组刻子' in a for a in ms_a), f'{ms_a}')

# D3 真·差一步:333m(碰)+555p+777s+99s+44m+2m ⇒ m+t=3、对子 2
H_G = [mk('man', 3), mk('man', 3), mk('pin', 5), mk('pin', 5), mk('pin', 5),
       mk('sou', 7), mk('sou', 7), mk('sou', 7), mk('sou', 9), mk('sou', 9),
       mk('man', 4), mk('man', 4), mk('man', 2)]
try:
    hg = list(H_G)
    hg.remove(mk('man', 3))
    hg.remove(mk('man', 3))
    mel_g = [{'tiles': [mk('man', 3)] * 3, 'type': 'pon', 'from': 'west'}]
    rg = g._open_hand_yaku_routes(hg, mel_g)
    gnames = [n for n, _ in (rg.get('potential') or [])]
    ms_g = g._analyze_meld_suggestions(list(H_G), Counter(H_G), False)
except Exception as e:
    gnames, ms_g = ['EXC:%r' % (e,)], []
check('D3 真差一步(3 刻 + 2 对)⇒ potential 含"对对和"',
      '对对和' in gnames, f'{gnames}')
check('D4 真差一步文案点名"再碰/摸一组刻子"',
      any('对对和' in a and '再碰/摸一组刻子' in a for a in ms_g), f'{ms_g}')

# D5 r56.81 事故钉:杠 2222s + 111p + 6688s ⇒ 不许报对对和
try:
    h5 = [mk('pin', 1)] * 3 + [mk('pin', 2), mk('pin', 3), mk('pin', 4)] + \
         [mk('sou', 6), mk('sou', 6), mk('sou', 8), mk('sou', 8)]
    mel5 = [{'tiles': [mk('sou', 2)] * 4, 'type': 'kan', 'from': 'west'}]
    r5 = g._open_hand_yaku_routes(h5, mel5)
    n5 = [n for n, _ in (r5.get('potential') or [])]
except Exception as e:
    n5 = ['EXC:%r' % (e,)]
check('D5 杠+111p+6688s(234p 是顺子)不报对对和', '对对和' not in n5, f'{n5}')

print('\n' + '=' * 60)
print(f' 结果:总检查={NCHECK[0]}  FAIL={len(FAILS)}  '
      f'PASS={NCHECK[0] - len(FAILS)}')
if FAILS:
    print(' 失败项:' + '; '.join(FAILS))
print('=' * 60)
sys.exit(1 if FAILS else 0)
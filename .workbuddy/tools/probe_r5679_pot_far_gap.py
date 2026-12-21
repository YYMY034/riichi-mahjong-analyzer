# -*- coding: utf-8 -*-
"""r56.79 · #85 远景文案按 potential 实际张数 探针

目标（验证口径，解决 P2-2 "差≥2张"写死问题）：
  1. 终盘（tiles_left<=12）且远景为"一气通顺（差1张）"时，
     文案显示 "远景差1张基本悬空到流局"（不再写死 差 2 张）；
  2. 废立直且远景为"一气通顺（差1张）"时，
     文案显示 "役只能靠差1张的远景"（不再写死 差≥2张）；
  3. 源码级断言：`_pot_far_gap` 存在且被 `_endgame`/`_richi_lost` 双分支使用，
     不再存在硬编码 "差 2 张" / "差≥2张" 文本。

设计纪律（MEMORY 探针/变异纪律）：
  · 支持 argv[1] 指定被测源码路径（变异体必须能真正被加载）；
  · 导入后立刻隔离 auto_diag / _update_work_log（不污染实盘日志）；
  · 所有断言都有区分度，无空断言，禁用 ck(name, True)。
"""
import sys
import os
import importlib.util

CUR_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(CUR_DIR))
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    ROOT, '日麻记牌器增强版.py')
_SRC_DIR = os.path.dirname(os.path.abspath(SRC))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

spec = importlib.util.spec_from_file_location('mj_probe_r5679', SRC)
CUR = importlib.util.module_from_spec(spec)
sys.modules['mj_probe_r5679'] = CUR
spec.loader.exec_module(CUR)

CUR.auto_diag = lambda msg, tag='AUTO': None

FAILS = []
N_PASS = 0


def ck(name, cond, extra=''):
    global N_PASS
    if cond:
        N_PASS += 1
        print(f'  [PASS] {name}')
    else:
        FAILS.append(name)
        print(f'  [FAIL] {name}  {extra}')


from mahjong_analyzer_complete import MahjongTile as MT


class _TM:
    def get_my_position(self):
        return 0

    wind_names = {0: '东'}


def mk(tiles_left=70):
    g = CUR.CompleteMahjongRecordEnhancedGUI.__new__(
        CUR.CompleteMahjongRecordEnhancedGUI)
    g.is_sanma = False
    g.turn_manager = _TM()
    g.public_discards = {0: []}
    g.player_melds = {0: [], 1: [], 2: [], 3: []}
    g.tiles_left = tiles_left
    return g


def parse(s):
    out = []
    for tok in s.split():
        tok = tok.strip()
        if not tok:
            continue
        if tok[-1] in 'mps':
            suit = {'m': 'man', 'p': 'pin', 's': 'sou'}[tok[-1]]
            out += [MT(suit, int(c)) for c in tok[:-1]]
        elif tok[-1] == 'z':
            out += [MT('honor', int(c)) for c in tok[:-1]]
    return out


print('=' * 66)
print(' A. _pot_far_gap 单元功能与步数解析')
print('=' * 66)

pot_sample_1 = [('一气通顺', '差1张'), ('断幺九', '暗手剩2张幺九，两巡内可成')]
res_1 = CUR.CompleteMahjongRecordEnhancedGUI._pot_far_gap(pot_sample_1)
ck('A1 包含 差1张 时能正确解析出 steps=1',
   res_1 is not None and res_1[2] == 1, str(res_1))

pot_sample_2 = [('断幺九', '暗手剩2张幺九，两巡内可成'), ('三色同顺', '差3张')]
res_2 = CUR.CompleteMahjongRecordEnhancedGUI._pot_far_gap(pot_sample_2)
ck('A2 包含 两巡内可成 与 差3张 时正确取最近步数=2',
   res_2 is not None and res_2[2] == 2, str(res_2))

pot_sample_3 = [('对对和', '再碰/摸一组刻子即成')]
res_3 = CUR.CompleteMahjongRecordEnhancedGUI._pot_far_gap(pot_sample_3)
ck('A3 不可数步数返回 None', res_3 is None, str(res_3))


print('=' * 66)
print(' B. 终盘分支(_endgame)动态步数输出')
print('=' * 66)

# 123m 456m 78m 55p 4s 7s 1p 碰 5p：一气通顺「差1张」
g_end = mk(tiles_left=10)
hand_end = parse('123m 456m 78m 55p 4s 7s 1p')
tile_end = MT('pin', 5)
tips_end = g_end._meld_yaku_tips(list(hand_end), [], tile_end, 'pon')

ck('B1 终盘分支输出包含 "远景差1张基本悬空"',
   any('远景差1张基本悬空' in t for t in tips_end), str(tips_end))
ck('B2 终盘分支不包含旧硬编码 "差2张" 或 "差 2 张"',
   not any('远景差2张基本悬空' in t or '远景差 2 张基本悬空' in t for t in tips_end),
   str(tips_end))


print('=' * 66)
print(' C. 废立直分支(_richi_lost)动态步数输出')
print('=' * 66)

# 123m 456m 78m 55p 4s 7s 1p 碰 5p（非终盘 tiles_left=70，一向听，一气通顺「差1张」，废立直）
g_lost = mk(tiles_left=70)
hand_lost = parse('123m 456m 78m 55p 4s 7s 1p')
tile_lost = MT('pin', 5)
tips_lost = g_lost._meld_yaku_tips(list(hand_lost), [], tile_lost, 'pon')

ck('C1 废立直分支输出包含 "役只能靠差1张的远景"',
   any('役只能靠差1张的远景' in t for t in tips_lost), str(tips_lost))
ck('C2 废立直分支不包含旧硬编码 "差≥2张"',
   not any('差≥2张' in t for t in tips_lost), str(tips_lost))


print('=' * 66)
print(' D. 源码静态断言')
print('=' * 66)

with open(SRC, encoding='utf-8') as f:
    src_lines = f.readlines()

# 过滤注释后检查代码字符串
code_lines = [line for line in src_lines if not line.strip().startswith('#')]
code_text = ''.join(code_lines)

ck('D1 源码定义了 _pot_far_gap 静态方法',
   'def _pot_far_gap(potential):' in code_text)
ck('D2 _meld_yaku_tips 中调用了 _pot_far_gap',
   'self._pot_far_gap(after.get(\'potential\'))' in code_text)
ck('D3 提示文案中旧死硬串 "差 2 张" / "差≥2张" 已彻底清除',
   '基本悬空到流局' in code_text and '远景差 2 张' not in code_text and '靠差≥2张' not in code_text)


print('=' * 66)
if FAILS:
    print(f'TOTAL: PASS={N_PASS} FAIL={len(FAILS)}')
    for f in FAILS:
        print(f'  FAILED: {f}')
    sys.exit(1)

print(f'TOTAL: PASS={N_PASS} FAIL=0')
sys.exit(0)

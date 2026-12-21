"""【r56.79 #82 探针】场况进裁决（落后追分/差1位仅1400点时提速吃权重高于保门清）

验证：
1. 场景 A（差1位仅1400点追分）：有成立役路（三色同顺）+ 吃牌提速 ⇒
   门清 ⚠️ 降格为 📌，输出场况提速 ✅，裁决为 ✅推荐 。
2. 场景 B（大幅领先稳守）：同样牌型吃牌 ⇒ 保持门清 ⚠️ 警示，不给场况追分提速。
3. 场景 C（无役死手）：落后追分场况但副露后无役死手 ⇒ 维持 ❌不推荐（役判断第一位）。
4. 静态断言：关键场况判断逻辑在位。
"""

import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, '日麻记牌器增强版.py')

_SRC_DIR = os.path.dirname(os.path.abspath(SRC))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

spec = importlib.util.spec_from_file_location('mj_probe_r5679_fc', SRC)
CUR = importlib.util.module_from_spec(spec)
sys.modules['mj_probe_r5679_fc'] = CUR
spec.loader.exec_module(CUR)

CUR.auto_diag = lambda msg, tag='AUTO': None
if hasattr(CUR.CompleteMahjongRecordEnhancedGUI, '_update_work_log'):
    CUR.CompleteMahjongRecordEnhancedGUI._update_work_log = lambda *a, **k: None

from mahjong_analyzer_complete import MahjongTile as MT

FAILS = []
N_PASS = 0


def ck(name, cond, extra=''):
    global N_PASS
    if cond:
        N_PASS += 1
        print(f'  [PASS] {name}')
    else:
        FAILS.append(name)
        print(f'  [FAIL] {name} {extra}')


def parse(s):
    out = []
    for tok in s.split():
        if tok[-1] == 'm':
            out += [MT('man', int(c)) for c in tok[:-1]]
        elif tok[-1] == 'p':
            out += [MT('pin', int(c)) for c in tok[:-1]]
        elif tok[-1] == 's':
            out += [MT('sou', int(c)) for c in tok[:-1]]
        elif tok[-1] == 'z':
            out += [MT('honor', int(c)) for c in tok[:-1]]
    return out


class _TM:
    def get_my_position(self):
        return 0
    wind_names = {0: '东'}


def mk(scores=[25000, 25000, 25000, 25000], tiles_left=60):
    g = CUR.CompleteMahjongRecordEnhancedGUI.__new__(CUR.CompleteMahjongRecordEnhancedGUI)
    g.is_sanma = False
    g.turn_manager = _TM()
    g.public_discards = {0: []}
    g.player_melds = {0: [], 1: [], 2: [], 3: []}
    g.tiles_left = tiles_left
    g.game_scores = list(scores)
    g.game_chang = 0
    g.game_ju = 0
    g.majsoul_game_state = None
    return g


print('=' * 66)
print(' A. 差1位仅1400点追分：提速吃权重高于保门清')
print('=' * 66)

# 234m 234p 23s 789s 99m 吃 4s（23s 吃 4s 组 234s 顺子，成三色同顺，且听 9m）
# 原手牌 13 张：234m 234p 23s 789s 99m
# 吃 4s 组成 234s 顺子，吃后暗手：234m 234p 789s 99m（听 9m，三色同顺成立，无字牌无役牌）
h_sanshoku = parse('234m 234p 23s 789s 99m')
tile_4s = MT('sou', 4)
chi_23s = parse('23s')

# 我 25000 点 2位，1位 26400 点，差1位恰好 1400 点！
g_chase1400 = mk([25000, 26400, 24000, 24600], tiles_left=50)
tips_a = g_chase1400._meld_yaku_tips(list(h_sanshoku), [], tile_4s, 'chi', chi_23s)
v_a = CUR.CompleteMahjongRecordEnhancedGUI._meld_verdict(tips_a, 'chi')

ck('A1 差1位1400点且吃牌提速成立三色，裁决为 ✅推荐 ', v_a == '✅推荐 ', f'verdict={v_a}')
ck('A2 输出了差1位仅1400点的场况行',
   any('差1位仅1400点' in t and '速度优先' in t for t in tips_a), str(tips_a))
ck('A3 门清专役从 ⚠️ 降为 📌 提示（不拦截推荐）',
   any(t.startswith('📌') and '门清专役' in t for t in tips_a)
   and not any(t.startswith('⚠️') and '门清专役' in t for t in tips_a), str(tips_a))
ck('A4 输出场况提速放行行（确定成立）',
   any('✅ 场况提速' in t and '确定成立' in t for t in tips_a), str(tips_a))


print('=' * 66)
print(' B. 大幅领先稳守对照：不给场况追分放行')
print('=' * 66)

# 我 45000 点 1位，领先 20000 点，非终盘
g_lead = mk([45000, 25000, 15000, 15000], tiles_left=50)
tips_b = g_lead._meld_yaku_tips(list(h_sanshoku), [], tile_4s, 'chi', chi_23s)

ck('B1 领先稳守时不出现差1位仅1400点',
   not any('差1位仅' in t for t in tips_b), str(tips_b))
ck('B2 领先稳守时不出现场况提速追分放行行',
   not any('✅ 场况提速' in t for t in tips_b), str(tips_b))
ck('B3 领先稳守时保持门清专役 ⚠️ 警示',
   any(t.startswith('⚠️') and '门清专役' in t for t in tips_b), str(tips_b))


print('=' * 66)
print(' C. 役判断第一位对照：无役死手绝不因落后而放行')
print('=' * 66)

# 123m 456p 789s 1p 9p 1s 9s 吃 2p（吃进后全手无役且全 dead）
h_dead = parse('123m 456p 789s 1p 9p 1s 9s')
tile_2p = MT('pin', 2)
chi_13p = parse('1p 3p') if False else [MT('pin', 1), MT('pin', 3)]
# 构造一个无役手牌吃牌
h_dead2 = parse('123m 456m 23s 1p 9p 1s 9s 7z')
tips_c = g_chase1400._meld_yaku_tips(list(h_dead2), [], tile_4s, 'chi', chi_23s)
v_c = CUR.CompleteMahjongRecordEnhancedGUI._meld_verdict(tips_c, 'chi')

ck('C1 无役死手即使落后追分也绝不升推荐（坚守 ❌不推荐）',
   v_c == '❌不推荐 ', f'verdict={v_c}')
ck('C2 无役死手不出现场况提速放行',
   not any('✅ 场况提速' in t for t in tips_c), str(tips_c))


print('=' * 66)
print(' D. 源码静态结构断言')
print('=' * 66)

with open(SRC, encoding='utf-8') as f:
    src_text = f.read()

ck('D1 源码包含 _is_chase_state 判断',
   '_is_chase_state =' in src_text)
ck('D2 源码覆盖差1位 0 < _gap1 <= 3000 点区间',
   '0 < _gap1 <= 3000' in src_text)
ck('D3 源码将门清专役降为 📌 提示',
   't.replace(\'⚠️\', \'📌\') + "（落后追分速度优先，不固守门清）"' in src_text)
ck('D4 源码包含场况提速放行行生成',
   'f"✅ 场况提速：落后追分（差1位{_fmt(_gap1)}点），"' in src_text)


print('=' * 66)
print(f' 汇总: {N_PASS} 通过, {len(FAILS)} 失败')
print('=' * 66)
if FAILS:
    print('FAIL LIST:', FAILS)
    sys.exit(1)
print('ALL PASS')
sys.exit(0)

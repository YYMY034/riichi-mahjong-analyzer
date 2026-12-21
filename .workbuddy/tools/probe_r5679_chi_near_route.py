"""【r56.79 #81 探针】吃硬门槛认近路（落后追分提速放行，领先保分谨慎）

验证：
1. 落后追分（3/4位或落后>=10000点）+ 吃后听牌 + 有打掉即成近路 ⇒ 升 ✅推荐。
2. 领先保分（1/2位且分差小）+ 吃后听牌 + 有打掉即成近路 ⇒ 降 ⚠️谨慎。
3. 远景役路（如差2张）或吃后未听牌 ⇒ 维持 ❌不推荐。
4. 源码静态结构合规（保留 if action == 'chi' 与 吃后没有**成立**役路 关键字）。
"""

import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, '日麻记牌器增强版.py')

_SRC_DIR = os.path.dirname(os.path.abspath(SRC))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

spec = importlib.util.spec_from_file_location('mj_probe_r5679_chi', SRC)
CUR = importlib.util.module_from_spec(spec)
sys.modules['mj_probe_r5679_chi'] = CUR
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
print(' A. 落后追分场景：吃近路升 ✅推荐')
print('=' * 66)

# 234m 456m 22s 45s 1p 67s 吃 8s（用 67s 吃进 8s 组成 678s 顺子）
# 吃后暗手 234m 456m 22s 45s 1p（11张，听牌，暗手剩 1 张幺九 1p 打掉即成断幺九）
h_near = parse('234m 456m 22s 45s 1p 67s')
tile_8s = MT('sou', 8)
chi_67s = parse('67s')

# 我 10000 点（4位），落后追分
g_behind = mk([10000, 35000, 30000, 25000])
tips_behind = g_behind._meld_yaku_tips(list(h_near), [], tile_8s, 'chi', chi_67s)
v_behind = CUR.CompleteMahjongRecordEnhancedGUI._meld_verdict(tips_behind, 'chi')

ck('A1 落后追分且吃后有打掉即成近路裁决为 ✅推荐 ', v_behind == '✅推荐 ', f'verdict={v_behind}')
ck('A2 落后追分包含提速放行文案',
   any('提速吃放行（确定成立）' in t for t in tips_behind), str(tips_behind))
ck('A3 虽无成立役但近路不出现硬 ❌ 这手不吃',
   not any('这手不吃' in t for t in tips_behind), str(tips_behind))


print('=' * 66)
print(' B. 领先保分场景：吃近路降 ⚠️谨慎（不硬 ❌）')
print('=' * 66)

# 我 35000 点（1位），领先保分
g_lead = mk([35000, 25000, 20000, 20000])
tips_lead = g_lead._meld_yaku_tips(list(h_near), [], tile_8s, 'chi', chi_67s)
v_lead = CUR.CompleteMahjongRecordEnhancedGUI._meld_verdict(tips_lead, 'chi')

ck('B1 领先保分且吃后有近路裁决为 ⚠️谨慎 ', v_lead == '⚠️谨慎 ', f'verdict={v_lead}')
ck('B2 领先保分包含保分场景谨慎吃文案',
   any('保分场景谨慎吃' in t for t in tips_lead), str(tips_lead))
ck('B3 领先保分不硬 ❌ 这手不吃',
   not any('这手不吃' in t for t in tips_lead), str(tips_lead))


print('=' * 66)
print(' C. 远景役路/未听牌场景：维持 ❌硬门槛')
print('=' * 66)

# 123m 456m 22s 4s 7s 1p 67s 吃 8s：吃后 123m 456m 22s 4s 7s 1p（未听牌/远景）
h_far = parse('123m 456m 22s 4s 7s 1p 67s')
g_far = mk([10000, 35000, 30000, 25000])
tips_far = g_far._meld_yaku_tips(list(h_far), [], tile_8s, 'chi', chi_67s)
v_far = CUR.CompleteMahjongRecordEnhancedGUI._meld_verdict(tips_far, 'chi')

ck('C1 远景或未听牌吃牌维持 ❌不推荐 ', v_far == '❌不推荐 ', f'verdict={v_far}')
ck('C2 远景或未听牌输出包含 ❌ 吃后没有**成立**役路',
   any('❌ 吃后没有**成立**役路' in t for t in tips_far), str(tips_far))


print('=' * 66)
print(' D. 源码静态断言与回归防回退')
print('=' * 66)

with open(SRC, encoding='utf-8') as f:
    src_text = f.read()

ck('D1 源码保留 if action == \'chi\': 分支（兼容 probe_r5633 B2）',
   "if action == 'chi':" in src_text)
ck('D2 源码保留 \"吃后没有**成立**役路\" 字符串',
   '吃后没有**成立**役路' in src_text)
ck('D3 源码包含近路放行逻辑判断（_pot_near/_pot_ty_live 合并 tier）',
   '_pot_near or _pot_ty_live' in src_text and '_sh_a <= 1' in src_text)
ck('D4 源码包含提速吃放行（确定成立）',
   '提速吃放行（确定成立）' in src_text)


print('=' * 66)
print(f' 汇总: {N_PASS} 通过, {len(FAILS)} 失败')
print('=' * 66)
if FAILS:
    print('FAIL LIST:', FAILS)
    sys.exit(1)
print('ALL PASS')
sys.exit(0)

"""【r56.89 探针】吃硬门槛认断幺九"打掉即成"potential（修口径分裂）

实盘现场（2026-10-24 第5局 00:58:55，logs/mahjong_session_20261024_010123）：
  手牌 2378m 67889p 2244s，东家出 6万，吃 6万7万8万。
  程序输出自相矛盾：
    "✅ 吃后仍有役可做：【断幺九】（暗手剩1张幺九，打掉即成）"
    "❌ 吃后没有**成立**役路（上面都是远景）—— 吃一定要能有役，这手不吃"
  ⇒ 裁决 ❌不推荐，该吃的提速不吃（同型 00:59:18 吃4万）。

根因：两套"打掉即成"口径打架——
  · `_open_hand_yaku_routes` 生成 potential 的 `_ty_live`（r56.57）：
    打掉幺九**不退向听**即生成（_s_post <= _s_pre）；
  · `_meld_yaku_tips` 近路复验 `_ok`（r56.36）：要求**移除后仍听牌**
    （_locked_shanten_core(rest) <= 0）。
  吃后向听 1 时（役锁了还没听牌），`_ok` 失败 ⇒ `_pot_near=False`
  ⇒ 吃硬门槛落 ❌"上面都是远景"，与两行上的 ✅ potential 行自相矛盾。

修复（r56.89）：
  ① 新增 `_pot_ty_live`（potential 含断幺九"打掉即成"即活路）；
  ② 吃硬门槛合并 tier：`(_pot_near or _pot_ty_live) and _sh_a <= 1
     and _speed_gain >= 1` ⇒ 落后 ✅ / 领先 ⚠️；
  ③ ❌ else 分型：有近路但条件不足时写实况（"虽有近路，但…提速不足"），
     不再谎称"上面都是远景"；无近路才保留原句。

验证：
  A. 00:58:55 同型（向听1+断幺九打掉即成+提速1）⇒ 落后 ✅推荐 / 领先 ⚠️谨慎；
  B. r56.79 A/B/C 对照不回退（已听牌 _pot_near ✅/⚠️、两巡内可成 ❌）；
  C. 新 ❌ 分型：有近路但提速不足 ⇒ ❌ 且文案不再谎称远景；
  D. 源码静态断言（_pot_ty_live / 合并 tier / 提速前提 / 分型文案）。
"""

import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, '日麻记牌器增强版.py')

_SRC_DIR = os.path.dirname(os.path.abspath(SRC))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

spec = importlib.util.spec_from_file_location('mj_probe_r5689', SRC)
CUR = importlib.util.module_from_spec(spec)
sys.modules['mj_probe_r5689'] = CUR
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


def mk(scores=[25000, 25000, 25000, 25000], tiles_left=44):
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


def verdict_of(g, hand, tile, action, chi_tiles):
    tips = g._meld_yaku_tips(list(hand), [], tile, action, chi_tiles)
    v = CUR.CompleteMahjongRecordEnhancedGUI._meld_verdict(tips, action)
    return tips, v


# ======================================================================
print('=' * 66)
print(' A. r56.89 实盘同型：吃6万（差一手听牌+断幺九打掉即成+提速1）')
print('=' * 66)

# 00:58:55：2378m 67889p 2244s 吃 6万（7万8万+6万 ⇒ 678m）
# 吃后暗手 23m 67889p 2244s（幺九 9p 一张，打掉不断幺九路）+ 678m
# before 向听2 / after 向听1（提速1），potential=断幺九"暗手剩1张幺九，打掉即成"
h_bug = parse('2378m 67889p 2244s')
t6m = MT('man', 6)
chi78m = parse('78m')

g_behind = mk([10000, 35000, 30000, 25000])     # 4位落后追分
tips_b, v_b = verdict_of(g_behind, h_bug, t6m, 'chi', chi78m)
ck('A1 落后追分：差一手听牌+打掉即成近路裁决为 ✅推荐 ',
   v_b == '✅推荐 ', f'verdict={v_b}')
ck('A2 落后追分包含"差一手听牌"提速放行文案',
   any('吃后打掉即成近路差一手听牌' in t for t in tips_b)
   and any('提速吃放行（确定成立）' in t for t in tips_b), str(tips_b))
ck('A3 落后追分不出现硬 ❌ 这手不吃',
   not any('这手不吃' in t for t in tips_b), str(tips_b))

g_lead = mk([35000, 25000, 20000, 20000])       # 1位领先保分
tips_l, v_l = verdict_of(g_lead, h_bug, t6m, 'chi', chi78m)
ck('A4 领先保分：同型降 ⚠️谨慎 ',
   v_l == '⚠️谨慎 ', f'verdict={v_l}')
ck('A5 领先保分包含保分场景谨慎吃文案',
   any('保分场景谨慎吃' in t for t in tips_l), str(tips_l))
ck('A6 领先保分不出现硬 ❌ 这手不吃',
   not any('这手不吃' in t for t in tips_l), str(tips_l))

# ======================================================================
print('=' * 66)
print(' B. r56.79 对照不回退（已听牌 _pot_near ✅/⚠️、两巡内可成 ❌）')
print('=' * 66)

# r56.79 A/B：234m 456m 22s 45s 1p 67s 吃 8s ⇒ 吃后听牌 + _pot_near=True
h_ab = parse('234m 456m 22s 45s 1p 67s')
t8s = MT('sou', 8)
chi67s = parse('67s')
tips_ab, v_ab = verdict_of(mk([10000, 35000, 30000, 25000]), h_ab, t8s, 'chi', chi67s)
ck('B1 r56.79 A（吃后已听牌+近路）落后仍 ✅推荐 ',
   v_ab == '✅推荐 ', f'verdict={v_ab}')
ck('B2 r56.79 A 文案保留"且已听牌"（_sh_a<=0 档未被动）',
   any('吃后打掉即成近路且已听牌' in t for t in tips_ab), str(tips_ab))

tips_abb, v_abb = verdict_of(mk([35000, 25000, 20000, 20000]), h_ab, t8s, 'chi', chi67s)
ck('B3 r56.79 B（同型领先）仍 ⚠️谨慎 ',
   v_abb == '⚠️谨慎 ', f'verdict={v_abb}')

# r56.79 C：123m 456m 22s 4s 7s 1p 67s 吃 8s ⇒ 2张幺九"两巡内可成"（非"打掉即成"）
# _pot_ty_live 只认"打掉即成" ⇒ 不该被误放行；speed_gain=0 双重保护
h_c = parse('123m 456m 22s 4s 7s 1p 67s')
tips_c, v_c = verdict_of(mk([10000, 35000, 30000, 25000]), h_c, t8s, 'chi', chi67s)
ck('B4 r56.79 C（两巡内可成/未听牌）仍 ❌不推荐 ',
   v_c == '❌不推荐 ', f'verdict={v_c}')
# 【r58.45】B5 原断言是"保留（上面都是远景）原句"——**前提错了**。
# 这手的 after.potential 是「('断幺九','暗手剩2张幺九，两巡内可成')」，
# 明确存在近路 ⇒ 说"上面都是远景"就是谎报（同一屏上一行还写着
# ✅ 吃后仍有役可做）。r58.45 把"两巡内可成"并入 `_why` 分支，
# 文案改成说出真实原因。断言同步改为"必须说出近路 + 提速不足"。
ck('B5 r56.79 C 文案不再谎称远景（必须点出“两巡内可成”）',
   any('（上面都是远景）' not in t for t in tips_c)
   and any('两巡内可成' in t and '❌' in t for t in tips_c),
   str([t for t in tips_c if '❌' in t]))

# ======================================================================
print('=' * 66)
print(' C. 新 ❌ 分型：有近路但提速不足 ⇒ ❌ 且文案不再谎称远景')
print('=' * 66)

# 234m 456m 22s 4s 7s 1p 67s 吃 8s：before/after 向听均 1（提速0），
# 但吃后暗手剩 1 张幺九（1p）打掉即成断幺九 ⇒ _pot_ty_live=True。
# 旧代码同样落 ❌，但理由是"上面都是远景"（与 ✅ potential 行自相矛盾）；
# 新分型应写"（虽有近路，但提速不足）"。
h_d = parse('234m 456m 22s 4s 7s 1p 67s')
tips_d, v_d = verdict_of(mk([10000, 35000, 30000, 25000]), h_d, t8s, 'chi', chi67s)
ck('C1 有近路但提速不足仍 ❌不推荐 ',
   v_d == '❌不推荐 ', f'verdict={v_d}')
ck('C2 ❌ 文案改写实况"（虽有近路，但提速不足）"',
   any('（虽有近路，但提速不足）' in t for t in tips_d), str(tips_d))
ck('C3 ❌ 文案不再谎称"（上面都是远景）"',
   not any('（上面都是远景）' in t for t in tips_d), str(tips_d))

# ======================================================================
print('=' * 66)
print(' D. 源码静态断言与回归防回退')
print('=' * 66)

with open(SRC, encoding='utf-8') as f:
    src_text = f.read()

ck('D1 源码定义 _pot_ty_live（断幺九打掉即成 potential 活性标志）',
   '_pot_ty_live = any(' in src_text)
ck('D2 源码吃硬门槛为 _pot_near/_pot_ty_live 合并 tier',
   '(_pot_near or _pot_ty_live)' in src_text)
ck('D3 合并 tier 要求提速>=1（不提速的吃不叫提速吃）',
   '_speed_gain is not None and _speed_gain >= 1' in src_text)
ck('D4 合并 tier 向听放宽到 <=1（差一手听牌可放行）',
   '_sh_a is not None and _sh_a <= 1' in src_text)
ck('D5 源码保留无近路分支的"（上面都是远景）"原句',
   '（上面都是远景）' in src_text)
ck('D6 源码保留"❌ 吃后没有**成立**役路"前缀（probe_r5679 C2/D2 兼容）',
   '吃后没有**成立**役路' in src_text)
ck('D7 源码保留提速吃放行（确定成立）文案',
   '提速吃放行（确定成立）' in src_text)


print('=' * 66)
print(f' 汇总: {N_PASS} 通过, {len(FAILS)} 失败')
print('=' * 66)
if FAILS:
    print('FAIL LIST:', FAILS)
    sys.exit(1)
print('ALL PASS')
sys.exit(0)

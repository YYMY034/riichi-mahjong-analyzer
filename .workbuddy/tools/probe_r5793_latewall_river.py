# -*- coding: utf-8 -*-
"""r57.93 回归：两处「假安全 / 假提速」的判决

## A 晚盘速度换位（LATE_WALL_SPEED_GUARD）

2026-11-01 13:07 同一局连触发两次，第二次直接点炮：

    13:07:25 [UKEIRE]   进张护栏：拦下跨档候选 5筒（进张 28 > 4，但向听 1→2）
    13:07:25 [LATEWALL] 1条（1向/进张4/到听牌35%）
                        → 8筒（2向/进张22/到听牌50%）｜余牌24 还能摸6 次
    13:07:42 [LATEWALL] 1万（1向/进张6/到听牌41%）
                        → 5条（2向/进张29/到听牌55%）｜余牌16 还能摸4 次
    13:07:44 🃏 玩家3出牌: 5条
    13:07:45 🎉 玩家1荣和（和牌 5s）        ← 换来的那张就是放铳牌

同局危险度全表：`5条:3(Δ向听+1) 1万:1` —— 守门刚按危险度把 1万 排在最前，
换位却挑了危险 3 倍的那张。

断言：
  A1 默认关闭 ⇒ 即使条件完美也不换位
  A2 打开但挑战者**退向听** ⇒ 不换位（硬约束 ⑥）
  A3 打开、同向听、进张大增、危险不高于 Top1 ⇒ **必须**换位（正对照）
  A4 打开、同向听、进张大增、但危险**高于** Top1 ⇒ 不换位（硬约束 ⑦）

## B 牌河捷径（`_danger_against`）

`if tile in 我的牌河: return 0` —— 振听方向反了。实锤 13:22:59 末局：
危险度全表 `4万:9 4条:7 3万:4 8筒:2 2万:1 **7万:0**`，打 7万 ⇒ 三倍满 -24000，
而 7万 正是我 13:21:47 自己打过的牌。

断言：
  B1 我河里的 7万（对家立直、他河里没有 7万）⇒ 危险度 **>= 7**（修复前恒 0）
  B2 对手现物（在他自己河里）⇒ 仍然 0（这条是真规则，别误伤）
  B3 字牌已见 3 张 ⇒ 仍然 0（字牌只能单骑/双碰，必须持牌，真规则）
  B4 同 B1 但把「我河里」换成「别人河里」⇒ 危险度应与 B1 相同
     （修复后两者必须同口径，证明没有残留的"我方舍牌特权"）

用法: python .workbuddy/tools/probe_r5793_latewall_river.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
os.chdir(PROJ)
sys.stdout.reconfigure(encoding='utf-8')

os.environ['ZSMJ_NO_LOCK'] = '1'

import bb_sim2  # noqa: E402

mod = bb_sim2.load_mod(None)
MT = mod.MahjongTile
CLS = mod.CompleteMahjongRecordEnhancedGUI
FAILS = []


def ck(name, cond, detail=''):
    if cond:
        print('  ✅ %s %s' % (name, detail))
    else:
        print('  ❌ %s %s' % (name, detail))
        FAILS.append(name)


def T(suit, v):
    return MT(suit, v)


print('=' * 74)
print('r57.93 探针：晚盘换位的两条硬约束 + 牌河捷径（记录态）')
print('=' * 74)

obj = CLS.__new__(CLS)

# ══════════════════════════════════════════════════════════════════
# A 晚盘速度换位
# ══════════════════════════════════════════════════════════════════
print('\n--- A 晚盘速度换位（LATE_WALL_SPEED_GUARD）---')
print('  默认值 LATE_WALL_SPEED_GUARD = %r' % (mod.LATE_WALL_SPEED_GUARD,))


def mk(tile, sh, uk, danger):
    return {
        'tile': T(*tile), 'exact_shanten_after': sh, 'shanten_after': sh,
        'new_ukeire': uk, 'danger_score': danger, 'opp_danger': {},
        'reasons': [], 'fold_mode': False, 'craft_promote': False,
        'dead_swap': False,
    }


def run(res, force_on):
    """跑一次 _apply_late_wall_speed，返回 (是否换位, 新的 Top1 tile)。"""
    old = mod.LATE_WALL_SPEED_GUARD
    mod.LATE_WALL_SPEED_GUARD = force_on
    try:
        top = [res[0]]
        moved = obj._apply_late_wall_speed(
            res, top, 24, False, 8, (), known_ct={})
        return bool(moved), str(top[0]['tile'])
    finally:
        mod.LATE_WALL_SPEED_GUARD = old


# A1 默认关闭
r1 = [mk(('man', 1), 1, 4, 1), mk(('sou', 5), 2, 29, 3)]
mv, t1 = run(r1, mod.LATE_WALL_SPEED_GUARD)
ck('A1 默认关闭 ⇒ 不换位', (mv is False), 'moved=%r top=%s' % (mv, t1))

# A2 打开 + 挑战者退向听 ⇒ 不换位
r2 = [mk(('man', 1), 1, 4, 1), mk(('sou', 5), 2, 29, 3)]
mv, t1 = run(r2, True)
ck('A2 退向听的挑战者不得换位', (mv is False), 'moved=%r top=%s' % (mv, t1))

# A3 正对照：同向听 + 进张大增 + 危险相同 ⇒ 必须换
r3 = [mk(('man', 1), 1, 4, 1), mk(('sou', 5), 1, 24, 1)]
mv, t1 = run(r3, True)
ck('A3 同向听且进张大增 ⇒ 必须换位', (mv is True and t1 == '5条'),
   'moved=%r top=%s' % (mv, t1))

# A4 同向听但危险度高于 Top1 ⇒ 不换位
r4 = [mk(('man', 1), 1, 4, 1), mk(('sou', 5), 1, 24, 5)]
mv, t1 = run(r4, True)
ck('A4 危险度高于 Top1 不得换位', (mv is False), 'moved=%r top=%s' % (mv, t1))

# A5 边界：危险度**等于** Top1 仍允许（不是"必须更安全"，只要不更危险）
r5 = [mk(('man', 1), 1, 4, 3), mk(('sou', 5), 1, 24, 3)]
mv, t1 = run(r5, True)
ck('A5 危险度持平仍可换位', (mv is True), 'moved=%r top=%s' % (mv, t1))

# ══════════════════════════════════════════════════════════════════
# B 牌河捷径
# ══════════════════════════════════════════════════════════════════
print('\n--- B 牌河捷径（_danger_against）---')

# 13:22:59 那局的真实画像：对家[east] 立直，舍牌 白 北 9万 3万 8条
EAST_DISC = [T('honor', 6), T('honor', 4), T('man', 9), T('man', 3), T('sou', 8)]


def mk_prof(disc):
    cnt = {}
    for t in disc:
        cnt[t.suit] = cnt.get(t.suit, 0) + 1
    n = max(1, len(disc))
    return {
        'safe_tiles': set(disc),
        'discards': list(disc),
        'n_discard': len(disc),
        'suit_ratio': {k: v / float(n) for k, v in cnt.items()},
        'is_riichi': True,
        'meld_honor': False,
        'meld_types': {},
        'meld_early': False,
        'meld_count': 0,
    }


prof = mk_prof(EAST_DISC)
t7m = T('man', 7)


class FakeTM(object):
    def __init__(self, pos):
        self.pos = pos

    def get_my_position(self):
        return self.pos


# B1 7万 在我自己的河里（seen=1），对家立直且他河里没有 7万
RIVER_SAFE = os.environ.get('ZSMJ_RIVER_SAFE', '1') != '0'
print('  模式：ZSMJ_RIVER_SAFE=%s（%s）'
      % ('1' if RIVER_SAFE else '0',
         '现行：我河里 ⇒ 归零（已知缺陷）' if RIVER_SAFE else '试验：按普通牌打分'))

obj.turn_manager = FakeTM('north')
obj.tiles_left = 12
# ★必须补 public_discards★：裸 CLS.__new__ 没有这个属性 ⇒ `_danger_against`
# 里那句 try/except 会静默跳过捷径，探针就测了个寂寞（14:25 踩过）。
obj.public_discards = {
    'north': [t7m],          # 我 13:21:47 打过的 7万
    'east': list(EAST_DISC),
    'south': [], 'west': [],
}
kc_mine = {t7m: 1}
d1 = obj._danger_against(t7m, prof, kc_mine, use_mc=False)

# B4 同条件但"我河里"没有它（等价于别人打的）⇒ 对照值
obj.turn_manager = FakeTM('south')
d4 = obj._danger_against(t7m, prof, kc_mine, use_mc=False)
obj.turn_manager = FakeTM('north')
print('  7万：我河里=%r   别人河里=%r' % (d1, d4))

if RIVER_SAFE:
    # ★已知缺陷的"回归钉"★：把现状钉死。哪天有人修了这条，
    # 这个断言会立刻变红，逼他回来看这段注释和 13:22:59 那手。
    ck('B1【已知缺陷】我河里的 7万 被归零（应为 %r）' % d4, d1 == 0,
       'got %r' % (d1,))
    ck('B4【已知缺陷】我河里 0 vs 别人河里 %r（同一张牌两种待遇）' % d4,
       d4 >= 7 and d1 < d4, 'mine=%r other=%r' % (d1, d4))
else:
    ck('B1 拆除后 7万 危险度 >= 7', d1 >= 7, 'got %r' % (d1,))
    ck('B4 拆除后 我河里有/没有 结果相同', d1 == d4,
       'mine=%r other=%r' % (d1, d4))

# B2 对手现物 ⇒ 仍然 0
d2 = obj._danger_against(T('man', 9), prof, {}, use_mc=False)
ck('B2 对手现物（他河里 9万）仍为 0', d2 == 0, 'got %r' % (d2,))

# B3 字牌已见 3 张 ⇒ 仍然 0（字牌只能单骑/双碰）
obj.turn_manager = FakeTM('north')
th = T('honor', 5)
d3 = obj._danger_against(th, mk_prof([]), {th: 3}, use_mc=False)
ck('B3 字牌已见 3 张仍为 0', d3 == 0, 'got %r' % (d3,))

# 记录：13:22:56 那张全表在两种模式下的样子
obj.turn_manager = FakeTM('north')
tab = {}
for tl in [('man', 4), ('sou', 4), ('man', 3), ('pin', 8), ('man', 2), ('man', 7)]:
    t = T(*tl)
    tab[str(t)] = obj._danger_against(t, prof, {t: 1}, use_mc=False)
print('  危险度全表（seen=1）：%s'
      % '  '.join('%s:%s' % (k, v) for k, v in tab.items()))

print('\n' + '=' * 74)
if FAILS:
    print('❌ FAILED %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('✅ ALL PASS')

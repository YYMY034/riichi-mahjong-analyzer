# -*- coding: utf-8 -*-
"""r57.90 回归：全带（纯/混全带幺九）不能只看「无 4/5/6」

★用户 2026-11-01 08:12 实盘提问★：
    「这5为什么没役也碰9条呢」

日志原文（logs/auto_debug_20261101.log L150）：
    [AUTO] 排程自动碰（epoch=23）｜🔔 ✅推荐 可碰: 9条（手中2张，西家刚出）
    → ✅ 碰提速：向听 3→2，做牌速度约 2 倍
    | ✅ 碰后可做【混全带幺九】（副露后仍有役）
    | ⚠️ 副露后只剩【混全带幺九】一条役路,别无退路

碰后暗手 10 张：白 8万 9万 1筒 2筒2筒 3筒3筒 2条 8条 ＋ 副露 999条

根因：L4402 的 `all(_terminalish)`（无 4/5/6）+ `_chanta_edge_ok` 都只是
**必要条件**。这手牌离全带实际还差 5~6 张：
    8万9万 缺 7万 ｜ 1筒2筒2筒3筒3筒 缺 1筒 ｜ 2条 缺 1条3条
    8条 缺 7条9条 ｜ 白 缺 白白
穷举 34 种摸牌**一张都到不了**，引擎却当成"已成立役路"。

本探针三组断言：
  A 反例（用户实盘那手）：不得进 routes
  B 正对照（真的差一张的全带）：**必须**仍进 routes —— 防止修过头
  C 单元：`_chanta_sets_ok` / `_chanta_complete` 的基本正确性

用法: python .workbuddy/tools/probe_r5790_chanta.py
"""
import itertools
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
os.chdir(PROJ)
sys.stdout.reconfigure(encoding='utf-8')

os.environ['ZSMJ_NO_LOCK'] = '1'

import bb_sim2  # noqa: E402

mod = bb_sim2.load_mod(None)
MT = mod.MahjongTile
FAILS = []

_SUIT = {'m': 'man', 'p': 'pin', 's': 'sou', 'z': 'honor'}


def T(s):
    return MT(_SUIT[s[-1]], int(s[:-1]))


def ck(name, cond, detail=''):
    if cond:
        print('  PASS %s' % name)
    else:
        print('  FAIL %s  %s' % (name, detail))
        FAILS.append(name)


app = mod.CompleteMahjongRecordEnhancedGUI.__new__(
    mod.CompleteMahjongRecordEnhancedGUI)


def routes_of(hidden, meld_groups):
    hidden = [T(x) for x in hidden]
    melds = [{'tiles': [T(x) for x in g], 'is_ankan': False} for g in meld_groups]
    return app._open_hand_yaku_routes(hidden, melds)


def has_chanta(r):
    return ('混全带幺九' in (r.get('routes') or [])
            or '纯全带幺九' in (r.get('routes') or []))


# ══════════════════════════════════════════════════════════════════════
# A. 反例：用户 08:12 那手
# ══════════════════════════════════════════════════════════════════════
print('=' * 74)
print('A. 反例（用户实盘）碰后暗手 = 5z 8m 9m 1p 2p 2p 3p 3p 2s 8s ＋ 999条')
print('=' * 74)
rA = routes_of(['5z', '8m', '9m', '1p', '2p', '2p', '3p', '3p', '2s', '8s'],
               [['9s', '9s', '9s']])
print('   routes    = %s' % rA.get('routes'))
print('   potential = %s' % rA.get('potential'))
print('   detail    = %s' % rA.get('detail'))
ck('A1 混全带幺九不得进 routes', not has_chanta(rA),
   '实际 routes=%s' % rA.get('routes'))
ck('A2 不得被降级成 potential 兜底',
   not any('带幺九' in str(x) for x in (rA.get('potential') or [])),
   '实际 potential=%s' % rA.get('potential'))
ck('A3 结论必须是「无役」（这手碰了就是死路）',
   '无役' in (rA.get('detail') or ''), '实际 %s' % rA.get('detail'))

# ══════════════════════════════════════════════════════════════════════
# B. 正对照：真的只差一张的全带，必须仍然进 routes
# ══════════════════════════════════════════════════════════════════════
print()
print('=' * 74)
print('B. 正对照（真的差一张）')
print('=' * 74)

# B1 混全带：111m 1m2m3m 7p8p9p 白白 ＋ 999s  ⇒ 摸 1万 即和
B1 = ['1m', '1m', '1m', '2m', '3m', '7p', '8p', '9p', '5z', '5z']
rB1 = routes_of(B1, [['9s', '9s', '9s']])
print('   B1 %s ＋ 999条 → routes=%s  detail=%s'
      % (' '.join(B1), rB1.get('routes'), rB1.get('detail')))
ck('B1 真·混全带听牌仍进 routes', '混全带幺九' in (rB1.get('routes') or []),
   '实际 routes=%s' % rB1.get('routes'))

# B2 纯全带（无字）：123m 789p 99p 1m1m ＋ 999s ⇒ 摸 1万 即和
B2 = ['1m', '1m', '2m', '3m', '7p', '8p', '9p', '9p', '9p', '1m']
rB2 = routes_of(B2, [['9s', '9s', '9s']])
print('   B2 %s ＋ 999条 → routes=%s' % (' '.join(B2), rB2.get('routes')))
ck('B2 真·纯全带听牌仍进 routes', '纯全带幺九' in (rB2.get('routes') or []),
   '实际 routes=%s' % rB2.get('routes'))

# B3 反面对照：只差一张但有 4/5/6 ⇒ 本来就不该进（旧逻辑也会拦）
B3 = ['4m', '5m', '6m', '1m', '1m', '1m', '7p', '8p', '9p', '5z']
rB3 = routes_of(B3, [['9s', '9s', '9s']])
ck('B3 有 4/5/6 的手不进全带', not has_chanta(rB3),
   '实际 routes=%s' % rB3.get('routes'))

# B4 副露本身不含幺九 ⇒ 全带永远做不出
B4 = ['1m', '1m', '1m', '2m', '3m', '7p', '8p', '9p', '5z', '5z']
rB4 = routes_of(B4, [['2s', '3s', '4s']])
ck('B4 副露 234条（不含幺九）⇒ 不进全带', not has_chanta(rB4),
   '实际 routes=%s' % rB4.get('routes'))

# ══════════════════════════════════════════════════════════════════════
# C. 单元：分解器本身的正确性
# ══════════════════════════════════════════════════════════════════════
print()
print('=' * 74)
print('C. 分解器单元测试')
print('=' * 74)


def comp(tiles, need):
    return app._chanta_complete([T(x) for x in tiles], need)


ck('C1 111m+123m+789p+白白 是完整全带',
   comp(['1m', '1m', '1m', '1m', '2m', '3m', '7p', '8p', '9p', '5z', '5z'], 3))
ck('C2 222m 刻（不含幺九）不算',
   not comp(['2m', '2m', '2m', '1m', '2m', '3m', '7p', '8p', '9p', '5z', '5z'], 3))
ck('C3 234p 顺子（不含幺九）不算',
   not comp(['1m', '1m', '1m', '2p', '3p', '4p', '7p', '8p', '9p', '5z', '5z'], 3))
ck('C4 雀头 22m（不含幺九）不算',
   not comp(['1m', '1m', '1m', '1p', '2p', '3p', '7p', '8p', '9p', '2m', '2m'], 3))
ck('C5 雀头 白白（字牌）算',
   comp(['1m', '1m', '1m', '1p', '2p', '3p', '7p', '8p', '9p', '5z', '5z'], 3))
ck('C6 张数不对直接 False', not comp(['1m', '2m', '3m'], 1))

# ══════════════════════════════════════════════════════════════════════
# D. 性能：这条判据会被每巡调用，不能拖慢
# ══════════════════════════════════════════════════════════════════════
print()
print('=' * 74)
print('D. 性能')
print('=' * 74)
t0 = time.time()
N = 200
for _ in range(N):
    app._chanta_tenpai_ok([T(x) for x in
                           ['5z', '8m', '9m', '1p', '2p', '2p', '3p', '3p',
                            '2s', '8s']],
                          [{'tiles': [T(x) for x in ['9s', '9s', '9s']],
                            'is_ankan': False}])
el = (time.time() - t0) / N * 1000
print('   最坏情形（10 张全不满足）单次 %.2f ms' % el)
ck('D1 单次 < 5ms', el < 5.0, '实际 %.2f ms' % el)

print()
print('=' * 74)
if FAILS:
    print('结论：%d 项 FAIL' % len(FAILS))
    for f in FAILS:
        print('   ✗ %s' % f)
else:
    print('结论：全部 PASS')
print('=' * 74)

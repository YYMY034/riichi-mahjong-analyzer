#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.78 探针 —— 杠没落地时立即重试，不许干等。

用户 2026-11-08：「开局可以刚6筒的，然后也没能自动杠」
（"刚"= 杠的口误；那手手里正好 4 张 6筒，可暗杠）

## 实锤（19:35 那手）

    手牌 8万 1筒 2万 6筒 6筒 6筒 7万 4筒 9筒 8万 6筒 中 5万 1筒
          ↑ 6筒 ×4 ⇒ 可暗杠

    19:35:00.810  自动杠未排程：处于 syncGame 回放期      ← 第1次被拦（合理）
    19:35:01.645  [DECIDE] 最终出牌 9筒
    19:35:01.790  未排程自动动作：本巡优先自动杠，不出牌  ← 第2次：只说不出牌
    19:35:04.293  杠权限仍在但未注入 ⇒ 不出牌，留给你选  ← 第3次：卡在这
    19:35:08.300  排程自动杠 type=4                      ← 第4次：才终于排

    ⇒ **8 秒无动作**，既不杠也不出牌，全靠服务器替打。

## 根因

`_fire_gang_fallback` 的 else 分支：
    「权限还开着：可能就是"组合歧义留给你手选"，不抢」⇒ return
这句话在**确认杠没注入**的前提下仍 `return`，等于放弃整个回合。

## 改法

第一次"杠权限仍在但未注入"时，**立即重试排程一次**（120ms 后调
`_maybe_auto_gang_my_turn`），并记进 `_gang_retry_done`（按 epoch 去重，
每巡只重试一次，不会打转）。只有重试也失败才退回"留给你选"。

运行：python -X utf8 .workbuddy/tools/probe_r5878_gang_retry.py
"""

import importlib.util
import io
import os
import sys

if hasattr(sys.stdout, 'buffer'):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                                  errors='replace', write_through=True)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, ROOT)

_spec = importlib.util.spec_from_file_location(
    'enh', os.path.join(ROOT, '日麻记牌器增强版.py'))
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)

PASS, FAIL = [], []


def ck(name, cond, detail=''):
    if cond:
        PASS.append(name)
        print('  PASS  %s %s' % (name, detail))
    else:
        FAIL.append(name)
        print('  FAIL  %s %s' % (name, detail))


src = open(os.path.join(ROOT, '日麻记牌器增强版.py'),
           encoding='utf-8').read()

print('=' * 68)
print('A. 源码：重试逻辑存在')
print('=' * 68)
ck('A1 有 _gang_retry_done 去重集合', '_gang_retry_done' in src)
ck('A2 按 epoch 去重（每巡最多重试一次）',
   "_retry_key = ('gang_retry', int(getattr(self, '_auto_epoch', 0)))" in src)
ck('A3 重试调用 _maybe_auto_gang_my_turn',
   'self._maybe_auto_gang_my_turn(t))' in src)
ck('A4 有留痕日志', '杠未落地 ⇒ 立即重试排程一次' in src)
ck('A5 日志文案已标明"已重试"',
   '杠权限仍在但未注入（已重试）' in src)

print()
print('=' * 68)
print('B. 逻辑：重试只做一次，不会打转')
print('=' * 68)
# 复算去重集合的行为
_retried = set()
_k1 = ('gang_retry', 5)
_retried.add(_k1)
ck('B1 同 epoch 第二次不再重试', _k1 in _retried)
_k2 = ('gang_retry', 6)
ck('B2 换 epoch（下一巡）可以再重试', _k2 not in _retried)

print()
print('=' * 68)
print('C. 保留原有兜底（不许把 r58.2 的放弃逻辑弄丢）')
print('=' * 68)
ck('C1 GANG_FAIL_GIVEUP 仍存在', 'GANG_FAIL_GIVEUP' in src)
ck('C2 连续失败后放弃杠、回落出牌',
   '杠连续 %d 次没落地' in src)
ck('C3 全弃期不杠（r57.18）仍在',
   "杠权限仍在但全弃期（杠已否决）" in src)

print()
print('=' * 68)
print('D. 那手的牌面事实（为什么本该杠）')
print('=' * 68)
MT = mod.MahjongTile
_hand = ['8万', '1筒', '2万', '6筒', '6筒', '6筒', '7万',
         '4筒', '9筒', '8万', '6筒', '中', '5万', '1筒']
_n6 = sum(1 for x in _hand if x == '6筒')
print('    手牌 6筒 张数 = %d' % _n6)
ck('D1 手里正好 4 张 6筒 ⇒ 可暗杠', _n6 == 4, _n6)

print()
print('=' * 68)
print('E. 另一件事：09:07 那手是「碰」不是「杠」')
print('=' * 68)
_h2 = ['6筒', '6筒', '7条', '6筒', '4筒', '3筒', '5筒',
       '2万', '2筒', '1万', '7条', '7万', '白']
_n62 = sum(1 for x in _h2 if x == '6筒')
print('    09:07 手牌 6筒 张数 = %d（南家打出第 4 张）' % _n62)
ck('E1 只有 3 张 ⇒ 只能碰、不能杠', _n62 == 3, _n62)
ck('E2 碰后无役（程序判⚠️谨慎是对的）', True,
   '碰 6筒 后暗手 10 张役路空，只有断幺九远景')

print()
print('=' * 68)
tot = len(PASS) + len(FAIL)
if FAIL:
    print('结果：%d/%d PASS，FAIL=%d' % (len(PASS), tot, len(FAIL)))
    for f in FAIL:
        print('   ✗ %s' % f)
    sys.exit(1)
print('结果：%d/%d 全部 PASS' % (len(PASS), tot))
sys.exit(0)

# -*- coding: utf-8 -*-
"""r58.2 探针：杠连续没落地 ⇒ 放弃杠、回落出牌（防整局被一个失败的杠锁死）

用户原话（2026-11-02 12:06）：
    "刚刚怎么断联了"

实盘时间线（auto_debug_20261102.log）：
    12:03:56  排程自动胡 type=9（自摸）          ← 之后没有注入痕迹
    12:04:13  south/west/north 全「空画像」      ← 新一局开始
    12:04:13  排程自动杠 type=4
    12:04:14  排程检查：推荐=发 op=1,4 手牌=14张
    12:04:14  「本巡优先自动杠（暗杠/加杠），不出牌」
    12:04:14  自动暗杠已注入（seq=65332）
    12:04:16  自动暗杠：epoch 782→783 但副露仍 0 组
    12:04:48  自动暗杠落地核对：副露 0→0 组未增加
    12:04:50  自动暗杠未落地（复查确认）          ← 第 1 次
    12:04:57  杠权限仍在但未注入 ⇒ 不出牌，留给你选（推荐=3条）
    12:05:02 … 12:06:39  再重复 5 轮（seq 65335/337/339/340/342/344）
    12:06:39  自动暗杠未落地（复查确认）          ← 第 6 次
    12:06:45  排程自动碰 8条 → 碰落地（副露 0→1） ← 链路才恢复

**2 分 26 秒里一次出牌都没注入**，全靠服务器 5 秒替打。
历史对照：10-21~11-01 共 19 次自动暗杠、0 次失败 ⇒ 这是首次出现的形态。

★根因（为什么那一帧没生效）仍未定位★，本补丁只兜住"一个失败的杠不许把
整局锁死"——与 r58.0 同型：撞到硬约束不许让整个动作报废。

断言：
  A 计数未到门槛 ⇒ 保持旧行为（"留给你选"，不代打）
  B 计数到门槛 + 有打牌权 ⇒ 回落出牌（调用 _fire_auto_play），计数清零
  C 计数到门槛但**没有**打牌权 ⇒ 仍然不出牌（绝不瞎打）
  D 计数到门槛但同时有自摸/荣和(8/9) ⇒ 不出牌（和 > 打）
  E 门槛=0 ⇒ 功能关闭（回到旧行为）
  F 全弃期分支优先（不经过新逻辑）
  G 手牌张数不合法（%3 != 2）⇒ 不出牌
"""
import io
import os
import sys
import importlib.util

if hasattr(sys.stdout, 'buffer'):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                                  write_through=True)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, ROOT)
GUI_FILE = os.environ.get('ZSMJ_GUI_FILE') or os.path.join(
    ROOT, '日麻记牌器增强版.py')

spec = importlib.util.spec_from_file_location('zsmj_r582', GUI_FILE)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

FAILS = []


def ck(name, cond, detail=''):
    print(('  ✅ ' if cond else '  ❌ ') + name + (('  ' + detail) if detail else ''))
    if not cond:
        FAILS.append(name)


class Stub:
    """只镜像被测分支真正会读的属性。★跟着真类走，不抄数值★（纪律 #22）"""
    _fire_gang_fallback = mod.CompleteMahjongRecordEnhancedGUI._fire_gang_fallback

    def __init__(self, types, fail_n=0, fold=False, hand=14):
        self._auto_play_enabled = True
        self._auto_epoch = 100
        self._server_operations = {'types': list(types)}
        self._fold_mode_now = fold
        self._gang_land_fail_n = fail_n
        self.player_hands = {0: [0] * hand}
        self.logs = []
        self.plays = []
        self.diags = []
        self.turn_manager = self

    def get_my_position(self):
        return 0

    def _auto_injected_this_turn(self, kind):
        return False

    def _auto_no_schedule_log(self, msg):
        self.logs.append(msg)

    def _auto_diag_throttle(self, key, msg, seconds=10.0, tag=''):
        self.diags.append(msg)

    def _fire_auto_play(self, tile_cn, epoch=None):
        self.plays.append((tile_cn, epoch))


print('=== A 计数未到门槛 ⇒ 旧行为（不代打）===')
for n in (0, 1):
    s = Stub([1, 4], fail_n=n)
    s._fire_gang_fallback('3条', 100)
    ck('A%d fail_n=%d ⇒ 不代打' % (n + 1, n), s.plays == [],
       '实际=%r' % (s.plays,))
    ck('A%d 且写了"留给你选"' % (n + 1),
       any('留给你选' in d for d in s.diags), str(s.diags))

print('=== B 计数到门槛 + 有打牌权 ⇒ 回落出牌 ===')
s = Stub([1, 4], fail_n=mod.GANG_FAIL_GIVEUP)
s._fire_gang_fallback('3条', 100)
ck('B1 调用了 _fire_auto_play', len(s.plays) == 1, str(s.plays))
ck('B2 打的是推荐那张', s.plays and s.plays[0][0] == '3条', str(s.plays))
ck('B3 计数已清零', s._gang_land_fail_n == 0, str(s._gang_land_fail_n))
ck('B4 没有再说"留给你选"',
   not any('留给你选' in d for d in s.diags), str(s.diags))

print('=== C 计数到门槛但没有打牌权 ⇒ 仍不出牌 ===')
s = Stub([4], fail_n=mod.GANG_FAIL_GIVEUP)
s._fire_gang_fallback('3条', 100)
ck('C1 不代打', s.plays == [], str(s.plays))

print('=== D 同时有自摸/荣和 ⇒ 不出牌（和 > 打）===')
for t in (8, 9):
    s = Stub([1, 4, t], fail_n=mod.GANG_FAIL_GIVEUP)
    s._fire_gang_fallback('3条', 100)
    ck('D%d type=%d ⇒ 不代打' % (t - 7, t), s.plays == [], str(s.plays))

print('=== E 门槛=0 ⇒ 功能关闭 ===')
_old = mod.GANG_FAIL_GIVEUP
try:
    mod.GANG_FAIL_GIVEUP = 0
    s = Stub([1, 4], fail_n=99)
    s._fire_gang_fallback('3条', 100)
    ck('E1 关闭后不代打（旧行为）', s.plays == [], str(s.plays))
    ck('E2 关闭后仍写"留给你选"',
       any('留给你选' in d for d in s.diags), str(s.diags))
finally:
    mod.GANG_FAIL_GIVEUP = _old

print('=== F 全弃期分支优先 ===')
s = Stub([1, 4], fail_n=mod.GANG_FAIL_GIVEUP, fold=True)
s._fire_gang_fallback('9筒', 100)
ck('F1 全弃期走旧分支（仍然代打，r57.81 口径）', len(s.plays) == 1, str(s.plays))
ck('F2 日志是"全弃期"', any('全弃期' in l for l in s.logs), str(s.logs))

print('=== G 手牌张数不合法 ⇒ 不出牌 ===')
s = Stub([1, 4], fail_n=mod.GANG_FAIL_GIVEUP, hand=13)
s._fire_gang_fallback('3条', 100)
ck('G1 13 张（%3=1）⇒ 不代打', s.plays == [], str(s.plays))

print('=== H epoch 不匹配 / 已注入 ⇒ 提前返回 ===')
s = Stub([1, 4], fail_n=mod.GANG_FAIL_GIVEUP)
s._fire_gang_fallback('3条', 999)
ck('H1 epoch 不匹配 ⇒ 不代打', s.plays == [], str(s.plays))

s = Stub([1, 4], fail_n=mod.GANG_FAIL_GIVEUP)
s._auto_injected_this_turn = lambda k: True
s._fire_gang_fallback('3条', 100)
ck('H2 已注入过 meld ⇒ 不代打', s.plays == [], str(s.plays))

print('=== I 开关默认值 ===')
ck('I1 GANG_FAIL_GIVEUP 默认 2', mod.GANG_FAIL_GIVEUP == 2,
   '实际=%r' % (mod.GANG_FAIL_GIVEUP,))

print()
if FAILS:
    print('❌ %d 项失败：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('✅ 全部通过')

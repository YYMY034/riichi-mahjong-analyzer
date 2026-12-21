# -*- coding: utf-8 -*-
"""r58.93 探针：按起始分自动切档（50000 ⇒ 金间，25000 ⇒ 银间）。

## 实锤（2026-11-18，replay_20261118_123528）
  起始分 [50000×4] 的房带着银间档打了整场（room_mode_name 显示"银间"
  只是浮窗设置，不是真实房间）——配置错配（11-03 教训的反面）。

## 场景（直接调 new_round 分支的切端口）
  A 起始 50000 + 当前银间 ⇒ 自动切金间
  B 起始 25000 + 当前金间 ⇒ 自动切银间
  C 起始 50000 + 已是金间 ⇒ 不动（无重复切档）
  D 非东 1 局（ju=1）⇒ 不切（局中手动切档不受影响）
  E 回滚开关 ZSMJ_AUTO_ROOM=0 ⇒ 不切

用法：ZSMJ_NO_LOCK=1 python -X utf8 probe_r5893_auto_room.py
"""
import io
import os
import sys
import textwrap

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')

FAILS = []


def chk(name, cond, detail=''):
    print('  [%s] %s%s' % ('PASS' if cond else 'FAIL', name,
                           ('  → %s' % str(detail)) if detail else ''))
    if not cond:
        FAILS.append(name)


import importlib.util                                  # noqa: E402

_spec = importlib.util.spec_from_file_location('gui_mod', SRC)
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)

src = open(SRC, encoding='utf-8').read()
_start = src.find('# 【r58.93】按起始分自动切档（判据与实锤见常量区）：')
_try = src.find('            try:', _start)
_end = src.find('            self.tiles_left = game_data.get', _try)
BLOCK = (src[_try:_end]
         + '\n            except Exception:\n                pass\n')
chk('X0 块提取成功', 200 < len(BLOCK) < 3000, len(BLOCK))

msgs = []


class _StubSelf(object):
    """new_round 分支的桩：只要切端口读到的字段。"""

    def __init__(self, scores, chang=0, ju=0, count=4):
        self.game_scores = list(scores)
        self.game_chang = chang
        self.game_ju = ju
        self.player_count = count


def run(scores, cur_profile, chang=0, ju=0, count=4, auto=True):
    g = _StubSelf(scores, chang, ju, count)
    mod.auto_diag = lambda m, tag='ROOM': msgs.append(str(m))
    old = mod.AUTO_ROOM_SWITCH
    mod.AUTO_ROOM_SWITCH = auto
    old_profile = mod.apply_room_profile(cur_profile)
    try:
        ns = {'self': g, 'auto_diag': lambda m, tag='ROOM': msgs.append(str(m)),
              'AUTO_ROOM_SWITCH': mod.AUTO_ROOM_SWITCH,
              'get_room_profile': mod.get_room_profile,
              'apply_room_profile': mod.apply_room_profile,
              'int': int, 'len': len}
        exec(textwrap.dedent(BLOCK), ns)
        _after = mod.get_room_profile()   # ★restore 之前读★
    finally:
        mod.apply_room_profile(old_profile)
        mod.AUTO_ROOM_SWITCH = auto
    return _after


print('[A] 起始 50000 + 银间 ⇒ 切金间')
_a = run([50000] * 4, 'silver')
chk('A1 档位=gold', _a == 'gold', _a)
chk('A2 有 ROOM 日志', any('自动切档' in m for m in msgs), msgs[-1:])

print('[B] 起始 25000 + 金间 ⇒ 切银间')
_b = run([25000] * 4, 'gold')
chk('B1 档位=silver', _b == 'silver', _b)

print('[C] 起始 50000 + 已是金间 ⇒ 不动（无重复切档）')
msgs.clear()
_c = run([50000] * 4, 'gold')
chk('C1 档位=gold', _c == 'gold', _c)
chk('C2 无切档日志', not any('自动切档' in m for m in msgs), msgs[-2:])

print('[D] 非 East-1（ju=1）⇒ 不切')
_d = run([50000] * 4, 'silver', ju=1)
chk('D1 档位仍=silver', _d == 'silver', _d)

print('[E] 回滚开关 ⇒ 不切')
_e = run([50000] * 4, 'silver', auto=False)
chk('E1 档位仍=silver', _e == 'silver', _e)

print('[F] 源码契约')
chk('F1 AUTO_ROOM_SWITCH 默认关(金银同25000,起始分不可分辨)', "ZSMJ_AUTO_ROOM', '0'" in src)
chk('F2 判据三字段齐全', 'game_chang' in src and 'game_ju' in src and 'player_count' in src)


print()
if FAILS:
    print('FAILED %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('ALL PASS')

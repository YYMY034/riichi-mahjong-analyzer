# -*- coding: utf-8 -*-
"""r58.11 探针：吃/碰落地后必须有人打牌（落地补一脚）

用户原话（2026-11-02 17:49）：
    "对，因为你没打，我就打了"

现场（logs/auto_debug_20261102.log 17:19:58~17:20:00，吃 6条）：
    17:19:58.2  自动吃已注入
    17:19:59.3  吃后分析完成 Top1=西（暗手 8 张，3 面听）
                → **没有任何「排程检查」/「注入出牌」日志**（静默丢失）
    17:19:59.7  自动吃落地确认（落地分支原口径"什么都不做"）
                → 5 秒超时 **服务器替用户打了 6万** → 6万 进河 → 振听

根因：副露后必须打一张牌是**确定要做**的动作，但
  · 落地前的打牌分析排程去向被 throttle 静默吞掉；
  · 落地确认分支确定没人负责打牌。
两头都假设对方会做，结果都没做。

修复（r58.11）：
  · `_maybe_auto_play` 开头把最新出牌候选记进 `_last_play_candidate`；
  · `_verify_meld_landed` 落地成功分支调 `_kick_play_after_meld`，
    拿本巡候选补一脚 `_fire_auto_play`（内部全套闸门，踢空必留痕）。

断言：
  A 吃(2)落地 → fire 被踢（候选 '西'/epoch 661），本巡防重置位
  B 同 epoch 再踢 → 不重复
  C 杠(5)落地 → 不踢（岭上自有链路）
  D epoch 不匹配 → 不踢
  E 无本巡候选 → 留痕不踢、不崩
  F 已立直 → 不踢
  G `_maybe_auto_play` 每次都刷新 `_last_play_candidate`（含被闸门
    拦下的分析 —— 这正是 17:19:59 那次要兜住的形态）

用法: python probe_r5811_kick_play.py [源码路径]
"""
import importlib.util
import os
import sys
import time
import tkinter as tk

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
SRC = (sys.argv[1].strip() if len(sys.argv) > 1 and sys.argv[1].strip()
       else os.path.join(ROOT, '日麻记牌器增强版.py'))

_SRC_DIR = os.path.dirname(os.path.abspath(SRC))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

spec = importlib.util.spec_from_file_location('mj_p5811', SRC)
CUR = importlib.util.module_from_spec(spec)
sys.modules['mj_p5811'] = CUR
spec.loader.exec_module(CUR)
CUR.auto_diag = lambda msg, tag='AUTO': None

G = CUR.CompleteMahjongRecordEnhancedGUI
g = G.__new__(G)

FAILS = []


def ck(name, cond, detail=''):
    if cond:
        print('  ✅ %s' % name)
    else:
        print('  ❌ %s  %s' % (name, detail))
        FAILS.append(name)


class MockTM:
    wind_names = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}

    def get_my_position(self):
        return 'east'

    def get_relative_positions(self):
        return {'self': 'east', 'next': 'south',
                'opposite': 'west', 'prev': 'north'}


def setup(riichi=False, hand_n=8):
    g.turn_manager = MockTM()
    g.root = tk.Tk()
    g.root.withdraw()
    g.player_hands = {'east': [object()] * hand_n, 'south': [],
                      'west': [], 'north': []}
    g.player_melds = {'east': [[object()] * 3], 'south': [],
                      'west': [], 'north': []}
    g.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
    g.riichi_players = set()
    g.is_sanma = False
    g.mini_overlay = None
    g._auto_play_enabled = True
    g._server_operations_ts = 12345.0
    g._server_operations = {'types': [1]}
    g._server_operations_tile = ''
    g._auto_epoch = 661
    g._meld_failed_epoch = None
    g._auto_riichi_pending_epoch = None
    g._auto_in_replay = lambda: False
    g._my_riichi_flag = lambda: riichi
    g._auto_injected_this_turn = lambda k: False
    g._find_kita_offer = lambda op: None
    g._kyuushu_verdict = None
    g._auto_diag_switch_off = lambda: None
    g._auto_no_schedule_log = lambda msg: None
    g._update_work_log = lambda msg: None
    g._auto_play_last = None
    g._last_play_candidate = None
    g._kick_play_done = None
    g._min_tiles_for_recommend = lambda pos: 1
    # fire 捕获（不真注入）
    g._fired = []

    def _fake_fire(tile_cn, epoch=None, post_replay=False):
        g._fired.append((tile_cn, epoch))

    g._fire_auto_play = _fake_fire
    # after 立即执行（同步），fire 捕获即可验证
    g.root.after = lambda ms, func=None, *a: (
        func(*a) if (func is not None and callable(func)) else None)


print('=' * 74)
print('r58.11 探针：吃/碰落地后补一脚打牌')
print('=' * 74)
print('源码 =', SRC)
print()

print('A 吃(2)落地 → fire 被踢')
setup()
g._last_play_candidate = ('西', 661, 8, time.time())
g._kick_play_after_meld(2, 661)
ck('A1 fire 被调用一次', len(g._fired) == 1, str(g._fired))
ck('A2 踢的候选 = (西, 661)',
   bool(g._fired) and g._fired[0] == ('西', 661), str(g._fired))
ck('A3 本巡防重已置位',
   getattr(g, '_kick_play_done', None) == ('kick_play', 661),
   str(getattr(g, '_kick_play_done', None)))

print()
print('B 同 epoch 再踢 → 不重复')
g._kick_play_after_meld(3, 661)
ck('B1 fire 仍只调一次', len(g._fired) == 1, str(g._fired))

print()
print('C 杠(5)落地 → 不踢（岭上自有链路）')
setup()
g._last_play_candidate = ('西', 661, 8, time.time())
g._kick_play_after_meld(5, 661)
ck('C1 fire 未被调用', len(g._fired) == 0, str(g._fired))

print()
print('D epoch 不匹配 → 不踢')
setup()
g._last_play_candidate = ('西', 660, 8, time.time())
g._kick_play_after_meld(2, 660)     # epoch 660 ≠ 当前 661
ck('D1 fire 未被调用', len(g._fired) == 0, str(g._fired))

print()
print('E 无本巡候选 → 留痕不踢、不崩')
setup()
g._last_play_candidate = None
try:
    g._kick_play_after_meld(2, 661)
    ck('E1 不崩且不踢', len(g._fired) == 0, str(g._fired))
except Exception as _e:
    ck('E1 不崩且不踢', False, repr(_e))
setup()
g._last_play_candidate = ('西', 660, 8, time.time())   # 旧 epoch 的候选
try:
    g._kick_play_after_meld(2, 661)
    ck('E2 旧候选不踢', len(g._fired) == 0, str(g._fired))
except Exception as _e:
    ck('E2 旧候选不踢', False, repr(_e))

print()
print('F 已立直 → 不踢')
setup(riichi=True)
g._last_play_candidate = ('西', 661, 8, time.time())
g._kick_play_after_meld(2, 661)
ck('F1 fire 未被调用', len(g._fired) == 0, str(g._fired))

print()
print('G `_maybe_auto_play` 每次刷新候选（含被闸门拦下的分析）')
setup(hand_n=10)          # 10 张 %3=1 ⇒ 会在张数闸门 return
try:
    g._maybe_auto_play('西', fresh=True)
    _c = getattr(g, '_last_play_candidate', None)
    ck('G1 候选已记录（张数闸门之前）',
       bool(_c) and _c[0] == '西' and int(_c[1]) == 661, str(_c))
except Exception as _e:
    ck('G1 候选已记录（张数闸门之前）', False, repr(_e))

print()
if FAILS:
    print('❌ 失败 %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('✅ 全部通过')

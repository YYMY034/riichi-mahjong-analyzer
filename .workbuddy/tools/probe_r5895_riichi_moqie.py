# -*- coding: utf-8 -*-
"""r58.95 探针：立直后摸切 fire 的手牌指纹兜底。

## 实锤（auto_debug_20261121.log 12:08-12:10，立直一整局）

  立直后摸切排程 10 次 / 放行 **0 次** / "fire 作废：已立直且…（摸切=未知）" **10 次**
  —— r58.3b 的 epoch 钉牌在 fire 前 1 秒窗口内被"我的出牌落地"bump 掉
  （每巡 fire 都比牌落地晚 ~0.2s），整局 bot 一张摸切都没敢发，
  用户被迫手点 10+ 巡。r58.3b 只救了"排程与 fire 之间无人出牌"的桌子。

## 修法

  fire 时若 epoch 失配且 _last_drawn_tile 为空 ⇒ 比对**手牌指纹**
  （排程时刻 14 张的多重集）：完全一致 = 我这巡摸牌还没处理完 = 钉的牌
  仍是刚摸的那张 ⇒ 放行；不一致（已出牌/换巡/被鸣）⇒ 照旧作废。

## 用例

  A epoch 失配+指纹一致 ⇒ 放行（本修的靶心）
  B epoch 失配+手牌已变（牌已落地 13 张）⇒ 作废（正确拒）
  C epoch 匹配 ⇒ 放行（r58.3b 原路径不回归）
  D epoch 失配+_last_drawn_tile 在 ⇒ 放行（原兜底不回归）
  E epoch 失配+手牌变成别的摸牌 ⇒ 作废（指纹严格性）
  F ZSMJ_RIICHI_TSUMOGIRI=0 ⇒ 作废（回滚开关）
  H 排程侧：_schedule_riichi_tsumogiri 钉牌+钉指纹+排 fire
用法：ZSMJ_NO_LOCK=1 python -X utf8 .workbuddy/tools/probe_r5895_riichi_moqie.py
"""
import io
import os
import sys
import time
import types

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
os.chdir(ROOT)
os.environ.setdefault('ZSMJ_NO_LOCK', '1')

FAILS = []


def chk(name, cond, detail=''):
    print('  [%s] %s%s' % ('PASS' if cond else 'FAIL', name,
                           ('  → ' + str(detail)) if detail else ''))
    if not cond:
        FAILS.append(name)


import bb_sim2                                            # noqa: E402
mod = bb_sim2.load_mod(None)
G = mod.CompleteMahjongRecordEnhancedGUI
MT = mod.MahjongTile

_diag = []
mod.auto_diag = lambda m, tag='AUTO': _diag.append((tag, str(m)))

LOCKED13 = [MT('pin', 4), MT('pin', 3), MT('pin', 7), MT('pin', 5),
            MT('pin', 7), MT('man', 4), MT('man', 5), MT('pin', 2),
            MT('pin', 9), MT('sou', 8), MT('sou', 8), MT('pin', 6),
            MT('man', 3)]
HAND14 = LOCKED13 + [MT('honor', 7)]


def fp(tiles):
    return tuple(sorted((getattr(t, 'suit', ''), getattr(t, 'value', 0))
                        for t in tiles))


def mk(hand, moqie_epoch, auto_epoch, moqie_tile='中',
       moqie_hand=None, last_drawn=''):
    g = G.__new__(G)
    g._auto_play_enabled = True
    g._my_riichi_flag = lambda: True
    g._auto_epoch = auto_epoch
    g._riichi_moqie_tile = moqie_tile
    g._riichi_moqie_epoch = moqie_epoch
    g._riichi_moqie_hand = moqie_hand
    g._last_drawn_tile = last_drawn
    g._auto_riichi_pending_epoch = None
    g._auto_in_replay = lambda: False
    g._auto_injected_this_turn = lambda k: False
    g._last_can_win = False
    g._zhenting_forbidden = []
    g._server_operations = {'types': []}
    g._update_work_log = lambda *a, **k: None
    g.player_hands = {'east': list(hand)}
    g.turn_manager = types.SimpleNamespace(get_my_position=lambda: 'east')
    return g


def run(g, tile='中', epoch=None):
    _diag[:] = []
    g._fire_auto_play(tile, epoch)
    msgs = [m for _, m in _diag]
    return ('立直后摸切放行' in ' '.join(msgs),
            'fire 作废：已立直' in ' '.join(msgs), msgs)


FP14 = fp(HAND14)

print('=' * 72)
print('[A] epoch 失配 + 手牌指纹一致 ⇒ 放行（本修靶心）')
print('=' * 72)
_a = run(mk(HAND14, moqie_epoch=41, auto_epoch=42, moqie_hand=FP14))
chk('A1 放行', _a[0], _a[2][:2])
chk('A2 无作废', not _a[1], _a[2][:2])

print('=' * 72)
print('[B] epoch 失配 + 手牌已变（13 张，牌已落地）⇒ 作废')
print('=' * 72)
_b = run(mk(LOCKED13, moqie_epoch=41, auto_epoch=42, moqie_hand=FP14))
chk('B1 作废', _b[1], _b[2][:2])
chk('B2 无放行', not _b[0], _b[2][:2])

print('=' * 72)
print('[C] epoch 匹配 ⇒ 放行（r58.3b 原路径）')
print('=' * 72)
_c = run(mk(HAND14, moqie_epoch=42, auto_epoch=42, moqie_hand=None))
chk('C1 放行', _c[0], _c[2][:2])

print('=' * 72)
print('[D] epoch 失配 + _last_drawn_tile 在 ⇒ 放行（原兜底）')
print('=' * 72)
_d = run(mk(HAND14, moqie_epoch=41, auto_epoch=42, moqie_hand=None,
            last_drawn='中'))
chk('D1 放行', _d[0], _d[2][:2])

print('=' * 72)
print('[E] epoch 失配 + 手牌变成别的摸牌 ⇒ 作废（指纹严格）')
print('=' * 72)
HAND14B = LOCKED13 + [MT('honor', 4)]
_e = run(mk(HAND14B, moqie_epoch=41, auto_epoch=42, moqie_hand=FP14))
chk('E1 作废', _e[1], _e[2][:2])

print('=' * 72)
print('[F] ZSMJ_RIICHI_TSUMOGIRI=0 ⇒ 作废（回滚开关）')
print('=' * 72)
_old_rt = mod.RIICHI_TSUMOGIRI
try:
    mod.RIICHI_TSUMOGIRI = False
    _f = run(mk(HAND14, moqie_epoch=41, auto_epoch=42, moqie_hand=FP14))
finally:
    mod.RIICHI_TSUMOGIRI = _old_rt
chk('F1 作废', _f[1], _f[2][:2])

print('=' * 72)
print('[H] 排程侧：钉牌 + 钉指纹 + 排 fire')
print('=' * 72)
_g = G.__new__(G)
_g._auto_play_enabled = True
_g._auto_epoch = 42
_g._my_riichi_flag = lambda: True
_g._auto_riichi_pending_epoch = None
_g._auto_injected_this_turn = lambda k: False
_g._auto_play_last = None
_g.player_hands = {'east': list(HAND14)}
_g.turn_manager = types.SimpleNamespace(get_my_position=lambda: 'east')
_fired = []
_g.root = types.SimpleNamespace(
    after=lambda ms, fn: _fired.append((ms, fn)))
_sched_diag = []
_real = mod.auto_diag
mod.auto_diag = lambda m, tag='AUTO': _sched_diag.append((tag, str(m)))
try:
    _g._schedule_riichi_tsumogiri('中', 42)
finally:
    mod.auto_diag = _real
chk('H1 钉牌', getattr(_g, '_riichi_moqie_tile', '') == '中',
    getattr(_g, '_riichi_moqie_tile', None))
chk('H2 钉 epoch', getattr(_g, '_riichi_moqie_epoch', None) == 42,
    getattr(_g, '_riichi_moqie_epoch', None))
chk('H3 钉手牌指纹 = 当前 14 张', getattr(_g, '_riichi_moqie_hand', None) == FP14,
    getattr(_g, '_riichi_moqie_hand', None))
chk('H4 fire 已排程(1000ms)', len(_fired) == 1 and _fired[0][0] == 1000,
    _fired)
_g._auto_diag_throttle = lambda *a, **k: None
mod.auto_diag = lambda m, tag='AUTO': _sched_diag.append((tag, str(m)))
try:
    _fired[0][1]()
finally:
    mod.auto_diag = _real
chk('H6 排程→fire 端到端放行',
    any('立直后摸切放行' in m for _, m in _sched_diag),
    [m for _, m in _sched_diag][-2:])
chk('H5 排程日志在', any('立直后摸切排程' in m for _, m in _sched_diag),
    _sched_diag[:1])

print()
print('[I] 源码结构')
src = open(os.path.join(ROOT, '日麻记牌器增强版.py'),
           encoding='utf-8').read()
chk('I1 排程侧钉指纹', '_riichi_moqie_hand = tuple(sorted' in src)
chk('I2 fire 侧指纹比对', '_cur == self._riichi_moqie_hand' in src)
chk('I3 回滚开关默认开', "ZSMJ_RIICHI_TSUMOGIRI', '1'" in src)

print()
if FAILS:
    print('FAILED %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('ALL PASS')

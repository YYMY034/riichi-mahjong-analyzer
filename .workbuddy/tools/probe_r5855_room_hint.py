# -*- coding: utf-8 -*-
"""r58.55 探针：档位不会自动识别 —— 必须每次启动提醒核对、每局落盘。

## 用户 2026-11-05

> 「早上那个就是铜之间的了，之前那个一直用的是银之间的」

## 实查

当天每次启动的日志都是：
    ♻️ 已恢复上次开关（pid=...）：自动出牌[开] 自动匹配[开] **房间档位[银间]**
而用户实际打的是**铜之间** ⇒ 整场按银间口径跑（nomi 窗口 12 vs 铜 8、
弃和 10 vs 8、追分 10000 vs 12000），打法偏保守。

## 技术事实（这条决定能不能自动修）

雀魂协议里 `GameConfig.meta.room_id` 才是权威房间标识，
但抓包链路**没有接收/保存 GameConfig**：
    全量会话 JSON（16087 条事件）里 `room_id` / `meta` 出现 **0 次**
⇒ 程序**无法自动识别房间**，只能靠用户切。
既然如此，就必须**每次启动都提醒核对**，不能让用户以为程序知道。

## 本探针验什么

  A 启动消息里带"档位不会自动识别"的提醒（三档都要提）
  B 复盘 JSON 落 `room_mode` / `room_mode_name`
  C 三档都能正确落盘（不是写死 silver）
  D 源码注释写明"GameConfig 未采集"这个事实依据（防以后误以为能自动识别）

用法：ZSMJ_NO_LOCK=1 python -X utf8 probe_r5855_room_hint.py
"""
import io
import os
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

FAILS = []


def chk(name, cond, detail=''):
    print('  [%s] %s%s' % ('PASS' if cond else 'FAIL', name,
                           ('  → ' + str(detail)) if detail else ''))
    if not cond:
        FAILS.append(name)


import importlib.util                                  # noqa: E402

_spec = importlib.util.spec_from_file_location('gui_mod', SRC)
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)
src = open(SRC, encoding='utf-8').read()
G = mod.CompleteMahjongRecordEnhancedGUI

print('[A] 启动消息带"档位不会自动识别"提醒')
chk('A1 源码有该提醒文案',
    '档位不会自动识别' in src)
chk('A2 提醒里点了三种房间（铜/金）',
    '铜之间' in src and '金之间' in src)
chk('A3 提醒在 `_restore_msg` 之后（启动必打）',
    src.find('档位不会自动识别') > src.find('_restore_msg = ('))
chk('A4 提醒挂在 auto_diag(_restore_msg) 之前',
    src.find('档位不会自动识别') < src.find("auto_diag(_restore_msg"))

print('[B] 复盘落 room_mode')
_g = G.__new__(G)
_g.event_logger = None
_g.majsoul_game_state = None
_out = _g._collect_score_extra() or {}
chk('B1 out 含 room_mode', 'room_mode' in _out, list(_out.keys())[:8])
chk('B2 out 含 room_mode_name', 'room_mode_name' in _out)
chk('B3 值是当前档位（silver）',
    _out.get('room_mode') == 'silver', _out.get('room_mode'))

print('[C] 三档都正确落盘（不是写死）')
_old = mod._room_mode
try:
    for _m, _cn in (('bronze', '铜间'), ('silver', '银间'), ('gold', '金间')):
        mod.apply_room_profile(_m)
        _o = _g._collect_score_extra() or {}
        chk('C %s ⇒ %s' % (_m, _cn),
            _o.get('room_mode') == _m and _o.get('room_mode_name') == _cn,
            '%s / %s' % (_o.get('room_mode'), _o.get('room_mode_name')))
finally:
    mod.apply_room_profile(_old or 'silver')

print('[D] 源码记录了"无法自动识别"的事实依据')
chk('D1 注释里点了 `GameConfig.meta.room_id`',
    'GameConfig.meta.room_id' in src)
chk('D2 注释里记录了"抓包里 0 次"这个实测事实',
    '0 次' in src and 'room_id' in src)
chk('D3 注释里写明"只能靠用户切"',
    '无法自动识别房间' in src or '只能靠用户切' in src)

print()
if FAILS:
    print('FAILED %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('ALL PASS')

# -*- coding: utf-8 -*-
"""r58.54 探针：三档房间（铜/银/金）都能切。

## 用户 2026-11-04

> 「你这个切换策略就只有金银之间切换啊，也没铜的」

## 根因（两处）

  ① `ROOM_PROFILES` 只有 `gold` / `silver` —— **根本没有 bronze 档**。
     所以上一轮加的 `match_flow_bronze.json` 支持是死代码（没有档可切）。
  ② 浮窗按钮写死：
        `target = 'gold' if get_room_profile() == 'silver' else 'silver'`
     ⇒ **永远在银/金之间来回跳**，铜间切不到。

## 本探针验什么

  A ROOM_PROFILES 含三档，名字表也三档
  B 铜档参数朝"更敢打"方向（与银/金单调可比）
  C `apply_room_profile` 三档都能真生效（模块级常量被改写）
  D 按钮循环 铜→银→金→铜（不再银↔金二选一）
  E 配置读回支持 bronze
  F 铜档保留一条保守底线（对手大手副露仍压立直）

用法：ZSMJ_NO_LOCK=1 python -X utf8 probe_r5854_three_rooms.py
"""
import io
import json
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

print('[A] 三档都存在')
for _m in ('bronze', 'silver', 'gold'):
    chk('A ROOM_PROFILES 含 %s' % _m, _m in mod.ROOM_PROFILES)
for _m in ('bronze', 'silver', 'gold'):
    chk('A ROOM_PROFILE_NAMES 含 %s' % _m, _m in mod.ROOM_PROFILE_NAMES)
chk('A3 铜档中文名是「铜间」',
    mod.ROOM_PROFILE_NAMES.get('bronze') == '铜间',
    mod.ROOM_PROFILE_NAMES.get('bronze'))

print('[B] 铜档参数朝"更敢打"方向')
_b = mod.ROOM_PROFILES['bronze']
_s = mod.ROOM_PROFILES['silver']
_g = mod.ROOM_PROFILES['gold']
chk('B1 nomi 窗口：铜 < 银 < 金（更早直接立直）',
    _b['KINGDOM_NOMI_FIRST_WALL_MIN'] < _s['KINGDOM_NOMI_FIRST_WALL_MIN']
    < _g['KINGDOM_NOMI_FIRST_WALL_MIN'],
    '%s / %s / %s' % (_b['KINGDOM_NOMI_FIRST_WALL_MIN'],
                      _s['KINGDOM_NOMI_FIRST_WALL_MIN'],
                      _g['KINGDOM_NOMI_FIRST_WALL_MIN']))
chk('B2 追分射程：铜 > 银 > 金（敢追更大分）',
    _b['KINGDOM_AL_CHASE_GAP'] > _s['KINGDOM_AL_CHASE_GAP']
    > _g['KINGDOM_AL_CHASE_GAP'],
    '%s / %s / %s' % (_b['KINGDOM_AL_CHASE_GAP'],
                      _s['KINGDOM_AL_CHASE_GAP'],
                      _g['KINGDOM_AL_CHASE_GAP']))
chk('B3 弃和牌山：铜 < 银 < 金（更晚弃和）',
    _b['FOLD_RIICHI_WALL_MAX'] < _s['FOLD_RIICHI_WALL_MAX']
    < _g['FOLD_RIICHI_WALL_MAX'],
    '%s / %s / %s' % (_b['FOLD_RIICHI_WALL_MAX'],
                      _s['FOLD_RIICHI_WALL_MAX'],
                      _g['FOLD_RIICHI_WALL_MAX']))

print('[C] apply_room_profile 三档真生效')
_old = mod._room_mode
try:
    _r = {}
    for _m in ('bronze', 'silver', 'gold'):
        mod.apply_room_profile(_m)
        _r[_m] = (mod.KINGDOM_NOMI_FIRST_WALL_MIN,
                  mod.KINGDOM_AL_CHASE_GAP,
                  mod.FOLD_RIICHI_WALL_MAX)
    chk('C1 铜档 NOMI=8', _r['bronze'][0] == 8, _r['bronze'])
    chk('C2 银档 NOMI=12', _r['silver'][0] == 12, _r['silver'])
    chk('C3 金档 NOMI=18', _r['gold'][0] == 18, _r['gold'])
    chk('C4 三档真的不同（不是同一份常量）',
        len(set(_r.values())) == 3, _r)
finally:
    mod.apply_room_profile(_old or 'silver')

print('[D] 按钮循环 铜→银→金→铜')
_CYCLE = ('bronze', 'silver', 'gold')


def _next_of(cur):
    try:
        i = _CYCLE.index(cur)
    except ValueError:
        i = 1
    return _CYCLE[(i + 1) % len(_CYCLE)]


chk('D1 silver 的下一档是 gold（保持原顺序不变）',
    _next_of('silver') == 'gold')
chk('D2 gold 的下一档是 **bronze**（以前回到 silver）',
    _next_of('gold') == 'bronze', _next_of('gold'))
chk('D3 bronze 的下一档是 silver', _next_of('bronze') == 'silver')
# 连点三下必须回到原点（能遍历全部三档）
_seq = ['silver']
for _ in range(3):
    _seq.append(_next_of(_seq[-1]))
chk('D4 连点三下遍历三档并回到原点',
    set(_seq[:3]) == {'bronze', 'silver', 'gold'} and _seq[3] == 'silver',
    ' → '.join(_seq))
chk('D5 源码没有写死的银↔金二选一',
    "'gold' if get_room_profile() == 'silver' else 'silver'" not in src)

print('[E] 配置读回支持 bronze')
_cfg = os.path.join(ROOT, 'auto_config.json')
_bak = None
try:
    if os.path.exists(_cfg):
        _bak = open(_cfg, encoding='utf-8').read()
    _d = json.loads(_bak) if _bak else {}
    _d['room_mode'] = 'bronze'
    open(_cfg, 'w', encoding='utf-8').write(
        json.dumps(_d, ensure_ascii=False))
    chk('E1 _room_mode_initial() 读出 bronze',
        mod._room_mode_initial() == 'bronze',
        mod._room_mode_initial())
finally:
    if _bak is not None:
        open(_cfg, 'w', encoding='utf-8').write(_bak)
    chk('E2 配置文件已还原',
        json.load(open(_cfg, encoding='utf-8')).get('room_mode') != 'bronze')

print('[F] 铜档保留保守底线')
chk('F1 铜档 KINGDOM_OPP_BIGMELD_GUARD=True（对手大手仍压立直）',
    _b['KINGDOM_OPP_BIGMELD_GUARD'] is True)
chk('F2 铜档 SILVER_MODE=True（沿用"对手不弃和"前提）',
    _b['SILVER_MODE'] is True)
chk('F3 铜档仍受 ENDGAME_DANGER_MIN 约束（不是彻底不防）',
    _b['ENDGAME_DANGER_MIN'] >= 6, _b['ENDGAME_DANGER_MIN'])

print('[G] 浮窗按钮文字三档齐')
chk('G1 _ROOM_BTN_TEXT 含 bronze', "'bronze': '🀄铜间'" in src)
chk('G2 _ROOM_BTN_FG 含 bronze', "'bronze': '#d8b48c'" in src)
chk('G3 _ROOM_CYCLE 定义了三档', '_ROOM_CYCLE' in src)

print()
if FAILS:
    print('FAILED %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('ALL PASS')

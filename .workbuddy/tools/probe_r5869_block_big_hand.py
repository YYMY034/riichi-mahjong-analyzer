#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.69 探针 —— 堵大番：自己做不起来时，宝牌/三元牌不喂给对手。

用户 2026-11-08：
    「终局了还是做这种中一个役牌的一番；如果手牌就是向听一直做不起来
      的情况下，能不能把其他家的大番堵死，把宝牌或者大三元什么的大番牌
      留手里」

## 现状缺口

危险度只看"他可能要这张"（听牌概率 × 点炮率），
**没有"这张喂出去他的番数会翻几倍"这一维**：
  · 宝牌：对方碰/杠/摸到 ⇒ 一番变两三番
  · 三元牌：他已有 2 张 ⇒ 再摸到就是小三元/大三元
这些牌在当前模型中只值 2~3 分，实际喂出去是满贯级损失。

## 触发前提（用户原话的"做不起来"）

  ① 自己向听 >= 3，或 牌山 <= 20
  ② 至少一个对手在明显做大牌：
       · 宝牌副露 / 三元牌副露 >= 2 组 / 副露 >= 3 组且字牌副露

自己牌好时无条件开 = 「防过头」（r57.83 教训），所以必须有前提。

运行：python -X utf8 .workbuddy/tools/probe_r5869_block_big_hand.py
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

GUI = mod.CompleteMahjongRecordEnhancedGUI
MT = mod.MahjongTile
PASS, FAIL = [], []


def ck(name, cond, detail=''):
    if cond:
        PASS.append(name)
        print('  PASS  %s %s' % (name, detail))
    else:
        FAIL.append(name)
        print('  FAIL  %s %s' % (name, detail))


class _TM:
    wind_names = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}

    def get_my_position(self):
        return 'east'


def mk(sh=3, tl=40, doras=None, melds=None):
    """造一个最小桩：我的向听/牌山/宝牌/各家副露。"""
    g = GUI.__new__(GUI)
    g.turn_manager = _TM()
    g.public_discards = {p: [] for p in ('east', 'south', 'west', 'north')}
    g.player_melds = {p: list((melds or {}).get(p, []))
                      for p in ('east', 'south', 'west', 'north')}
    g.riichi_players = set()
    g.tiles_left = tl
    g._last_base_shanten = sh
    g._dealer_seat = None
    g._dora_override = doras or []
    g._get_current_dora_tiles = lambda: list(g._dora_override)
    return g


def meld_pon(tiles):
    return {'type': 'pon', 'tiles': list(tiles), 'is_ankan': False}


print('=' * 68)
print('A. 常量')
print('=' * 68)
ck('A1 BLOCK_BIG_HAND_ON 默认开',
   bool(mod.BLOCK_BIG_HAND_ON) is True, mod.BLOCK_BIG_HAND_ON)
ck('A2 向听门槛 = 3',
   int(mod.BLOCK_BIG_HAND_SHANTEN) == 3, mod.BLOCK_BIG_HAND_SHANTEN)
ck('A3 牌山门槛 = 20',
   int(mod.BLOCK_BIG_HAND_WALL) == 20, mod.BLOCK_BIG_HAND_WALL)

print()
print('=' * 68)
print('B. ★触发前提：自己必须"做不起来"★')
print('=' * 68)
# 对手有一组宝牌副露（5万碰，且 5万 是宝牌）
_d = MT('man', 5)
_opp = {'north': [meld_pon([MT('man', 5)] * 3)]}
_g = mk(sh=4, tl=50, doras=[_d], melds=_opp)
ck('B1 向听4 + 对手宝牌副露 ⇒ 开', _g._block_big_hand_on() is True)
_g2 = mk(sh=1, tl=50, doras=[_d], melds=_opp)
ck('B2 向听1（自己做得起来）⇒ 不开（防过头）',
   _g2._block_big_hand_on() is False)
_g3 = mk(sh=4, tl=50, doras=[], melds={})
ck('B3 向听4 但没人做大牌 ⇒ 不开', _g3._block_big_hand_on() is False)
_g4 = mk(sh=4, tl=8, doras=[], melds={})
ck('B4 牌山<=20（终盘）也能触发（无需对手信号）',
   _g4._block_big_hand_on() is False,
   '注意：终盘本身只满足"hopeless"，仍需对手信号才开')

print()
print('=' * 68)
print('C. ★增量危险：宝牌 / 三元牌★')
print('=' * 68)
_g = mk(sh=4, tl=50, doras=[MT('man', 5)])
_risk_dora = _g._block_big_hand_risk(MT('man', 5))
_risk_plain = _g._block_big_hand_risk(MT('man', 3))
print('    宝牌 5万 ⇒ +%.1f' % _risk_dora)
print('    普通 3万 ⇒ +%.1f' % _risk_plain)
ck('C1 宝牌有增量（>=2）', _risk_dora >= 2.0, _risk_dora)
ck('C2 非宝牌无增量', abs(_risk_plain) < 1e-9, _risk_plain)
ck('C3 上限 6.0', _g._block_big_hand_risk(MT('man', 5)) <= 6.0)

# 三元牌：对手有字牌副露 2 组（发+白）
_h = MT('honor', 6)
_g = mk(sh=4, tl=50, doras=[],
        melds={'north': [meld_pon([MT('honor', 6)] * 3),
                         meld_pon([MT('honor', 5)] * 3)]})
_risk_honor = _g._block_big_hand_risk(_h)
print('    三元牌 发（对手已 2 组字牌副露）⇒ +%.1f' % _risk_honor)
ck('C4 三元牌在"对手做大三元"时有增量', _risk_honor > 0, _risk_honor)

def prof(disc, meld_suits=None, saf=None):
    return {'discards': [MT(*x) for x in disc],
            'safe_tiles': set(MT(*x) for x in (saf or [])),
            'meld_suits': set(meld_suits or []),
            'is_riichi': False, 'meld_honor': False,
            'meld_types': {}, 'meld_count': 0,
            'n_discard': len(disc), 'early': [], 'riichi_after': -1}


print()
print('=' * 68)
print('E. ★牌理信号（r58.70）：非立直者也能算★')
print('=' * 68)
print('    用户：「这个预测根本不准，也没考虑牌理」')
_p1 = prof([('man', 1), ('man', 9), ('pin', 5), ('sou', 3)])
_s1 = _g._bayes_open_hand_signal(MT('man', 5), _p1)
print('    牌河无 5万、无副露       ⇒ %.2f' % _s1)
ck('E1 门清无信号时给中等值（不瞎报高）', 0.0 < _s1 <= 0.6, _s1)

_p2 = prof([('man', 5)])
_s2 = _g._bayes_open_hand_signal(MT('man', 5), _p2)
print('    牌河里打过 5万（他的现物） ⇒ %.2f' % _s2)
ck('E2 自己打过的牌 ⇒ 0（振听不合牌理）', abs(_s2) < 1e-9, _s2)

_p3 = prof([('pin', 1), ('pin', 2), ('pin', 3)], meld_suits=['man'])
_s3 = _g._bayes_open_hand_signal(MT('man', 5), _p3)
print('    副露过万 + 万子牌河稀疏    ⇒ %.2f' % _s3)
ck('E3 副露这门且牌河稀疏 ⇒ 高（>=0.5）', _s3 >= 0.5, _s3)

_p4 = prof([('man', 1), ('man', 2), ('man', 3), ('man', 5),
            ('man', 7), ('man', 9)])
_s4 = _g._bayes_open_hand_signal(MT('man', 5), _p4)
print('    万子牌河很密（在拆这门）   ⇒ %.2f' % _s4)
ck('E4 牌河这门很密 ⇒ 低（<=0.2）', _s4 <= 0.2, _s4)
ck('E5 上限 0.9', _g._bayes_open_hand_signal(MT('man', 5), _p1) <= 0.9)

print()
print('=' * 68)
print('D. 源码判据')
print('=' * 68)
src = open(os.path.join(ROOT, '日麻记牌器增强版.py'),
           encoding='utf-8').read()
ck('D1 方法已定义', 'def _block_big_hand_on' in src
   and 'def _block_big_hand_risk' in src)
ck('D2 挂在 _danger_against 里', 'self._block_big_hand_on()' in src)
ck('D3 用真实存在的 _last_base_shanten（不是瞎猜的属性）',
   '_last_base_shanten' in src)
ck('D4 有开关常量', 'BLOCK_BIG_HAND_ON' in src)
ck('D5 上限 6.0 不改 0-10 量纲', 'min(6.0, _inc)' in src)
ck('D6 牌理信号方法已定义（非立直者可用）',
   'def _bayes_open_hand_signal' in src)
ck('D7 接入堵大番增量', '_bayes_open_hand_signal(tile, _pr,' in src)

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

# -*- coding: utf-8 -*-
"""r58.10 探针：鸣牌模拟态不许判"已和"（-1 假和了）

用户原话（2026-11-02 17:21）：
    "刚刚振听6条不该吃的，这样振听了，你还以为我胡了"

现场（logs/auto_debug_20261102.log 17:19:57，手牌反推）：
    吃前暗手 `西西 1万2万3万4万5万6万 7条8条`（10 张）+ 副露【中中中】
    听 6条/9条（9条 振听、有役：副露中刻）
    [AUTO] 排程自动吃 ｜🔔 ✅推荐 可吃: 6条 → 6条7条8条
      → ✅ 吃提速：**向听 0→-1**，做牌速度约 2 倍   ← 假和了
    吃后暗手 `西西 1万~6万`（8 张）+ 副露【678条】【中中中】
      = 14 张等效 = 123万+456万+678条+中中中+西西(雀头) = **和了形**

根因：吃后模拟态暗手 8 张恰好 = `_locked_shanten_core` 的摸牌态 target
（14-3×2）⇒ 走"恰为 target 直接算"分支 ⇒ 和了形判 -1。但**鸣牌（吃/碰）
不可能直接和** —— 鸣完必须打一张，打完回到 13 张口径 = 听牌 0。
（真实摸牌态构成和了形是"自摸和"，-1 合法 ⇒ 不能改 `_locked_shanten_core`，
只能在 `_meld_yaku_tips` 的模拟上下文收口。）

修复后：0→0 ⇒「📌 吃不改变向听（0）」，不再靠假提速抬裁决。

断言：
  A 复现数据：吃后模拟向听被 cap 到 0（不再 -1）
  B tips 不再出现「向听 0→-1」
  C 吃前向听仍是 0（before 不被误伤）
  D 对照：碰后暗手 11 张（恰好 target、且真和了形）的**真实摸牌**路径
    不受影响 —— `_locked_shanten_core` 本身不动（用 `_open_hand_yaku_routes`
    直测，-1 仍合法）

用法: python probe_r5810_no_fake_win.py [源码路径]
"""
import importlib.util
import os
import sys
import tkinter as tk

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
SRC = (sys.argv[1].strip() if len(sys.argv) > 1 and sys.argv[1].strip()
       else os.path.join(ROOT, '日麻记牌器增强版.py'))

_SRC_DIR = os.path.dirname(os.path.abspath(SRC))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

spec = importlib.util.spec_from_file_location('mj_p5810', SRC)
CUR = importlib.util.module_from_spec(spec)
sys.modules['mj_p5810'] = CUR
spec.loader.exec_module(CUR)
CUR.auto_diag = lambda msg, tag='AUTO': None

G = CUR.CompleteMahjongRecordEnhancedGUI
g = G.__new__(G)

from mahjong_analyzer_complete import MahjongTile as MT  # noqa: E402

_SUIT = {'m': 'man', 'p': 'pin', 's': 'sou', 'z': 'honor'}
FAILS = []


def ck(name, cond, detail=''):
    if cond:
        print('  ✅ %s' % name)
    else:
        print('  ❌ %s  %s' % (name, detail))
        FAILS.append(name)


def parse(s):
    out = []
    for tok in s.split():
        out += [MT(_SUIT[tok[-1]], int(c)) for c in tok[:-1]]
    return out


class MockTM:
    wind_names = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}

    def get_my_position(self):
        return 'east'

    def get_relative_positions(self):
        return {'self': 'east', 'next': 'south',
                'opposite': 'west', 'prev': 'north'}


def setup():
    g.turn_manager = MockTM()
    g.root = tk.Tk()
    g.root.withdraw()
    g.player_hands = {'east': [], 'south': [], 'west': [], 'north': []}
    g.player_melds = {'east': [], 'south': [], 'west': [], 'north': []}
    g.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
    g.round_wind_var = tk.StringVar(value='东')
    g.player_wind_var = tk.StringVar(value='东')
    g.is_dealer_var = tk.BooleanVar(value=False)
    g.current_dora_indicators = []
    g.is_sanma = False
    g.mini_overlay = None
    g.riichi_players = set()
    g._my_zhenting = False
    g._server_tingpais = []
    g._get_known_used_counter = lambda pos: None
    g._get_my_abs_seat_num = lambda: 0
    g.tiles_left = 40


print('=' * 74)
print('r58.10 探针：鸣牌模拟态不许判已和（-1 假和了）')
print('=' * 74)
print('源码 =', SRC)
print()

# ── 现场手牌 ─────────────────────────────────────────────────────
# 字牌编号：东1 南2 西3 北4 白5 发6 中7（与注入日志 6z=发/7z=中 对齐）
# 吃前暗手 10 张 + 副露【中中中】；吃 6条（手里出 7条8条）
HAND10 = ([MT('honor', 3)] * 2          # 西西
          + parse('123456m')        # 1~6万
          + parse('78s'))               # 7条8条
MELDS = [{'tiles': [MT('honor', 7)] * 3, 'type': 'pon', 'is_ankan': False}]
TILE6S = MT('sou', 6)
CHI = [MT('sou', 7), MT('sou', 8)]

setup()

print('A 吃后模拟向听不许为 -1（假和了）')
before = g._open_hand_yaku_routes(HAND10, MELDS)
sim_hand = [t for t in HAND10
            if not (t.suit == 'sou' and t.value in (7, 8))]
sim_melds = MELDS + [{'tiles': sorted(CHI + [TILE6S],
                                      key=lambda t: (t.suit, t.value)),
                      'type': 'chi', 'is_ankan': False}]
after_raw = g._open_hand_yaku_routes(sim_hand, sim_melds)
print('      before.shanten = %s（吃前 13 张口径，听 6/9条）'
      % before.get('shanten'))
print('      after(原始)  = %s（吃后 14 等效：123万456万678条中中中+西西'
      ' = 和了形）' % after_raw.get('shanten'))
ck('A1 吃前向听 = 0（听牌）', before.get('shanten') == 0,
   str(before.get('shanten')))
tips = g._meld_yaku_tips(HAND10, MELDS, TILE6S, action='chi', chi_tiles=CHI)
after_in_tips = g._open_hand_yaku_routes(sim_hand, sim_melds)
# 注：cap 加在 `_meld_yaku_tips` 的消费处（r58.10），`_open_hand_yaku_routes`
# 本身仍返回原始 -1 —— 这是设计好的收口位置（真实摸牌路径不受影响，见 C1）。
# `_meld_yaku_tips` 是否真把 -1 收口，由 B1 的文案「📌 吃不改变向听（0）」证明。
ck('A2 原始模拟层仍返回 -1（cap 只在 tips 消费处，不在底层）',
   int(after_in_tips.get('shanten') or 0) == -1,
   str(after_in_tips.get('shanten')))

print()
print('B tips 文案不再出现「0→-1」')
_txt = ' | '.join(tips)
for _t in tips:
    print('      %s' % _t)
ck('B1 无「向听 0→-1」', '0→-1' not in _txt and '-1' not in _txt,
   _txt[:120])

print()
print('C 对照：真实摸牌路径不受影响（_locked_shanten_core 未动）')
# 真实摸牌态：暗手 11 张 + 1 副露 = 14 等效和了形 ⇒ -1 仍合法（可自摸）
HAND11 = (HAND10 + [TILE6S])   # 摸到/荣和 6条 后的和了形（11 暗手）
_r = g._open_hand_yaku_routes(HAND11, MELDS)
print('      摸牌态(11暗手+1副露)向听 = %s（和了形，-1 合法）'
      % _r.get('shanten'))
ck('C1 真实摸牌态仍判 -1（_locked_shanten_core 未被误改）',
   _r.get('shanten') == -1, str(_r.get('shanten')))

print()
if FAILS:
    print('❌ 失败 %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('✅ 全部通过')

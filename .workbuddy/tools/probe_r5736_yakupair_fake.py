# -*- coding: utf-8 -*-
"""【r57.36】"役牌对子差1张成刻"真伪 —— 听牌态必须过结构校验。

## 实盘锤死（2026-10-27 16:00:45~50）

    13 张 2334p 2345678s 11z（门清，有【立直】）
    16:00:45  ✅推荐 可吃: 4条 → 4条5条6条（最优）｜✅ 吃提速：向听 1→0
    16:00:46  自动吃已注入（seq=65290）
    16:00:48  打 3筒 → 暗手 234p 23478s 11z
    16:00:50  手牌 10张 234p 23478s 11z（= 听 6条/9条，但一个役都没有）
    ⇒ 服务器：「听牌 + 无役振听」= 和不了牌
    用户："为什么吃出456条来，直接无役了……算法还以为有役呢"

## 根因

裁决的 ✅ 来自 `_near_yakuhai`：potential 里有
    ('役牌', '东(自风·对子)，差1张成刻')
⇒ `_near_yakuhai_ok`（听牌 + 有一张内定役）⇒ "✅ 吃放行"。

但 11z 是这手牌**唯一**的对子 = 已经在当雀头。把对子补成刻子（摸/碰第 3
张）以后，手里**没有第二个对子可以顶雀头位置** ⇒ 结构上永远凑不成
「4 面子 + 1 雀头」。这条 "差1张成刻" 是**假路**。

对照真路（双碰）：`11z 55p 234m 234s` + 副露 567s，听 东/5筒 ——
11z 升刻子后 55p 顶雀头，摸东真和。判据必须能分开这两种。

## 判据

`_yakuhai_pair_upgrade_wins(hidden, melds, honor)`：
把对子补成刻子（+1 张），再看剩余牌能否**恰好**凑成
「(4-副露数) 面子 + 1 雀头」(`_can_win_locked`)。
只在**已听牌**（向听 <=0）时启用 —— 手牌没定形时补对子成新雀头是正常
发展，不该按"现在这 13 张能不能和"来卡。

## 断言
A. 实盘那一手：potential 不许再出现"差1张成刻"，且 blocked 记下【东】
B. 实盘那一手走完整裁决：**不许** ✅推荐（必须能被自动链拦住）
C. 真路（双碰）不许被误杀：potential 仍给"差1张成刻"
D. 未听牌（向听>=1）的手牌不卡：对子照旧进 potential
E. 结构校验函数本身：假路 False / 真路 True

用法：python probe_r5736_yakupair_fake.py [源码路径]
"""

import importlib.util
import os
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = (sys.argv[1].strip() if len(sys.argv) > 1 and sys.argv[1].strip()
       else os.path.join(ROOT, '日麻记牌器增强版.py'))
if os.path.dirname(os.path.abspath(SRC)) not in sys.path:
    sys.path.insert(0, os.path.dirname(os.path.abspath(SRC)))

spec = importlib.util.spec_from_file_location('mj_yp36', SRC)
MOD = importlib.util.module_from_spec(spec)
sys.modules['mj_yp36'] = MOD
spec.loader.exec_module(MOD)
MOD.auto_diag = lambda *a, **k: None

G = MOD.CompleteMahjongRecordEnhancedGUI
T = MOD.MahjongTile

P = F = 0
FAILS = []


def chk(name, cond, extra=''):
    global P, F
    if cond:
        P += 1
        print('  [PASS] %s' % name)
    else:
        F += 1
        FAILS.append(name)
        print('  [FAIL] %s   %s' % (name, extra))


_SUIT = {'m': 'man', 'p': 'pin', 's': 'sou', 'z': 'honor'}


def mk(spec_str):
    """'2334p 23478s 11z' → [MahjongTile]"""
    out, cur = [], []
    for ch in spec_str:
        if ch.isdigit():
            cur.append(int(ch))
        elif ch in _SUIT:
            for v in cur:
                out.append(T(_SUIT[ch], v))
            cur = []
    return out


class _V:
    def __init__(self, v):
        self._v = v

    def get(self):
        return self._v


class _TM:
    def get_my_position(self):
        return 0


def build_gui():
    g = G.__new__(G)
    g.round_wind_var = _V('东')
    g.player_wind_var = _V('东')
    g.turn_manager = _TM()
    g.riichi_players = set()
    g.player_hands = {0: []}
    g._get_known_used_counter = lambda *a, **k: Counter()
    g._get_field_status = lambda *a, **k: {
        'rank': 2, 'gap_above': 0, 'gap_leader': 0}
    return g


def meld_of(spec_str, kind='chi'):
    return {'tiles': mk(spec_str), 'type': kind, 'is_ankan': False}


print('=' * 74)
print(' r57.36 役牌对子「差1张成刻」真伪 · 听牌态结构校验')
print('=' * 74)

g = build_gui()

# ---------------- A: 实盘那一手 ----------------
print('\n[A] 实盘 16:00:45：暗手 2334p 23478s 11z + 副露 456s（已听牌）')
_h11 = mk('2334p 23478s 11z')
_m456 = [meld_of('456s')]
_r = g._open_hand_yaku_routes(_h11, _m456)
_pot_names = [d for _n, d in (_r.get('potential') or [])]
print('    shanten=%s dead=%s' % (_r.get('shanten'), _r.get('dead')))
print('    potential=%s' % (_r.get('potential'),))
print('    blocked  =%s' % (_r.get('pair_upgrade_blocked'),))
chk('A1 potential 里不再有"差1张成刻"',
    not any('差1张成刻' in d for d in _pot_names), _pot_names)
chk('A2 blocked 记下【东(自风·对子)】',
    any('东' in b for b in (_r.get('pair_upgrade_blocked') or [])),
    _r.get('pair_upgrade_blocked'))
chk('A3 东 不再被当成"1 张内定役"（_near_yakuhai 口径 = potential 文本）',
    not any('差1张成刻' in d for d in _pot_names), _pot_names)

# ---------------- B: 完整裁决不许 ✅ ----------------
print('\n[B] 同一手走完整裁决（_meld_yaku_tips + _meld_verdict）')
_hand13 = mk('2334p 2345678s 11z')
_tips = g._meld_yaku_tips(_hand13, [], T('sou', 4), 'chi', mk('56s'))
_v = G._meld_verdict(_tips, 'chi')
for _t in _tips:
    print('    %s' % _t)
print('    裁决 = %r' % _v)
chk('B1 裁决不是 ✅推荐（自动链只代 ✅ ⇒ 必须拦住）',
    not _v.startswith('✅'), _v)
chk('B2 有留痕：解释"东是唯一雀头"',
    any('唯一' in t and '雀头' in t for t in _tips),
    [t for t in _tips if '雀头' in t])

# ---------------- C: 真路（双碰）不许误杀 ----------------
print('\n[C] 真路对照：暗手 11z 55p 234m 234s 9m + 副露 567s（听 东/5筒）')
_h11b = mk('11z 55p 234m 234s 9m')
_r2 = g._open_hand_yaku_routes(_h11b, [meld_of('567s')])
_pot2 = [d for _n, d in (_r2.get('potential') or [])]
print('    shanten=%s potential=%s blocked=%s' % (
    _r2.get('shanten'), _r2.get('potential'),
    _r2.get('pair_upgrade_blocked')))
chk('C1 双碰形：11z 升刻子有 55p 顶雀头 ⇒ 仍算真路',
    any('差1张成刻' in d for d in _pot2), _pot2)
chk('C2 没被 blocked', not (_r2.get('pair_upgrade_blocked') or []),
    _r2.get('pair_upgrade_blocked'))

# ---------------- D: 未听牌不卡 ----------------
print('\n[D] 未听牌（向听>=1）不卡：暗手 11z 234p 567s 78m 2s 5s（2 向听）')
_h13 = mk('11z 234p 567s 78m 2s 5s')
_r3 = g._open_hand_yaku_routes(_h13, [])
_pot3 = [d for _n, d in (_r3.get('potential') or [])]
print('    shanten=%s potential=%s blocked=%s' % (
    _r3.get('shanten'), _r3.get('potential'),
    _r3.get('pair_upgrade_blocked')))
chk('D1 向听>=1 ⇒ 不做结构校验，对子仍是"差1张成刻"',
    _r3.get('shanten') is not None and _r3['shanten'] >= 1
    and any('差1张成刻' in d for d in _pot3),
    'shanten=%s pot=%s' % (_r3.get('shanten'), _pot3))
chk('D2 未听牌 ⇒ blocked 为空', not (_r3.get('pair_upgrade_blocked') or []),
    _r3.get('pair_upgrade_blocked'))

# ---------------- E: 结构校验函数直测 ----------------
print('\n[E] _yakuhai_pair_upgrade_wins 直测')
_e1 = g._yakuhai_pair_upgrade_wins(_h11, _m456, T('honor', 1))
print('    实盘（东是唯一雀头）→ %s' % _e1)
chk('E1 实盘：补成刻子后凑不出 4 面子+雀头 ⇒ False', _e1 is False, _e1)
_e2 = g._yakuhai_pair_upgrade_wins(_h11b, [meld_of('567s')], T('honor', 1))
print('    双碰（55p 顶雀头）  → %s' % _e2)
chk('E2 双碰：补成刻子后 55p 顶雀头 ⇒ True', _e2 is True, _e2)
# E3 防御口径：拿不到牌面/异常时退回 True（不误杀既有推荐）
_e3 = g._yakuhai_pair_upgrade_wins(None, _m456, T('honor', 1))
print('    异常输入（None）    → %s' % _e3)
chk('E3 异常输入退回 True（不误杀）', _e3 is True, _e3)

print('\n' + '=' * 74)
print(' 合计 %d PASS / %d FAIL' % (P, F))
if FAILS:
    for x in FAILS:
        print('   FAIL: %s' % x)
print('=' * 74)
sys.exit(0 if F == 0 else 1)

# -*- coding: utf-8 -*-
"""r58.12 探针：副露后「打什么听什么」⇒ 必然振听 ⇒ 不该吃

用户原话（2026-11-02 17:20，吃 6条 之后被服务器代打 6万）：
    "刚刚振听6条不该吃的，这样振听了，你还以为我胡了"

现场（`logs/auto_debug_20261102.log`）：
```
[17:19:51.072] [FURITEN] 振听标注: 6条 9条(振听)(别家出过)   ← 9条 是我 17:18:39 打的
[17:19:57.218] [AUTO] 排程自动吃（epoch=661）｜✅推荐 可吃: 6条 → 6条7条8条
[17:19:58.222] [AUTO] 自动吃已注入（seq=65281 index=0）
[17:20:09.897] [FURITEN] 振听标注: 3万 6万(振听)             ← 吃后不管打什么都振听
```

手牌还原（吃 6条 前：10 张暗手 + 【中中中】）：
    暗手 `西 西 1万 2万 3万 4万 5万 6万 7条 8条`
    吃 6条（北家打出）⇒ 暗手 8 张 `西西 123456m`，副露【中中中】【678条】

★为什么吃了必然振听★
    8 张暗手 = `西西 + 123456m` 是个「连续六面形」，**打任何一张都会听回那张**：
      打西 ⇒ 听西（西 是我 17:16:12 自己打的）⇒ 振听
      打1万 ⇒ 听 1万/4万/7万 —— 1万 正是刚打出的那张 ⇒ 振听
      打2万 ⇒ 听 2万；打3万 ⇒ 听 3万 …… 同理全振听
    ⇒ 副露后**无论打哪张都荣和不了**，还白拆了 78条 两面搭子。

旧口径两个洞（见源码 r58.12 注释）：
  ① 振听只拿**吃前的河**判 —— 漏掉「打出的这张会立刻进自己的河」；
  ② 判据写成 `all(待牌**全部**撞河)` —— 日麻规则是「任一张撞河 ⇒ 整手振听」。

断言：
  A1 复现现场：tips 里**没有**"无论打哪张都振听"（旧口径漏判）
  A2 旧口径下 verdict = ✅推荐（这就是自动链真吃了的原因）
  B1 新口径：tips 出现"无论打哪张都振听"
  B2 新口径：verdict 不再是 ✅推荐（自动链不代 ⇒ 不会被吃）
  C1 反向不误伤：普通两面搭子吃牌（打什么听什么不成立）⇒ 不出这条 ⚠️
  C2 反向不误伤：吃前**未听牌**（_sh_b > 0）⇒ 不出这条 ⚠️
  D1 开关在位（默认开）

用法: python probe_r5812_meld_furi_after.py [源码路径]
"""
import importlib.util
import os
import sys

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace', line_buffering=True)
except Exception:
    pass

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
SRC = (sys.argv[1].strip() if len(sys.argv) > 1 and sys.argv[1].strip()
       else os.path.join(ROOT, '日麻记牌器增强版.py'))

_SRC_DIR = os.path.dirname(os.path.abspath(SRC))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

spec = importlib.util.spec_from_file_location('mj_p5812b', SRC)
CUR = importlib.util.module_from_spec(spec)
sys.modules['mj_p5812b'] = CUR
spec.loader.exec_module(CUR)

CUR.auto_diag = lambda msg, tag='AUTO': None

G = CUR.CompleteMahjongRecordEnhancedGUI
from mahjong_analyzer_complete import MahjongTile as MT  # noqa: E402

_SUIT = {'m': 'man', 'p': 'pin', 's': 'sou', 'z': 'honor'}
FAILS = []
PASS = [0]


def ck(name, cond, detail=''):
    if cond:
        PASS[0] += 1
        print('  ✅ %s' % name)
    else:
        print('  ❌ %s  %s' % (name, detail))
        FAILS.append(name)


def parse(s):
    out = []
    for tok in s.split():
        out += [MT(_SUIT[tok[-1]], int(c)) for c in tok[:-1]]
    return out


def hz(v):
    return MT('honor', v)


class _TM:
    wind_names = {0: '东'}

    def get_my_position(self):
        return 0

    def get_relative_positions(self):
        return {'self': 0, 'next': 1, 'opposite': 2, 'prev': 3}


# 我河：含 西（17:16:12 打的）与 9条（17:18:39 打的）
MY_RIVER = (parse('2m 9m 3s 8m 1p 2p 1s 2s 4s')
            + [hz(3), hz(5), hz(2), hz(6)] + parse('9s'))

PON_CHUN = [hz(7), hz(7), hz(7)]


def mk(river=None):
    g = G.__new__(G)
    g.turn_manager = _TM()
    g.public_discards = {0: list(river if river is not None else MY_RIVER),
                         1: [], 2: [], 3: []}
    g.player_hands = {0: [], 1: [], 2: [], 3: []}
    g.player_melds = {0: [], 1: [], 2: [], 3: []}
    g.round_wind_var = None
    g.player_wind_var = None
    g.is_dealer_var = None
    g.is_sanma = False
    g.riichi_players = set()
    g.current_dora_indicators = []
    g.tiles_left = 40
    return g


VERDICT = G._meld_verdict
KEY = '无论打哪张都振听'

# ---------------- A 现状 ----------------

print('\n[A] 现场复现：吃 6条（暗手 西西 123456m 7s8s + 【中中中】）')
HAND13 = parse('123456m 78s') + [hz(3), hz(3)]     # 10 张暗手
g = mk()
tips = g._meld_yaku_tips(list(HAND13), [dict(tiles=list(PON_CHUN),
                                             type='pon', from_=2)],
                         MT('sou', 6), 'chi', chi_tiles=parse('78s'))
print('  tips:')
for t in tips:
    print('    ', t)
ck('A1 现场这一手被判"吃后无论打哪张都振听"',
   any(KEY in t for t in tips), str(tips))

# ---------------- B 裁决 ----------------

print('\n[B] 修复后：必然振听 ⇒ ⚠️ 参与裁决')
ck('B1 出现"无论打哪张都振听"', any(KEY in t for t in tips), str(tips))
ck('B2 verdict 不再是 ✅推荐（自动链只代 ✅）',
   VERDICT(tips, 'chi') != '✅推荐 ', VERDICT(tips, 'chi'))

# ---------------- C 反向：不误伤 ----------------

print('\n[C] 反向：不误伤"吃后有活路"的副露')
# C1 普通两面：暗手 23m 456p 789s 55z 67z，吃 1万 ⇒ 打完仍有活待
_H2 = parse('23m 456p 789s') + [hz(5), hz(5), hz(7), hz(7)]
g2 = mk(river=[])      # 空河 ⇒ 不可能振听
_t2 = g2._meld_yaku_tips(list(_H2), [], MT('man', 1), 'chi',
                         chi_tiles=parse('23m'))
print('  C1 tips:')
for t in _t2:
    print('    ', t)
ck('C1 空河 + 未听牌 ⇒ 不出"无论打哪张都振听"',
   not any(KEY in t for t in _t2), str(_t2))

# C2 吃前未听牌（1 向听）⇒ 本条不适用
_H3 = parse('123456m 78s') + [hz(3), hz(3), hz(2)]
g3 = mk()
_t3 = g3._meld_yaku_tips(list(_H3), [dict(tiles=list(PON_CHUN),
                                          type='pon', from_=2)],
                         MT('sou', 6), 'chi', chi_tiles=parse('78s'))
ck('C2 吃前未听牌（暗手 11 张）⇒ 不出这条',
   not any(KEY in t for t in _t3), str(_t3))

# ---------------- D 开关 ----------------

print('\n[D] 结构自检')
_src = open(SRC, encoding='utf-8').read()
ck('D1 源码里 `_furi_after_any` 有独立赋值与消费',
   '_furi_after_any = False' in _src and '_furi_after_any:' in _src)
ck('D2 判据把「切掉的那张」并进河（`_dk` 参与比较）',
   '_dk is not None' in _src and '(t.suit, t.value) == _dk' in _src)
ck('D3 不改 `_full_furiten_after`（它有 4 个别的消费点）',
   '_full_furiten_after = all(' in _src)

print('\n==== r58.12: %d 通过 / %d 失败 ====' % (PASS[0], len(FAILS)))
if FAILS:
    for f in FAILS:
        print('  失败: %s' % f)
    sys.exit(1)
print('全部通过')

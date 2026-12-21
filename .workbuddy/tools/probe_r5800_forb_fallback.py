# -*- coding: utf-8 -*-
"""r58.0 探针：禁打牌不许让整巡报废（挑次优合法牌）

用户原话（2026-11-01 23:33）：
    "我发现刚刚他吃了四条，然后要打出7条，但是七条因为吃了不能打出的，
     然后就卡住了"

实盘时间线（工作日志_20261101_233316.txt）：
    23:30:15  手牌 7张 `6m 66p 0567s`（6万 6筒6筒 赤5条 5条 6条 7条）
    23:30:15  服务器允许: 吃    玩家3出牌: 4条
    23:30:16  自动吃已注入（seq=65447）
    23:30:17  玩家0副露: 046s   ← 吃 4条 用的就是手里那两张 5条+6条
    23:30:17  手牌 5张 `6m 66p 57s`（6万 6筒6筒 5条 7条）
    23:30:17  智能分析完成 - 推荐: 7条
    23:30:18  🤖 自动出牌跳过：7条 是振听禁打牌      ← 整巡报废
    23:30:24  玩家0出牌: 6万                          ← 5 秒后服务器替我打的

★纠正上一轮的误判★：当时判"7条 是误报、本该能打"，**判错了**。副露 4-5-6
里的 5条6条 本来也能吃 7条 ⇒ 打 7条 就是「食い替え」，雀魂禁止，服务器判得
对。真正的 bug 是**处置方式**：撞到禁打牌直接 return，整巡没人动手。手牌里
6万/6筒/5条 三张都合法，本来完全有牌可打。

断言：
  A `_pick_legal_discard` 的纯逻辑（8 条，含真实那一手）
  B 开关默认必须是开的（否则整组假绿灯）
  C 开关关闭 ⇒ 回到旧行为（源码文本断言 + 分支可达）
  D 不改排序：排行榜对象是同一批（不做深拷贝/重排）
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

spec = importlib.util.spec_from_file_location('zsmj_r5800', GUI_FILE)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

FAILS = []


def ck(name, cond, detail=''):
    if cond:
        print(f'  [OK] {name}')
    else:
        print(f'  [FAIL] {name}  {detail}')
        FAILS.append(name)


class _TM:
    def __init__(self, pos=0):
        self._p = pos

    def get_my_position(self):
        return self._p


class _Tile:
    def __init__(self, suit, value):
        self.suit = suit
        self.value = value

    def __str__(self):
        return f'{self.value}{ {"man": "万", "pin": "筒", "sou": "条"}.get(self.suit, "") }'


def mk(hand, forb, ranked):
    """构造一个只够 `_pick_legal_discard` 用的壳"""
    o = type('Shell', (), {})()
    o._zhenting_forbidden = list(forb)
    o._last_ranked_discards = list(ranked)
    o.turn_manager = _TM(0)
    o.player_hands = {0: list(hand)}
    o._cn_to_code = mod.CompleteMahjongRecordEnhancedGUI._cn_to_code
    return o


PICK = mod.CompleteMahjongRecordEnhancedGUI._pick_legal_discard

print('=== A 纯逻辑 ===')

# ---- A0 开关默认开 ----
ck('A0 AUTO_PLAY_FORB_FALLBACK 默认 True',
   mod.AUTO_PLAY_FORB_FALLBACK is True,
   f'实际={mod.AUTO_PLAY_FORB_FALLBACK!r}')

# ---- A1 真实那一手：7条 禁打 ⇒ 改打排行榜下一张合法的 6万 ----
hand = [_Tile('man', 6), _Tile('pin', 6), _Tile('pin', 6),
        _Tile('sou', 5), _Tile('sou', 7)]
ranked = [{'tile': '7条', 'total_score': 10},
          {'tile': '6万', 'total_score': 12},
          {'tile': '6筒', 'total_score': 15},
          {'tile': '5条', 'total_score': 20}]
o = mk(hand, ['7s'], ranked)
r = PICK(o, '7s')
ck('A1 实盘那一手：7条(禁) ⇒ 6万', r == ('6万', '6m'), f'实际={r!r}')

# ---- A2 排行榜里夹着"不在手里"的牌 ⇒ 必须跳过 ----
ranked2 = [{'tile': '7条'}, {'tile': '8条'}, {'tile': '6万'}, {'tile': '6筒'}]
o = mk(hand, ['7s'], ranked2)
r = PICK(o, '7s')
ck('A2 不在手里的 8条 被跳过 ⇒ 6万', r == ('6万', '6m'), f'实际={r!r}')

# ---- A3 禁打表里有两张 ⇒ 两张都跳 ----
o = mk(hand, ['7s', '6m'], ranked)
r = PICK(o, '7s')
ck('A3 禁打表 7条+6万 ⇒ 落到 6筒', r == ('6筒', '6p'), f'实际={r!r}')

# ---- A4 全禁 ⇒ None（绝不瞎猜） ----
o = mk(hand, ['7s', '6m', '6p', '5s'], ranked)
r = PICK(o, '7s')
ck('A4 四张全禁 ⇒ None（不瞎猜）', r is None, f'实际={r!r}')

# ---- A5 排行榜为空 ⇒ None ----
o = mk(hand, ['7s'], [])
ck('A5 空排行榜 ⇒ None', PICK(o, '7s') is None)

# ---- A6 手牌为空 ⇒ None ----
o = mk([], ['7s'], ranked)
ck('A6 空手牌 ⇒ None', PICK(o, '7s') is None)

# ---- A7 红5：解析时已归一成 value=5 ⇒ 排行榜的 '5条' 要能匹配 ----
hand_r = [_Tile('sou', 5), _Tile('man', 3)]      # 赤5条 已归一
o = mk(hand_r, ['7s'], [{'tile': '5条'}, {'tile': '3万'}])
r = PICK(o, '7s')
ck('A7 赤5条(value=5) 能被 5条 命中', r == ('5条', '5s'), f'实际={r!r}')

# ---- A8 字牌映射 ----
hand_z = [_Tile('honor', 3), _Tile('honor', 5)]   # 西 / 白
o = mk(hand_z, ['7s'], [{'tile': '西'}, {'tile': '白'}])
ck('A8 字牌 西 ⇒ 3z', PICK(o, '7s') == ('西', '3z'),
   f'实际={PICK(o, "7s")!r}')

print('=== B 开关默认开（源码层） ===')
src = open(GUI_FILE, encoding='utf-8').read()
ck('B1 常量定义在源码里',
   "AUTO_PLAY_FORB_FALLBACK = os.environ.get('ZSMJ_FORB_FALLBACK', '1') != '0'"
   in src)
ck('B2 撞到禁打牌时有开关分支',
   'if not AUTO_PLAY_FORB_FALLBACK:' in src)
ck('B3 有改选分支',
   '_alt = self._pick_legal_discard(code)' in src)
ck('B4 改选失败仍保留"整巡不代打"',
   '且无其它合法替代 ⇒ 本巡不代打' in src
   or '手牌里没有其它合法替代' in src)

print('=== C 开关关闭 ⇒ 旧行为 ===')
os.environ['ZSMJ_FORB_FALLBACK'] = '0'
spec2 = importlib.util.spec_from_file_location('zsmj_r5800_off', GUI_FILE)
mod2 = importlib.util.module_from_spec(spec2)
spec2.loader.exec_module(mod2)
ck('C1 开关=0 ⇒ 常量 False', mod2.AUTO_PLAY_FORB_FALLBACK is False,
   f'实际={mod2.AUTO_PLAY_FORB_FALLBACK!r}')
ck('C2 旧日志文案仍在（回退可用）',
   '是振听禁打牌' in src)
del os.environ['ZSMJ_FORB_FALLBACK']

print('=== D 不改排序 ===')
o = mk(hand, ['7s'], ranked)
PICK(o, '7s')
ck('D1 排行榜对象未被改写（同一批 dict）',
   o._last_ranked_discards[0] is ranked[0]
   and [x['tile'] for x in o._last_ranked_discards]
   == ['7条', '6万', '6筒', '5条'],
   f'实际={[x["tile"] for x in o._last_ranked_discards]}')
ck('D2 禁打表未被污染', o._zhenting_forbidden == ['7s'],
   f'实际={o._zhenting_forbidden!r}')

print()
if FAILS:
    print(f'❌ {len(FAILS)} 项失败：' + ', '.join(FAILS))
    sys.exit(1)
print('✅ 全部通过')

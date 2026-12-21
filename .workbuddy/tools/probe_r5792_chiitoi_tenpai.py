# -*- coding: utf-8 -*-
"""r57.92 探针：副露幻觉把七对子听牌打成拆对

用户 2026-11-01 12:50:18 实盘（logs/replay_20261101_131554_game_end.json
idx 12755，局起点 12095 = 12:47:37）：

    手牌 14 张：11m 0114466p 22399s
      = 1万1万 | 赤5筒 1筒1筒 4筒4筒 6筒6筒 | 2条2条 3条 9条9条
    6 对 + 2 孤张 ⇒ 七对子**听牌**（打 5筒听 3条 / 打 3条听 5筒）

引擎推荐打 1筒（拆对），同一时刻刷出
`⚠️ 手牌张数异常：共 20 张（暗手14+副露2组）`——可我这一局一次都没副露。

断言：
  A1 独立向听器：七对向听 = 0（听牌）
  A2 独立向听器：标准形向听 >= 1（min 一定是 0）
  B1 引擎门清向听 = 0；B2 引擎七对向听 = 0
  C1 拆对后（13 张）七对向听 = 1
  D1 幻觉副露下 `_open_hand_shanten` 把整张表翻面（打 5筒 反被判退向听）
  D2 `_sanitize_my_melds`：20 张 ⇒ 丢副露；14 张（8 暗手+2 组）⇒ 保留
  D3 清洗后 is_open_hand = False（七对路线重新可用）

用法: python .workbuddy/tools/probe_r5792_chiitoi_tenpai.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
os.chdir(PROJ)
sys.stdout.reconfigure(encoding='utf-8')

os.environ['ZSMJ_NO_LOCK'] = '1'

import _shanten_ref as REF  # noqa: E402
import bb_sim2  # noqa: E402

mod = bb_sim2.load_mod(None)
CLS = mod.CompleteMahjongRecordEnhancedGUI
T = mod.MahjongTile

FAILS = []


def ck(name, cond, detail=''):
    if cond:
        print('  ✅ %s %s' % (name, detail))
    else:
        print('  ❌ %s %s' % (name, detail))
        FAILS.append(name)


def cnt_of(s):
    ids = REF.parse(s)
    cnt = [0] * 34
    for i in ids:
        cnt[i] += 1
    return cnt, len(ids)


def tiles_of(s):
    out = []
    for tok in s.split():
        suit = {'m': 'man', 'p': 'pin', 's': 'sou', 'z': 'honor'}[tok[-1]]
        for ch in tok[:-1]:
            v = int(ch) or 5
            out.append(T(suit, v))
    return out


def sh_of(s):
    c, n = cnt_of(s)
    return min(REF._std(c), REF._chiitoi(c, n), REF._kokushi(c, n))


H14 = '11m 0114466p 22399s'
H13 = '11m 014466p 22399s'     # 打掉一张 1筒

# 幻觉副露：别家的 666m(碰) + 678s(吃)
FAKE = [
    {'tiles': [T('man', 6)] * 3, 'type': 'pon', 'from_pos': 'south'},
    {'tiles': [T('sou', 6), T('sou', 7), T('sou', 8)],
     'type': 'chi', 'from_pos': 'east'},
]

print('=' * 74)
print('r57.92 探针：副露幻觉把七对子听牌打成拆对')
print('=' * 74)
c14, n14 = cnt_of(H14)
print('\n手牌 14 张：%s' % H14)
print('  对子 %d 组 / 不同种类 %d 种 / 共 %d 张'
      % (sum(1 for x in c14 if x >= 2), sum(1 for x in c14 if x), n14))

print('\n--- A 独立实现（_shanten_ref，不引用引擎）---')
ck('A1 七对向听 = 0（听牌）', REF._chiitoi(c14, n14) == 0,
   'got %d' % REF._chiitoi(c14, n14))
ck('A2 标准形向听 >= 1', REF._std(c14) >= 1, 'got %d' % REF._std(c14))

print('\n--- B 引擎实现（门清 14 张）---')
obj = CLS.__new__(CLS)
HAND14 = tiles_of(H14)
b1 = obj._calculate_shanten_exact(HAND14)
ck('B1 引擎门清向听 = 0', b1 == 0, 'got %r' % (b1,))
b2 = obj._calc_chiitoi_shanten(obj._hand_to_counts(HAND14), len(HAND14))
ck('B2 引擎七对向听 = 0', b2 == 0, 'got %r' % (b2,))

print('\n--- C 打掉 1筒 之后 ---')
ck('C1 拆对后七对向听 = 1', REF._chiitoi(*cnt_of(H13)) == 1,
   'got %d' % REF._chiitoi(*cnt_of(H13)))

print('\n--- D 幻觉副露（暗手14 + 2组 = 20 张，引擎自己的告警口径）---')
rows = []
seen = set()
for t in HAND14:
    k = (t.suit, t.value)
    if k in seen:
        continue
    seen.add(k)
    h = list(HAND14)
    h.remove(t)
    s = ' '.join('%d%s' % (x.value, {'man': 'm', 'pin': 'p',
                                     'sou': 's', 'honor': 'z'}[x.suit])
                 for x in h)
    rows.append(('%d%s' % (t.value, {'man': '万', 'pin': '筒',
                                     'sou': '条', 'honor': 'z'}[t.suit]),
                 sh_of(s), obj._open_hand_shanten(h, FAKE)))
print('     打      门清口径   幻觉口径')
for nm, mz, op in rows:
    print('     %-6s %-10s %s%s' % (nm, mz, op, '   ← 被翻面' if mz != op else ''))
inverted = any(mz == 0 and op != 0 for _, mz, op in rows)
ck('D1 幻觉副露确实翻面（有"门清0/幻觉非0"的候选）', inverted)

d2 = obj._sanitize_my_melds(HAND14, FAKE)
ck('D2a 暗手14+副露2组=20 ⇒ 清洗后为空', d2 == [], 'got %r' % (len(d2),))
LEGIT_HAND = tiles_of('11m 01p 22s 99s')   # 8 张暗手 + 2 组副露 = 14
d3 = obj._sanitize_my_melds(LEGIT_HAND, FAKE)
ck('D2b 暗手8+副露2组=14 ⇒ 副露保留', len(d3) == 2, 'got %r' % (len(d3),))
ck('D2c 无副露 ⇒ 原样返回空', obj._sanitize_my_melds(HAND14, []) == [])
# 吃牌模拟态（12 张暗手 + 1 组 = 15）是合法中间态，**不许**误伤
SIM_HAND = tiles_of('11m 0114p 223s 99s')          # 12 张
d4 = obj._sanitize_my_melds(SIM_HAND, FAKE[:1])
ck('D2d 吃模拟态 12张+1组 ⇒ 副露保留（不误伤）', len(d4) == 1,
   'got %r' % (len(d4),))

print('\n--- E 清洗后门清路线恢复 ---')
d4 = obj._sanitize_my_melds(HAND14, FAKE)
is_open = any(not m.get('is_ankan', False) for m in d4)
ck('D3 is_open_hand = False（七对路线重新可用）', not is_open)

print('\n' + '=' * 74)
if FAILS:
    print('FAILED %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
else:
    print('ALL PASS')

# -*- coding: utf-8 -*-
"""r57.87 冲突探针：Top1 退向听闸门 vs 危险守门，谁说了算？

## 为什么必须测这个

MEMORY 的重复性 bug 模式：「后面环节推翻前面守门」
（r56.94 / r57.47 / r57.57 / r57.59 都是）。

r57.87 的插入位置（L11294）在 `_trace_mark('危险守门')`（L10473）**之后**，
而它的 `_better` 筛选只排除 fold_mode / dead_swap / craft_promote /
kok_delta / chiitoi_delta —— **完全不看危险度**。

⇒ 如果「保向听的牌很危险、退向听的牌很安全」，危险守门刚把安全牌顶上
   Top1，r57.87 就会因为"安全牌向听更差"把它换回危险牌。

11:42:34 实盘正是这个局面（从 MEMORY + 日志还原）：
  [TRACE]   排序 6条 → 危险守门 1条
  [DEFENSE] 保向听组全是危险牌(6条)且明显超线(危险10 >= 门槛10)，
            退向听里有安全牌(危险0) ⇒ 否决向听优先，保持安全牌打头
  ⇒ 守门把 Top1 从 6条(危险10/听牌) 换成 1条(危险0/退向听)
  ⇒ r57.87 看到 1条 向听更差、6条 向听更好 ⇒ **可能换回 6条**

## 用例

[C1] 11:42:34 那手：45m 234p 123s 6s 白白白 发发（14 张）
     打 6s ⇒ 听牌（3m/6m）；打 1s ⇒ 1 向听。
     三家立直、6s 是危险牌、1s 是安全牌。
     断言：Top1 必须是 1s（守门说了算），不能被 r57.87 换回 6s。
[C2] 对照：关掉 TOP1_SHANTEN_GUARD 时的行为（应保持一致或更安全）。

用法: python probe_r5787_conflict.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
os.chdir(PROJ)
sys.stdout.reconfigure(encoding='utf-8')
os.environ['ZSMJ_NO_LOCK'] = '1'

import bb_sim2  # noqa: E402

mod = bb_sim2.load_mod(None)
MT = mod.MahjongTile
FAILS = []


def T(s, v):
    return MT(s, v)


def ck(name, cond, detail=''):
    if cond:
        print('  PASS %s' % name)
    else:
        print('  FAIL %s  %s' % (name, detail))
        FAILS.append(name)


app = bb_sim2.BlackBox(mod, mod.CompleteMahjongRecordEnhancedGUI)
GUI = app.app
POS = ('east', 'south', 'west', 'north')
_SEAT_IDX = {p: i for i, p in enumerate(POS)}


def fresh():
    my = GUI.turn_manager.get_my_position()
    GUI.public_discards = {p: [] for p in POS}
    GUI.player_melds = {p: [] for p in POS}
    try:
        GUI.riichi_players = set()
    except Exception:
        pass
    GUI.current_dora_indicators = []
    GUI._last_candidates = []
    return my


def run_core(hand, discards=None, riichi=None, tiles_left=40):
    my = fresh()
    if discards:
        for p, ts in discards.items():
            GUI.public_discards[p] = list(ts)
    if riichi:
        GUI.riichi_players = set(_SEAT_IDX[p] for p in riichi if p in _SEAT_IDX)
    try:
        GUI.tiles_left = tiles_left
    except Exception:
        pass
    GUI.player_hands[my] = list(hand)
    GUI._analysis_hand_snapshot = tuple(
        sorted((t.suit, t.value) for t in hand))
    GUI._last_candidates = []
    GUI._smart_discard_analysis_core()
    return list(getattr(GUI, '_last_candidates', None) or [])


def sh_of(c):
    v = c.get('exact_shanten_after')
    if v is None:
        v = c.get('shanten_after')
    return v


def find(cands, suit, val):
    for c in cands:
        t = c.get('tile')
        if t is not None and t.suit == suit and t.value == val:
            return c
    return None


print('=' * 74)
print('r57.87 冲突探针：闸门 vs 危险守门')
print('=' * 74)
print('TOP1_SHANTEN_GUARD =', mod.TOP1_SHANTEN_GUARD)

# ── 11:42:34 那手（从 MEMORY 还原）──
# 45m 234p 123s 6s 白白白 发发 = 14 张
#   打 6s ⇒ 45m 234p 123s 白白白 发发 = 3 面子 + 发发对子 + 45m 两面 ⇒ 听 3m/6m
#   打 1s ⇒ 45m 234p 23s 6s 白白白 发发 ⇒ 1 向听
hand = [T('man', 4), T('man', 5),
        T('pin', 2), T('pin', 3), T('pin', 4),
        T('sou', 1), T('sou', 2), T('sou', 3), T('sou', 6),
        T('honor', 5), T('honor', 5), T('honor', 5),
        T('honor', 6), T('honor', 6)]

# 三家立直；弃牌河里打满安全牌（1s / 9s / 字牌），**刻意不打 6s** ⇒ 6s 危险
my = fresh()
discards = {}
riichi = []
for p in POS:
    if p == my:
        continue
    discards[p] = [T('sou', 1), T('sou', 9), T('pin', 1),
                   T('pin', 9), T('man', 1), T('man', 9)]
    riichi.append(p)

cands = run_core(hand, discards=discards, riichi=riichi, tiles_left=45)

print('\n候选（按 _last_candidates 顺序）：')
for i, c in enumerate(cands[:8]):
    t = c.get('tile')
    d = c.get('danger_score')
    sh = sh_of(c)
    rs = [str(x) for x in (c.get('reasons') or [])]
    guard_hit = any('不打退向听的' in x for x in rs)
    print('  #%d %-4s danger=%-3s shanten=%-3s total=%-10.2f %s'
          % (i, str(t), d, sh, float(c.get('total_score') or 0),
             '<== Top1' if i == 0 else ('[r57.87 触发]' if guard_hit else '')))

top1 = cands[0] if cands else None
c6s = find(cands, 'sou', 6)
c1s = find(cands, 'sou', 1)

print('\n--- 引擎诊断（DEFENSE / GUARD / TRACE）---')
for _d in (getattr(app, 'diag', None) or []):
    if any(k in _d for k in ('DEFENSE', '守门', '否决', '保向听', 'TOPTRACE', '闸门')):
        print('   ', _d[:150])
print()

print('\n[C1] 守门把危险牌 6s 换成安全牌 1s 后，r57.87 会不会换回去？')
if top1 is None or c6s is None or c1s is None:
    ck('C1.0 候选齐全', False,
       'top1=%s 6s=%s 1s=%s' % (bool(top1), bool(c6s), bool(c1s)))
else:
    d6 = int(c6s.get('danger_score') or 0)
    d1 = int(c1s.get('danger_score') or 0)
    sh6 = sh_of(c6s)
    sh1 = sh_of(c1s)
    print('  打6s: danger=%s shanten=%s  (保向听) ' % (d6, sh6))
    print('  打1s: danger=%s shanten=%s  (退向听) ' % (d1, sh1))
    print('  Top1 = %s' % (str(top1.get('tile')),))

    ck('C1.1 前提：6s 危险度 > 1s',
       d6 > d1, '6s=%s 1s=%s' % (d6, d1))
    ck('C1.2 前提：打6s 向听 < 打1s 向听',
       sh6 is not None and sh1 is not None and int(sh6) < int(sh1),
       '6s=%s 1s=%s' % (sh6, sh1))

    t1 = top1.get('tile')
    is_1s = (t1.suit == 'sou' and t1.value == 1)
    rs = [str(x) for x in (top1.get('reasons') or [])]
    guard = [x for x in rs if '不打退向听的' in x]
    if guard:
        print('  ★r57.87 触发了：%s' % guard[0][:110])
    else:
        print('  r57.87 未触发')
    ck('C1.3 ★Top1 必须是安全牌 1s（守门说了算，闸门不许顶回 6s）★',
       is_1s, 'Top1=%s' % (str(t1),))

print()
print('=' * 74)
if FAILS:
    print('结果: %d 项 FAIL —— %s' % (len(FAILS), ', '.join(FAILS)))
else:
    print('结果: 全部 PASS')
print('=' * 74)
app.close()
sys.exit(1 if FAILS else 0)

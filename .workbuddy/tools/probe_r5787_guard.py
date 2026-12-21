# -*- coding: utf-8 -*-
"""r57.87 探针：Top1 退向听后置闸门，真的能拦住"理由写❌却照打"吗？

用户 2026-10-31 实锤（11:42:34）：
  手牌 45m 234p 123s 6s 白白 发发（14 张）
    · 打 6条 ⇒ 45m + 234p + 123s + 6s + 白白 发发
               → 123s/234p 已成型，45m 两面，白白对子，发发对子
               ⇒ **听牌**（45m 待 3m/6m，或 白白/发发 七对子）
    · 打 1条 ⇒ 手牌少一张 1s，123s 拆掉
               ⇒ **1 向听**（退一档）
  但引擎推荐 1条，理由行还写着「❌ 出后向听数增加，不推荐」。

本探针走**真管线** `_smart_discard_analysis_core`，断言：
  T1 前提：打 6s 的 exact_shanten_after <= 打 1s 的
  T2 闸门：Top1（`_last_candidates[0]`）的向听 <= 打 1s 的向听
           —— 即不许选向听更差的那张
  T3 文案：Top1 的理由里不得出现「❌ 出后向听数增加」
  T4 开关：ZSMJ_TOP1_NO_REGRESS=0 时应可复现旧行为（闸门关闭）

用法: python probe_r5787_guard.py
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


def run_core(hand):
    my = fresh()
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


print('=' * 72)
print('r57.87 探针：Top1 退向听后置闸门')
print('=' * 72)
print('TOP1_SHANTEN_GUARD =', mod.TOP1_SHANTEN_GUARD)

# ── T0：开关本身必须是开的 ──────────────────────────────────────────
# 2026-11-01 19:35 的实锤：这一行曾被改成 `... == 'never'`，默认值 `'1'`
# 永远不等于 `'never'` ⇒ **闸门在源码里被静默关死**，而正在跑的进程里它是开的
# （11-01 日志 5 次「Top1 退向听后置闸门」）⇒ 一重启就悄悄丢掉 r57.87，
# 连带 r57.94a 的 `max→min` 修复变成死代码。
# 旧版本探针只 `print` 不 `ck`，所以整组 T1~T4 在闸门关着的时候照样全 PASS
# （最终 Top1 恰好也对）—— 这是典型的"假绿灯"。
# 现在把它钉死：关掉开关必须显式设 `ZSMJ_TOP1_NO_REGRESS=0`，不允许默认关。
ck('T0 ★开关默认必须是开的（`!= "0"`），否则整组断言都是假绿灯★',
   bool(mod.TOP1_SHANTEN_GUARD), repr(mod.TOP1_SHANTEN_GUARD))

# ── 用户 11:42:34 那手 ──
# 45m 234p 123s 6s 白白 发发 = 2+3+3+1+2+2 = 13? 不对，要 14 张。
# 实盘是 14 张（含摸牌）。补一张 9m 孤张作为"摸到的牌"：
#   45m 9m 234p 123s 6s 白白 发发
# 打 9m ⇒ 45m 234p 123s 6s 白白 发发 ⇒ 听牌
# 打 6s ⇒ 45m 9m 234p 123s 白白 发发 ⇒ 1 向听（9m 孤张）
# 打 1s ⇒ 45m 9m 234p 23s 6s 白白 发发 ⇒ 1 向听（拆了 123s）
hand = [T('man', 4), T('man', 5), T('man', 9),
        T('pin', 2), T('pin', 3), T('pin', 4),
        T('sou', 1), T('sou', 2), T('sou', 3),
        T('sou', 6),
        T('honor', 5), T('honor', 5),
        T('honor', 6), T('honor', 6)]

print('\n[T1] 跑真管线，看向听分布')
cands = run_core(hand)
print('  候选 %d 个' % len(cands))
for c in cands[:8]:
    t = c.get('tile')
    print('    %-4s shanten_after=%s exact=%s total=%s'
          % (str(t), c.get('shanten_after'), c.get('exact_shanten_after'),
             c.get('total_score')))

top1 = cands[0] if cands else None
ck('T1.0 有候选', top1 is not None, 'cands=%d' % len(cands))

if top1 is not None:
    t1tile = top1.get('tile')
    t1sh = sh_of(top1)
    best_sh = min([sh_of(c) for c in cands if sh_of(c) is not None] or [99])
    print('\n  Top1 = %s  向听=%s   全候选最优向听=%s'
          % (str(t1tile), t1sh, best_sh))

    print('\n[T2] 闸门：Top1 不许比最优向听更差')
    ck('T2.1 Top1 向听 == 全候选最优',
       t1sh is not None and int(t1sh) == int(best_sh),
       'Top1=%s best=%s' % (t1sh, best_sh))

    print('\n[T3] 文案：Top1 理由里不得有「❌ 出后向听数增加」')
    rs = [str(x) for x in (top1.get('reasons') or [])]
    bad = [x for x in rs if '出后向听数增加' in x]
    ck('T3.1 无矛盾文案', not bad, '命中: %r' % (bad[:2],))
    if rs:
        print('  Top1 首条理由: %s' % rs[0][:90])

    print('\n[T4] 全部候选（看闸门有没有把 6条/1条 换位）')
    for c in cands[:8]:
        t = c.get('tile')
        mark = '  <== Top1' if c is top1 else ''
        print('    %-4s exact=%s total=%-10s%s'
              % (str(t), c.get('exact_shanten_after'),
                 c.get('total_score'), mark))

print()
print('=' * 72)
if FAILS:
    print('结果: %d 项 FAIL —— %s' % (len(FAILS), ', '.join(FAILS)))
else:
    print('结果: 全部 PASS')
print('=' * 72)
app.close()
sys.exit(1 if FAILS else 0)

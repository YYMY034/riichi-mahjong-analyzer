# -*- coding: utf-8 -*-
"""r57.59 探针：待牌和率重排不许推翻「打后即成役」。

用户 2026-10-29 12:20 实盘（原话："进了9万把2筒打了，直接无役了"）：

  [12:20:20.590] DEFENSE 保役豁免集=9万 ... "打后即成役"这张已被锁定不许动
  [12:20:20.592] WAIT    待牌和率重排：2筒（和率 56%）顶替 9万（54%），差值 49.3pp
  [12:20:20.592] TRACE   排序 2筒 → 役可达性 9万 → 待牌和率重排 2筒  ↩回退:待牌和率重排
  [12:20:21.623] PLAY    注入出牌 2筒
  [12:20:22.503] FURITEN 振听标注: 2筒(振听)(无役)     ← 打成死牌

  `役可达性`（L9787）已把 9万 排到 Top1，`危险守门` 也没动它（9万 危险度 0），
  是 `_apply_wait_quality_rerank` **单方面**把它换成了 2筒。

口径与 r57.49 / r57.57 一致：
  · r57.49：无役听牌是死手，任何危险度都不如 0 和牌率 ⇒ 役 > 危险
  · r57.57：不许用危险牌换安全牌          ⇒ 危险 > 和率
  · r57.59：不许用无役换有役              ⇒ 役 > 和率
  合起来：**役 > 危险 > 和率**

本探针用打桩把 `_find_winning_tiles` / `_akagi_agari_rate` 固定住，
只测**排序决策**本身（不测牌理，牌理有 r5695 等专门探针）。
"""
import importlib
import os
import sys

sys.stdout.reconfigure(encoding='utf-8')
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

M = importlib.import_module('日麻记牌器增强版')
GUI = M.CompleteMahjongRecordEnhancedGUI
T = M.MahjongTile

PASS, FAIL = [], []


def ck(name, cond, extra=''):
    (PASS if cond else FAIL).append(name)
    print(('  PASS  ' if cond else '  FAIL  ') + name + (('  ' + extra) if extra else ''))


def _key(eq):
    return tuple(sorted((t.suit, t.value) for t in eq))


class Stub:
    _apply_wait_quality_rerank = GUI._apply_wait_quality_rerank
    WAIT_RERANK_ON = True
    WAIT_RERANK_MIN_GAP = 3.0
    # 【r58.1】必须跟着真类走 —— 手抄一份常量会在新增开关时**静默失效**：
    # 取不到属性 ⇒ 函数整体 except 吞掉 ⇒ 直接 return 0（本次实测 6 项假红）。
    WAIT_RERANK_FURITEN = GUI.WAIT_RERANK_FURITEN
    # 【r58.8】同型第二次：加了 `WAIT_RERANK_BIG` 后本夹具又报 6 红。
    # 这次不再逐条手抄，直接给 `__getattr__` 兜底（见下）—— 手抄清单永远会漏。
    WAIT_SUIT_COLD_ALPHA = 0.5
    WAIT_SUIT_COLD_CLAMP = (0.78, 1.28)

    def __getattr__(self, name):
        """【r58.8】类属性缺失时一律转发到真类 GUI。

        只在**正常查找失败**时触发（实例 dict → 类 dict 都没有），
        所以不会覆盖上面显式声明的值。
        ★这就是纪律 #22 的正解★：给 `_apply_wait_quality_rerank` 每加一个
        开关，手抄型 Stub 就要改一次，漏一次就是「功能整体没生效 + 6 项假红」。
        转发之后，以后加开关**不需要再动这个探针**。
        真类也没有该属性时仍抛 AttributeError，不掩盖拼写错误。
        """
        try:
            return getattr(GUI, name)
        except AttributeError:
            raise AttributeError(name)

    def __init__(self, plan, danger=None):
        """plan: {打出的牌名: (待牌list, 和率)}；danger: {牌名: 危险度}"""
        self.plan = dict(plan)
        self.danger = dict(danger or {})
        self.public_discards = {}
        self.calls = []

    # ---- 打桩：不碰真牌理 ----
    def _wait_suit_cold(self, pos):
        return {}

    def _find_winning_tiles(self, eq, locked_groups=None):
        k = _key(eq)
        for name, v in self.plan.items():
            if self._eq_of(name) == k:
                return list(v[0])
        return []

    def _akagi_agari_rate(self, wts, known_ct=None, my_river=None,
                          is_furiten=False, dora_tiles=None):
        for name, v in self.plan.items():
            if [(t.suit, t.value) for t in v[0]] == \
                    [(t.suit, t.value) for t in wts]:
                return v[1]
        return 0.0

    def _danger_of_result(self, r, riichi_now=False):
        return int(self.danger.get(str(r.get('tile')), 0))

    # ---- 预先把"打出某张牌后的 13 张"算出来 ----
    def _eq_of(self, name):
        hand = list(self.hand)
        for i, h in enumerate(hand):
            if str(h) == name:
                hand.pop(i)
                break
        return _key(hand + list(self.add))


def build(plan, danger=None, hand=None, melds=None, order=None):
    s = Stub(plan, danger)
    s.hand = list(hand or HAND)
    s.add = []
    for m in (melds or MELDS):
        mt = list(m['tiles'])
        s.add.extend(mt[:3] if len(mt) >= 4 else mt)
    res = []
    for nm in (order or list(plan.keys())):
        res.append({'tile': next(t for t in s.hand if str(t) == nm),
                    'total_score': 0.0,
                    'yaku_reach_after': plan[nm][2],
                    'shanten_change': 0})
    s.results = res
    return s


# 实盘 12:20:20 的手牌：6m7m8m 9m 2p + 567s，副露 = 8s 暗杠 + 东刻子
HAND = [T('man', 6), T('man', 7), T('man', 8), T('man', 9),
        T('pin', 2),
        T('sou', 5), T('sou', 6), T('sou', 7)]
MELDS = [{'tiles': [T('sou', 8)] * 4},
         {'tiles': [T('honor', 1)] * 3}]

# plan[name] = (待牌, 和率, yaku_reach_after)
PLAN_REAL = {
    '9万': ([T('pin', 2)], 54.0, 0),    # 打9万 ⇒ 听2筒单骑，断幺九成立（有役）
    '2筒': ([T('man', 9)], 56.0, 1),    # 打2筒 ⇒ 听9万单骑，无役
    '5条': ([T('sou', 5)], 7.0, 1),    # 陪跑，制造 49pp 极差（复现实盘）
}

print('=' * 72)
print('T1 复现 12:20:20：役可达性给的有役牌被和率重排推翻（修复前行为）')
print('=' * 72)
s = build(PLAN_REAL)
# 修复前的排序 key = (-和率, 原序) —— 这里直接验证"如果没有役维度会怎样"
_rows = [(i, r, PLAN_REAL[str(r['tile'])][1], 1, PLAN_REAL[str(r['tile'])][1])
         for i, r in enumerate(s.results)]
_old_order = sorted(_rows, key=lambda x: (-x[4], x[0]))
ck('T1.1 修复前 key=(-和率) 会把 2筒 顶到 Top1（复现 bug）',
   str(_old_order[0][1]['tile']) == '2筒', f'实际={_old_order[0][1]["tile"]}')
ck('T1.2 被顶掉的正是「打后即成役」的 9万',
   s.results[0].get('yaku_reach_after') == 0
   and str(s.results[0]['tile']) == '9万')

print()
print('=' * 72)
print('T2 修复后：有役优先，和率再高也换不掉')
print('=' * 72)
s = build(PLAN_REAL)
ret = s._apply_wait_quality_rerank(s.results, s.hand, 'east', MELDS,
                                   known_ct=None, danger_thr=0)
ck('T2.1 Top1 仍是 9万（打后即成役）',
   str(s.results[0]['tile']) == '9万', f'实际={s.results[0]["tile"]}')
ck('T2.2 和率更高的 2筒 被压到 9万 之后',
   [str(r['tile']) for r in s.results].index('2筒')
   > [str(r['tile']) for r in s.results].index('9万'),
   f'顺序={[str(r["tile"]) for r in s.results]}')
ck('T2.3 陪跑的低和率候选仍在最后',
   str(s.results[-1]['tile']) == '5条',
   f'顺序={[str(r["tile"]) for r in s.results]}')
ck('T2.4 原序已正确 ⇒ 函数如实返回 0（没改就不报改）', ret == 0, f'ret={ret}')

# T2.5 关键对照：把有役的 9万 人为挪到第 2 位（模拟"上游已经排错"），
# 验证本函数会把它**顶回** Top1 —— 证明役分档真的在起作用，
# 而不是"碰巧原序就是对的"。
s = build(PLAN_REAL, order=['2筒', '9万', '5条'])
s._apply_wait_quality_rerank(s.results, s.hand, 'east', MELDS,
                             known_ct=None, danger_thr=0)
ck('T2.5 9万 被上游排到第2 ⇒ 本函数顶回 Top1',
   str(s.results[0]['tile']) == '9万',
   f'顺序={[str(r["tile"]) for r in s.results]}')

print()
print('=' * 72)
print('T3 零回归：两张都有役 ⇒ 仍按和率优化（r57.54 收益不丢）')
print('=' * 72)
plan = {
    '9万': ([T('pin', 2)], 54.0, 0),
    '2筒': ([T('man', 9)], 56.0, 0),
    '5条': ([T('sou', 5)], 7.0, 0),
}
s = build(plan)
s._apply_wait_quality_rerank(s.results, s.hand, 'east', MELDS,
                             known_ct=None, danger_thr=0)
ck('T3.1 都有役 ⇒ 和率高的 2筒 顶到 Top1',
   str(s.results[0]['tile']) == '2筒', f'实际={s.results[0]["tile"]}')

print()
print('=' * 72)
print('T4 零回归：两张都无役 ⇒ 仍按和率（没得选，不该乱动）')
print('=' * 72)
plan = {
    '9万': ([T('pin', 2)], 54.0, 1),
    '2筒': ([T('man', 9)], 56.0, 1),
    '5条': ([T('sou', 5)], 7.0, 1),
}
s = build(plan)
s._apply_wait_quality_rerank(s.results, s.hand, 'east', MELDS,
                             known_ct=None, danger_thr=0)
ck('T4.1 都无役 ⇒ 和率高的 2筒 顶到 Top1',
   str(s.results[0]['tile']) == '2筒', f'实际={s.results[0]["tile"]}')

print()
print('=' * 72)
print('T5 役 > 危险（与 r57.49 保役豁免同口径）')
print('=' * 72)
# 9万 有役但危险度 9；2筒 无役但危险度 0
plan = {
    '9万': ([T('pin', 2)], 54.0, 0),
    '2筒': ([T('man', 9)], 56.0, 1),
    '5条': ([T('sou', 5)], 7.0, 1),
}
s = build(plan, danger={'9万': 9, '2筒': 0, '5条': 0})
s._apply_wait_quality_rerank(s.results, s.hand, 'east', MELDS,
                             known_ct=None, danger_thr=8)
ck('T5.1 有役但危险(9) 仍压过 无役但安全(0)',
   str(s.results[0]['tile']) == '9万', f'实际={s.results[0]["tile"]}')
ck('T5.2 危险度标记已写进候选',
   s.results[0].get('_wait_danger') == 9
   or any(r.get('_wait_danger') == 9 for r in s.results),
   f'危险={[r.get("_wait_danger") for r in s.results]}')

print()
print('=' * 72)
print('T6 危险分档仍生效（r57.57 不回归）')
print('=' * 72)
# 两张都无役，一张危险一张安全 ⇒ 安全优先
plan = {
    '9万': ([T('pin', 2)], 54.0, 1),
    '2筒': ([T('man', 9)], 80.0, 1),
    '5条': ([T('sou', 5)], 7.0, 1),
}
s = build(plan, danger={'9万': 0, '2筒': 9, '5条': 0})
s._apply_wait_quality_rerank(s.results, s.hand, 'east', MELDS,
                             known_ct=None, danger_thr=8)
ck('T6.1 都无役时，安全(9万) 压过 和率80%但危险(2筒)',
   str(s.results[0]['tile']) == '9万', f'实际={s.results[0]["tile"]}')

print()
print('=' * 72)
print('T7 和率极差 < 阈值 ⇒ 整体不动（噪声保护，口径未变）')
print('=' * 72)
plan = {
    '9万': ([T('pin', 2)], 54.0, 0),
    '2筒': ([T('man', 9)], 56.0, 1),
}
s = build(plan)
ret = s._apply_wait_quality_rerank(s.results, s.hand, 'east', MELDS,
                                   known_ct=None, danger_thr=0)
ck('T7.1 极差 2pp < 3pp ⇒ 返回 0', ret == 0, f'ret={ret}')
ck('T7.2 原序保留 ⇒ Top1 仍是 9万',
   str(s.results[0]['tile']) == '9万', f'实际={s.results[0]["tile"]}')

print()
print('=' * 72)
print('T8 yaku_reach_after 缺失/脏数据 ⇒ 不抢占（保守口径）')
print('=' * 72)
s = build(PLAN_REAL)
for r in s.results:
    r['yaku_reach_after'] = None
s._apply_wait_quality_rerank(s.results, s.hand, 'east', MELDS,
                             known_ct=None, danger_thr=0)
ck('T8.1 None ⇒ 全归无役档 ⇒ 按和率，不炸',
   str(s.results[0]['tile']) == '2筒', f'实际={s.results[0]["tile"]}')

s = build(PLAN_REAL)
for r in s.results:
    r['yaku_reach_after'] = 'abc'
s._apply_wait_quality_rerank(s.results, s.hand, 'east', MELDS,
                             known_ct=None, danger_thr=0)
ck('T8.2 脏数据 ⇒ 不抛异常，按无役档处理',
   str(s.results[0]['tile']) == '2筒', f'实际={s.results[0]["tile"]}')

print()
print('=' * 72)
print('T9 源码在位')
print('=' * 72)
_src = open(os.path.join(ROOT, '日麻记牌器增强版.py'), encoding='utf-8').read()
ck('T9.1 役分档已写进 rows', "self._rows.append" not in _src
   and "_rows.append((_i, _r, _rate, len(_w), _adj, _ycls))" in _src)
ck('T9.2 排序 key 带役档（有危险阈值）',
   "key=lambda x: (x[5], x[6], -x[4], x[0])" in _src)
ck('T9.3 排序 key 带役档（无危险阈值）',
   "key=lambda x: (x[5], -x[4], x[0])" in _src)
ck('T9.4 旧的 (-和率, 原序) key 已不存在',
   "key=lambda x: (-x[4], x[0])" not in _src)
ck('T9.5 日志把役状态写进留痕', "｜打后役 %s vs %s" in _src)
ck('T9.6 日志"差值"改为"全体和率极差"（避免误读为两张之差）',
   "全体和率极差 %.1fpp" in _src)
ck('T9.7 排程检查日志标注分析过期',
   "（⚠️分析已过期，本手不会执行）" in _src)
ck('T9.8 大字位标注作废', "⚠️手牌已变·作废" in _src)
ck('T9.9 主窗口推荐行标注作废', "⚠️手牌已变·本条作废" in _src)
ck('T9.10 待牌行不再借用危险度术语「现物」',
   "_who_tag = '【现物】'" not in _src)
ck('T9.11 待牌行改用「(别家出过)」（与振听语义分开）',
   "_who_tag = '(别家出过)'" in _src)

print()
print('=' * 72)
print(f'结果：{len(PASS)} PASS / {len(FAIL)} FAIL')
if FAIL:
    for f in FAIL:
        print('  FAILED:', f)
    sys.exit(1)
print('全部通过')

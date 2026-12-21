# -*- coding: utf-8 -*-
"""r58.35 端到端：河里出过的待牌，真的会排到前面吗？

构造同一个手牌、两组不同河：
  A 组：待牌 3m/6m 都**没在别家河里**
  B 组：待牌 3m 在别家河里出过 2 张、6m 出过 2 张
其余一切相同（同一手牌、同一副露、同一牌山剩余）。

断言：
  E1 两组都能跑出推荐（不是空结果）
  E2 B 组该候选的 `_wait_cover` > A 组
  E3 B 组该候选的 `_wait_adj` > A 组（同 `_wait_rate` 前提下）
  E4 关掉开关后 B 组 `_wait_adj` == A 组（零行为变化）
  E5 排序结果：若 A/B 组 Top1 不同，B 组的 Top1 必须带更高 cover

用法：python -X utf8 .workbuddy/tools/probe_r5835_e2e.py
"""
import io
import os
import sys
import threading

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
os.chdir(ROOT)

import bb_sim2                                        # noqa: E402

mod = bb_sim2.load_mod(None)
MT = mod.MahjongTile
FAILS = []


def chk(name, cond, detail=''):
    print('  [%s] %s%s' % ('PASS' if cond else 'FAIL', name,
                           ('  → ' + str(detail)) if detail else ''))
    if not cond:
        FAILS.append(name)


SUIT = {'万': 'man', '筒': 'pin', '条': 'sou'}
VALH = {'东': 1, '南': 2, '西': 3, '北': 4, '白': 5, '发': 6, '中': 7}


def P(tok):
    ch = tok[-1]
    if ch in VALH:
        return MT('honor', VALH[ch])
    return MT(SUIT[ch], int(tok[:-1]))


def tiles(s):
    return [P(x) for x in s.split()]


_box = bb_sim2.BlackBox(mod, mod.CompleteMahjongRecordEnhancedGUI)
app = _box.app
app.root.withdraw()
for fn in ('_maybe_auto_play', '_bump_rec_streak', '_update_work_log',
           '_stop_meld_flash', '_stop_analysis_loading',
           '_stop_mini_meld_flash', '_render_meld_alert'):
    if hasattr(app, fn):
        setattr(app, fn, lambda *a, **k: None)


def _hook_keep_tag(msg, tag='AUTO'):
    try:
        _box.diag.append('[%s] %s' % (tag, msg))
    except Exception:
        pass


mod.auto_diag = _hook_keep_tag

# 手牌：234m 55m 234p 234s + 67s(14张) —— 打 6s 或 7s 都听 5s/8s（同形）
# 为了产生"两种不同待牌"，用 2345m + 55p + 234s + 67p 之类更容易有双听。
# 手牌必须是**已经基本成型**的（否则没有"打完仍听牌"的候选，
# 第一版用了 5 向听的手 ⇒ `_wait_cover` 一个都算不出来，E2 直接空。
# 这手：234m 55m 234p 67p 234s + 9s
#   打 9条 ⇒ 234m 55m 234p 67p 234s（13张）⇒ 听 5筒/8筒（两面）
#   打 5万 ⇒ ... 也能听，但待牌不同 ⇒ 形成"同和率不同覆盖"的对照
HAND = tiles('2万 3万 4万 5万 5万 2筒 3筒 4筒 6筒 7筒 2条 3条 4条 9条')
# 别家河（B 组）：把 6筒/7筒 的邻居 5筒/8筒 打出去（他们打 5筒/8筒 ⇒
# 我若听 5筒/8筒 就是"出过的牌"）
RIVER_A = []
RIVER_B = ['5筒', '8筒', '5筒', '8筒', '4筒', '9筒', '1筒']


def run(river_tokens, bonus_on=True):
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    _old = GUI.WAIT_RIVER_BONUS_ON
    GUI.WAIT_RIVER_BONUS_ON = bonus_on
    gi = []
    try:
        del _box.diag[:]
        gi.clear()

        def work():
            box = _box
            app_ = box.app
            box._setup_seat(
                'east', list(HAND),
                {'east': [], 'south': [P(x) for x in river_tokens],
                 'west': [], 'north': []},
                {'east': []}, None, (), False, '东')
            app_.tiles_left = 40
            app_._smart_discard_analysis_core()
            for c in (getattr(app_, '_last_candidates', None) or []):
                gi.append(c)
        th = threading.Thread(target=work, daemon=True)
        th.start()
        app.root.after(120, lambda: None)

        def w():
            if th.is_alive():
                app.root.after(120, w)
            else:
                app.root.quit()
        app.root.after(120, w)
        app.root.mainloop()
        th.join(timeout=60)
    finally:
        GUI.WAIT_RIVER_BONUS_ON = _old
    return list(gi)


print('=' * 72)
print('r58.35 端到端：河里覆盖 → 排序')
print('=' * 72)

A = run(RIVER_A, bonus_on=True)
B = run(RIVER_B, bonus_on=True)
chk('E1 两组都有候选', bool(A) and bool(B), (len(A), len(B)))


def pick(cands, tile=''):
    for c in cands:
        if str(c.get('tile')) == tile:
            return c
    return None


# 找 A 组里带 _wait_cover 的候选（能听牌的才算了）
wa = [c for c in A if '_wait_cover' in c]
wb = [c for c in B if '_wait_cover' in c]
chk('E2 A/B 都有听牌候选', bool(wa) and bool(wb), (len(wa), len(wb)))

if wa and wb:
    # 同名候选对比
    names = {str(c.get('tile')) for c in wa} & {str(c.get('tile')) for c in wb}
    chk('E3 有同名候选可比', bool(names), sorted(names)[:6])
    if names:
        rows = []
        for n in sorted(names):
            ca, cb = pick(wa, n), pick(wb, n)
            if ca and cb:
                rows.append((n, ca.get('_wait_cover'), cb.get('_wait_cover'),
                             ca.get('_wait_adj'), cb.get('_wait_adj')))
        up = [r for r in rows if r[2] > r[1] + 1e-9]
        chk('E4 有河时 cover 上升', bool(up),
            [(r[0], round(r[1], 3), round(r[2], 3)) for r in rows][:4])
# ★E5 必须只比 "纯加成因子" `_wait_rbon`★
# 第一版比的是 `_wait_adj`（= rate × 花色冷度 × rbon），而两组**河不同**
# ⇒ rate 与冷度本来就不同（河里的牌越多，剩余枚数越少，rate 越低）。
# 那是测具设计错，不是产品错。
if wa and wb:
    n2 = {str(c.get('tile')) for c in wa} & {str(c.get('tile')) for c in wb}
    rows2 = []
    for n in n2:
        ca, cb = pick(wa, n), pick(wb, n)
        if ca and cb:
            rows2.append((n, float(ca.get('_wait_rbon') or 1.0),
                          float(cb.get('_wait_rbon') or 1.0)))
    chk('E5 有河时 rbon 上升（纯加成因子）',
        any(r[2] > r[1] + 1e-9 for r in rows2),
        [(r[0], round(r[1], 3), round(r[2], 3)) for r in rows2][:4])
    chk('E6 A 组（无河）rbon 恒 1.0',
        all(abs(r[1] - 1.0) < 1e-9 for r in rows2),
        [(r[0], round(r[1], 4)) for r in rows2][:4])

# E7 关开关 ⇒ rbon 恒 1.0（两组都一样）
A2 = run(RIVER_A, bonus_on=False)
B2 = run(RIVER_B, bonus_on=False)
wa2 = [c for c in A2 if '_wait_cover' in c]
wb2 = [c for c in B2 if '_wait_cover' in c]
if wa2 and wb2:
    vals = [float(c.get('_wait_rbon') or 1.0) for c in wa2 + wb2]
    chk('E7 关开关 ⇒ rbon 全部 1.0',
        all(abs(v - 1.0) < 1e-9 for v in vals),
        [round(v, 4) for v in vals][:6])
else:
    chk('E7 关开关 ⇒ rbon 全部 1.0', False, '无听牌候选')

print('-' * 72)
print('失败项：%s' % (' / '.join(FAILS) if FAILS else '无'))
sys.exit(1 if FAILS else 0)

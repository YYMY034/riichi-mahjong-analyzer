# -*- coding: utf-8 -*-
"""r58.38 端到端：无役副露真的会被"搅局"放行吗（而不是只写在注释里）

故意构造一手**副露后必然无役**的牌，调用真实 `_meld_yaku_tips`：
  A 起手 4 向听（chase）/ 10 巡 / 无人立直 / 向听会提速
    ⇒ 必须出现「🎭 战术放行（无役搅局）」，且**不能**出现「❌ 不推荐：
      副露后无役」
  B 同一手，把巡目改成 3（< 8）⇒ 必须回到「❌ 不推荐：副露后无役」
  C 同一手，起手 6（abandon 档）⇒ 必须回到 ❌
  D 同一手，有人立直 ⇒ 必须回到 ❌
  E 开关关掉 ⇒ 必须回到 ❌
  F 放行时文案必须含"放弃和牌"

用法：python -X utf8 .workbuddy/tools/probe_r5838_e2e.py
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


# 13 张：234m 567m 234p 678s 3z（单张发）—— 碰 发 后必然无役
# （断幺九破：有三门中张无幺九其实断幺成立……所以用带幺九的形）
# 改：123m 789m 234p 678s + 単张发（有 1/9 ⇒ 断幺不成立）
# ★必须构造"碰后**彻底无役**且**没听牌**"的手★
# 第一版用 123m 789m 234p 678s 99p ⇒ 碰后**已听牌**，走的是
# 「听牌但无役」（另一条分支），根本进不了 `after['dead']` ⇒ E1 假红。
# 现在：9筒对子 + 两门完整顺子 + 搭子 + 孤张，碰后仍 1~2 向听，
# 且全手含 1/9 ⇒ 断幺不成立、无役牌 ⇒ `after['dead'] == True`。
# 向听必须**碰后真的提速**（第 5 条）：上一版是 1→1 不提速 ⇒ 正确被拦。
# 这手：4 向听 → 碰 9筒 → 3 向听，且全手有 1/9、无役牌 ⇒ 无役 + 提速。
_H = ('1万 5万 9万 2筒 6筒 9筒 9筒 3条 7条 1条 5条 8条 3万')
HAND13 = [P(x) for x in _H.split()]


def run_tips(start, turns, riichi=(), guard_on=True):
    """调真实 `_meld_yaku_tips`，返回 tips 列表"""
    _old = mod.START_TIER_ON
    mod.START_TIER_ON = guard_on
    try:
        box = bb_sim2.BlackBox(mod, mod.CompleteMahjongRecordEnhancedGUI)
        app = box.app
        app.root.withdraw()
        for fn in ('_maybe_auto_play', '_bump_rec_streak',
                   '_update_work_log', '_stop_meld_flash',
                   '_stop_analysis_loading', '_stop_mini_meld_flash',
                   '_render_meld_alert'):
            if hasattr(app, fn):
                setattr(app, fn, lambda *a, **k: None)
        app._round_start_shanten = start
        app._round_my_discards = turns
        app.riichi_players = set(riichi)
        if not riichi:
            app._riichi_pos_set = lambda: set()
        else:
            app._riichi_pos_set = lambda: {'south'}
        out = {}
        err = {}

        def work():
            try:
                out['tips'] = app._meld_yaku_tips(
                    list(HAND13), [], P('9筒'), 'pon')
            except Exception as e:
                err['e'] = repr(e)

        th = threading.Thread(target=work, daemon=True)
        th.start()
        app.root.after(100, lambda: None)

        def w():
            if th.is_alive():
                app.root.after(100, w)
            else:
                app.root.quit()
        app.root.after(100, w)
        app.root.mainloop()
        th.join(timeout=30)
        tips = out.get('tips')
        if tips is None:
            tips = ['__ERR__' + err.get('e', '?')]
        try:
            app.root.destroy()
        except Exception:
            pass
        return tips
    finally:
        mod.START_TIER_ON = _old


print('=' * 76)
print('r58.38 端到端：无役副露能否被搅局放行')
print('=' * 76)

A = run_tips(4, 10)
print('  [基准] tips =')
for t in A:
    print('     ' + str(t)[:110])

_joined = '\n'.join(str(x) for x in A)
chk('E0 产出 tips', bool(A), len(A))
chk('E1 起手4/10巡/无立直 ⇒ 出现"战术放行（无役搅局）"',
    '战术放行' in _joined, [t for t in A if '战术放行' in str(t)][:1])
chk('E2 同时**不再**出现"❌ 不推荐：副露后无役"',
    '❌ 不推荐：副露后无役' not in _joined,
    [t for t in A if '❌ 不推荐：副露后无役' in str(t)][:1])
chk('E3 放行文案含"放弃和牌"', '放弃和牌' in _joined,
    [t for t in A if '放弃和牌' in str(t)][:1])
chk('E4 放行文案说明收益来源（消耗进张/安全牌）',
    '消耗对手进张' in _joined or '安全牌' in _joined, 'ok')

# 对照：逐条关掉一个条件，都必须回到 ❌
for label, kwargs, expect_chaos in (
        ('E5 巡目 3（< 8）', dict(start=4, turns=3), False),
        ('E6 起手 6（abandon）', dict(start=6, turns=10), False),
        ('E7 有人立直', dict(start=4, turns=10, riichi=('south',)), False),
        ('E8 开关关闭', dict(start=4, turns=10, guard_on=False), False)):
    R = run_tips(**kwargs)
    j = '\n'.join(str(x) for x in R)
    has_chaos = '战术放行' in j
    has_veto = '❌ 不推荐：副露后无役' in j
    chk(label + ' ⇒ 无搅局放行', has_chaos is False, has_chaos)
    chk(label + ' ⇒ 回到 ❌ 不推荐', has_veto is True, has_veto)

print('-' * 76)
print('失败项：%s' % (' / '.join(FAILS) if FAILS else '无'))
sys.exit(1 if FAILS else 0)

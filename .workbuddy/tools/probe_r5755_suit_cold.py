# -*- coding: utf-8 -*-
"""r57.55 花色冷读探针 —— 「别人都打筒条 ⇒ 万该降权」

被测真的东西
────────────
`_wait_suit_cold` + 它在 `_apply_wait_quality_rerank` 里的**实际乘法**。
★光测 `_wait_suit_cold` 返回的字典是对的，抓不到"算了但没用"★
（MEMORY 纪律："字段存在/值对" ≠ 真参与计算 ⇒ 跨两臂比最终产物）。
所以核心断言是 T5/T6：**同一个听牌，在"该花色冷"和"该花色热"两种场况下，
`_wait_adj` 必须不同**，且方向正确。

夹具（14 张，打一张恰好听牌）
──────────────────────────────
  H_MAN = 1m2m3m 4p5p6p 7s8s9s 5z5z 2m3m 2p   → 打 2p ⇒ 听 1m/4m
  H_PIN = 1m2m3m 4p5p6p 7s8s9s 5z5z 2p3p 2s   → 打 2s ⇒ 听 1p/4p
两个夹具共 11 张底子，只差最后 3 张 —— 保证"唯一变量是待牌花色"。

场况
────
  MAN_COLD：三家共打 12 张筒 + 6 张条，**万 0 张** ⇒ 万被捏在手里
  PIN_COLD：三家共打 12 张万 + 6 张条，**筒 0 张**
  TINY    ：只打 4 张（< WAIT_SUIT_COLD_MIN=12）⇒ 必须不判

用法
────
  python probe_r5755_suit_cold.py
  python probe_r5755_suit_cold.py --src .mut_5755_noop.py
"""
import argparse
import importlib.util
import os
import sys

sys.stdout.reconfigure(encoding='utf-8')
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

SRC = os.path.join(ROOT, '日麻记牌器增强版.py')

P = F = 0
FAILS = []


def chk(name, cond, extra=''):
    global P, F
    if cond:
        P += 1
        print('  [PASS] %s  %s' % (name, extra))
    else:
        F += 1
        FAILS.append(name)
        print('  [FAIL] %s  %s' % (name, extra))


def load(path):
    spec = importlib.util.spec_from_file_location('p5755_mod', path)
    m = importlib.util.module_from_spec(spec)
    sys.modules['p5755_mod'] = m
    spec.loader.exec_module(m)
    return m


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--src', default='')
    a = ap.parse_args()

    mod = load(a.src or SRC)
    T = mod.MahjongTile
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    g = GUI.__new__(GUI)
    g._win_tiles_cache = {}

    def mk(tok):
        suit = {'m': 'man', 'p': 'pin', 's': 'sou', 'z': 'honor'}[tok[-1]]
        return T(suit, int(tok[:-1]))

    H_MAN = [mk(x) for x in ('1m', '2m', '3m', '4p', '5p', '6p',
                             '7s', '8s', '9s', '5z', '5z', '2m', '3m', '2p')]
    H_PIN = [mk(x) for x in ('1m', '2m', '3m', '4p', '5p', '6p',
                             '7s', '8s', '9s', '5z', '5z', '2p', '3p', '2s')]
    # ★自家河必须**塞满该花色**，否则"把自家也算进对手统计"这个变异
    #   根本测不出来（首版 east 是空河 ⇒ M4 零红灯）。塞 9 张万后：
    #   正确实现 cold[man]=0.0；错误实现 (9/27)/0.2647=1.259 > 1 ⇒ A1 红。
    DISC_MAN_COLD = {
        'east': [mk(x) for x in ('1m', '2m', '3m', '4m', '5m',
                                 '6m', '7m', '8m', '9m')],
        'south': [mk(x) for x in ('1p', '2p', '3p', '4p', '5p', '6p')],
        'west': [mk(x) for x in ('7p', '8p', '9p', '1p', '2p', '3p')],
        'north': [mk(x) for x in ('1s', '2s', '3s', '4s', '5s', '6s')],
    }
    DISC_PIN_COLD = {
        'east': [],
        'south': [mk(x) for x in ('1m', '2m', '3m', '4m', '5m', '6m')],
        'west': [mk(x) for x in ('7m', '8m', '9m', '1m', '2m', '3m')],
        'north': [mk(x) for x in ('1s', '2s', '3s', '4s', '5s', '6s')],
    }
    DISC_TINY = {'east': [], 'south': [mk('1p'), mk('2p')],
                 'west': [mk('3p')], 'north': [mk('4p')]}

    # ---------- A. 冷度数学 ----------
    print('\n[A] 花色冷度计算')
    g.public_discards = DISC_MAN_COLD
    cold_m = g._wait_suit_cold('east')
    g.public_discards = DISC_PIN_COLD
    cold_p = g._wait_suit_cold('east')

    def _f(x):
        return 'n/a' if x is None else '%.3f' % x

    chk('A1 万被打得少 ⇒ 万冷度 < 1',
        cold_m.get('man') is not None and cold_m['man'] < 1.0,
        'man=%s' % _f(cold_m.get('man')))
    chk('A2 筒被打得多 ⇒ 筒冷度 > 1', (cold_m.get('pin') or 0) > 1.0,
        'pin=%s' % _f(cold_m.get('pin')))
    chk('A3 反向场况同样成立（筒冷 < 1、万热 > 1）',
        cold_p.get('pin') is not None and cold_p['pin'] < 1.0
        and (cold_p.get('man') or 0) > 1.0,
        'pin=%s man=%s' % (_f(cold_p.get('pin')), _f(cold_p.get('man'))))
    # ★冷度可以是 0.0（整门一张没出）—— 断言里绝不能用 `x or 默认值`，
    #   0.0 是 falsy，会被替换成默认值 ⇒ 假红（本探针首版就这么错的）★
    chk('A4 冷度为 0 时由 clamp 兜住，不会把系数压到 0',
        cold_m.get('man') == 0.0,
        'man=%.3f（下游 clamp 到 %.2f）'
        % (cold_m.get('man') or 0.0, GUI.WAIT_SUIT_COLD_CLAMP[0]))

    # ---------- B. 样本不足 / 开关 ----------
    print('\n[B] 边界')
    g.public_discards = DISC_TINY
    chk('B1 对手舍牌 <12 张时不判（返回空字典）',
        g._wait_suit_cold('east') == {}, repr(g._wait_suit_cold('east')))
    _old = GUI.WAIT_SUIT_COLD_ON
    try:
        GUI.WAIT_SUIT_COLD_ON = False
        g.public_discards = DISC_MAN_COLD
        chk('B2 开关关闭时返回空字典',
            g._wait_suit_cold('east') == {}, repr(g._wait_suit_cold('east')))
    finally:
        GUI.WAIT_SUIT_COLD_ON = _old
    g.public_discards = DISC_MAN_COLD
    chk('B3 自家河 9 张万不参与统计（若计入，冷度会变成 1.259>1）',
        cold_m.get('man') is not None and cold_m['man'] == 0.0,
        'man=%.3f（正确应为 0.000）' % (cold_m.get('man') or 0.0))

    # ---------- C. ★端到端：冷度真的乘进 `_wait_adj`★ ----------
    print('\n[C] ★端到端：算了必须真用上★')

    def run(hand, disc, drop):
        g.public_discards = disc
        res = [{'tile': mk(drop), 'total_score': 100.0}]
        r = g._apply_wait_quality_rerank(res, hand, 'east', [], known_ct=None)
        row = res[0]
        return r, row.get('_wait_rate'), row.get('_wait_adj'), \
            row.get('_wait_cold')

    r1, rate_m, adj_m, k_m = run(H_MAN, DISC_MAN_COLD, '2p')
    r2, rate_p, adj_p, k_p = run(H_PIN, DISC_PIN_COLD, '2p')

    chk('C1 听 1m/4m 的手牌算出了和率', rate_m is not None,
        'rate=%s' % _f(rate_m))
    chk('C2 万冷场况下，待牌为万的冷度系数 < 1',
        (k_m is not None and k_m < 1.0), 'k=%s' % _f(k_m))
    chk('C3 修正后和率 < 原始和率（真的乘上去了）',
        (adj_m is not None and rate_m is not None and adj_m < rate_m),
        '%s → %s' % (_f(rate_m), _f(adj_m)))
    chk('C4 数学一致：adj == rate × k',
        (adj_m is not None and rate_m is not None and k_m is not None
         and abs(adj_m - rate_m * k_m) < 1e-6),
        '%s vs %s' % (_f(adj_m), _f((rate_m or 0) * (k_m or 0))))

    # 反向：筒冷场况听筒，也必须被降权（证明不是只对万生效）
    g.public_discards = DISC_PIN_COLD
    _tmp = [{'tile': mk('2s'), 'total_score': 100.0}]
    g._apply_wait_quality_rerank(_tmp, H_PIN, 'east', [], known_ct=None)
    k_pin = _tmp[0].get('_wait_cold')
    adj_pin = _tmp[0].get('_wait_adj')
    rate_pin = _tmp[0].get('_wait_rate')
    chk('C5 听 1p/4p 的手牌在筒冷场况下同样被降权',
        (k_pin is not None and k_pin < 1.0 and adj_pin < rate_pin),
        'k=%s %s→%s' % (_f(k_pin), _f(rate_pin), _f(adj_pin)))

    # 冷热两臂对比：同一个待牌花色，冷场况的系数必须显著低于热场况
    g.public_discards = DISC_MAN_COLD
    _hot = [{'tile': mk('2p'), 'total_score': 100.0}]
    g._apply_wait_quality_rerank(_hot, H_MAN, 'east', [], known_ct=None)
    k_man_cold = _hot[0].get('_wait_cold')
    g.public_discards = DISC_PIN_COLD
    _hot2 = [{'tile': mk('2p'), 'total_score': 100.0}]
    g._apply_wait_quality_rerank(_hot2, H_MAN, 'east', [], known_ct=None)
    k_man_hot = _hot2[0].get('_wait_cold')
    chk('C6 同一待牌(万)：万冷场况系数 < 万热场况系数',
        (k_man_cold is not None and k_man_hot is not None
         and k_man_cold < k_man_hot),
        '冷 %s < 热 %s' % (_f(k_man_cold), _f(k_man_hot)))

    # ★抓"去掉 clamp"★ 只剩方向断言（<）是抓不到的 —— 冷度 0.0 直接开根号
    # 相乘得 0.0，`adj < rate` 依然成立（0 < 62），四条方向断言全绿。
    # 但系数 0.0 = 这手牌永远和不了，是灾难性行为 ⇒ 必须钉**幅度下限**。
    _lo = GUI.WAIT_SUIT_COLD_CLAMP[0] ** GUI.WAIT_SUIT_COLD_ALPHA
    chk('C7 系数有下限（冷度 0 也不许被乘成 0）',
        k_man_cold is not None and k_man_cold >= _lo - 1e-9,
        'k=%s 下限=%.3f' % (_f(k_man_cold), _lo))
    chk('C8 系数有上限（热花色不许无限放大）',
        k_man_hot is not None
        and k_man_hot <= (GUI.WAIT_SUIT_COLD_CLAMP[1]
                          ** GUI.WAIT_SUIT_COLD_ALPHA) + 1e-9,
        'k=%s 上限=%.3f'
        % (_f(k_man_hot),
           GUI.WAIT_SUIT_COLD_CLAMP[1] ** GUI.WAIT_SUIT_COLD_ALPHA))

    # ---------- D. 没拿到场况时不许乱动 ----------
    print('\n[D] 兜底')
    g.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
    _n = [{'tile': mk('2p'), 'total_score': 100.0}]
    g._apply_wait_quality_rerank(_n, H_MAN, 'east', [], known_ct=None)
    chk('D1 无对手舍牌时候选照常算和率', _n[0].get('_wait_rate') is not None,
        _f(_n[0].get('_wait_rate')))
    chk('D2 无场况时冷度系数恒为 1.0（不偷改）',
        abs((_n[0].get('_wait_cold') or 0) - 1.0) < 1e-9,
        _f(_n[0].get('_wait_cold')))

    print('\n' + '=' * 68)
    print(' 合计 %d PASS / %d FAIL' % (P, F))
    if FAILS:
        print(' 红灯: %s' % FAILS)
    print('=' * 68)
    return 0 if F == 0 else 1


if __name__ == '__main__':
    sys.exit(main())

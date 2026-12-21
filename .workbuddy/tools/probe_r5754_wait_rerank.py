# -*- coding: utf-8 -*-
"""r57.54 待牌和率重排探针

被测真的东西
────────────
`_apply_wait_quality_rerank` 的**唯一安全承诺**是：
  ① 只在「打完仍听牌」的候选之间换位；
  ② 把它们**填回原来的坑位** ⇒ 与非听牌候选的相对位置一位不变；
  ③ 不增删候选；
  ④ 换位依据是 `_akagi_agari_rate` 算出的**实际待牌和率**，不是枚数。

为什么必须钉 ②
──────────────
如果偷懒写成 `results[:] = results[:t] + sorted(tenpai) + rest`（整表重排），
一个听牌候选会被顶到非听牌候选前面 —— 那正是危险守门 / 进张护栏 / 保向听
重分区辛苦保住的东西。**这条断言必须能杀死那个变异**，否则等于没测。

夹具
────
手牌 14 张：1m2m3m 4m5m6m 7m8m9m 5p5p 3s4s6s
  · 打 6s ⇒ 3 面子 + 5p5p 雀头 + 3s4s 两面 ⇒ 听 2s/5s（8 枚）
  · 打 3s ⇒ 3 面子 + 5p5p 雀头 + 4s6s 嵌张 ⇒ 只听 5s（4 枚）
  · 打 5p ⇒ 剩 1m..9m 3s4s6s + 5p ⇒ 不听（非听牌对照）
两面 8 枚 vs 嵌张 4 枚，Akagi 和率差应 > 3pp（触发阈值）。

用法
────
  python probe_r5754_wait_rerank.py
  python probe_r5754_wait_rerank.py --mut flat   # 变异：整表重排
"""
import argparse
import io
import os
import sys

sys.stdout.reconfigure(encoding='utf-8')
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

import importlib.util

SRC = os.path.join(ROOT, '日麻记牌器增强版.py')


def load(argv_src=None):
    path = argv_src or SRC
    spec = importlib.util.spec_from_file_location('p5754_mod', path)
    m = importlib.util.module_from_spec(spec)
    sys.modules['p5754_mod'] = m
    spec.loader.exec_module(m)
    return m, path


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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--mut', default='')
    ap.add_argument('--src', default='',
                    help='被测源码路径（变异体必须放项目根，见 MEMORY 纪律）')
    a = ap.parse_args()

    mod, path = load(a.src or None)
    T = mod.MahjongTile
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    g = GUI.__new__(GUI)          # 不建 Tk（会卡在 mainloop）
    g.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
    g._win_tiles_cache = {}

    def mk(tok):
        suit = {'m': 'man', 'p': 'pin', 's': 'sou'}[tok[-1]]
        return T(suit, int(tok[:-1]))

    hand = [mk(x) for x in ('1m', '2m', '3m', '4m', '5m', '6m',
                            '7m', '8m', '9m', '5p', '5p', '3s', '4s', '6s')]
    results = [
        {'tile': mk('3s'), 'total_score': 100.0},   # 嵌张（原第 1）
        {'tile': mk('5p'), 'total_score': 99.0},    # 非听牌对照（原第 2）
        {'tile': mk('6s'), 'total_score': 98.0},    # 两面（原第 3）
        {'tile': mk('9m'), 'total_score': 10.0},    # 非听牌对照（原第 4）
        {'tile': mk('1m'), 'total_score': 5.0},     # 非听牌对照（原第 5）
    ]
    n0 = len(results)
    ids0 = {id(r) for r in results}
    slots_tenpai = [0, 2]                 # 3s / 6s 是听牌候选的原始坑位
    slots_other = [1, 3, 4]

    # 先算两个候选的真实和率，作为断言的参照（不硬编码数字）
    r1 = g._apply_wait_quality_rerank(results, hand, 'east', [], known_ct=None)
    rate = {r['tile']: r.get('_wait_rate') for r in results}
    print('\n[A] 和率口径')
    # ★格式化必须容 None★ 变异体让方法提前 return 时 `_wait_rate` 全是 None，
    # 用 `%.1f` 直接 TypeError ⇒ 探针自己崩掉，真实红灯被 Traceback 盖住，
    # 会误判成"变异体有问题"（刚才实际踩到）。
    _r3 = rate.get(mk('3s'))
    _r6 = rate.get(mk('6s'))

    def _fmt(x):
        return 'None' if x is None else '%.1f%%' % x

    chk('A1 两个听牌候选都算出了和率',
        _r3 is not None and _r6 is not None,
        '3s=%s 6s=%s' % (_fmt(_r3), _fmt(_r6)))
    chk('A2 两面(6s) 和率 > 嵌张(3s)',
        (_r6 or 0) > (_r3 or 0),
        'Δ=%s' % ('n/a' if (_r3 is None or _r6 is None)
                  else '%.1fpp' % (_r6 - _r3)))
    chk('A3 非听牌候选没有被塞和率', rate.get(mk('5p')) is None,
        repr(rate.get(mk('5p'))))
    _n_tenpai = sum(1 for v in rate.values() if v is not None)
    chk('A4 只有听牌候选带和率（其余必须 None）', _n_tenpai <= 2,
        '带和率 %d 个' % _n_tenpai)

    print('\n[B] 排序行为')
    chk('B1 方法报告“改过顺序”', r1 == 1, 'return=%r' % (r1,))
    chk('B2 两面(6s) 升到听牌组第一位',
        results[0]['tile'] == mk('6s'), str(results[0]['tile']))
    chk('B3 嵌张(3s) 降到原 6s 的坑位',
        results[2]['tile'] == mk('3s'), str(results[2]['tile']))
    chk('B4 候选数不变、身份不变（只换位不增删）',
        len(results) == n0 and {id(r) for r in results} == ids0,
        '%d→%d' % (n0, len(results)))

    print('\n[C] ★跨档安全（这条是变异测试的靶子）★')
    # ★长度守卫★ 变异体把候选表改短时，按原坑位取 index 会 IndexError ⇒
    # 探针崩成 Traceback，真实红灯被盖住（M3 实际踩到）。先判长度再取坑位。
    if len(results) == n0:
        keep = [results[i]['tile'] for i in slots_other]
        chk('C1 非听牌候选仍在原坑位（5p/9m/1m）',
            keep == [mk('5p'), mk('9m'), mk('1m')], str(keep))
        chk('C2 听牌候选只占了听牌坑位（0/2）',
            {i for i, r in enumerate(results)
             if r['tile'] in (mk('3s'), mk('6s'))} == set(slots_tenpai),
            str([i for i, r in enumerate(results)
                 if r['tile'] in (mk('3s'), mk('6s'))]))
    else:
        chk('C1 非听牌候选仍在原坑位（5p/9m/1m）', False,
            '候选数 %d≠%d，坑位无法对齐' % (len(results), n0))
        chk('C2 听牌候选只占了听牌坑位（0/2）', False, '候选数已变')

    print('\n[D] 阈值与幂等')
    g2 = GUI.__new__(GUI)
    g2.public_discards = g.public_discards
    g2._win_tiles_cache = {}
    res2 = [{'tile': mk('6s')}, {'tile': mk('3s')}]
    r2 = g2._apply_wait_quality_rerank(res2, hand, 'east', [], known_ct=None)
    r3 = g2._apply_wait_quality_rerank(res2, hand, 'east', [], known_ct=None)
    chk('D1 已是正确顺序时返回 0（幂等）', r3 == 0, 'second=%r' % (r3,))

    g3 = GUI.__new__(GUI)
    g3.public_discards = g.public_discards
    g3._win_tiles_cache = {}
    g3.WAIT_RERANK_ON = False
    res3 = [{'tile': mk('3s')}, {'tile': mk('6s')}]
    r4 = g3._apply_wait_quality_rerank(res3, hand, 'east', [], known_ct=None)
    chk('D2 开关关闭时完全不动',
        r4 == 0 and res3[0]['tile'] == mk('3s'), 'return=%r' % (r4,))

    g4 = GUI.__new__(GUI)
    g4.public_discards = g.public_discards
    g4._win_tiles_cache = {}
    g4.WAIT_RERANK_MIN_GAP = 999.0
    res4 = [{'tile': mk('3s')}, {'tile': mk('6s')}]
    r5 = g4._apply_wait_quality_rerank(res4, hand, 'east', [], known_ct=None)
    chk('D3 差距小于阈值时不动（防同分抖动）',
        r5 == 0 and res4[0]['tile'] == mk('3s'), 'return=%r' % (r5,))

    print('\n' + '=' * 68)
    print(' 合计 %d PASS / %d FAIL' % (P, F))
    if FAILS:
        print(' FAIL: %s' % ', '.join(FAILS))
    print('=' * 68)
    return 0 if F == 0 else 1


if __name__ == '__main__':
    sys.exit(main())

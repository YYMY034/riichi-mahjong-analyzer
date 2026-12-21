# -*- coding: utf-8 -*-
"""【r57.78 变异】金间档四改的"牙齿"检查。

原则：每个变异必须能让对应断言**失败**（KILLED）。若变异存活，说明
那条断言其实没在测这个通道 —— r57.77 的 M1/M2 就是这样漏掉的。

变异清单
────────
M1  P1 防守权重：`KINGDOM_W_SAFETY_BY_SHANTEN = {0:2.0,...}` → None
    （退回 8.0/4.0 旧档）⇒ 期望 [P1-1] FAIL（w_safety 变成 8.0）
M2  P2① 亲家：`KINGDOM_DEALER_RIICHI = True` → False
    ⇒ 期望 [P2-1b] FAIL（亲家不再升级）
M3  P2② 大top：`KINGDOM_TOP_DEFER = True` → False
    ⇒ 期望 [P2-2] FAIL
M4  P2③ AL：`KINGDOM_AL_MODE = True` → False
    ⇒ 期望 [P2-3] FAIL
M5  P3 副露大手：`KINGDOM_OPP_BIGMELD_GUARD = True` → False
    ⇒ 期望 [P3-1] FAIL
M6  总开关：`KINGDOM_MODE = True` → False
    ⇒ 期望 P1-1 与 P2/P3 全线 FAIL（确认总开关真的统管全部）
M7  P4 愚形底线：`KINGDOM_BAD_SHAPE_MIN_WAITS = 2` → None（退回 wc<=3）
    ⇒ 期望 [P4-1] FAIL（wc=3 又变回 bad_shape）
M8  ★自动代打白名单★：把 `kingdom_dealer` 从 `_AUTO_RIICHI_OK_STATES`
    里删掉（= 复现 r57.39 的老 bug：overlay 面板 ✅ 但自动侧不立）
    ⇒ 期望 [G1a] FAIL。这条变异的意义不是"改坏某个功能"，而是验证
    **防止重犯的断言本身有牙齿**——否则下次再漏改白名单还是查不出来。

判定分三态：KILLED / SURVIVED / **CRASHED**（探针没跑完，见下方说明）。
"""
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
PY = sys.executable

MUTS = [
    ('M1', 'KINGDOM_W_SAFETY_BY_SHANTEN = {0: 2.0, 1: 2.0, 2: 2.0, 3: 1.0}',
     'KINGDOM_W_SAFETY_BY_SHANTEN = None', ['P1-1']),
    ('M2', 'KINGDOM_DEALER_RIICHI = True',
     'KINGDOM_DEALER_RIICHI = False', ['P2-1b']),
    ('M3', 'KINGDOM_TOP_DEFER = True',
     'KINGDOM_TOP_DEFER = False', ['P2-2']),
    ('M4', 'KINGDOM_AL_MODE = True',
     'KINGDOM_AL_MODE = False', ['P2-3']),
    ('M5', 'KINGDOM_OPP_BIGMELD_GUARD = True',
     'KINGDOM_OPP_BIGMELD_GUARD = False', ['P3-1']),
    ('M6', 'KINGDOM_MODE = True',
     'KINGDOM_MODE = False', ['P1-1', 'P2-2', 'P3-1']),
    # M7：愚形底线退回 r57.53 的 wc<=3 ⇒ wc=2 用例仍是 bad_shape，
    #     但 P2-1b 依然通过（亲家照样能抬）⇒ 所以牙齿要挂在"3 枚不再愚形"
    #     这条上。探针里 P2-1b 的 wc=2 与底线无关，故 M7 期望 P4 断言失败。
    ('M7', 'KINGDOM_BAD_SHAPE_MIN_WAITS = 2',
     'KINGDOM_BAD_SHAPE_MIN_WAITS = None', ['P4-1']),
    # M8：把新增的 ✅ state 从自动白名单撤掉 ⇒ 复现"面板✅但不自动立"。
    #   锚串必须带换行/缩进，避免误伤别处的同名单。
    ('M8', "_AUTO_RIICHI_OK_STATES = ('noyaku', 'ok', 'ok_guard',\n"
           "                                  'kingdom_dealer', 'kingdom_al_chase')",
     "_AUTO_RIICHI_OK_STATES = ('noyaku', 'ok', 'ok_guard',\n"
     "                                  'kingdom_al_chase')", ['G1a']),
    ('M9', "base_ukeire = self._count_ukeire(\n"
           "            hand, known_used, meld_tiles_expanded,\n"
           "            locked_groups=[list(m.get('tiles', []))[:3]\n"
           "                           for m in (melds or [])\n"
           "                           if len(m.get('tiles', [])) >= 3])",
     "base_ukeire = self._count_ukeire(hand, known_used, meld_tiles_expanded)",
     ['U1']),
    # M10：play 链 4/6 分支不再按全弃分叉 ⇒ 复现 r57.81 死锁（不杠也不出）
    ('M10', "        if 4 in _ot or 6 in _ot:\n"
            "            if getattr(self, '_fold_mode_now', False):",
     "        if 4 in _ot or 6 in _ot:\n"
     "            if False:", ['GK0a']),
    # M11：兜底全弃回落分支被撤 ⇒ fire 时才转全弃的竞态回归
    ('M11',
     "if (4 in _ot or 6 in _ot) and getattr(self, '_fold_mode_now', False):",
     "if False and getattr(self, '_fold_mode_now', False):", ['GK1']),
]


def read(p):
    with open(p, 'r', encoding='utf-8') as f:
        return f.read()


def write(p, s):
    with open(p, 'w', encoding='utf-8') as f:
        f.write(s)


def run_probe():
    r = subprocess.run([PY, os.path.join(HERE, '_probe_r5778.py')],
                       capture_output=True, text=True, encoding='utf-8',
                       errors='replace', cwd=ROOT)
    return (r.stdout or '') + (r.stderr or '')


def main():
    orig = read(SRC)
    tgt = None
    killed = []
    survived = []
    try:
        base = run_probe()
        if 'PROBE_RESULT: ALL_OK' not in base:
            print('!! 基线探针不是 ALL_OK，先修探针再谈变异')
            for ln in base.split('\n'):
                if 'FAIL' in ln:
                    print('   ' + ln.strip())
            return 2

        for name, old, new, expects in MUTS:
            cur = read(SRC)
            if old not in cur:
                print('[%s] 锚串 0 次命中 —— 变异体自身无效' % name)
                survived.append(name)
                continue
            write(SRC, cur.replace(old, new, 1))
            try:
                out = run_probe()
            finally:
                write(SRC, cur)          # 立即还原
            bad = [e for e in expects if '[%s] *** FAIL' % e in out]
            if len(bad) == len(expects):
                print('[%s] KILLED  期望失败项 %s 全部触发'
                      % (name, ','.join(expects)))
                killed.append(name)
            elif 'PROBE_RESULT:' not in out:
                # ★探针中途崩了 ≠ 变异被捕获★
                #   r57.78 M7 首跑就是这种：变异把常量改成 None ⇒ 探针里
                #   `int(None)` 抛 TypeError 直接死，`FAIL` 一条都没有，
                #   旧版逻辑记成"SURVIVED"（其实是探针自己脆弱）；反过来
                #   如果只把它当 KILLED，又会掩盖"根本没跑到断言"。
                #   ⇒ 单列 CRASHED，判失败，先修探针再谈牙齿。
                print('[%s] *** CRASHED *** 探针未跑完（无 PROBE_RESULT）'
                      '—— 先确认不是探针自身脆弱' % name)
                for ln in out.strip().split('\n')[-6:]:
                    print('      ' + ln.strip()[:140])
                survived.append(name)
            else:
                miss = [e for e in expects if e not in bad]
                print('[%s] *** SURVIVED *** 未触发：%s' % (name, ','.join(miss)))
                for ln in out.split('\n'):
                    if 'FAIL' in ln or 'state=' in ln:
                        print('      ' + ln.strip()[:120])
                survived.append(name)
    finally:
        # 字节级还原校验
        write(SRC, orig)
        same = read(SRC) == orig
        print('\n还原校验: %s' % ('字节一致 OK' if same else '!! 不一致 !!'))

    print()
    if survived:
        print('MUT_RESULT: SURVIVED=%s' % survived)
        return 1
    print('MUT_RESULT: ALL_KILLED (%d/%d)' % (len(killed), len(MUTS)))
    return 0


if __name__ == '__main__':
    sys.exit(main())

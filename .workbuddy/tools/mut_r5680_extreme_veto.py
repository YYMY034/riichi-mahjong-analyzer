"""【r56.80 #A 变异测试】验证 probe_r5680_extreme_veto.py 的杀伤力

变异体设计（每个都必须被**断言**击杀：rc!=0 且 stdout 含 [FAIL]）：
M1: _apply_veto_guard 整体失效（直接 return 0）⇒ 档10 沉底断言必 FAIL
M2: 阈值口径从"否决级(10)"放宽到"极端档(9)"⇒ 档9 不沉底断言必 FAIL
M3: 沉底方向反了（把否决的排到**前面**）⇒ 顺序断言必 FAIL
M4: 把否决层调用点删掉（整段 if 块移除）⇒ 静态断言必 FAIL
M5: MC 闸门被去掉（无条件调用）⇒ 静态断言必 FAIL
M6: 阈值常量改成 11（永远不生效）⇒ 常量断言必 FAIL

纪律：变异体必须与源码同目录；"被杀"必须是断言 FAIL，裸崩溃不算。
"""

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
PROBE = os.path.join(ROOT, '.workbuddy', 'tools', 'probe_r5680_extreme_veto.py')

with open(SRC, encoding='utf-8') as f:
    ORIG_SRC = f.read()


def must_replace(text, old, new, tag):
    """替换必须命中，否则直接报错（防止变异体根本没生效却算'存活'）。"""
    if old not in text:
        print(f'  [ERROR] {tag}: 定位串未命中，变异体未真正生效')
        sys.exit(2)
    return text.replace(old, new, 1)


# ---------- M1: 否决层整体失效 ----------
M1 = must_replace(
    ORIG_SRC,
    """            for r in results:
                d = CompleteMahjongRecordEnhancedGUI._danger_of_result(
                    r, riichi_now)
                (_veto if d >= _thr else _rest).append(r)""",
    """            return 0
            for r in results:
                d = CompleteMahjongRecordEnhancedGUI._danger_of_result(
                    r, riichi_now)
                (_veto if d >= _thr else _rest).append(r)""",
    'M1')

# ---------- M2: 阈值放宽到极端档(9) ⇒ 档9 也被沉底 ----------
M2 = must_replace(
    ORIG_SRC,
    '    _EXTREME_VETO = 10',
    '    _EXTREME_VETO = 9',
    'M2')

# ---------- M3: 沉底方向反了（否决的排前面）----------
M3 = must_replace(
    ORIG_SRC,
    """            if not _veto or not _rest:
                return 0     # 全否决/无否决 ⇒ 排序无意义（必须出一张）
            results[:] = _rest + _veto
            return len(_veto)""",
    """            if not _veto or not _rest:
                return 0     # 全否决/无否决 ⇒ 排序无意义（必须出一张）
            results[:] = _veto + _rest
            return len(_veto)""",
    'M3')

# ---------- M4: 整段调用点删掉 ----------
M4 = must_replace(
    ORIG_SRC,
    """                if _mc_live_v:
                    _veto_n = self._apply_veto_guard(results, riichi_now)
                    if _veto_n:""",
    """                if False:
                    _veto_n = self._apply_veto_guard(results, riichi_now)
                    if _veto_n:""",
    'M4')

# ---------- M5: MC 闸门被去掉（无条件调用）----------
M5 = must_replace(
    ORIG_SRC,
    """                _mc_tab_v = getattr(self, '_mc_cache', None) or {}
                _mc_live_v = bool(_mc_tab_v.get('tables'))
                if _mc_live_v:""",
    """                _mc_tab_v = getattr(self, '_mc_cache', None) or {}
                _mc_live_v = True
                if True:""",
    'M5')

# ---------- M6: 阈值常量改成 11（永远不生效）----------
M6 = must_replace(
    ORIG_SRC,
    '    _EXTREME_VETO = 10',
    '    _EXTREME_VETO = 11',
    'M6')

MUTANT_SOURCES = [
    ('M1 否决层整体失效', M1),
    ('M2 阈值放宽到档9', M2),
    ('M3 沉底方向反了', M3),
    ('M4 调用点被禁用', M4),
    ('M5 MC 闸门被去掉', M5),
    ('M6 阈值改成 11', M6),
]

KILLED = 0
TOTAL = len(MUTANT_SOURCES)
MUT_PATH = os.path.join(ROOT, '_test_mut_veto.py')   # 与源码同目录

for name, mut_text in MUTANT_SOURCES:
    try:
        with open(MUT_PATH, 'w', encoding='utf-8') as f:
            f.write(mut_text)
        res = subprocess.run([sys.executable, PROBE, MUT_PATH],
                             capture_output=True, text=True)
        if res.returncode != 0 and '[FAIL]' in res.stdout:
            KILLED += 1
            print(f'  [KILL] {name} 被探针击杀 (rc={res.returncode})')
        else:
            print(f'  [SURVIVE] {name} 幸存! rc={res.returncode}')
            print('--- STDOUT (前 600) ---')
            print(res.stdout[:600])
            if res.stderr:
                print('--- STDERR (前 300) ---')
                print(res.stderr[:300])
    finally:
        if os.path.exists(MUT_PATH):
            os.remove(MUT_PATH)

print('=' * 66)
print(f' 变异汇总: 击杀 {KILLED}/{TOTAL}')
print('=' * 66)
if KILLED == TOTAL:
    print('ALL MUTANTS KILLED')
    sys.exit(0)
else:
    sys.exit(1)

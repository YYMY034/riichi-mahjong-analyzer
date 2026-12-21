# -*- coding: utf-8 -*-
"""r57.54 变异测试：待牌和率重排的安全承诺是否真的被钉住

变异体必须落**项目根**（`.mut_5754_*.py`）：主程序 `from mahjong_analyzer_complete
import ...` 靠同目录解析，丢在 `.workbuddy/tmp/` 会 ModuleNotFoundError ⇒
探针 exit=1 但零断言执行 = **假“被杀”**（MEMORY 第 3 条纪律）。

三个变异体，每个都要"有断言 FAIL + 无 Traceback"，否则不算被杀：
  M1_flat      听牌候选整表排到最前（跨档塌陷）⇒ C1/C2 必须红
  M2_noop      方法直接 return 0（死代码）      ⇒ B1/B2 必须红
  M3_count     听牌候选按和率排序但**不填回坑位**（长度变化）⇒ B4 必须红
"""
import io
import os
import re
import subprocess
import sys

sys.stdout.reconfigure(encoding='utf-8')
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
PY = sys.executable
PROBE = os.path.join(HERE, 'probe_r5754_wait_rerank.py')

ANCHOR = """            _new = list(results)
            for _slot, _row in zip(_slots, _order):
                _new[_slot] = _row[1]
            results[:] = _new"""

MUTS = [
    ('M1_flat', ANCHOR,
     """            _keep = [results[i] for i in range(len(results))
                     if i not in _slots]
            results[:] = [_row[1] for _row in _order] + _keep""",
     ['C1', 'C2']),
    ('M2_noop', """        if not self.WAIT_RERANK_ON or not results or not hand:
            return 0""",
     """        if True:
            return 0""",
     ['B1', 'B2']),
    ('M3_count', ANCHOR,
     """            _keep = [results[i] for i in range(len(results))
                     if i not in _slots]
            results[:] = _keep""",
     ['B4']),
]


def run_probe(src_path):
    r = subprocess.run([PY, PROBE, '--src', src_path],
                       capture_output=True, text=True, cwd=HERE,
                       env=dict(os.environ, PYTHONIOENCODING='utf-8',
                                ZSMJ_NO_LOCK='1'))
    out = (r.stdout or '') + (r.stderr or '')
    return r.returncode, out


def reds(out):
    return re.findall(r'\[FAIL\] (\w+|[A-Z]\d\w*)', out)


def main():
    orig = io.open(SRC, encoding='utf-8').read()
    P = F = 0
    try:
        code, out = run_probe(SRC)
        ok = (code == 0 and '[FAIL]' not in out)   # 注意：汇总行写的是 '0 FAIL'，含 FAIL 子串
        print('[基线] exit=%d' % code)
        print('  [%s] BASE 基线 0 FAIL' % ('PASS' if ok else 'FAIL'))
        P += 1 if ok else 0
        F += 0 if ok else 1

        for name, old, new, expect in MUTS:
            if orig.count(old) != 1:
                print('[%s] 锚点匹配 %d 次 ⇒ 变异无法施加（源码已变，先修锚点）'
                      % (name, orig.count(old)))
                F += 1
                continue
            mp = os.path.join(ROOT, '.mut_5754_%s.py' % name)
            io.open(mp, 'w', encoding='utf-8', newline='').write(
                orig.replace(old, new))
            try:
                code, out = run_probe(mp)
                tb = 'Traceback' in out
                got = reds(out)
                print('\n[%s] exit=%d  红灯=%s%s'
                      % (name, code, got, '  ★Traceback★' if tb else ''))
                if tb:
                    print('  [FAIL] %s 产生 Traceback（不算被杀）' % name)
                    F += 1
                    continue
                if code == 0:
                    print('  [FAIL] %s 变异体居然全绿（断言没抓到）' % name)
                    F += 1
                    continue
                for a in expect:
                    hit = [g for g in got if g.startswith(a)]
                    if hit:
                        P += 1
                        print('  [PASS] %s 断言 %s 被杀' % (name, a))
                    else:
                        F += 1
                        print('  [FAIL] %s 断言 %s 没红  红灯=%s' % (name, a, got))
            finally:
                if os.path.exists(mp):
                    os.remove(mp)
    finally:
        cur = io.open(SRC, encoding='utf-8').read()
        print('\n源码未被改动：%s' % ('OK' if cur == orig else '!! 已变'))

    print('\n' + '=' * 62)
    print(' 合计 %d PASS / %d FAIL' % (P, F))
    print('=' * 62)
    return 0 if F == 0 else 1


if __name__ == '__main__':
    sys.exit(main())

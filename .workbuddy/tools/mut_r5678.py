# -*- coding: utf-8 -*-
"""r56.78 变异测试：证明 probe_r5678_mcdebounce 的断言有真实杀伤力。

纪律（MEMORY 探针/变异纪律）：
  · 变异体必须与源码**同目录**（兄弟模块相对解析）；
  · 先 py_compile 再跑，"被杀"必须是断言 FAIL（rc!=0 且 stdout 有 FAIL），
    **裸崩溃不算**；
  · 变异必须复刻真凶的确切形态，不是"随便改一行"。
"""
import io
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
PROBE = os.path.join(ROOT, '.workbuddy', 'tools',
                     'probe_r5678_mcdebounce.py')
PY = sys.executable
TMP = os.path.join(ROOT, '.workbuddy', 'tmp')
os.makedirs(TMP, exist_ok=True)

MUTS = [
    # (名字, 原文, 变异, 期望被哪组抓)
    ('M1 a-2 不保位（直接返回原值）',
     '        if kind in _a2_kinds:\n'
     '            return max(p, _p_for(_target_d))',
     '        if False:\n'
     '            return max(p, _p_for(_target_d))'),

    ('M2 切片前不做保位优先重排',
     '                if _hk or _pk:',
     '                if False:'),

    ('M3 保位寿命永不衰减（永久钉死）',
     '                _h[_k] = _h.get(_k, 0) - 1\n'
     '                if _h[_k] <= 0:\n'
     '                    _h.pop(_k, None)',
     '                pass'),

    ('M4 换局不清状态（跨局残留）',
     '        self._mc_hold = {}            # pos -> {(suit,val): 剩余寿命(表数)}',
     '        self._mc_hold = getattr(self, \'_mc_hold\', {})'),

    ('M5 名次映射不复刻贝叶斯（口径分裂）',
     '            if len(rows) > 1:\n'
     '                try:\n'
     '                    _bt = self._bayes_wait_dist(prof)[0]',
     '            if False:\n'
     '                try:\n'
     '                    _bt = self._bayes_wait_dist(prof)[0]'),

    ('M6 a-1 不封顶（曾排第一就永久高位）',
     '                    _pr[_k] = min(self._MC_DEB_PROMO_CAP,\n'
     '                                  max(_dd, self._MC_DEB_PROMO_D))',
     '                    _pr[_k] = _dd'),

    ('M7 反算用 +0.5（多给一分）',
     '            _need = max(0.0, float(_d) - 0.5 + 1e-4)',
     '            _need = max(0.0, float(_d) + 0.5)'),

    ('M8 key=None 也建状态（脏表也推断）',
     '        if key is None:\n'
     '            return\n'
     '        self._mc_deb_ensure()',
     '        if key is None:\n'
     '            key = \'__none__\'\n'
     '        self._mc_deb_ensure()'),

    ('M9 显示层不走同口径（百分比丢失）',
     '                    _p = self._mc_effective_p_cond(\n'
     '                        pos, _mc_tab, t, prof)',
     '                    _p = _mc_tab[\'p_ron\'].get((t.suit, t.value))'),

    ('M10 只保 1 张（名额被历史牌抢走）',
     '    _MC_DEB_SLOTS = 99',
     '    _MC_DEB_SLOTS = 1'),
]


def run_probe(path):
    p = subprocess.run([PY, PROBE, path], capture_output=True,
                       cwd=ROOT, timeout=300)
    out = (p.stdout or b'').decode('utf-8', 'replace')
    err = (p.stderr or b'').decode('utf-8', 'replace')
    return p.returncode, out, err


def main():
    rc0, out0, err0 = run_probe(SRC)
    if rc0 != 0 or 'FAIL=0' not in out0:
        print('BASELINE BROKEN rc=%s' % rc0)
        print(out0[-1500:])
        print(err0[-800:])
        return 2
    print('baseline OK: %s' % [ln for ln in out0.splitlines()
                               if ln.startswith('TOTAL')][0])

    base = io.open(SRC, encoding='utf-8').read()
    # 变异体必须同目录（兄弟模块相对解析）
    mut_path = os.path.join(os.path.dirname(SRC), '_mut_r5678.py')
    killed = 0
    for name, old, new in MUTS:
        if old not in base:
            print('  SKIP  %s  (原文未命中)' % name)
            continue
        io.open(mut_path, 'w', encoding='utf-8').write(
            base.replace(old, new, 1))
        c = subprocess.run([PY, '-m', 'py_compile', mut_path],
                           capture_output=True, cwd=ROOT)
        if c.returncode != 0:
            print('  SKIP  %s  (编译失败)' % name)
            continue
        rc, out, err = run_probe(mut_path)
        fails = [ln for ln in out.splitlines() if ln.startswith('  FAIL')]
        is_killed = (rc != 0 and fails)
        if is_killed:
            killed += 1
            print('  KILL  %s  -> %s' % (name, fails[0].strip()[:78]))
        else:
            print('  ALIVE %s  (rc=%s, FAIL 行 %d 条) %s'
                  % (name, rc, len(fails), (err or '')[-160:]))
    try:
        os.remove(mut_path)
    except Exception:
        pass
    print('\nMUTATION: killed %d / %d' % (killed, len(MUTS)))
    return 0 if killed == len(MUTS) else 1


if __name__ == '__main__':
    sys.exit(main())

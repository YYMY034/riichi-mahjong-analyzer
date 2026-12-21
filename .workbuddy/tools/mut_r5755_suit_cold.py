# -*- coding: utf-8 -*-
"""r57.55 花色冷读 · 变异测试

证明 probe_r5755_suit_cold.py 的 15 条断言**有区分度**。
每个变异体都必须让指定断言变红，且**不能有 Traceback**（有 Traceback
说明探针自己崩了，红灯不算数 —— MEMORY 纪律第 6 条）。

变异体
──────
  M1_nojudge   `_wait_suit_cold` 恒返回 {}          → A1/A2/A3/A4 红
  M2_nouse     `_adj = _rate`（算了不乘）           → C2/C3/C5/C6 红
  M3_no_clamp  去掉 clamp（冷度 0.0 直接乘）        → C2 仍绿但 C3 更极端，
               实际抓的是 C6（冷 0.0 vs 热 2.52）；用 A4 的 clamp 存在性兜
  M4_ignore_me 把自家河也算进对手统计               → B3 红

★变异体必须落在项目根★（`.workbuddy/tmp/` 里会 ModuleNotFoundError，
探针 exit=1 但零断言执行 = 假"被杀"）。
"""
import os
import subprocess
import sys

sys.stdout.reconfigure(encoding='utf-8')
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOLS = os.path.join(ROOT, '.workbuddy', 'tools')
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
PY = sys.executable
PROBE = os.path.join(TOOLS, 'probe_r5755_suit_cold.py')

P = F = 0


def chk(name, cond, extra=''):
    global P, F
    if cond:
        P += 1
        print('  [PASS] %s  %s' % (name, extra))
    else:
        F += 1
        print('  [FAIL] %s  %s' % (name, extra))


REPL = {
    # M1: 直接不判
    'M1_nojudge': [
        ("            if not self.WAIT_SUIT_COLD_ON:\n                return {}",
         "            if True:\n                return {}"),
    ],
    # M2: 算了但排序不用（本轮最关键的靶子）
    'M2_nouse': [
        ("                        _adj = _rate * _kfac",
         "                        _adj = _rate"),
    ],
    # M3: 去掉 clamp —— 冷度 0.0 直接相乘 ⇒ adj 变 0
    'M3_noclamp': [
        ("                        _mc = max(_lo, min(_hi, _mc))",
         "                        _mc = _mc"),
    ],
    # M4: 把自家河也算进"对手舍牌"
    # 【r58.35】锚点必须带**只有冷度函数才有**的下一行！
    # 新版在 `_wait_suit_cold` 之前插了 `_wait_river_cover`，两者都有
    #     `if _p == my_pos: continue`
    # 裸锚点会改错地方（M4 于是 SURVIVED）。冷度函数下一行是
    # `for _d in (_pd.get(_p) or []):`（river_cover 是 `_ds`）⇒ 用它锁定。
    'M4_ignoreme': [
        ("                if _p == my_pos:\n"
         "                    continue\n"
         "                for _d in (_pd.get(_p) or []):",
         "                if False:\n"
         "                    continue\n"
         "                for _d in (_pd.get(_p) or []):"),
    ],
}

# ★期望表按"这个变异体真正该被哪几条抓住"写★
#   M2 只影响 `_adj`，`_wait_cold` 照样算出正确值 ⇒ C2/C6（测冷度本身）
#   不该红，只有 C3/C4/C5（测"用上"）该红。首版期望写错，误判成失败。
EXPECT = {
    'M1_nojudge': ['A1', 'A2', 'A3', 'A4'],
    'M2_nouse': ['C3', 'C4', 'C5'],
    'M3_noclamp': ['C7'],
    'M4_ignoreme': ['A1', 'B3'],
}


def run_probe(src=None):
    cmd = [PY, PROBE]
    if src:
        cmd += ['--src', src]
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                       encoding='utf-8', errors='replace', timeout=300)
    return p.returncode, (p.stdout or '') + (p.stderr or '')


def main():
    print('[基线]')
    rc, out = run_probe()
    base_ok = rc == 0 and '0 FAIL' in out
    chk('BASE 基线 0 FAIL', base_ok, 'exit=%d' % rc)
    if not base_ok:
        print(out[-2500:])
        return 1

    orig = open(SRC, encoding='utf-8').read()
    made = []
    try:
        for tag, pairs in REPL.items():
            s = orig
            ok = True
            for old, new in pairs:
                if old not in s:
                    print('  !! 变异 %s 找不到锚点：%r' % (tag, old[:60]))
                    ok = False
                    break
                s = s.replace(old, new, 1)
            if not ok:
                chk('%s 变异应用' % tag, False)
                continue
            mp = os.path.join(ROOT, '.mut_5755_%s.py' % tag)
            with open(mp, 'w', encoding='utf-8') as f:
                f.write(s)
            made.append(mp)

            print('\n[%s]' % tag)
            rc, out = run_probe(mp)
            has_tb = 'Traceback (most recent call last)' in out
            reds = []
            for line in out.splitlines():
                if '[FAIL]' in line:
                    reds.append(line.split('[FAIL]')[1].strip().split(' ')[0])
            print('  exit=%d  红灯=%s%s'
                  % (rc, reds, '  ★有Traceback★' if has_tb else ''))
            chk('%s 无 Traceback（探针自己没崩）' % tag, not has_tb)
            for exp in EXPECT[tag]:
                chk('%s 断言 %s 被杀' % (tag, exp),
                    any(r.startswith(exp) for r in reds),
                    '红灯=%s' % reds)
    finally:
        for mp in made:
            try:
                os.remove(mp)
            except OSError:
                pass

    after = open(SRC, encoding='utf-8').read()
    chk('源码未被改动', after == orig)

    print('\n' + '=' * 68)
    print(' 合计 %d PASS / %d FAIL' % (P, F))
    print('=' * 68)
    return 0 if F == 0 else 1


if __name__ == '__main__':
    sys.exit(main())

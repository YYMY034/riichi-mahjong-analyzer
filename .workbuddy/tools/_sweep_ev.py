# -*- coding: utf-8 -*-
"""EV 通道参数小扫描（临时工具，扫完删）

对每档 (CEIL, SCALE)：
  1. 正则替换主程序里两行类常量
  2. py_compile 校验
  3. 跑 offline_discard_probe.py（4 进程）产出 probe_ev<tag>.json
最后把源码恢复成扫描前的内容并核对 md5（不恢复 = 灾难）。

★为什么扫★ CEIL=4000/SCALE=50 的上限 = CEIL/SCALE = 80 分，超过
shanten_weight=50（"绝不退向听"的硬契约）。若交叉评审变差，说明 EV 项
压过了向听；SCALE 翻倍能把上限压回 40 分，同时保留对中段 ev 的分辨力。

★IO 纪律★ 必须**二进制读写**。文本模式 `read()` 会把 CRLF 归一成 LF，
再以 newline='' 写回就变成 LF-only ⇒ 恢复后 md5 对不上、整个文件被改写。
"""
import hashlib
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
PY = sys.executable

CFGS = [
    ('C4000s100', 4000.0, 100.0),
    ('C2000s50', 2000.0, 50.0),
]


def patch(text, ceil, scale):
    text = re.sub(r'(?m)^    _EV_CEIL = [\d.]+', '    _EV_CEIL = %.1f' % ceil, text)
    text = re.sub(r'(?m)^    _EV_SCALE = [\d.]+', '    _EV_SCALE = %.1f' % scale, text)
    return text


def main():
    raw = open(SRC, 'rb').read()
    h0 = hashlib.md5(raw).hexdigest()
    orig = raw.decode('utf-8')
    print('原 md5', h0)
    try:
        for tag, ceil, scale in CFGS:
            t = patch(orig, ceil, scale)
            open(SRC, 'wb').write(t.encode('utf-8'))
            r = subprocess.run([PY, '-m', 'py_compile', SRC],
                               capture_output=True, text=True)
            if r.returncode != 0:
                print('py_compile FAIL', (r.stderr or '')[-400:])
                return 1
            out = os.path.join(ROOT, '.workbuddy', 'tmp', 'probe_ev%s.json' % tag)
            env = dict(os.environ, PROBE_MC='off', PYTHONIOENCODING='utf-8')
            print('=== %s  CEIL=%.1f SCALE=%.1f 上限=%.0f 分'
                  % (tag, ceil, scale, ceil / scale), flush=True)
            r = subprocess.run(
                [PY, 'offline_discard_probe.py', '--games', '../tmp/_all440.txt',
                 '--out', '../tmp/probe_ev%s.json' % tag, '--procs', '4'],
                cwd=HERE, env=env, capture_output=True, text=True)
            print((r.stdout or '')[-260:], flush=True)
            if not os.path.exists(out):
                print('!! 产物缺失', out)
                return 1
    finally:
        open(SRC, 'wb').write(raw)
        h1 = hashlib.md5(open(SRC, 'rb').read()).hexdigest()
        print('恢复后 md5', h1, 'OK' if h1 == h0 else '!! 不一致')
    return 0


if __name__ == '__main__':
    sys.exit(main())

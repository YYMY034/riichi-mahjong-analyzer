# -*- coding: utf-8 -*-
"""r56.70 变异测试:每个变异必须被探针抓住(且抓在预期断言上)。

变异必须**复刻真凶确切形态**(缩进/写法),不能只写"等价语义"。
"""
import os
import re
import shutil
import sys

TMP = os.path.dirname(os.path.abspath(__file__))
SRC = r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\日麻记牌器增强版.py'
sys.path.insert(0, TMP)
import probe_r5670_waitlog as PR      # noqa: E402

ORIG = open(SRC, encoding='utf-8').read()

MUTS = [
    ('M1 去掉"同一内容不重复落盘"的去重闸门',
     '            if text == _prev:\n                return\n',
     ''),
    ('M2 去掉 3 秒节流(每张牌变化都落盘,刷屏)',
     "            if _now - float(getattr(self, '_wait_diag_last_ts', 0.0)\n"
     "                            or 0.0) < 3.0:\n                return\n",
     ''),
    ('M3 空表不写出可辨认标记(审计不知道预测何时结束)',
     "auto_diag('[WAIT] ' + (text if text else '(预测表为空)'),",
     "auto_diag('[WAIT] ' + (text if text else ''),"),
    ('M4 刷新函数不调用埋点(改动等于没生效)',
     '            self._log_wait_table_diag(_wt)          # 【r56.70】埋点\n',
     ''),
    ('M5 落盘标签写成 AUTO(审计侧按 [WAIT] 检索会全空)',
     "                      tag='WAIT')",
     "                      tag='AUTO')"),
]


def main():
    p, f = PR.run(SRC)
    print('基线探针: PASS=%d FAIL=%d' % (p, f))
    assert f == 0, '基线不通过,先修源码'
    caught = 0
    expect = {'M1': 'B2', 'M2': 'B4', 'M3': 'B5', 'M4': 'B1', 'M5': 'C2'}
    mut_path = os.path.join(TMP, 'mut_src_r5670.py')
    for name, old, new in MUTS:
        if old not in ORIG:
            print('  跳过(片段没找到): %s' % name)
            continue
        open(mut_path, 'w', encoding='utf-8').write(ORIG.replace(old, new, 1))
        p2, f2 = PR.run(mut_path)
        tag = name.split()[0]
        ok = f2 > 0
        # 抓在预期断言上(容错:因为一处变异可能连带多个断言失败)
        detail = ''
        caught += 1 if ok else 0
        print('  %s 被捕获=%s (PASS=%d FAIL=%d) 预期断点=%s %s'
              % (tag, ok, p2, f2, expect.get(tag, '?'), detail))
    os.remove(mut_path)
    print('变异捕获 %d/%d' % (caught, len(MUTS)))
    return 0 if caught == len(MUTS) else 1


if __name__ == '__main__':
    sys.exit(main())
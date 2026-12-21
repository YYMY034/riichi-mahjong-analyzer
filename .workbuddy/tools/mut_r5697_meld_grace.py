# -*- coding: utf-8 -*-
"""r56.97 变异测试:证明 probe_r5697 的断言真的能杀掉错误实现。

纪律(来自 r56.72 教训):**没做变异测试的断言等于没写**。
变异体必须与源码**同目录**(被测源码 import 同目录兄弟模块);
先 py_compile;"被杀"= 探针有 FAIL 且 rc!=0(裸崩溃不算)。

用法: python mut_r5697_meld_grace.py [源码路径]
"""
import io
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROBE = os.path.join(HERE, 'probe_r5697_meld_grace.py')
PY = r'C:\Users\YYMY\AppData\Local\Programs\Python\Python314\python.exe'

# (标签, 说明, 原文, 变异后)
MUTS = [
    ('M1', '宽限分支永不进入(退回"首核失败即定性")',
     "        if getattr(self, '_meld_land_grace_key', None) != _grace_key:\n",
     "        if False:\n"),

    ('M2', '复查延时 2500ms → 50ms(窗口又不够)',
     "                self.root.after(2500, _recheck)\n",
     "                self.root.after(50, _recheck)\n"),

    ('M3', '复查落地时不撤此前误置的止损标记',
     "                        try:\n"
     "                            if (getattr(self, '_meld_failed_epoch', None)\n"
     "                                    == epoch):\n"
     "                                self._meld_failed_epoch = None\n"
     "                        except Exception:\n"
     "                            pass\n",
     "                        pass\n"),

    ('M4', 'meld 帧自愈整块删掉(收到副露帧也不撤销止损)',
     "                try:\n"
     "                    if getattr(self, '_meld_failed_epoch', None) is not None:\n"
     "                        auto_diag(\n"
     "                            '收到我方副露帧 ⇒ 撤销\"副露未生效\"止损'\n"
     "                            '（此前标记 epoch=%s，实为核对时序竞态）'\n"
     "                            % getattr(self, '_meld_failed_epoch', None),\n"
     "                            tag='AUTO')\n"
     "                        self._meld_failed_epoch = None\n"
     "                except Exception:\n"
     "                    pass\n"
     "                try:\n"
     "                    if getattr(self, '_meld_land_retry_epoch', None) is not None:\n"
     "                        self._meld_land_retry_epoch = None\n"
     "                except Exception:\n"
     "                    pass\n",
     "                pass\n"),

    ('M5', '宽限把重发也延后了(首核失败后本帧内不再重发)',
     "                self._meld_failed_epoch = getattr(self, '_auto_epoch', 0)\n"
     "            op = getattr(self, '_server_operations', None) or {}\n",
     "                self._meld_failed_epoch = getattr(self, '_auto_epoch', 0)\n"
     "            return\n"
     "            op = getattr(self, '_server_operations', None) or {}\n"),

    ('M6', '无 UI 定时器时不再降级定性(宽限任务永远不跑 ⇒ 永不止损)',
     "            except Exception:\n"
     "                # 没有 UI 定时器（探针/无头）⇒ 直接走原逻辑（不宽限）\n"
     "                self._meld_failed_epoch = getattr(self, '_auto_epoch', 0)\n",
     "            except Exception:\n"
     "                pass\n"),

    ('M7', '宽限键每次调用都不同(永不直接定性 ⇒ 无限宽限)',
     "        _grace_key = (int(epoch or 0), int(n_melds or 0), int(cur))\n",
     "        _grace_key = (int(epoch or 0), int(n_melds or 0), int(cur),\n"
     "                     object())\n"),

    ('M8', '宽限键判据反转(首次也当成"已宽限过")',
     "        if getattr(self, '_meld_land_grace_key', None) != _grace_key:\n",
     "        if getattr(self, '_meld_land_grace_key', None) == _grace_key:\n"),
]


def main():
    src = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        HERE, '..', '..', '日麻记牌器增强版.py')
    src = os.path.abspath(src)
    base = io.open(src, encoding='utf-8').read()
    d = os.path.dirname(src)
    killed = 0
    total = 0
    for tag, desc, old, new in MUTS:
        total += 1
        if base.count(old) != 1:
            print('  %-4s ⏭ 跳过(原文不唯一, 次数=%d): %s'
                  % (tag, base.count(old), desc))
            total -= 1
            continue
        mut = base.replace(old, new, 1)
        mp = os.path.join(d, '_mut_r5697_%s.py' % tag)
        io.open(mp, 'w', encoding='utf-8').write(mut)
        try:
            c = subprocess.run([PY, '-m', 'py_compile', mp],
                               capture_output=True, text=True)
            if c.returncode != 0:
                print('  %-4s ⏭ 跳过(变异体编译不过): %s' % (tag, desc))
                print('        %s' % (c.stderr or '')[-200:].replace('\n', ' '))
                total -= 1
                continue
            r = subprocess.run([PY, '-u', PROBE, mp],
                               capture_output=True, text=True,
                               encoding='utf-8', errors='replace')
            out = r.stdout or ''
            bad = [ln.strip() for ln in out.splitlines()
                   if ln.strip().startswith('FAIL')]
            if r.returncode != 0 and bad:
                print('  %-4s ✔ 击杀: %s' % (tag, desc))
                print('        被杀断言: %s' % (bad[0][:90] if bad else '?'))
                killed += 1
            elif r.returncode != 0:
                print('  %-4s ✘ 裸崩溃不算击杀: %s' % (tag, desc))
                print('        %s' % ((out + (r.stderr or ''))[-200:]
                                      .replace('\n', ' ')))
            else:
                print('  %-4s ✘ **存活**(断言没覆盖到): %s' % (tag, desc))
        finally:
            try:
                os.remove(mp)
            except OSError:
                pass
    print('变异结果: %d/%d 击杀' % (killed, total))
    return 0 if killed == total and total > 0 else 1


if __name__ == '__main__':
    sys.exit(main())

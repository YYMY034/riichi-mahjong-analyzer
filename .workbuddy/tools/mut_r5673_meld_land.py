# -*- coding: utf-8 -*-
"""r56.73 变异测试:证明 probe_r5673 的断言真的能杀掉错误实现。

纪律(来自 r56.72 教训):**没做变异测试的断言等于没写**。
变异体必须与源码**同目录**(被测源码 import 同目录兄弟模块);
先 py_compile;"被杀"= 探针有 [FAIL] 且 rc!=0(裸崩溃不算)。

用法: python mut_r5673_meld_land.py [源码路径]
"""
import io
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROBE = os.path.join(HERE, 'probe_r5673_meld_land.py')
PY = r'C:\Users\YYMY\AppData\Local\Programs\Python\Python314\python.exe'

# (标签, 说明, 原文, 变异后)
MUTS = [
    ('M1', '不打落地核对(退回旧口径 if not rej: return)',
     "        if not rej:\n"
     "            # 【r56.73】没有\"明确拒绝\"不等于成功 —— 副露类补一次落地核对。\n"
     "            self._verify_meld_landed(kind, label, retry, op_type, epoch, n_melds)\n"
     "            return\n",
     "        if not rej:\n            return\n"),

    ('M2', '复查路径不置出牌止损标记(r56.97 后唯一定性入口)',
     "                    self._meld_failed_epoch = getattr(self, '_auto_epoch', 0)\n",
     "                    pass\n"),

    ('M3', '落地判据反过来(永不当成落地)',
     "        if cur > n_melds:\n",
     "        if False:\n"),

    ('M4', '撤掉出牌止损闸门(_maybe_auto_play 不再止损)',
     "        _mfail = getattr(self, '_meld_failed_epoch', None)\n"
     "        if _mfail is not None and _mfail == getattr(self, '_auto_epoch', 0):\n"
     "            self._auto_no_schedule_log(\n"
     "                \"上一次副露注入没生效（状态已错位），等服务器重建状态后再打\")\n"
     "            return\n",
     "        pass\n"),

    ('M5', '去掉每 epoch 重试封顶',
     "        if getattr(self, '_meld_land_retry_epoch', None) == epoch:\n"
     "            return\n",
     "        pass\n"),

    ('M6', '落地后不撤止损标记',
     "            if getattr(self, '_meld_failed_epoch', None) == epoch:\n"
     "                self._meld_failed_epoch = None\n",
     "            pass\n"),

    ('M7', '_my_meld_count 恒返回 0(硬信号变瞎)',
     "    def _my_meld_count(self):\n"
     "        \"\"\"我方副露组数（取不到返回 -1）\"\"\"\n"
     "        try:\n"
     "            pos = self.turn_manager.get_my_position()\n"
     "            return len(self.player_melds.get(pos, []) or [])\n"
     "        except Exception:\n"
     "            return -1\n",
     "    def _my_meld_count(self):\n"
     "        return 0\n"),

    ('M8', '重试后不补排落地核对',
     "            if isinstance(n_melds, int) and n_melds >= 0 and epoch is not None:\n",
     "            if False:\n"),

    ('M9', '去掉 n_melds<0 守卫(注入前没取到也被当成有值)',
     "        if kind != 'meld' or not isinstance(n_melds, int) or n_melds < 0:\n"
     "            return\n",
     "        if kind != 'meld' or not isinstance(n_melds, int):\n"
     "            return\n"),

    ('M10', '注入点不传副露数(闭环断掉)',
     "                op_type=op_type, epoch=epoch, n_melds=_n_melds_before)\n",
     "                op_type=op_type, epoch=epoch)\n"),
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
        mp = os.path.join(d, '_mut_r5673_%s.py' % tag)
        io.open(mp, 'w', encoding='utf-8').write(mut)
        try:
            c = subprocess.run([PY, '-m', 'py_compile', mp],
                               capture_output=True, text=True)
            if c.returncode != 0:
                print('  %-4s ⏭ 跳过(变异体编译不过): %s' % (tag, desc))
                total -= 1
                continue
            r = subprocess.run([PY, '-u', PROBE, mp],
                               capture_output=True, text=True,
                               encoding='utf-8', errors='replace')
            out = r.stdout or ''
            # 探针的失败标记是 "  FAIL xxx"（不是 [FAIL]）
            bad = [ln.strip() for ln in out.splitlines() if ln.strip().startswith('FAIL')]
            if r.returncode != 0 and bad:
                print('  %-4s ✔ 击杀: %s' % (tag, desc))
                print('        被杀断言: %s' % (bad[0][:90] if bad else '?'))
                killed += 1
            elif r.returncode != 0:
                print('  %-4s ✘ 裸崩溃不算击杀: %s' % (tag, desc))
                print('        %s' % (out[-200:].replace('\n', ' ')))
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

# -*- coding: utf-8 -*-
"""r56.75 变异测试：录制/回放抢占的每个修复点都必须可被探针击杀。

纪律：探针支持 argv[1]（主源码）/ argv[2]（拦截器）；变异体与源码同目录；
"被杀" = rc!=0 且 stdout 有 FAIL（裸崩溃不算）。
"""
import io
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
PY = r'C:\Users\YYMY\AppData\Local\Programs\Python\Python314\python.exe'
PROBE = os.path.join(HERE, 'probe_r5675_record_race.py')
SRC_MAIN = os.path.join(ROOT, '日麻记牌器增强版.py')
SRC_IC = os.path.join(ROOT, 'majsoul_interceptor.py')

MN = io.open(SRC_MAIN, encoding='utf-8').read()
IC = io.open(SRC_IC, encoding='utf-8').read()

MUTS = [
    ('M1', 'ic', '乐观置位删除(回到排队等线程的旧口径)',
     IC,
     "        self._rec_kind = 'lobby' if kind == 'lobby' else 'settle'\n"
     "        self._click_recording = True\n"
     "        self._rec_click_count = 0\n",
     "        pass\n"),
    ('M2', 'ic', '回放循环头让位检查删除(回放抢到底)',
     IC,
     "            if getattr(self, '_click_recording', False):\n"
     "                self.match_flow_abort_reason = \"用户开始录制，回放中止让位\"\n"
     "                self._log(\"⏹ 用户开始录制 ⇒ 回放第 %d 步中止（录制优先，\"\n"
     "                          \"不抢页面）\" % (i + 1), \"WARNING\")\n"
     "                break\n",
     ""),
    ('M3', 'ic', '关录制块守卫去掉(回放清掉用户录制态)',
     IC,
     "        if not getattr(self, '_click_recording', False):\n"
     "            try:\n"
     "                self._page.evaluate(\n"
     "                    \"() => { if (window.__mjRecClick) { window.__mjRecClick = false; } }\")\n"
     "            except Exception:\n"
     "                pass\n"
     "            self._click_recording = False\n",
     "        try:\n"
     "            self._page.evaluate(\n"
     "                \"() => { if (window.__mjRecClick) { window.__mjRecClick = false; } }\")\n"
     "        except Exception:\n"
     "            pass\n"
     "        self._click_recording = False\n"),
    ('M4', 'main', '让位豁免删除(用户接手也被计失败)',
     MN,
     "        if '录制' in reason:\n"
     "            auto_diag('回放让位：%s ⇒ 不计失败' % reason, tag='MATCH')\n"
     "            self._update_work_log(\n"
     "                \"ℹ️ 自动流程已让位给录制（\" + reason + \"）—— 录完这遍以录制为准\")\n"
     "            return\n",
     ""),
    ('M5', 'main', '时效校验整段禁用(旧流程继续假阳性)',
     MN,
     "        if clicks and t0 and _flow_ts < t0 - 2.0:\n",
     "        if False:\n"),
    ('M6', 'main', '时效校验方向反转(新流程也被判没生效)',
     MN,
     "        if clicks and t0 and _flow_ts < t0 - 2.0:\n",
     "        if clicks and t0 and _flow_ts > t0 - 2.0:\n"),
]

killed = 0
for tag, which, desc, base, old, new in MUTS:
    src = base
    assert src.count(old) == 1, (tag, src.count(old))
    mut = src.replace(old, new, 1)
    if which == 'ic':
        mp = os.path.join(ROOT, '_mut_r5675_ic.py')
        args = [SRC_MAIN, mp]
    else:
        mp = os.path.join(ROOT, '_mut_r5675_main.py')
        args = [mp, SRC_IC]
    io.open(mp, 'w', encoding='utf-8').write(mut)
    # 变异体必须先能编译（编译都过不了 = 裸崩溃，不算击杀证据）
    c = subprocess.run([PY, '-m', 'py_compile', mp], capture_output=True,
                       text=True, encoding='utf-8', errors='replace')
    if c.returncode != 0:
        print('  %-4s ✘ 变异体编译失败(不算击杀): %s' % (tag, desc))
        print('        %s' % (c.stderr or '')[-200:].replace('\n', ' '))
        os.remove(mp)
        continue
    try:
        r = subprocess.run([PY, '-u', PROBE] + args, capture_output=True,
                           text=True, encoding='utf-8', errors='replace',
                           cwd=ROOT, timeout=180)
        out = r.stdout or ''
        fails = [ln.strip() for ln in out.splitlines()
                 if ln.strip().startswith('[FAIL]')]
        if r.returncode != 0 and fails:
            print('  %-4s ✔ 击杀: %s' % (tag, desc))
            print('        被杀断言: %s' % fails[0][:100])
            killed += 1
        elif r.returncode != 0:
            print('  %-4s ✘ 裸崩溃不算击杀: %s' % (tag, desc))
            print('        %s' % out[-200:].replace('\n', ' '))
        else:
            print('  %-4s ✘ **存活**(断言没覆盖到): %s' % (tag, desc))
    finally:
        if os.path.exists(mp):
            os.remove(mp)

print()
print('变异结果: %d/%d 击杀' % (killed, len(MUTS)))
sys.exit(0 if killed == len(MUTS) else 1)

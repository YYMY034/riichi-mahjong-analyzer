# -*- coding: utf-8 -*-
"""r56.72 变异测试：改坏源码后探针必须挂。

铁律（本轮再次验证过）：
  ① 变异体必须和源码**同目录**（源码 import majsoul_interceptor 等兄弟模块
     按文件自身目录解析；写到 .workbuddy/tmp/ 会 rc=1 + stdout 空，
     看起来像"探针挂了"，实则被误判成"变异存活"）。
  ② 变异后先 py_compile，语法坏掉的变异体不算击杀。
  ③ 被杀必须是**断言失败**（rc=1 且 stderr 含 FAIL），不是崩溃。
"""

import io
import os
import shutil
import subprocess
import sys

ROOT = r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将'
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
PROBE = os.path.join(ROOT, '.workbuddy', 'tools', 'probe_r5672_trate.py')
PY = r'C:\Users\YYMY\AppData\Local\Programs\Python\Python314\python.exe'
PREFIX = '_mut_r5672_'

MUTS = [
    ('M1', '去掉 t_rate 修正（回到过期的 0.38 打折）',
     """            if (prof or {}).get('is_riichi') and not tab.get('is_riichi'):
                _t_rate = 1.0
""",
     """            if False:
                _t_rate = 1.0
""",
     'T1b/T4/T5'),

    ('M2', '条件写反（未立直时反而覆盖成 1.0）',
     """            if (prof or {}).get('is_riichi') and not tab.get('is_riichi'):
                _t_rate = 1.0
""",
     """            if not (prof or {}).get('is_riichi') and not tab.get('is_riichi'):
                _t_rate = 1.0
""",
     'T2'),

    ('M3', '去掉 tab.is_riichi 检查（表说立直时也强改，无实际差异→应存活）',
     """            if (prof or {}).get('is_riichi') and not tab.get('is_riichi'):
                _t_rate = 1.0
""",
     """            if (prof or {}).get('is_riichi'):
                _t_rate = 1.0
""",
     '（预期存活：语义等价，1.0→1.0）'),

    ('M4', 't_rate 乘而不用（写成 += 0 之外还翻倍）',
     """            return min(0.98, p_cond * _t_rate)
""",
     """            return min(0.98, p_cond * _t_rate * 2.0)
""",
     'T1b/T2/T3/T4/T5b/T5c'),

    ('M5', '空 p_ron 判定去掉（r54.4 口径破坏）',
     """            if not tab.get('p_ron'):
                return None
""",
     """            if tab.get('p_ron') is None and False:
                return None
""",
     'T6b'),

    ('M6', '用立直实况覆盖整张表的 is_riichi（进而影响 t_rate 之外的东西）',
     """            _t_rate = float(tab.get('t_rate', 1.0))
""",
     """            _t_rate = 1.0 if (prof or {}).get('is_riichi') else 0.0
""",
     'T2/T5c'),
]


def run_probe(path):
    """必须把变异体路径喂给探针 —— 否则探针仍 import 原文件，
    所有变异都会"存活"（本文件首跑 0/6 的真凶）。"""
    env = dict(os.environ, PYTHONIOENCODING='utf-8')
    p = subprocess.run([PY, '-u', PROBE, path], cwd=ROOT, env=env,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       timeout=180)
    return (p.returncode,
            p.stdout.decode('utf-8', 'replace'),
            p.stderr.decode('utf-8', 'replace'))


def main():
    with io.open(SRC, encoding='utf-8') as f:
        base = f.read()

    print('=' * 68)
    print('基线（原始源码）')
    rc, out, err = run_probe(SRC)
    ok = '10/10 通过' in out
    print('  rc=%d  10/10=%s' % (rc, ok))
    if not ok:
        print(out[-1500:])
        print(err[-800:])
        print('!! 基线不通过，变异测试无意义')
        return 1

    made = []
    killed = 0
    try:
        for tag, desc, old, new, exp in MUTS:
            if base.count(old) != 1:
                print('\n[%s] 定位失败：命中 %d 次（应为 1）' % (tag, base.count(old)))
                continue
            mut = base.replace(old, new)
            # 变异体必须与源码同目录（铁律①）
            mpath = os.path.join(ROOT, PREFIX + tag + '.py')
            with io.open(mpath, 'w', encoding='utf-8') as f:
                f.write(mut)
            made.append(mpath)

            # 铁律②：先确认语法合法
            cp = subprocess.run([PY, '-m', 'py_compile', mpath], cwd=ROOT,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            if cp.returncode != 0:
                print('\n[%s] %s' % (tag, desc))
                print('   !! 变异体语法非法（py_compile 失败），不计入击杀')
                print('   ' + cp.stderr.decode('utf-8', 'replace')[:400])
                continue

            rc, out, err = run_probe(mpath)
            # 铁律③：必须看到 FAIL 行才算断言失败；空 stdout + rc!=0 = 崩溃
            fails = [ln.strip() for ln in out.splitlines() if '[FAIL]' in ln]
            crashed = (rc != 0 and not fails)
            if fails and rc != 0:
                killed += 1
                print('\n[%s] %s' % (tag, desc))
                print('   KILLED  预期 %s' % exp)
                for ln in fails[:3]:
                    print('     %s' % ln)
            elif crashed:
                print('\n[%s] %s' % (tag, desc))
                print('   !! 探针崩溃（不是断言失败），不计入击杀')
                print('   stderr: ' + err[-500:].replace('\n', ' | '))
            else:
                print('\n[%s] %s' % (tag, desc))
                print('   SURVIVED  预期 %s  ⇒ %s'
                      % (exp, '语义等价，符合预期'
                         if '预期存活' in exp else '**模型有漏洞**'))
    finally:
        for p in made:
            try:
                os.remove(p)
            except OSError:
                pass
        for p in made:
            for suffix in ('c', 'pyc'):
                try:
                    os.remove(p + suffix)
                except OSError:
                    pass

    print('\n' + '=' * 68)
    print('击杀 %d / %d（M3 为语义等价，预期存活）' % (killed, len(MUTS)))
    return 0


if __name__ == '__main__':
    sys.exit(main())

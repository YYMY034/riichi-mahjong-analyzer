# -*- coding: utf-8 -*-
"""【r56.96 变异测试】验证 probe_r5696_tenpai_table.py 的杀伤力

 M1  表数值抄错（1副露5巡手切2 19.88 -> 12.0）⇒ A1 必 FAIL
 M2  副露 0/4 不再返回 None（返回 0.0）⇒ B1/B2 必 FAIL
 M3  巡目 clamp 去掉 ⇒ B3/B4 必 FAIL
 M4  手切 clamp 去掉 ⇒ B5/B6 必 FAIL
 M5  显示层阈值 30 改成 0（噪音也标）⇒ D2 必 FAIL
 M6  立直者也不加判断（去掉 else 分支）⇒ D3 必 FAIL
"""
import io
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
PROBE = os.path.join(ROOT, '.workbuddy', 'tools',
                     'probe_r5696_tenpai_table.py')
PY = 'C:/Users/YYMY/AppData/Local/Programs/Python/Python314/python.exe'
SRC_TXT = io.open(SRC, encoding='utf-8').read()

MUTANTS = [
    ('M1 表数值抄错',
     """            [8.56, 14.42, 19.88, 25.19, 31.25],""",
     """            [8.56, 14.42, 12.00, 25.19, 31.25],"""),
    ('M2 副露 0/4 返回 0.0 而非 None',
     """            tab = cls._AKAGI_TENPAI.get(m)
            if not tab:
                return None""",
     """            tab = cls._AKAGI_TENPAI.get(m)
            if not tab:
                return 0.0"""),
    ('M3 巡目 clamp 去掉',
     """            t = max(1, min(len(tab) - 1, int(turn or 1)))""",
     """            t = int(turn or 1)"""),
    ('M4 手切 clamp 去掉',
     """            d = max(0, min(len(row) - 1, int(tedashi or 0)))""",
     """            d = int(tedashi or 0)"""),
    ('M5 显示阈值 30 -> 0（噪音也标）',
     """                    if _tp is not None and _tp >= 30.0:""",
     """                    if _tp is not None and _tp >= 0.0:"""),
    ('M6 立直者也加听牌率',
     """            if prof.get('is_riichi'):
                cn += '[已立直]'
            else:""",
     """            if prof.get('is_riichi'):
                cn += '[已立直]'
            if True:"""),
]


def run_probe(main_py):
    env = dict(os.environ)
    env['PYTHONIOENCODING'] = 'utf-8'
    return subprocess.run([PY, PROBE, main_py], capture_output=True,
                          text=True, encoding='utf-8', errors='replace',
                          env=env, timeout=420)


def main():
    probe_txt = io.open(PROBE, encoding='utf-8').read()
    if 'sys.argv[1]' not in probe_txt:
        print('!! 探针不支持 argv[1]')
        return 2
    killed = 0
    for name, old, new in MUTANTS:
        cnt = SRC_TXT.count(old)
        if cnt != 1:
            print('!! [%s] 锚点匹配 %d 次' % (name, cnt))
            continue
        tmp = tempfile.mkdtemp(prefix='mut_r5696_')
        dst = os.path.join(tmp, '日麻记牌器增强版.py')
        shutil.copy(SRC, dst)
        txt = io.open(dst, encoding='utf-8').read().replace(old, new, 1)
        io.open(dst, 'w', encoding='utf-8').write(txt)
        import ast
        try:
            ast.parse(txt)
        except SyntaxError as e:
            print('!! [%s] 语法错误 %s' % (name, e))
            shutil.rmtree(tmp, ignore_errors=True)
            continue
        p = run_probe(dst)
        out = p.stdout or ''
        if ('FAIL' in out) and (p.returncode != 0):
            killed += 1
            fails = [l.strip() for l in out.splitlines() if 'FAIL' in l]
            print('  KILLED %-28s %s' % (name, '; '.join(fails[:2])))
        else:
            print('  SURVIVED %-28s rc=%d' % (name, p.returncode))
            print('    stdout尾: ' + (out[-200:].replace('\n', '\n    ')))
            print('    stderr尾: ' + ((p.stderr or '')[-400:].replace(
                '\n', '\n    ')))
        shutil.rmtree(tmp, ignore_errors=True)
    print('\n===== 变异结果：%d/%d 被杀 =====' % (killed, len(MUTANTS)))
    return 0 if killed == len(MUTANTS) else 1


if __name__ == '__main__':
    sys.exit(main())

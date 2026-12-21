# -*- coding: utf-8 -*-
"""【r56.95 变异测试】验证 probe_r5695_agari_table.py 的杀伤力

 M1  表数值抄错（无筋5 四枚 31.0 -> 25.0）⇒ A1/C2 必 FAIL
 M2  牌型判定用**对手现物**口径（把自家河换成空）⇒ B2/B3 必 FAIL
 M3  Suji19 空档不退化（返回 0）⇒ C4 必 FAIL
 M4  振听分支删掉（按牌型算）⇒ C7/C8 必 FAIL
 M5  两面折扣删掉 ⇒ D2 必 FAIL
 M6  宝牌乘数删掉 ⇒ C9 必 FAIL
 M7  复合公式写成直接相加（丢掉 -r1*r2/100）⇒ D2/D4 必 FAIL
 M8  立直链 ⑨ 退回只看枚数 ⇒ E2 必 FAIL
"""
import io
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
PROBE = os.path.join(ROOT, '.workbuddy', 'tools', 'probe_r5695_agari_table.py')
PY = 'C:/Users/YYMY/AppData/Local/Programs/Python/Python314/python.exe'
SRC_TXT = io.open(SRC, encoding='utf-8').read()

MUTANTS = [
    ('M1 表数值抄错 无筋5四枚',
     """        0: [0.0, 11.8, 20.3, 26.7, 31.0],    # 无筋5""",
     """        0: [0.0, 11.8, 20.3, 26.7, 25.0],    # 无筋5"""),
    ('M2 和率判筋误用对手口径',
     """            if v in (1, 9):
                need = [v + 3 if v == 1 else v - 3]
                return 10 if all(n in gb for n in need) else 4""",
     """            if v in (1, 9):
                return 4"""),
    ('M3 Suji19 空档不退化',
     """            if r <= 0 and left > 0:
                # 原表该档无数据（Suji19 的 4 枚档）⇒ 退到最后一档有值的
                for _i in range(left - 1, -1, -1):
                    if arr[_i] > 0:
                        r = arr[_i]
                        break""",
     """            pass"""),
    ('M4 振听分支删掉',
     """            if is_furiten:
                # 每摸一次 5.9%，多次复合：r = r + 5.9 - r*5.9/100
                r = 0.0
                for _ in range(left):
                    r = r + cls._AKAGI_FURITEN_BASE \\
                        - r * cls._AKAGI_FURITEN_BASE / 100.0
                return r""",
     """            if False:
                return 0.0"""),
    ('M5 两面折扣删掉',
     """                        total *= self._AKAGI_RYANMEN_MULTI""",
     """                        total *= 1.0"""),
    ('M6 宝牌乘数删掉',
     """            return r * (cls._AKAGI_NUMBER_DORA_MULTI if is_dora else 1.0)""",
     """            return r * 1.0"""),
    ('M7 复合公式直接相加',
     """            for _r, _wt in _rates:
                total = total + _r - total * _r / 100.0""",
     """            for _r, _wt in _rates:
                total = total + _r"""),
    ('M8 立直链 ⑨ 退回只看枚数',
     """        _bad_shape = False
        if _ar > 0:
            _bad_shape = (_ar < 15.0 and wc <= 6)
        else:
            _bad_shape = (wc <= 4)""",
     """        _bad_shape = (wc <= 4)"""),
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
        tmp = tempfile.mkdtemp(prefix='mut_r5695_')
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
            print('  KILLED %-30s %s' % (name, '; '.join(fails[:2])))
        else:
            print('  SURVIVED %-30s rc=%d' % (name, p.returncode))
            print('    stdout尾: ' + (out[-200:].replace('\n', '\n    ')))
            print('    stderr尾: ' + ((p.stderr or '')[-400:].replace(
                '\n', '\n    ')))
        shutil.rmtree(tmp, ignore_errors=True)
    print('\n===== 变异结果：%d/%d 被杀 =====' % (killed, len(MUTANTS)))
    return 0 if killed == len(MUTANTS) else 1


if __name__ == '__main__':
    sys.exit(main())

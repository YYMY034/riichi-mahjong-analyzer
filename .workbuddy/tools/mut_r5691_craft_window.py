# -*- coding: utf-8 -*-
"""【r56.91 变异测试】验证 probe_r5691_craft_window.py 的杀伤力

用户 2026-10-24 拍板："无役不一定要立直，只要程序能有更好出路"
（原 r56.87"无役即立"作废）。

变异体（每个都必须让探针 FAIL —— rc!=0 且 stdout 有 FAIL）：
 M1  craft 识别恒关闭（_riichi_craft_window 直接 return None）
     ⇒ A1/A2/B1 必 FAIL
 M2  ⑥ 分支忽略 craft（判了 craft 也不改判，仍走 ✅推荐立直）
     ⇒ B1/B2 必 FAIL
 M3  ty 判据放宽到"幺九<=2 就算"（不看 potential 的 断幺九(接近)）
     ⇒ A5 必 FAIL（幺九=3 的对照被误开窗）
 M4  牌山 guard 删掉（tl=20 也开窗）⇒ A3/B2/C3 必 FAIL
 M5  定向覆盖删掉（craft_promote 不再提 Top1）⇒ C1/C1b 必 FAIL
 M6  craft_term 不接进总分（做牌方向分失效）⇒ 结构性断言 D5 必 FAIL
"""
import io
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
PROBE = os.path.join(ROOT, '.workbuddy', 'tools', 'probe_r5691_craft_window.py')
PY = 'C:/Users/YYMY/AppData/Local/Programs/Python/Python314/python.exe'
SRC_TXT = io.open(SRC, encoding='utf-8').read()

MUTANTS = [
    ('M1 craft 识别恒关闭',
     """        try:
            if is_open_hand:
                # 副露手不能立直 ⇒ 不存在"为立直做牌"的选项（断幺九/役牌
                # 由副露裁决链自己管）。big 路线副露手也走不到这里（② 已拦）。
                return None""",
     """        try:
            if True:
                return None
            if is_open_hand:
                return None"""),
    ('M2 ⑥ 分支忽略 craft',
     """            if _craft:
                out['state'] = 'craft'
                out['verdict'] = '⚠️先做一手（不急着立直）'""",
     """            if False:
                out['state'] = 'craft'
                out['verdict'] = '⚠️先做一手（不急着立直）'"""),
    ('M3 ty 判据放宽到幺九<=3（不看 potential 口径）',
     """            if (_bp >= 4.0 and _broutes):
                _kinds.append('big')
            if not _kinds:
                return None""",
     """            if (_bp >= 4.0 and _broutes):
                _kinds.append('big')
            if _yao <= 3:
                _kinds.append('ty')
            if not _kinds:
                return None"""),
    ('M4 牌山 guard 删掉',
     """            _min = 34 if 'big' in _kinds else 26
            if tiles_left and tiles_left < _min:
                return None""",
     """            _min = 34 if 'big' in _kinds else 26
            if False:
                return None"""),
    ('M5 定向覆盖删掉',
     """                results.remove(_pick)
                results.insert(0, _pick)
                _pick['craft_promote'] = True""",
     """                pass"""),
    ('M6 craft_term 不接进总分',
     """                craft_term +                   # 【r56.91】做牌窗口方向分（幺九/役牌对）""",
     """                0.0 * craft_term +             # 【r56.91】做牌窗口方向分（幺九/役牌对）"""),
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
        print('!! 探针不支持 argv[1]，先改探针')
        return 2
    killed = 0
    for name, old, new in MUTANTS:
        cnt = SRC_TXT.count(old)
        if cnt != 1:
            print('!! [%s] 锚点匹配 %d 次（必须恰好 1 次）' % (name, cnt))
            continue
        tmp = tempfile.mkdtemp(prefix='mut_r5691_')
        dst = os.path.join(tmp, '日麻记牌器增强版.py')
        # 变异体必须与源码同目录（同目录的相对 import 才成立）
        shutil.copy(SRC, dst)
        txt = io.open(dst, encoding='utf-8').read().replace(old, new, 1)
        io.open(dst, 'w', encoding='utf-8').write(txt)
        import ast
        try:
            ast.parse(txt)
        except SyntaxError as e:
            print('!! [%s] 变异体语法错误 %s' % (name, e))
            shutil.rmtree(tmp, ignore_errors=True)
            continue
        p = run_probe(dst)
        out = p.stdout or ''
        if ('FAIL' in out) and (p.returncode != 0):
            killed += 1
            fails = [l.strip() for l in out.splitlines() if 'FAIL' in l]
            print('  KILLED %-32s %s' % (name, '; '.join(fails[:2])))
        else:
            print('  SURVIVED %-32s rc=%d' % (name, p.returncode))
            print('    stdout尾: ' + (out[-200:].replace('\n', '\n    ')))
            print('    stderr尾: ' + ((p.stderr or '')[-500:].replace('\n', '\n    ')))
        shutil.rmtree(tmp, ignore_errors=True)
    print('\n===== 变异结果：%d/%d 被杀 =====' % (killed, len(MUTANTS)))
    return 0 if killed == len(MUTANTS) else 1


if __name__ == '__main__':
    sys.exit(main())

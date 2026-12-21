# -*- coding: utf-8 -*-
"""r56.87 变异测试：验证 ⑥.5/⑥.5b 降级 + ⑤.5 十三张闸门的新断言真能杀死变异体

变异体必须与源码同目录；"被杀"必须是断言 FAIL（rc!=0 且 stdout 有 FAIL），
裸崩溃不算。每个变异跑完立即恢复源码，最后校验源码与备份逐字节一致。
"""
import io
import os
import shutil
import subprocess
import sys

SRC = '日麻记牌器增强版.py'
BAK = '.workbuddy/tmp/mut_r5687_src.bak'
# Windows 下 subprocess 的 executable 必须用 Windows 路径（不能是 /c/...）
PY = r'C:\Users\YYMY\AppData\Local\Programs\Python\Python314\python.exe'

P_R5647 = '.workbuddy/tmp/probe_r5647_riichi_dealin.py'
P_R5676 = '.workbuddy/tools/probe_r5676_p03.py'
P_R5685 = '.workbuddy/tools/probe_r5685_riichi_bai.py'

MUTS = [
    ('M1 ⑥.5 降级改回"拦截+return"',
     """        if _dmax >= 7:
            out['danger_flag'] = True
            out['reasons'].append(
                f"⚠️ 宣言牌 {dtile} 危险度 {_dmax}/10（{_dname or '某家'}）"
                f"—— 这一张打出去有被荣和的风险；按当前口径"
                f"（自动出牌开启 ⇒ 由程序自己决定）照常评估，"
                f"危险只告知、不拦截")""",
     """        if _dmax >= 7:
            out['state'] = 'dangerous_discard'
            out['verdict'] = '⚠️谨慎立直'
            out['danger_flag'] = True
            out['reasons'].append(
                f"⚠️ 宣言牌 {dtile} 危险度 {_dmax}/10（{_dname or '某家'}）"
                f"—— 这一张打出去有被荣和的风险；按当前口径"
                f"（自动出牌开启 ⇒ 由程序自己决定）照常评估，"
                f"危险只告知、不拦截")
            return out"""),

    ('M2 删掉 ⑤.5 十三张闸门（回到马后炮 ✅）',
     """        if dtile is None:
            out['state'] = 'window_closed'
            out['verdict'] = '📌本手不能立直'
            out['reasons'].append(
                "立直必须在摸牌后、出牌前一并宣告；现在手牌只有 13 张"
                "（这一手已经出过牌、或还没摸牌），没有可打的宣言牌，"
                "立直窗口已关 —— 按推荐的那张正常打即可")
            return out

""",
     ''),

    ('M3 删掉 ⑥.5b 的 danger_flag 赋值',
     """        if _wrk == 0:
            out['danger_flag'] = True
            _wtag =""",
     """        if _wrk == 0:
            _wtag ="""),

    ('M4 ⑥.5 彻底不再提示（阈值永假）',
     '        if _dmax >= 7:',
     '        if False and _dmax >= 7:'),
]


def run(probe):
    env = dict(os.environ)
    env['PYTHONIOENCODING'] = 'utf-8'
    try:
        p = subprocess.run([PY, probe], capture_output=True, timeout=300,
                           env=env, cwd='.')
        out = p.stdout + p.stderr
        if isinstance(out, bytes):
            out = out.decode('utf-8', 'replace')
        return p.returncode, out
    except subprocess.TimeoutExpired:
        return 99, 'TIMEOUT'


def main():
    orig = io.open(SRC, encoding='utf-8').read()
    shutil.copy2(SRC, BAK)
    print('备份 ->', BAK, '(%d 字节)' % len(orig))
    results = []
    try:
        for name, old, new in MUTS:
            if old not in orig:
                results.append((name, 'SETUP-FAIL', 'old_string 未找到'))
                print('  [SETUP-FAIL] %s' % name)
                continue
            io.open(SRC, 'w', encoding='utf-8', newline='').write(
                orig.replace(old, new, 1))
            killed_by = []
            rc0 = None
            for probe in (P_R5647, P_R5676, P_R5685):
                rc, out = run(probe)
                if rc0 is None:
                    rc0 = rc
                if rc != 0 and 'FAIL' in out:
                    killed_by.append(os.path.basename(probe))
            # 恢复
            shutil.copy2(BAK, SRC)
            if killed_by:
                results.append((name, 'KILLED', ','.join(killed_by)))
                print('  [KILLED]    %-42s by %s' % (name, ','.join(killed_by)))
            else:
                results.append((name, 'SURVIVED', '三个探针全过'))
                print('  [SURVIVED]  %-42s 三个探针全过' % name)
    finally:
        shutil.copy2(BAK, SRC)

    now = io.open(SRC, encoding='utf-8').read()
    same = (now == orig)
    print()
    print('源码已恢复且与原始逐字节一致:', same)
    killed = sum(1 for _, s, _ in results if s == 'KILLED')
    print('变异结果: %d/%d 被杀' % (killed, len(MUTS)))
    if not same:
        print('!! 源码未正确恢复，请从备份手动还原 !!')
        return 2
    return 0 if killed == len(MUTS) else 1


if __name__ == '__main__':
    sys.exit(main())

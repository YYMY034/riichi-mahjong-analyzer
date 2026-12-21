# -*- coding: utf-8 -*-
"""【r57.0 变异测试】验证 probe_r5693_akagi_table.py 的杀伤力

变异体（每个都必须让探针 FAIL —— rc!=0 且 stdout 有 FAIL）：
 M1  表数值抄错（turn9 NoSuji5 12.8 -> 8.2）⇒ A1/D1 必 FAIL
 M2  巡目 clamp 去掉 ⇒ B2/B2b 必 FAIL
 M2b clamp 上限改回 18 ⇒ B3/D5b 必 FAIL
 M3  筋判定 ±3 退回 ±1（1/2/3 那一侧）⇒ C2a/C2d 必 FAIL
 M4  字牌役牌判定关掉（全按客风）⇒ C4a/D7 必 FAIL
 M4b HTT 役/客两行对调 ⇒ C4a/C4e 必 FAIL
 M5  多对手取 min 而不是 max（一炮就完）⇒ D2 必 FAIL
 M6  宝牌乘数删掉 ⇒ D4 必 FAIL
 M7  兜底判据改成无条件覆盖（danger_score < 6 -> True）⇒ E1 必 FAIL
 M8  5断⇒37安牌筋 规则删掉 ⇒ D9 必 FAIL
 M9  1/9 壁零化 规则删掉 ⇒ D10 必 FAIL
 M10 现物不归零 ⇒ C5/D3 必 FAIL
 M11 left34 忽略可见牌（恒 4）⇒ D9 必 FAIL

夹具纪律：变异体与探针都支持 argv[1]；"被杀"= rc!=0 且 stdout 有 FAIL；
变异脚本必须打印 stderr 尾（否则崩溃被吞成"rc=1 无输出"）。
"""
import ast
import io
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
PROBE = os.path.join(ROOT, '.workbuddy', 'tools', 'probe_r5693_akagi_table.py')
PY = 'C:/Users/YYMY/AppData/Local/Programs/Python/Python314/python.exe'
SRC_TXT = io.open(SRC, encoding='utf-8').read()

MUTANTS = [
    ('M1 表数值抄错 turn9 NoSuji5',
     """        9: [12.8, 13.1, 9.5, 8.6, 7.4, 7.4, 7.2, 7.9, 5.5, 3.9, 1.8, 2.2,""",
     """        9: [8.2, 13.1, 9.5, 8.6, 7.4, 7.4, 7.2, 7.9, 5.5, 3.9, 1.8, 2.2,"""),
    ('M2 巡目 clamp 去掉',
     """        t = max(1, min(19, int(turn or 1)))""",
     """        t = int(turn or 1)"""),
    ('M2b clamp 上限改回 18',
     """        t = max(1, min(19, int(turn or 1)))""",
     """        t = max(1, min(18, int(turn or 1)))"""),
    ('M3 筋判定 ±3 退回 ±1（1/2/3 侧）',
     """                col = row[low27[_si * 9 + j + 3]]""",
     """                col = row[low27[_si * 9 + j + 1]]"""),
    ('M4 字牌役牌判定关掉（全按客风）',
     """                yakuhai = (v >= 5) or (v == round_wind) or (v == player_wind)""",
     """                yakuhai = False"""),
    ('M4b HTT 役/客两行对调',
     """                return cls._AKAGI_HTT[1 if yakuhai else 0][idx], False""",
     """                return cls._AKAGI_HTT[0 if yakuhai else 1][idx], False"""),
    ('M5 多对手取 min 而非 max',
     """                if best is None or _rate > best:
                    best = _rate""",
     """                if best is None or _rate < best:
                    best = _rate"""),
    ('M6 宝牌乘数删掉',
     """                    _rate = _row[_tt]
                    if tile in _dora:
                        _rate *= self._AKAGI_DORA_MULTI[_tt] ** _dora[tile]""",
     """                    _rate = _row[_tt]
                    if False:
                        _rate *= self._AKAGI_DORA_MULTI[_tt] ** _dora[tile]"""),
    ('M7 兜底无条件覆盖引擎判断',
     """                if danger_score < 6:
                    _ak = self._akagi_deal_in_rate(tile)""",
     """                if True:
                    _ak = self._akagi_deal_in_rate(tile)"""),
    ('M8 5断⇒37安牌筋 规则删掉',
     """                        if _v in (3, 7) and _left34[_si * 9 + 4] == 0:""",
     """                        if False and _v in (3, 7) and _left34[_si * 9 + 4] == 0:"""),
    ('M9 1/9 壁零化 规则删掉',
     """                        elif _left34[_si * 9 + _v - 1] == 0 and (""",
     """                        elif False and _left34[_si * 9 + _v - 1] == 0 and ("""),
    ('M10 现物不归零',
     """            if tile in (opp_genbutsu or ()):
                return None, True          # 现物：风险 0""",
     """            if False and tile in (opp_genbutsu or ()):
                return None, True          # 现物：风险 0"""),
    ('M11 left34 忽略可见牌（恒 4）',
     """                _left34 = [max(0, 4 - c) for c in self._akagi_visible34(my_pos)]""",
     """                _left34 = [4] * 34"""),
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
        tmp = tempfile.mkdtemp(prefix='mut_r570_')
        dst = os.path.join(tmp, '日麻记牌器增强版.py')
        shutil.copy(SRC, dst)
        txt = io.open(dst, encoding='utf-8').read().replace(old, new, 1)
        io.open(dst, 'w', encoding='utf-8').write(txt)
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
            print('  KILLED %-28s %s' % (name, '; '.join(fails[:2])))
        else:
            print('  SURVIVED %-28s rc=%d' % (name, p.returncode))
            print('    stdout尾: ' + (out[-200:].replace('\n', '\n    ')))
            print('    stderr尾: ' + ((p.stderr or '')[-500:].replace(
                '\n', '\n    ')))
        shutil.rmtree(tmp, ignore_errors=True)
    print('\n===== 变异结果：%d/%d 被杀 =====' % (killed, len(MUTANTS)))
    return 0 if killed == len(MUTANTS) else 1


if __name__ == '__main__':
    sys.exit(main())

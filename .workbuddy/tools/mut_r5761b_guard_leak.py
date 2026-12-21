# -*- coding: utf-8 -*-
"""r57.61b 变异测试：`_guard_leak_reason`（守门漏判归因，纯函数）。

纪律（踩过十三次，逐条照做）
----------------------------
  ① 变异体落**项目根**（否则 import 失败 = ModuleNotFoundError = 假杀）
  ② 「被杀」必须是 **exit!=0 + 输出里没有 Traceback + 有 FAIL 行**
     —— 异常也是 exit!=0，但那说明变异体自己崩了，不是断言抓到
  ③ 每个 old 串必须**恰好出现一次**，否则变异打在别处
  ④ 变异体必须**改语义**，不能只改等价写法（等价突变杀不死 = 自欺）

变异清单（按「归因结论会不会骗人」排）
--------------------------------------
  会骗人 = 把"被下游抬回"报成"有意豁免/合理"，或反过来漏报。
"""
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
PY = sys.executable
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
PROBE = os.path.join(HERE, 'probe_r5761b_guard_leak.py')

MUTANTS = [
    # ---- 归因分类（最危险的一类：结论说反了）----
    ('M01 keep 分支失效（有意豁免被报成 bug ⇒ 下轮去修不该修的）',
     "        if keep_ids and id(results[0]) in keep_ids:\n"
     "            return ('keep', _td, _mn)",
     "        if False:\n"
     "            return ('keep', _td, _mn)"),

    ('M02 alldead 分支失效（真没安全牌被报成"下游抬回"）',
     "        if _mn >= thr:\n"
     "            return ('alldead', _td, _mn)",
     "        if False:\n"
     "            return ('alldead', _td, _mn)"),

    ('M03 downstream 报成 alldead（要修的那类被洗白成"合理"）',
     "        return ('downstream', _td, _mn)",
     "        return ('alldead', _td, _mn)"),

    ('M04 keep/alldead 优先级反了（全超线时错报 keep）',
     "        if keep_ids and id(results[0]) in keep_ids:\n"
     "            return ('keep', _td, _mn)\n"
     "        if _mn >= thr:\n"
     "            return ('alldead', _td, _mn)",
     "        if _mn >= thr:\n"
     "            return ('alldead', _td, _mn)\n"
     "        if keep_ids and id(results[0]) in keep_ids:\n"
     "            return ('keep', _td, _mn)"),

    ('M05 豁免集判断用 any（Top1 没被豁免也报 keep ⇒ 漏报源头）',
     "        if keep_ids and id(results[0]) in keep_ids:",
     "        if keep_ids and any(id(x) in keep_ids for x in results):"),

    # ---- 口径（守门同口径，改了就报错对象）----
    ('M06 用 danger_score 代替 _danger_of_result（丢掉非立直对手 opp_danger）',
     "            _td = int(_G._danger_of_result(results[0], riichi_now) or 0)",
     "            _td = int(results[0].get('danger_score', 0) or 0)"),

    ('M07 "最安全候选"取 max 而不是 min（数字自相矛盾）',
     "            if _mn is None or _d < _mn:",
     "            if _mn is None or _d > _mn:"),

    # ---- 触发条件（该报不报 / 不该报乱报）----
    ('M08 低于阈值也报警（把守门生效的手全污成漏）',
     "        if _td < thr:\n            return None",
     "        if False:\n            return None"),

    ('M09 阈值 0 不再短路（守门未启用也报警）',
     "        if thr <= 0:\n            return None",
     "        if False:\n            return None"),

    # ---- 接线（算了不告诉你 == 没算）----
    ('M10 调用点 tag 改名（日志筛不到 ⇒ 等于没埋点）',
     "}.get(_lk_rsn, _lk_rsn))," + chr(10)
     + "                    tag='GUARD')",
     "}.get(_lk_rsn, _lk_rsn))," + chr(10)
     + "                    tag='GUARDX')"),
]


def main():
    with open(SRC, 'r', encoding='utf-8') as f:
        base_src = f.read()

    print('=' * 78)
    print('r57.61b 变异测试 —— %d 个变异体' % len(MUTANTS))
    print('=' * 78)

    killed, survived, broken = [], [], []
    for name, old, new in MUTANTS:
        _n = base_src.count(old)
        if _n != 1:
            print('  [SKIP] %s —— old 串出现 %d 次（必须恰好 1 次）' % (name, _n))
            broken.append(name + ' (old 串不唯一)')
            continue

        mut_path = os.path.join(ROOT, '_mut_r5761b_tmp.py')
        with open(mut_path, 'w', encoding='utf-8') as f:
            f.write(base_src.replace(old, new))

        try:
            r = subprocess.run(
                [PY, PROBE, '_mut_r5761b_tmp.py'],
                cwd=ROOT, capture_output=True, text=True,
                encoding='utf-8', errors='replace', timeout=600,
                env=dict(os.environ, PYTHONIOENCODING='utf-8'))
            out = (r.stdout or '') + (r.stderr or '')
            rc = r.returncode
        except subprocess.TimeoutExpired:
            killed.append(name + ' (超时)')
            print('  [KILL] %s —— 超时（也算被杀，但需人工确认）' % name)
            continue
        finally:
            try:
                os.remove(mut_path)
            except OSError:
                pass

        has_tb = 'Traceback' in out
        fails = re.findall(r'^\s*FAIL\s+(\S+)', out, re.M)
        if has_tb:
            broken.append(name + ' (Traceback — 变异体自己崩了，不算真杀)')
            print('  FAIL %s —— 出现 Traceback，判定无效' % name)
            for ln in out.splitlines():
                if 'Error' in ln or 'error' in ln:
                    print('         %s' % ln.strip()[:110])
                    break
        elif rc != 0 and fails:
            killed.append(name)
            print('  PASS %s —— 被 %d 条断言抓住（%s）'
                  % (name, len(fails), ', '.join(fails[:4])))
        elif rc != 0 and not fails:
            broken.append(name + ' (exit!=0 但无 FAIL 行)')
            print('  FAIL %s —— exit=%d 但没有 FAIL 行' % (name, rc))
        else:
            survived.append(name)
            print('  FAIL %s —— ★没杀掉，探针有洞★' % name)

    print('\n' + '=' * 78)
    print('KILL %d / ALIVE %d / BAD %d   (共 %d)'
          % (len(killed), len(survived), len(broken), len(MUTANTS)))
    if survived:
        print('\n存活（必须补断言）：')
        for s in survived:
            print('  · %s' % s)
    if broken:
        print('\n无效（需人工看）：')
        for b in broken:
            print('  · %s' % b)
    print('=' * 78)

    if survived or broken:
        sys.exit(1)


if __name__ == '__main__':
    main()

# -*- coding: utf-8 -*-
"""r57.63 变异测试：证明 `probe_r5763_ladder_judge.py` 真能抓住裁判回归。

★为什么必须做★ 项目里已经有十一次教训指向同一件事：
    "没做变异测试的断言等于没写"。
    全绿的探针只证明「代码按设计工作」，不证明「设计有用」；
    但如果连变异体都杀不掉，那探针连"代码按设计工作"都没证到。

★变异体放哪★ 必须放在 `.workbuddy/tools/`（**和被测模块同目录**）。
    原因是 `bb_ladder` 靠同目录 `bb_sim2` / `bb_selfplay` 解析；
    放到项目根会 ModuleNotFoundError ⇒ 探针 exit=1 但一条断言都没跑，
    那是**假杀**（项目纪律 ⑩，r57.57 实测踩过）。

闸门（三条同时满足才算"被杀"）：
  ① 探针 exit != 0
  ② 输出里**没有 Traceback**（防"崩了"冒充"断言红了"）
  ③ 输出里出现 FAIL 行，且**至少一条 EXPECT 片段**出现在该 FAIL 行里

用法：python mut_r5763_ladder_judge.py
"""
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, 'bb_ladder.py')
PROBE = os.path.join(HERE, 'probe_r5763_ladder_judge.py')
MUT = os.path.join(HERE, '_mut_bb_ladder.py')
PY = sys.executable

# (变异名, 原文, 替换文, 期望出现在 FAIL 行的断言片段, 说明)
MUTANTS = [
    ('M1_ev_ok_回到只看点数',
     "    ev_ok = (c['d_ev'] >= margin) and (c['t_ev'] >= min_t)",
     "    ev_ok = c['d_ev'] >= margin",
     ['D3'],
     '旧判据的精确复刻：只比点数，不看 t'),

    ('M2_样本不够也放行',
     "    if not enough and min_t > 0:",
     "    if False and min_t > 0:",
     ['D5'],
     '去掉"样本不足 ⇒ 不许晋级"这一闸'),

    ('M3_enough_不看MDE',
     "    enough = (c['n_pairs'] >= min_seeds) and (c['mde'] <= target)",
     "    enough = (c['n_pairs'] >= min_seeds)",
     ['D1b'],
     '只看局数不看分辨率 ⇒ 6 局噪声被当成"样本够"'),

    ('M4_target_去掉下限',
     "    target = max(100.0, abs(c['d_ev']))",
     "    target = abs(c['d_ev'])",
     ['D3'],
     '去掉 100 点下限 ⇒ 效应越小越"容易够"，逻辑反了'),

    ('M5_CI含0也算过',
     "    ci_ok = c_lo > 0.0",
     "    ci_ok = c_lo >= 0.0",
     ['D4'],
     '区间下界恰 0 时放过'),

    ('M6_mde少算功效项',
     "    return (2.0 + 0.84) * se",
     "    return 2.0 * se",
     ['B1'],
     '只算 α 不算功效 80% ⇒ MDE 偏小 30%'),

    ('M7_和了率阈值归零',
     "    win_ok = cm['win_rate'] >= bm['win_rate'] - 0.05",
     "    win_ok = cm['win_rate'] >= bm['win_rate'] - 0.0",
     ['D6'],
     '任何和了率下降都否决'),

    ('M8_passed丢掉软否决',
     "    passed = bool(win_ok and size_ok and ev_ok and ci_ok)",
     "    passed = bool(ev_ok and ci_ok)",
     ['D6b', 'D7'],
     'EV 显著即可晋级，和了率/打点塌了也不管'),

    ('M9_配对差用max不取均值',
     "        dc.append(sum(r['players'][p]['delta'] for p in cs) / len(cs))",
     "        dc.append(max(r['players'][p]['delta'] for p in cs))",
     ['C1'],
     '两家候选一家赢一家输，被当成"两家都赢"'),

    ('M10_标准误漏除根号n',
     "    se = sd / math.sqrt(n)",
     "    se = sd",
     ['A3'],
     'SE 偏大 √n 倍 ⇒ MDE 永远够不着'),

    ('M11_函数被改名',
     "def judge_stage(c, cm, bm, margin=0.0, min_t=2.0, min_seeds=0):",
     "def judge_stageX(c, cm, bm, margin=0.0, min_t=2.0, min_seeds=0):",
     ['D0', 'E1'],
     '模拟"方法被埋进别的函数体/改名"⇒ run() 里成 NotDefined'),

    ('M12_把旧判据插回来',
     "                j = judge_stage(c, cm, bm, margin=args.margin,",
     "                ev_ok = c['d_ev'] >= args.margin\n"
     "                j = judge_stage(c, cm, bm, margin=args.margin,",
     ['E2'],
     '旧判据残留（算了但没用，最典型的技术债）'),
]


def run_probe(path):
    p = subprocess.run([PY, PROBE, path], capture_output=True, text=True,
                       encoding='utf-8', errors='replace',
                       env=dict(os.environ, PYTHONIOENCODING='utf-8'))
    return p.returncode, (p.stdout or '') + (p.stderr or '')


def main():
    src = open(SRC, 'r', encoding='utf-8').read()

    rc0, out0 = run_probe(SRC)
    print('== 原件基线：exit=%d %s' % (rc0, 'OK' if rc0 == 0 else '⚠ 基线就红'))
    if rc0 != 0:
        print(out0[-2000:])
        print('\n★基线不通过，先修原件再谈变异★')
        return 2

    survived, killed, falsekill = [], [], []
    for name, old, new, expect, why in MUTANTS:
        if old not in src:
            print('  SKIP  %-24s 锚点不存在（源码已变）' % name)
            survived.append(name + '(锚点缺失)')
            continue
        open(MUT, 'w', encoding='utf-8').write(src.replace(old, new, 1))
        rc, out = run_probe(MUT)
        tb = 'Traceback' in out
        fail_lines = [ln for ln in out.split('\n') if 'FAIL' in ln]
        hit = [e for e in expect if any(e in ln for ln in fail_lines)]
        if tb:
            falsekill.append((name, '出现 Traceback'))
            print('  假杀  %-24s 出现 Traceback（崩了 ≠ 断言红）' % name)
        elif rc != 0 and hit:
            killed.append(name)
            print('  被杀  %-24s ← %s  [%s]' % (name, why, ','.join(hit)))
        else:
            survived.append(name)
            print('  存活  %-24s exit=%d 期望 %s，FAIL 行：%s'
                  % (name, rc, expect, fail_lines[:2] or '无'))

    # ★不删★ 本环境有安全删除闸门，累计删满 50 个会把整轮回归打死
    # （MUT 是固定路径，下次运行会覆盖）

    # ★格式必须能被 run_regress._parse 认出来★
    # 旧格式「汇总: 被杀 12 / 存活 0 / 假杀 0」匹配不上任何一条正则 ⇒ 被记成 0P/0F，
    # 于是永远报 BASE MISMATCH(0 vs 12)。统一改成其它变异脚本用的 "N/M PASS"。
    print('\n汇总: %d/%d PASS（被杀 %d，存活 %d，假杀 %d）'
          % (len(killed), len(MUTANTS), len(killed), len(survived), len(falsekill)))
    if survived:
        print('存活：', survived)
    if falsekill:
        print('假杀：', falsekill)
    return 0 if (not survived and not falsekill) else 1


if __name__ == '__main__':
    sys.exit(main())

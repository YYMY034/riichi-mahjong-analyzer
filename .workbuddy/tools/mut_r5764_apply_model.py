# -*- coding: utf-8 -*-
"""mut_r5764_apply_model.py —— 变异测试：证明探针真的能抓到"退回静默版"

为什么要变异
------------
探针 26 条全绿只说明"现在的代码没问题"，不说明"以后改坏了会被发现"。
只有把**已知的坏实现**放回去，看探针会不会红，才算数。

本脚本把 `bb_sim2.py` / `bb_arena.py` 的几种"看起来合理"的退化写法
做成变异体（M1~M8），逐个跑探针：

  · 被杀 = 探针 FAIL（至少一条），且**不是** Traceback 崩掉
  · 存活 = 探针全绿 ⇒ 说明这条断言是摆设
  · 假杀 = 探针 Traceback 崩掉（函数都没了，不是判据生效）

★纪律★
  · 变异体落**项目根**（.workbuddy/tools 里的路径相对导入需要；
    bb_sim2 无本地 import，放根目录最稳）
  · 每个变异体都必须**真改到字节**（先断言 old 在源码里出现且只出现一次），
    否则"没改动的变异体存活"是假的存活
  · 跑完删干净临时文件

用法：python mut_r5764_apply_model.py
"""
import io
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
PY = sys.executable
PROBE = os.path.join(HERE, 'probe_r5764_apply_model.py')
SIM = os.path.join(HERE, 'bb_sim2.py')
ARENA = os.path.join(HERE, 'bb_arena.py')

SIM_SRC = io.open(SIM, encoding='utf-8').read()
ARENA_SRC = io.open(ARENA, encoding='utf-8').read()

OLD_OWNER_OK = """    if hasattr(mod, k):
        return mod, 'module'
    for cn in _MODEL_OWNER_CLASSES:
        c = getattr(mod, cn, None)
        if c is not None and hasattr(c, k):
            return c, 'class:' + cn
    if app is not None and hasattr(app, k):
        return app, 'instance'
    return None, ''"""

# (名字, 说明, 目标文件, old, new)  —— 只改 sim 的用 '_sim'
MUTANTS = [
    ('M1', '_model_owner 退回只认模块级（旧 bug 原样）', 'sim',
     OLD_OWNER_OK,
     """    if hasattr(mod, k):
        return mod, 'module'
    return None, ''"""),

    ('M2', '类查找漏掉（只试第一个类就 return）', 'sim',
     """    for cn in _MODEL_OWNER_CLASSES:
        c = getattr(mod, cn, None)
        if c is not None and hasattr(c, k):
            return c, 'class:' + cn""",
     """    c = getattr(mod, _MODEL_OWNER_CLASSES[0], None)
    if c is not None and hasattr(c, k):
        return c, 'class:'"""),

    ('M3', '找不到时不留痕（回到静默跳过）', 'sim',
     """            if owner is None:
                # ★不再静默★ 记下来，调用方负责把本轮判成"不可用"
                try:
                    self.unapplied.append(k)
                except Exception:
                    pass
                continue""",
     """            if owner is None:
                continue"""),

    ('M4', '快照记新值而不是旧值', 'sim',
     """            old[k] = (owner, getattr(owner, k))
            try:
                setattr(owner, k, v)
            except Exception:
                old.pop(k, None)
                try:
                    self.unapplied.append(k)
                except Exception:
                    pass""",
     """            try:
                setattr(owner, k, v)
                old[k] = (owner, getattr(owner, k))
            except Exception:
                try:
                    self.unapplied.append(k)
                except Exception:
                    pass"""),

    ('M5', '_restore_model 只会写回模块（丢 owner）', 'sim',
     """                if isinstance(rec, tuple) and len(rec) == 2:
                    owner, v = rec
                    setattr(owner, k, v)
                else:
                    # 兼容旧快照格式（纯值）
                    setattr(self.mod, k, rec)""",
     """                if isinstance(rec, tuple) and len(rec) == 2:
                    owner, v = rec
                    setattr(self.mod, k, v)
                else:
                    # 兼容旧快照格式（纯值）
                    setattr(self.mod, k, rec)"""),

    ('M6', 'setattr 失败也当成功（不记 unapplied）', 'sim',
     """            try:
                setattr(owner, k, v)
            except Exception:
                old.pop(k, None)
                try:
                    self.unapplied.append(k)
                except Exception:
                    pass""",
     """            try:
                setattr(owner, k, v)
            except Exception:
                pass"""),

    # 【r57.76 锚串更新】bb_arena 的 unapplied 行在 --src-b 双模块改造
    # （bb_b 合并）时改成了多行写法，旧单行锚串出现 0 次 ⇒ M7 被误报
    # "变异体自身无效"。锚串跟随现源码，语义不变：删掉这行 ⇒ F7 的
    # "作废分支字符串在位"断言应失败。
    ('M7', 'bb_arena 的行里不带 unapplied', 'arena',
     """        # ★模型里没能写进去的常量★ 非空 ⇒ 这一行不是在测你想要的版本
        'unapplied': sorted(set(
            list(getattr(bb, 'unapplied', [])[_u0:])
            + (list(getattr(bb_b, 'unapplied', [])[_u0b:])
               if bb_b is not None else []))),
""", ''),

    ('M8', 'bb_arena 不再按 unapplied 作废（只留打印）', 'arena',
     """    elif _un:
        print('★判定★ 作废 —— 常量 %s 没能写进去，两臂可能是同一版本'
              % '、'.join(sorted(_un)))
    elif fb_rate > 0.30:""",
     """    elif fb_rate > 0.30:"""),
]


def run_probe(sim_path, arena_path):
    p = subprocess.run([PY, PROBE, sim_path, arena_path],
                       cwd=ROOT, capture_output=True, text=True,
                       encoding='utf-8', errors='replace',
                       env=dict(os.environ, PYTHONIOENCODING='utf-8'))
    out = (p.stdout or '') + (p.stderr or '')
    fails = [l for l in out.splitlines() if l.strip().startswith('FAIL')]
    crashed = ('Traceback' in out)
    return p.returncode, fails, crashed, out


def main():
    print('=' * 78)
    print('mut_r5764_apply_model —— 变异测试（%d 个变异体）' % len(MUTANTS))
    print('=' * 78)

    # 0. 先确认原始体全绿（否则后面"被杀"没意义）
    rc, fails, crashed, out = run_probe(SIM, ARENA)
    base_ok = (rc == 0 and not fails and not crashed)
    print('\n【基线】原始体 %s' % ('全绿 OK' if base_ok else '★不绿，先修探针★'))
    if not base_ok:
        print(out[-2500:])
        return 2

    killed = survived = fake = 0
    for name, why, tgt, old, new in MUTANTS:
        src = SIM_SRC if tgt == 'sim' else ARENA_SRC
        cnt = src.count(old)
        if cnt != 1:
            print('  %-4s ★变异体自身无效★ old 在源码里出现 %d 次（应为 1）  %s'
                  % (name, cnt, why))
            fake += 1
            continue
        mp = os.path.join(ROOT, '_mut_%s_%s.py'
                          % (name, 'sim' if tgt == 'sim' else 'arena'))
        io.open(mp, 'w', encoding='utf-8').write(src.replace(old, new, 1))
        try:
            sim_p = mp if tgt == 'sim' else SIM
            arena_p = mp if tgt == 'arena' else ARENA
            rc, fails, crashed, out = run_probe(sim_p, arena_p)
            if crashed:
                print('  %-4s 假杀（Traceback 崩掉，不是判据生效）  %s' % (name, why))
                for l in out.splitlines():
                    if 'Error' in l:
                        print('        %s' % l.strip())
                        break
                fake += 1
            elif fails:
                killed += 1
                print('  %-4s 被杀  %-46s  首条 FAIL: %s'
                      % (name, why, fails[0].strip()[:60]))
            else:
                survived += 1
                print('  %-4s ★存活★  %s  ⇒ 这些断言是摆设' % (name, why))
        finally:
            pass  # ★不删★ 本环境有安全删除闸门，累计删满 50 个会把整轮回归打死

    print('\n' + '-' * 78)
    n_ok = killed
    n_all = len(MUTANTS)
    # ★这一行是给 run_regress 用的★ 它的解析器认 "N/M PASS" 这种汇总格式，
    # 只写"被杀 8"会被算成 0 PASS ⇒ 回归表上假 BAD。
    print('汇总: %d/%d PASS（被杀 %d ／ 存活 %d ／ 假杀 %d ／ 无效 %d）'
          % (n_ok, n_all, killed, survived, fake,
             n_all - killed - survived - fake))
    ok = (survived == 0 and fake == 0 and killed == n_all)
    print('判定：%s' % ('全部杀掉，探针有牙齿' if ok else '★不合格★'))
    print('=' * 78)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())

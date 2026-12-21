# -*- coding: utf-8 -*-
"""r56.88 变异测试：每个变异体必须被 probe_r5688_riichi_gates.py 杀死。

判定"被杀"= 探针 rc!=0 且 stdout 含 FAIL（裸崩溃不算）。
变异尽量复刻改动前的真实代码；M3 是反向变异（防呆断言）。
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(os.path.dirname(HERE))
SRC = os.path.join(PROJ, '日麻记牌器增强版.py')
OUT = os.path.join(HERE, 'mut_r5688')
PROBE = os.path.join(HERE, 'probe_r5688_riichi_gates.py')
PY = r'C:\Users\YYMY\AppData\Local\Programs\Python\Python314\python.exe'

src = open(SRC, encoding='utf-8').read()

MUTS = {
    # M1 复刻旧代码：防重 key 退回裸 ('riichi',) ⇒ T1/T2 应 FAIL
    'M1_old_dedup_key': [(
        "        key = (getattr(self, '_auto_epoch', 0), 'riichi')",
        "        key = ('riichi',)",
    )],
    # M2 复刻旧代码：振听保险无条件拦 ⇒ T3 应 FAIL
    'M2_zhenting_always_block': [(
        '            if self._zhenting_flag_stale(tile_key):',
        '            if False:',
    )],
    # M3 反向变异：助手恒真（永不过拦）⇒ T4/T6b/c/d 应 FAIL
    'M3_stale_always_true': [(
        '            return not (rk & set((t.suit, t.value) for t in wts))',
        '            return True',
    )],
    # M4 复刻旧代码：新局不清振听标志 ⇒ T7 应 FAIL
    'M4_no_newgame_reset': [(
        '            # 实证 2026-10-23 22:17:18：9筒/7条 那一手 22:15:52 才开牌、\n'
        '            # 河里没有 9筒/7条，却被 22:17:16 的标志拦下，白等 30 秒。\n'
        '            self._my_zhenting = False\n'
        '            self._zhenting_forbidden = []\n',
        '',
    )],
    # M5 复刻旧代码：过期分析的跳过日志静默 return ⇒ T5c 应 FAIL
    'M5_skip_log_silent': [(
        '        if epoch != getattr(self, \'_auto_epoch\', 0):\n'
        '            # 【r56.88】旧分析的裁决也留痕（标注陈旧）—— 静默 return 正是\n'
        '            # "面板写着⚠️谨慎立直、auto_debug 却一片空白"的来源：\n'
        '            # 排查看不到理由，只能靠猜（10-23 22:47 那一手连查三轮\n'
        '            # 都查不到为什么不立，就是这条）。\n'
        '            self._auto_no_schedule_log(\n'
        '                f"立直裁决 {verdict or \'?\'}（state={state}）非 ✅，"\n'
        '                f"不自动宣告（该分析已过期：epoch={epoch}→"\n'
        '                f"{getattr(self, \'_auto_epoch\', 0)}）")\n'
        '            return\n',
        '        if epoch != getattr(self, \'_auto_epoch\', 0):\n'
        '            return    # 旧分析的裁决，局面已推进\n',
    )],
    # M6 复刻旧代码：开关关时静默 return ⇒ T5a 应 FAIL
    'M6_switch_off_silent': [(
        '        if not getattr(self, \'_auto_play_enabled\', False):\n'
        '            # 【r56.88】留痕：开关关着时立直链整体沉默，用户看到的就是\n'
        '            # "该立直就是不立"——必须能分辨"闸门拦"和"开关没开"\n'
        '            # （重启后开关默认关，只有 config 里是 true，最易误判）。\n'
        '            self._auto_no_schedule_log(\n'
        '                "立直不代点：自动出牌开关=关（刚重启过的话开关默认关，"\n'
        '                "请在面板勾选「自动出牌」）")\n'
        '            return\n',
        '        if not getattr(self, \'_auto_play_enabled\', False):\n'
        '            return\n',
    )],
    # M7 复刻旧代码：无宣言牌时静默 return ⇒ T5b 应 FAIL
    'M7_no_bd_silent': [(
        '        bd = ri_result.get(\'best_discard\')\n'
        '        if bd is None:\n'
        '            self._auto_no_schedule_log(\n'
        '                "立直不代点：评估没给出宣言牌（state=%s）" % state)\n'
        '            return\n',
        '        bd = ri_result.get(\'best_discard\')\n'
        '        if bd is None:\n'
        '            return\n',
    )],
}


def main():
    os.makedirs(OUT, exist_ok=True)
    env = dict(os.environ, PYTHONIOENCODING='utf-8')
    killed, survived = 0, []
    for name, pairs in MUTS.items():
        text = src
        ok = True
        for old, new in pairs:
            if old not in text:
                print(f'{name}: 变异锚点没找到 —— 变异脚本与源码脱节！')
                print('  锚点: %r' % old[:80])
                ok = False
                break
            text = text.replace(old, new, 1)
        if not ok:
            survived.append(name)
            continue
        path = os.path.join(OUT, 'mutant.py')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text)
        r = subprocess.run([PY, PROBE, path], capture_output=True, text=True,
                           encoding='utf-8', errors='replace', env=env,
                           cwd=PROJ, timeout=300)
        out = r.stdout or ''
        fails = [ln.strip() for ln in out.splitlines() if 'FAIL' in ln]
        if r.returncode != 0 and fails:
            killed += 1
            print(f'{name}: 被杀 ✅  （{len(fails)} 条断言 FAIL）')
            for ln in fails[:4]:
                print('    ', ln)
        else:
            survived.append(name)
            print(f'{name}: 存活 ❌  rc={r.returncode}')
            print('    stdout tail:', out[-300:].replace('\n', ' | '))
            if r.stderr:
                print('    stderr tail:', (r.stderr or '')[-300:].replace('\n', ' | '))
    print('\n=== 变异汇总: %d 杀 / %d 存 ===' % (killed, len(survived)))
    if survived:
        print('SURVIVED:', ', '.join(survived))
        return 1
    print('ALL MUTANTS KILLED')
    return 0


if __name__ == '__main__':
    sys.exit(main())

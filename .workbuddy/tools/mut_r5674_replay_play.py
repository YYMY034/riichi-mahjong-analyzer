# -*- coding: utf-8 -*-
"""r56.74 变异测试：证明 probe_r5674_replay_play 的断言真能抓到回归。

纪律（本轮踩过的坑，见 MEMORY）：
  · 探针源码路径必须支持 argv[1] —— 否则变异体写了仍 import 原文件，
    全绿假象（r56.72 首跑 0/6、r56.73 的 r5620 探针同病）。
  · "被杀"必须是断言 FAIL（rc!=0 且 stdout 有 FAIL 行），裸崩溃不算。
  · 变异体必须与源码**同目录**（兄弟模块相对解析）。
  · 变异必须复刻真凶的确切缩进。
"""
import io
import os
import subprocess
import sys

SRC = '日麻记牌器增强版.py'
PY = r'C:\Users\YYMY\AppData\Local\Programs\Python\Python314\python.exe'
PROBE = os.path.join('.workbuddy', 'tools', 'probe_r5674_replay_play.py')

# (tag, 说明, 原文, 变异后)
MUTS = [
    # ---- 修复本体：fresh 放行判据 ----
    ('M1', '排程侧回到旧口径(一律拦) ⇒ 北又被吞',
     '            if not self._replay_play_fresh():\n',
     '            if True:\n'),
    ('M2', '放行判据丢掉"手牌晚于钉"(半成品也放行)',
     "        _ic = self.majsoul_interceptor\n"
     "        if _ic is not None and bool(getattr(_ic, '_in_restore', False)):\n"
     "            return False\n"
     "        return float(getattr(self, '_hand_applied_ts', 0.0) or 0.0) > _pin\n",
     "        _ic = self.majsoul_interceptor\n"
     "        if _ic is not None and bool(getattr(_ic, '_in_restore', False)):\n"
     "            return False\n"
     "        return True\n"),
    ('M3', '放行判据丢掉"回放已结束"',
     "        _ic = self.majsoul_interceptor\n"
     "        if _ic is not None and bool(getattr(_ic, '_in_restore', False)):\n"
     "            return False\n"
     "        return float(getattr(self, '_hand_applied_ts', 0.0) or 0.0) > _pin\n",
     "        _ic = self.majsoul_interceptor\n"
     "        return float(getattr(self, '_hand_applied_ts', 0.0) or 0.0) > _pin\n"),
    # ---- fire 侧 post_replay ----
    ('M4', 'fire 侧一律放行(老调用方也不再拦)',
     '            if not post_replay:\n',
     '            if False:\n'),
    ('M5', 'fire 侧一律拦(等于没修)',
     '            if not post_replay:\n',
     '            if True:\n'),
    # ---- 手牌时刻戳 ----
    ('M6', '空手牌分支不打戳',
     "            self.player_hands[my_pos_empty] = []\n"
     "            # 【r56.74】记下\"当前这版手牌是这一刻建立的\"——回放钉的出牌\n"
     "            # 放行判据靠它区分\"重建后的真实手牌\"与\"回放中途的半成品\"\n"
     "            self._hand_applied_ts = time.time()\n",
     "            self.player_hands[my_pos_empty] = []\n"),
    ('M10', '有手牌分支不打戳(判据永远拿不到真时刻)',
     "        self.player_hands[my_pos] = tiles\n"
     "        # 【r56.74】同上：给\"当前手牌\"打建立时刻戳\n"
     "        self._hand_applied_ts = time.time()\n",
     "        self.player_hands[my_pos] = tiles\n"),
    # ---- r54.13 三道防线必须还在 ----
    ('M7', '去掉 3n+2 张数不变式(幻影出牌回归)',
     '        if _hand_n >= 0 and _hand_n % 3 != 2:\n',
     '        if False:\n'),
    ('M8', '去掉 fire 层 epoch 作废(旧排程穿墙)',
     "        if epoch is not None and getattr(self, '_auto_epoch', 0) != epoch:\n"
     "            # 【r56.2】最常见的静默失败：排程后局面推进（新巡/同步重建），\n",
     "        if False:\n"
     "            # 【r56.2】最常见的静默失败：排程后局面推进（新巡/同步重建），\n"),
    ('M9', '去掉"本巡已注入过出牌"闸门',
     "        if self._auto_injected_this_turn('play'):\n"
     "            self._auto_no_schedule_log(\"本巡已注入过出牌，不重复\")\n",
     "        if False:\n"
     "            self._auto_no_schedule_log(\"本巡已注入过出牌，不重复\")\n"),
]


def main():
    base = io.open(SRC, encoding='utf-8').read()
    # 先确认原文件全绿（顺带验证 argv[1] 覆盖真的生效）
    r0 = subprocess.run([PY, '-u', PROBE, SRC], capture_output=True,
                        text=True, encoding='utf-8', errors='replace', cwd='.')
    ok0 = r0.returncode == 0
    print('原文件: rc=%d %s' % (r0.returncode, '全绿' if ok0 else '**非全绿**'))
    if not ok0:
        print((r0.stdout or '')[-1500:])
        return 1

    killed = survived = crashed = 0
    for tag, desc, old, new in MUTS:
        n = base.count(old)
        if n != 1:
            print('  %-4s ? 原文匹配 %d 次（应为 1）: %s' % (tag, n, desc))
            survived += 1
            continue
        mp = '_mut_r5674_%s.py' % tag
        io.open(mp, 'w', encoding='utf-8').write(base.replace(old, new, 1))
        try:
            # 先 py_compile：变异体语法坏掉不算击杀
            rc_c = subprocess.run([PY, '-m', 'py_compile', mp],
                                  capture_output=True, text=True,
                                  encoding='utf-8', errors='replace', cwd='.')
            if rc_c.returncode != 0:
                print('  %-4s ? 变异体编译不过（跳过）: %s' % (tag, desc))
                print('        %s' % (rc_c.stderr or '')[-200:].replace('\n', ' '))
                survived += 1
                continue
            r = subprocess.run([PY, '-u', PROBE, os.path.abspath(mp)],
                               capture_output=True, text=True,
                               encoding='utf-8', errors='replace', cwd='.')
            out = r.stdout or ''
            fails = [ln.strip() for ln in out.splitlines()
                     if ln.strip().startswith('FAIL')]
            if r.returncode != 0 and fails:
                killed += 1
                print('  %-4s ✔ 击杀: %s' % (tag, desc))
                print('        被杀断言: %s' % (fails[0][:95]))
            elif r.returncode != 0:
                crashed += 1
                print('  %-4s ✘ 裸崩溃不算击杀: %s' % (tag, desc))
                print('        %s' % (out[-260:].replace('\n', ' ')))
            else:
                survived += 1
                print('  %-4s ✘ **存活**(断言没覆盖到): %s' % (tag, desc))
        finally:
            if os.path.exists(mp):
                os.remove(mp)
    print('\n变异结果: 击杀 %d / 存活 %d / 裸崩溃 %d（共 %d）'
          % (killed, survived, crashed, len(MUTS)))
    return 0 if survived == 0 else 1


if __name__ == '__main__':
    sys.exit(main())

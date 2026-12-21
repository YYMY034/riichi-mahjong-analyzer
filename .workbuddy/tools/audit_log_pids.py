# -*- coding: utf-8 -*-
"""auto_debug 日志「实盘进程 vs 工装进程」分离审计（r57.51 工具，只读）

背景（2026-10-28 22:40 实锤）
────────────────────────────
`auto_debug_YYYYMMDD.log` 是**手工写的纯文本**，任何 `import 日麻记牌器增强版`
的进程都会往里写 —— 包括探针/诊断/仿真脚本。它们：
  · 不经过 `main()` ⇒ 不写 `instance.lock`、不设 `_SECOND_INSTANCE_QUIET`
  · 照样跑完整分析 ⇒ `_maybe_auto_play` 照写「自动出牌开关=关（pid=…）」
  · 每次决策用 `cls.__new__(cls)` 造新实例 ⇒ 60 秒限频被击穿，一条不漏

后果：实盘日志里混进另一批 pid 的行，看起来像「多开了窗口 / 手牌串台 /
数据丢了」。2026-10-28 21:29~22:28 的 7 个 pid（34224/24516/21676/30872/
32692/23544/33448）**全部无 [START]**、各写 23 条、时间点正对上离线跑探针
的时刻 ⇒ 上一轮「三实例抢 config」的结论不成立。

判据（唯一可靠）：**有 `[START]` 的 pid 才是走 `main()` 的实盘窗口。**
`[START]` 在 `main()` 里第一件事就打，工装进程永远不会有。

用法
────
  python audit_log_pids.py                          # 自动取 logs/ 下最新的 auto_debug
  python audit_log_pids.py logs/auto_debug_20261028.log
  python audit_log_pids.py <log> --pid 25124        # 只看某个 pid（实盘窗口）
  python audit_log_pids.py <log> --clean            # 只输出实盘行（丢工装行）
  python audit_log_pids.py <log> --since 21:58      # 只看该时刻之后

退出码：0 正常；2 找不到日志。
"""
import os
import re
import sys
import glob
import argparse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))     # → 项目根
LOG_DIR = os.path.join(ROOT, 'logs')

RE_TS = re.compile(r'^\[(\d{2}:\d{2}:\d{2})(?:\.(\d+))?\]')
RE_TAG = re.compile(r'^\[[^\]]*\]\s*\[([A-Za-z_]+)\]\s?')
RE_PID = re.compile(r'pid=(\d+)')

# ★工装进程指纹★（补 pid 法的盲区：工装行大多不带 pid=）
# `主线程闸门` 只在「分析没有落在后台线程」时出现 —— 实盘窗口恒定在
# `bb_core` 后台线程里算 MC，所以实盘永远不会打这一行。
TOOL_SIGS = {
    'MC空表+主线程闸门': re.compile(r'MC表 0家.*主线程闸门'),
    '分析线程缺失': re.compile(r'主线程闸门（没落到后台线程）'),
}


def latest_log():
    cands = sorted(glob.glob(os.path.join(LOG_DIR, 'auto_debug_*.log')))
    return cands[-1] if cands else None


def ts_of(line):
    m = RE_TS.match(line)
    return m.group(1) if m else None


def tag_of(line):
    m = RE_TAG.match(line)
    return m.group(1) if m else '?'


def pid_of(line):
    m = RE_PID.search(line)
    return m.group(1) if m else None


def classify(lines):
    """返回 (real_pids, tool_pids, detail)。

    real_pids: 打过 [START] 的 pid（走 main()，= 实盘窗口）
    tool_pids: 出现过但从未 [START] 的 pid（= 导入主模块的工装进程）
    detail: pid → {'lines': n, 'tags': {tag: n}, 'first': ts, 'last': ts}
    """
    real, seen = set(), {}
    for l in lines:
        if '[START]' in l:
            p = pid_of(l)
            if p:
                real.add(p)
        p = pid_of(l)
        if not p:
            continue
        d = seen.setdefault(p, {'lines': 0, 'tags': {}, 'first': None,
                                'last': None})
        d['lines'] += 1
        t = tag_of(l)
        d['tags'][t] = d['tags'].get(t, 0) + 1
        ts = ts_of(l)
        if ts:
            if d['first'] is None:
                d['first'] = ts
            d['last'] = ts
    tool = set(seen) - real
    return real, tool, seen


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('log', nargs='?')
    ap.add_argument('--pid', help='只看这个 pid 的行')
    ap.add_argument('--clean', action='store_true', help='只输出实盘行')
    ap.add_argument('--since', help='HH:MM，只统计该时刻之后')
    a = ap.parse_args()

    path = a.log or latest_log()
    if not path or not os.path.exists(path):
        print('[ERR] 找不到 auto_debug 日志'); return 2

    with open(path, 'r', encoding='utf-8', errors='replace') as f:
        lines = f.read().split('\n')

    if a.since:
        out, on = [], False
        for l in lines:
            ts = ts_of(l)
            if ts and ts >= a.since:
                on = True
            if on:
                out.append(l)
        lines = out
        print('[INFO] 只统计 %s 之后：%d 行' % (a.since, len(lines)))

    real, tool, seen = classify(lines)

    if a.clean:
        keep = []
        for l in lines:
            p = pid_of(l)
            if p is None or p in real:
                keep.append(l)
        sys.stdout.write('\n'.join(keep))
        return 0

    if a.pid:
        n = 0
        for l in lines:
            if pid_of(l) == a.pid:
                print(l)
                n += 1
        print('\n[INFO] pid=%s 共 %d 行（%s）'
              % (a.pid, n, '实盘窗口' if a.pid in real else '工装进程'))
        return 0

    print('日志：%s（%d 行）' % (path, len(lines)))
    print()
    print('=== 实盘窗口（有 [START]，走 main()）%d 个 ===' % len(real))
    for p in sorted(real, key=int):
        d = seen[p]
        print('  pid=%-7s 首次 %s（该 pid 只出现在 [START] 里 —— 实盘行'
              '本身大多不带 pid=，属正常）' % (p, d['first']))

    print()
    print('=== 工装进程（无 [START]，导入主模块）%d 个 ===' % len(tool))
    print('  （行数 = 带 pid= 的行；这类进程的行大多不带 pid，见下方指纹统计）')
    pollute = 0
    for p in sorted(tool, key=lambda x: -seen[x]['lines']):
        d = seen[p]
        pollute += d['lines']
        tags = ' '.join('%s×%d' % (k, v) for k, v in
                        sorted(d['tags'].items(), key=lambda x: -x[1]))
        print('  pid=%-7s %2d 行  %s~%s  %s'
              % (p, d['lines'], d['first'], d['last'], tags))

    print()
    print('=== 工装指纹（不带 pid 也能钉死的行）===')
    sig_tot = 0
    for name, rx in TOOL_SIGS.items():
        hits = [l for l in lines if rx.search(l)]
        sig_tot = max(sig_tot, len(hits))
        if hits:
            print('  %-16s %4d 行   首 %s  末 %s'
                  % (name, len(hits), ts_of(hits[0]) or '-',
                     ts_of(hits[-1]) or '-'))
    if not sig_tot:
        print('  （无）')

    total = len(lines)
    print()
    print('=== 结论 ===')
    print('  带 pid 的工装行 %d / 总 %d = %.1f%%'
          % (pollute, total, 100.0 * pollute / max(1, total)))
    print('  工装指纹行 %d / 总 %d = %.1f%%'
          % (sig_tot, total, 100.0 * sig_tot / max(1, total)))
    if pollute or sig_tot:
        print('  ⚠️ 这些行不属于实盘对局，任何「手牌串台 / 开关莫名关 / 数据丢失」')
        print('     的统计都必须先把它们剔掉：加 --clean 或 --pid <实盘pid>')
    else:
        print('  ✅ 本次日志干净，只有实盘窗口在写')
    return 0


if __name__ == '__main__':
    sys.exit(main())

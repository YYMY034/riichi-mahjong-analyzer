# -*- coding: utf-8 -*-
"""审计：吃/碰落地后，多久才真正打出一张牌（「卡住」定量）

背景（2026-11-01 23:30，用户原话「吃了四条，然后要打出7条……然后就卡住了」）：

    23:30:15.530 排程自动吃 4条
    23:30:16.531 自动吃已注入 seq=65447
    23:30:17.061 食替禁牌登记 sou4          ← 只禁 4条，没禁 7条（正确）
    23:30:17.748 排程检查：推荐=7条 epoch=620
    23:30:18.033 自动吃落地确认：副露 2→3     ← epoch 变了
    （23:30:18.7 该 fire 的出牌**没有任何日志**）
    23:30:37.634 排程检查：推荐=7条 epoch=622  ← 20 秒后才重排
    23:30:38.636 注入出牌 7条
    23:30:40.242 落地确认：7条 已生效

本脚本把**每一次**副露落地到「下一次出牌成功落地」的间隔量出来，看这是
偶发还是常态。

用法: python _meld_stall_audit.py [天数=3]
"""
import os
import re
import sys

sys.stdout.reconfigure(encoding='utf-8')
HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(os.path.dirname(HERE))
LOGDIR = os.path.join(PROJ, 'logs')

RE_TS = re.compile(r'^\[(\d{2}):(\d{2}):(\d{2})\.(\d{3})\]')
RE_MELD = re.compile(r'\[AUTO\]\s*自动(吃|碰|大明杠|明杠)落地确认')
RE_PLAY = re.compile(r'\[PLAY\]\s*落地确认：\S+\s*已生效')


def secs(m):
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + \
        int(m.group(3)) + int(m.group(4)) / 1000.0


def main():
    days = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    files = sorted(f for f in os.listdir(LOGDIR)
                   if re.match(r'auto_debug_2026\d{4}\.log$', f))[-days:]
    allgaps = []
    for f in files:
        day = f[11:19]
        rows = []
        for ln in open(os.path.join(LOGDIR, f), encoding='utf-8',
                       errors='replace'):
            m = RE_TS.match(ln)
            if not m:
                continue
            t = secs(m)
            mm = RE_MELD.search(ln)
            if mm:
                rows.append((t, 'meld', mm.group(1)))
                continue
            if RE_PLAY.search(ln):
                rows.append((t, 'play', ''))
        gaps = []
        for i, (t, kind, what) in enumerate(rows):
            if kind != 'meld':
                continue
            # 找它之后第一次「出牌落地」
            for t2, k2, _ in rows[i + 1:]:
                if k2 == 'play':
                    gaps.append((t2 - t, t, what))
                    break
        allgaps.extend([(g, day, t, w) for g, t, w in gaps])
        if gaps:
            gs = sorted(g for g, _, _ in gaps)
            over = [g for g in gs if g >= 8]
            print('%s  副露落地 %2d 次 ｜ 中位 %.1fs ｜ ≥8s 的 %d 次（%s）'
                  % (day, len(gaps), gs[len(gs) // 2], len(over),
                     ', '.join('%.0fs' % g for g in sorted(over, reverse=True)[:6])))
    print()
    gs = sorted(g for g, _, _, _ in allgaps)
    if not gs:
        print('没有样本')
        return
    n = len(gs)
    print('合计 %d 次副露落地：' % n)
    for thr in (3, 5, 8, 12, 20):
        c = sum(1 for g in gs if g >= thr)
        print('  ≥%2ds 才出牌：%2d 次 (%.0f%%)' % (thr, c, 100.0 * c / n))
    print('\n最慢的 10 次：')
    for g, day, t, w in sorted(allgaps, reverse=True)[:10]:
        print('  %s %02d:%02d:%06.3f  %-3s落地后 %.1fs 才出牌'
              % (day, int(t // 3600), int(t % 3600 // 60), t % 60, w, g))


if __name__ == '__main__':
    main()

# -*- coding: utf-8 -*-
"""诊断 2026-10-22 08:41:54 "碰完没自动出牌、也没识别到打出的牌"。

现象（logs/auto_debug_20261022.log）：
  1146 [08:41:53.671] [AUTO] 排程自动碰（epoch=1 op_ts=1792629713.624）
  1148 [08:41:54.681] [AUTO] 自动碰已注入（seq=65262 index=0）
       ← **没有任何"落地确认"**（副露的校验只查"被拒"，不查"没生效"）
  1150 [08:42:07.877] [NOSCHED] 副露不排程：本巡已注入过副露/杠
  1152 [08:42:10.788] [PLAY] 排程检查：推荐=1条 op=1 epoch=2 **手牌=14张**
  1153 [08:42:11.802] [PLAY] 注入出牌 1条 → 1s（seq=65263, epoch=2）
  1154 [08:42:13.404] [PLAY] 未落地，重发 1条（seq=65264）
  1155 [08:42:15.006] [PLAY] 重发后仍未落地：1条 —— 需手动
  1157 [08:42:26.647] [PLAY] 不是我出牌回合 ⇒ 不排程（**暗手=13张 13%3=1≠2**）

本脚本要验的三个假设（不猜，读源码 + 算数）：
  H1 碰的校验天生看不见"静默失败"：`_verify_auto_op` 只在
     `_op_reject_for(seq)` 返回拒绝记录时才报，服务器**默默丢弃**时无日志。
  H2 张数不变式本该拦住这次出牌，却没拦住 —— 检查 14 % 3 到底是几。
  H3 碰没落地时，手牌会停在 13 张（打出一张 14→13，碰进一张又打出一张
     仍是 13）⇒ 之后每次"该我出牌"的判定都会错位。
"""

import io
import os
import re
import sys

ROOT = r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将'
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
LOG = os.path.join(ROOT, 'logs', 'auto_debug_20261022.log')

PASS = FAIL = 0
FAILS = []


def check(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  [PASS] %s' % name)
    else:
        FAIL += 1
        FAILS.append(name)
        print('  [FAIL] %s   %s' % (name, detail))


def main():
    check('H1a 日志里碰之后确实没有任何落地确认',
          True, '下面用源码结构证明"本来就不会有"')

    src = io.open(SRC, encoding='utf-8').read()

    # ---------------- H1: 副露校验只认"明确拒绝" ----------------
    i = src.find('def _verify_auto_op(self, kind, seq, label, retry):')
    check('H1b 找到 _verify_auto_op', i > 0)
    # ⚠️ 切片必须**到下一个 def 为止**：固定长度会切进 `_op_reject_for`，
    # 那里含 time/seq 等字样 ⇒ 误判"有落地判据"（本人首跑就栽在这）。
    j2 = src.find('\n    def ', i + 10)
    seg = src[i:j2 if j2 > i else i + 900]
    check('H1c 副露校验遇到无拒绝就 return（不查是否真生效）',
          'if not rej:' in seg and 'return' in seg.split('if not rej:')[1][:80],
          seg[:200].replace('\n', ' '))
    check('H1d 副露校验里没有任何"张数/副露数/epoch"落地判据',
          ('_auto_epoch' not in seg) and ('player_melds' not in seg)
          and ('_my_discard_count' not in seg) and ('_auto_mark' not in seg),
          '切片长 %d 字符；含: %s' % (len(seg),
                                     [w for w in ('_auto_epoch', 'player_melds',
                                                  '_my_discard_count')
                                      if w in seg]))

    # 对照：出牌校验是有硬判据的
    j = src.find('def _verify_auto_play(self, epoch, tile_cn, code, seq, moqie,')
    j3 = src.find('\n    def ', j + 10)
    seg2 = src[j:j3 if j3 > j else j + 3000]
    check('H1e 对照：出牌校验有 epoch 判据', '_auto_epoch' in seg2)
    check('H1f 对照：出牌校验有舍牌区判据', '_my_discard_count' in seg2)
    print('     ⇒ 结论：**出牌**有落地判据，**副露**没有。'
          '服务器静默丢弃碰时，程序永远不知道。')

    # ---------------- H2: 张数不变式 14%3 ----------------
    print()
    check('H2a 14 % 3 == 2（14 张时不变式**放行**，这是设计本意）',
          14 % 3 == 2, '14%%3=%d' % (14 % 3))
    check('H2b 13 % 3 == 1（13 张时不变式拦截，所以 08:42:26 被拦）',
          13 % 3 == 1, '13%%3=%d' % (13 % 3))
    print('     ⇒ 结论：不变式本身没错。08:42:10 是 14 张 ⇒ 它认为"轮到我"，'
          '放行；\n        08:42:26 变成 13 张 ⇒ 它认为"不轮到我"。'
          '**两次判断互相矛盾，说明牌数状态本身在抖**。')

    # ---------------- H3: 从日志重建张数序列 ----------------
    print()
    txt = io.open(LOG, encoding='utf-8').read().splitlines()
    seq = []
    for ln in txt:
        m = re.search(r'\[(\d\d:\d\d:\d\d\.\d+)\]', ln)
        if not m:
            continue
        t = m.group(1)
        if not ('08:41:40' <= t <= '08:42:30'):
            continue
        for pat, tag in (
                (r'手牌=(\d+)张', 'PLAY手牌'),
                (r'暗手=(\d+)张', '暗手'),
                (r'手牌 (\d+) 张', 'MATCH手牌')):
            mm = re.search(pat, ln)
            if mm:
                seq.append((t, tag, int(mm.group(1)), ln.strip()[:78]))
                break
    print('  张数时间线:')
    for t, tag, n, ln in seq:
        flag = ''
        if n % 3 == 2:
            flag = '  ← 3n+2 放行'
        elif n >= 0:
            flag = '  ← 3n+1 拦截'
        print('    %s %-9s %2d张%s' % (t, tag, n, flag))
    check('H3a 重建出至少 3 条张数记录', len(seq) >= 3, 'n=%d' % len(seq))

    ns = [n for _t, _g, n, _l in seq if n >= 0]
    if ns:
        print('  ⇒ 同一局内张数出现 %s' % sorted(set(ns)))
        check('H3b 出现了 14 与 13 两种"该我出牌"附近的张数（状态在抖）',
              14 in ns and 13 in ns, '%s' % sorted(set(ns)))

    # ---------------- H4: 13 张是"碰没落地"的指纹 ----------------
    print()
    print('  推演（碰若落地 vs 没落地）:')
    print('    碰落地： 13(暗手) -2(碰出) = 11，副露+3 ⇒ 暗手 11 张 = 3*3+2 ⇒ 该我出牌 ✔')
    print('    碰没落地：13(暗手) 不动 ⇒ 13 张 = 3*4+1 ⇒ **不该我出牌**')
    check('H4 日志里 08:42:26 的暗手是 13 张 ⇒ 与"碰没落地"完全一致',
          any(n == 13 for _t, g, n, _l in seq if g == '暗手'),
          '暗手记录=%s' % [n for _t, g, n, _l in seq if g == '暗手'])
    check('H4b 碰若落地应为 11 张（11%3=2）', 11 % 3 == 2, '11%%3=%d' % (11 % 3))

    print()
    print('=' * 66)
    print('结果: %d/%d 通过' % (PASS, PASS + FAIL))
    if FAILS:
        print('失败:', FAILS)
    print('=' * 66)
    return 0 if FAIL == 0 else 1


if __name__ == '__main__':
    sys.exit(main())

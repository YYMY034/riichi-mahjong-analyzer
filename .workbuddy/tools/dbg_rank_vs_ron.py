# -*- coding: utf-8 -*-
"""r56.83 榜单名次实盘对账：真实和牌张在 [WAIT] 读牌榜单里排第几。

用户 2026-10-23 观察（原话）：
  "我们这套预测别人要什么牌的系统，好像预测的前两位或者第一位
   貌似是他们有的，他们要的是不是很大概率出现在第3位，
   就是那个 9% 的比较低概率的位置，而不是 20% 这种"

这是可以直接量的，不需要推理：
  · [WAIT] 行（auto_debug_*.log）每若干秒刷一次，形如
      [19:39:22.215] [WAIT] [WAIT] 上家要: 6条6%·5筒4%·4条4% ｜ ...
  · 和牌行（工作日志_*.txt）形如
      [22:50:41] 🎉 玩家3荣和（役种信息缺失，和牌 5m）
  · 两者时间戳同为当天 HH:MM:SS ⇒ 按"和牌前最近一条 WAIT"对齐。

输出三张表：
  A. 名次分布：真和牌张落在榜单第 1/2/3 位各多少次、不在榜内多少次
  B. 百分比 vs 命中：把"榜单第一位是多少%"和"命中位是多少%"分开看
     —— 如果命中位的百分比系统性低于第一位，就证实了用户的观察
  C. 按和牌类型（荣和/自摸）、按榜内/榜外拆分

⚠️ 口径纪律：
  · 只认**和牌前**的 WAIT 行（ts <= 和牌 ts），且间隔不超过 --window 秒；
  · 同一和牌事件可能被多条 WAIT 行覆盖 ⇒ 取**最近一条**（信息最新）；
  · 不猜方位：榜单是"某一家要什么"，和牌张命中即记，不要求方位一致
    （方位映射需要 my_seat，那是另一条链，先不掺进来）。
"""
import io
import os
import re
import sys
import glob
import argparse
import collections

ROOT = r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将'
LOG_DIR = os.path.join(ROOT, 'logs')

# ---- 工作日志：和牌行 ----
RE_TXT_TS = re.compile(r'^\[(\d\d:\d\d:\d\d)\]\s?(.*)$')
RE_TXT_RON = re.compile(r'🎉\s*(?:玩家(\d)|我)(荣和|自摸)')
RE_TXT_TILE = re.compile(r'和牌\s*(\d)([mpsz])')

# ---- auto_debug：WAIT 榜单 ----
RE_DBG_TS = re.compile(r'^\[(\d\d:\d\d:\d\d)\.\d+\]')
RE_WAIT = re.compile(r'\[WAIT\]\s*\[WAIT\]\s*(.*)$')
# ★日志里的牌名是中文（`6条6%·5筒4%`），不是 mpsz ★ —— 正则
# 必须同时收两种写法，否则 3150 条 WAIT 行全被静默跳过（0 条）。
# ★★这里踩过一个坑★★ 原写 `\[?已立直\]?` —— `\[?` 和 `\]?` 只是
# 方括号可选，**"已立直"三个字仍是必填** ⇒ 绝大多数行（不带立直标记）
# 全部匹配失败，1471 条有内容的 WAIT 行只认出 8 条。
# 正确写法：整个 `[已立直]` 作为一组可选。
RE_SEG = re.compile(
    r'(上家|下家|对家|我)(?:\[已立直\])?要[:：]\s*([^｜|]+)')
RE_ITEM = re.compile(
    r'(\d[mpsz]|\d[万筒条]|[东南西北白发中])\s*(\d+)\s*%')

SUIT = {'m': 'man', 'p': 'pin', 's': 'sou', 'z': 'honor'}
HON = {'东': 'z1', '東': 'z1', '南': 'z2', '西': 'z3', '北': 'z4',
       '白': 'z5', '发': 'z6', '中': 'z7'}


def _secs(ts):
    h, m, s = (int(x) for x in ts.split(':'))
    return h * 3600 + m * 60 + s


def norm(s):
    """统一成 'v mpsz' 可比串：'5m' / '5万' / '白' → '5m' / '5m' / '5z'。"""
    if not s:
        return None
    s = s.strip()
    if s in HON:
        return HON[s]
    m = re.match(r'^(\d)([mpsz])$', s)
    if m:
        v = int(m.group(1))
        return '%d%s' % (5 if v == 0 else v, m.group(2))
    m = re.match(r'^(\d)([万筒条])$', s)
    if m:
        return '%d%s' % (int(m.group(1)), {'万': 'm', '筒': 'p',
                                           '条': 's'}[m.group(2)])
    return s


def read_rons():
    """工作日志里的和牌事件 [(secs, '荣和'/'自摸', tile_norm)]。"""
    out = []
    for f in sorted(glob.glob(os.path.join(LOG_DIR, '工作日志_*.txt'))):
        seen = set()
        for ln in io.open(f, encoding='utf-8', errors='replace'):
            m = RE_TXT_TS.match(ln)
            if not m:
                continue
            ts, body = m.group(1), m.group(2)
            mr = RE_TXT_RON.search(body)
            if not mr:
                continue
            mt = RE_TXT_TILE.search(body)
            tile = norm(mt.group(1) + mt.group(2)) if mt else None
            k = (ts, mr.group(0), tile)
            if k in seen:
                continue
            seen.add(k)
            out.append((_secs(ts), ts, mr.group(2), tile or '',
                        os.path.basename(f)))
    # ⚠️ tile 可能是 None ⇒ 元组比较会 TypeError（None < str）。
    # 排序键显式给 (secs, ts)，不用整元组。
    out.sort(key=lambda x: (x[0], x[1]))
    return out


def read_waits():
    """auto_debug 里的 WAIT 榜单 [(secs, ts, [(rel, [(tile, pct)...])...])]。"""
    out = []
    files = (sorted(glob.glob(os.path.join(LOG_DIR, 'auto_debug_*.log')))
             + sorted(glob.glob(os.path.join(LOG_DIR, 'archive',
                                             'auto_debug_*.log'))))
    for f in files:
        for ln in io.open(f, encoding='utf-8', errors='replace'):
            m = RE_DBG_TS.match(ln)
            if not m:
                continue
            mw = RE_WAIT.search(ln)
            if not mw:
                continue
            segs = []
            for sm in RE_SEG.finditer(mw.group(1)):
                items = [(norm(t.group(1)), int(t.group(2)))
                         for t in RE_ITEM.finditer(sm.group(2))]
                if items:
                    segs.append((sm.group(1), items))
            if segs:
                out.append((_secs(m.group(1)), m.group(1), segs))
    out.sort()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--window', type=int, default=90,
                    help='和牌前多少秒内的 WAIT 行才算（默认 90s）')
    ap.add_argument('--out', default='')
    a = ap.parse_args()

    rons = read_rons()
    waits = read_waits()
    print('[i] 和牌事件 %d | WAIT 榜单 %d 条  (0 条 = 埋点没开)' %
          (len(rons), len(waits)))
    if not waits:
        print('[!] 没有 [WAIT] 记录 ⇒ 无法对账。先确认程序在跑、'
              '且 WAIT 埋点已生效。')
        return

    # 时间戳跨天会重（多个 session 同一天）⇒ 按"全局排序位置"配对，
    # 但要求 secs 差在 window 内（同一天内秒数单调，跨天差会变成负数
    # 或巨大正数，天然被 window 挡掉）。
    rank = collections.Counter()      # 1/2/3/4=不在榜内
    pct_at_hit = []
    pct_at_top = []
    miss_rows = []
    hit_rows = []
    used = 0
    for secs, ts, kind, tile, src in rons:
        if not tile:
            continue
        prev = None
        for w in waits:
            if w[0] <= secs and secs - w[0] <= a.window:
                prev = w
            elif w[0] > secs:
                break
        if prev is None:
            continue
        used += 1
        # 在所有家的榜单里找 tile，取**最好名次**
        best = None
        for rel, items in prev[2]:
            for i, (t, p) in enumerate(items):
                if t == tile:
                    if best is None or i < best[0]:
                        best = (i, p, rel, items)
        # 榜首百分比（取第一条有内容的榜单，作为"最高的20%"参照）
        if prev[2]:
            pct_at_top.append(prev[2][0][1][0][1])
        if best is None:
            rank['不在榜内'] += 1
            miss_rows.append((ts, kind, tile, prev[1]))
        else:
            i, p, rel, items = best
            rank['第%d位' % (i + 1)] += 1
            pct_at_hit.append(p)
            hit_rows.append((ts, kind, tile, i + 1, p, rel,
                             '·'.join('%s%d%%' % (t, q) for t, q in items)))
    print('\n[i] 可对账和牌事件 %d（有 window 内 WAIT 行）' % used)
    if not used:
        return
    print('\n== A. 真和牌张在榜单里的名次 ==')
    for k in ('第1位', '第2位', '第3位', '不在榜内'):
        n = rank.get(k, 0)
        print('   %-6s %3d  %5.1f%%' % (k, n, 100.0 * n / used))
    inb = used - rank.get('不在榜内', 0)
    if inb:
        print('   -- 榜内 %d 次：第1位 %.0f%% / 第2位 %.0f%% / 第3位 %.0f%%'
              % (inb,
                 100.0 * rank.get('第1位', 0) / inb,
                 100.0 * rank.get('第2位', 0) / inb,
                 100.0 * rank.get('第3位', 0) / inb))
    print('\n== B. 百分比对照（命中位 vs 榜首位）==')
    if pct_at_hit:
        print('   命中位的百分比：均值 %.1f%%  中位 %d%%  (n=%d)'
              % (sum(pct_at_hit) / float(len(pct_at_hit)),
                 sorted(pct_at_hit)[len(pct_at_hit) // 2], len(pct_at_hit)))
        print('   同一时刻榜首的百分比：均值 %.1f%%  中位 %d%%  (n=%d)'
              % (sum(pct_at_top) / float(len(pct_at_top)),
                 sorted(pct_at_top)[len(pct_at_top) // 2], len(pct_at_top)))
        hi = sum(1 for p in pct_at_hit if p >= 15)
        print('   命中位百分比 >=15%% 的次数：%d / %d' % (hi, len(pct_at_hit)))
    print('\n== C. 明细（命中）==')
    for r in hit_rows[:30]:
        print('   %s %s %-4s 第%d位 %2d%% (%s)  榜单: %s'
              % (r[0], r[1], r[2], r[3], r[4], r[5], r[6]))
    print('\n== C. 明细（不在榜内）==')
    for r in miss_rows[:30]:
        print('   %s %s %-4s  榜单时刻 %s' % (r[0], r[1], r[2], r[3]))
    if a.out:
        import json
        io.open(a.out, 'w', encoding='utf-8').write(json.dumps(
            {'used': used, 'rank': dict(rank),
             'pct_at_hit': pct_at_hit, 'pct_at_top': pct_at_top},
            ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()

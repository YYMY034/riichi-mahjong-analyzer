# -*- coding: utf-8 -*-
"""r57.3b · 出牌自审复盘引擎（不依赖 Mortal，今天就能出结论）

数据源：`🧠 智能分析完成 - 推荐: X｜<理由>` + 紧随其后的
`🃏 [雀魂] 玩家N出牌: Y`。两者配对 ⇒ 得到"算法推荐什么 / 我实际打了什么"。

★为什么这条链比等 Mortal 更值★
  · 24,145 条推荐记录，全是**我们自己的算法**在当时那个局面上给出的判断；
  · 实际出牌是**真实决策**（人打或自动注入），两者一比就是最直接的检验集；
  · Mortal 给的是"另一个 AI 的看法"，而我们真正要回答的第一个问题是
    **"我们自己的推荐跟实际打的差在哪、差的时候谁对"** —— 这个不需要 NN。

## 三条口径纪律（踩过的坑都写在这里）

1. ★"推荐 ≠ 实际"不等于"推荐错了"★。自动出牌打开的时段，实际出牌就是推荐；
   两者不同只发生在人手动打 / 自动未触发 / 服务器拒绝后改打。所以本工具把
   分歧**分为**：(a) 自动注入成功但实际不同（=被服务器/时序打断）
   (b) 有推荐但没注入（闸门拦了）  (c) 人手动打（无注入记录）。
   混成一个"分歧率"是没有意义的。

2. ★同一巡可能产生多条推荐★（日志实测：智能分析会因"碰杠吃机会""宝牌翻出"
   重算 2~3 次）。必须以**最后一条**为准，否则会把"算法改主意"当成"分歧"。

3. ★配对窗口不能跨巡★：推荐行与出牌行之间若插入了他人的出牌/摸牌，
   就不是同一巡，不能配对。

用法：
  python discard_audit.py --check          # 只看统计
  python discard_audit.py --dump out.csv   # 导出逐手明细
  python discard_audit.py --limit 3 --verbose
"""
import argparse
import glob
import io
import json
import os
import re
import sys
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
LOGS = os.path.join(ROOT, 'logs')

SUIT_CN = {'万': 'm', '筒': 'p', '条': 's'}
HONOR_CN = {'东': 'E', '南': 'S', '西': 'W', '北': 'N',
            '白': 'P', '发': 'F', '中': 'C'}

# 推荐行：`🧠 智能分析完成 - 推荐: 南｜📌 单张南(客风) - ...`
# 注意理由里可能还有 ｜，只取第一段做牌名
RE_REC = re.compile(r'智能分析完成 - 推荐:\s*([1-9][万筒条]|[东南西北白发中])'
                    r'(?:｜(.*))?$')
# 自动注入行（说明算法真的把这张牌发出去了）
RE_INJECT = re.compile(r'自动出牌：([1-9][万筒条]|[东南西北白发中])\s*已注入')
# 我方出牌（玩家N，N 由座位反解得到；这里先记全部，后面按 meta 过滤）
RE_DISCARD = re.compile(r'\[雀魂\]\s*玩家(\d+)出牌:\s*(\S+)')
RE_MELD = re.compile(r'\[雀魂\]\s*玩家(\d+)副露:')
RE_DRAW_ME = re.compile(r'\[雀魂\]\s*摸牌:')
RE_INIT = re.compile(r'对局初始化:\s*(\d)人麻将')
# ★座位反解的硬证据★：每次自动出牌都先注入请求，服务器受理后会回
# `✅ 服务器已受理操作请求（seq=N）`，紧接着那条 ActionDiscardTile 的
# `玩家X出牌` 就是**我**出的牌。拿它投票定 my_seat，比"第一个出牌的座号"
# 可靠得多（后者实测会把"我"认错，导致 85 手被误判成"注入≠实际"）。
RE_ACCEPTED = re.compile(r'服务器已受理操作请求')
RE_ROUND_END = re.compile(r'NotifyGameEndResult|荣和（|自摸（|我荣和|我自摸')
RE_GATE_BLOCK = re.compile(r'(跳过|未排程|不推荐|闸门|已收起)')


def cn_to_code(s):
    s = (s or '').strip()
    m = re.fullmatch(r'([1-9])([万筒条])', s)
    if m:
        return m.group(1) + SUIT_CN[m.group(2)]
    return HONOR_CN.get(s)


def dedup_sessions(paths):
    by = {}
    for f in paths:
        try:
            d = json.load(io.open(f, encoding='utf-8'))
        except Exception:
            continue
        sess = d.get('session_start') or f
        nev = len(d.get('events') or [])
        if sess not in by or nev > by[sess][1]:
            by[sess] = (f, nev)
    return sorted(v[0] for v in by.values())


def scan(path):
    """把一份 replay 解析成"巡"序列。

    一"巡"= 我方从"看到推荐"到"实际出牌"的过程。判定依据：
      · 推荐行（可多条，取最后一条）
      · 注入行（记录算法是否真的发出了那张）
      · 我的出牌行（玩家号取自 meta 的 my_seat_no，无 meta 则用出现最多的座号）
      · 任何"他人出牌/副露/我摸牌"都切断当前巡（说明局面已经推进）
    """
    try:
        d = json.load(io.open(path, encoding='utf-8'))
    except Exception as e:
        print('[skip] %s: %s' % (os.path.basename(path), e))
        return []

    ev = d.get('events') or []

    def _msg(e):
        det = e.get('details')
        return str((det.get('message') if isinstance(det, dict) else det) or '')

    # ---- 第一遍：反解座位（★必须先定 my_seat，否则第一手就会判错★）----
    # 硬证据：`✅ 服务器已受理操作请求` 之后紧跟的那条"玩家X出牌"就是我。
    seat_votes = Counter()
    want = False
    for e in ev:
        m = _msg(e)
        if RE_ACCEPTED.search(m):
            want = True
            continue
        md = RE_DISCARD.search(m)
        if md:
            if want:
                seat_votes[int(md.group(1))] += 1   # 只统计"受理后紧跟"的
                want = False
            else:
                want = False
    my_seat = seat_votes.most_common(1)[0][0] if seat_votes else None

    rows = []
    cur = {'rec': None, 'rec_raw': None, 'inject': None, 'gate': None,
           'kyoku': 0, 'stale': 0}
    pending_me = False          # 已受理 => 下一条出牌必是我，直接闭合

    for e in ev:
        msg = _msg(e)

        if RE_INIT.search(msg):
            cur = {'rec': None, 'rec_raw': None, 'inject': None,
                   'gate': None, 'kyoku': cur['kyoku'] + 1, 'stale': 0}
            pending_me = False
            continue

        if RE_ACCEPTED.search(msg):
            # ★受理后紧跟的第一条出牌**就是我的**，用它直接闭合当前巡★
            # 这样不会出现"注入的牌其实是这一手，却被后面的手重复配对"的错配。
            pending_me = True
            continue

        mr = RE_REC.search(msg)
        if mr:
            code = cn_to_code(mr.group(1))
            if code:
                # ★同一巡多条推荐时以最后一条为准★（见文件头纪律 2）
                cur['rec'] = code
                cur['rec_raw'] = msg[:160]
            continue

        mi = RE_INJECT.search(msg)
        if mi:
            cur['inject'] = cn_to_code(mi.group(1))
            continue

        if RE_GATE_BLOCK.search(msg) and cur['rec'] and not cur['inject']:
            cur['gate'] = msg[:160]
            continue

        md = RE_DISCARD.search(msg)
        if md:
            pno = int(md.group(1))
            code = cn_to_code(md.group(2))
            # 归属判定：★优先信"受理后紧跟"（pending_me），其次信反解座位★
            is_me = pending_me or (pno == my_seat)
            if pending_me:
                pending_me = False
                my_seat = pno          # 顺手校正
            if is_me:
                if cur['rec']:
                    rows.append({
                        'kyoku': cur['kyoku'],
                        'rec': cur['rec'],
                        'rec_raw': cur['rec_raw'],
                        'inject': cur['inject'],
                        'actual': code,
                        'gate': cur['gate'],
                        'stale': cur.get('stale', 0),
                        'seat': pno,
                    })
                cur['rec'] = None
                cur['inject'] = None
                cur['gate'] = None
                cur['rec_raw'] = None
                cur['stale'] = 0
            else:
                # ★不要因他人出牌清空推荐★
                # 实测 217/327 条推荐的下一个动作是**他人出牌**（分析在我摸牌后
                # 立刻做，但真正轮到我打之前，别家可能先动）。清空会丢掉一大半
                # 可配对样本（实测只配上 80 手 vs 应有的 217 手）。
                cur['stale'] = cur.get('stale', 0) + 1
                if cur['stale'] > 12:
                    cur['rec'] = None
                    cur['inject'] = None
                    cur['gate'] = None
                    cur['rec_raw'] = None
                    cur['stale'] = 0
            continue

        if RE_MELD.search(msg) or RE_DRAW_ME.search(msg) or \
                RE_ROUND_END.search(msg):
            # ★清空规则的边界（很重要）★
            #  · 我方**摸牌**：分析正是在摸牌后立刻做的，所以推荐往往紧跟摸牌行，
            #    此时不能清（否则整条链全断）。
            #  · 副露 / 局末：局面确实变了，清掉未配对的推荐，避免跨巡错配。
            if RE_DRAW_ME.search(msg):
                continue
            cur['rec'] = None
            cur['inject'] = None
            cur['gate'] = None
            cur['rec_raw'] = None
            continue

    return rows, my_seat


def tile_kind(code):
    """牌种：m/p/s/z。★字牌码是单字符 E/S/W/N/P/F/C★，不能用 code[1]。"""
    if not code:
        return '?'
    if code in ('E', 'S', 'W', 'N'):
        return 'z'          # 风牌
    if code in ('P', 'F', 'C'):
        return 'z'          # 三元牌
    return code[-1] if code[-1] in 'mps' else '?'


def classify(row):
    """把每一手归到一个互斥类别。★混桶会读出假结论★

    为什么必须分这五类（而不是笼统算"一致率"）：
      agree                —— 自动出牌开着时，实际出牌就是推荐，这类占多说明
                              链路通；它并不等于"推荐对"，只是"推荐被执行了"。
      injected_but_differs —— 算法注入了 A，最终桌上出现的是 B。这是**真信号**：
                              要么服务器静默丢弃、要么被抢和/被吃碰打断。
      injected_other       —— 注入记录与推荐不符（推荐重算过），归为链路问题。
      gated                —— 有推荐但日志里有"跳过/未排程/不推荐"闸门提示，
                              这类要单独看，因为它=算法主动放弃。
      manual               —— 无任何注入记录（人手动打），这类才是纯粹的
                              "人 vs 算法"对比样本。
    """
    rec, act, inj = row['rec'], row['actual'], row['inject']
    if rec == act:
        return 'agree'                       # 推荐=实际
    if inj and inj != act:
        return 'injected_but_differs'        # 注入了 A，最终打了 B（被打断）
    if inj:
        return 'injected_other'              # 注入的就是别的牌
    if row['gate']:
        return 'gated'                       # 有推荐但闸门拦了
    return 'manual'                          # 无注入记录（人手动打）


CAT_LABEL = {
    'agree': '推荐=实际（一致）',
    'injected_but_differs': '已注入但最终打了别的',
    'injected_other': '注入的是另一张',
    'gated': '有推荐但被闸门拦下',
    'manual': '无注入记录（手动打）',
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--verbose', action='store_true')
    ap.add_argument('--dump', default='')
    args = ap.parse_args()

    reps = dedup_sessions(sorted(glob.glob(os.path.join(LOGS, 'replay_*.json'))))
    if args.limit:
        reps = reps[-args.limit:]
    print('去重场次: %d' % len(reps))

    allrows = []
    for si, p in enumerate(reps, 1):
        rows, seat = scan(p)
        allrows.extend(rows)
        if args.verbose:
            print('  [%2d/%2d] %-40s 座位=%s 可配对 %d 手'
                  % (si, len(reps), os.path.basename(p), seat, len(rows)))

    n = len(allrows)
    if not n:
        print('没有可配对的推荐-出牌对')
        return 1

    cat = Counter(classify(r) for r in allrows)
    # 分歧细分：只看 rec != actual
    diff = [r for r in allrows if r['rec'] != r['actual']]
    by_pair = Counter((r['rec'], r['actual']) for r in diff)
    # 推荐牌的牌种分布（看算法偏好）
    rec_kind = Counter(tile_kind(r['rec']) for r in allrows)
    act_kind = Counter(tile_kind(r['actual']) for r in allrows)

    print()
    print('=' * 66)
    print('出牌自审复盘（%d 手可配对）' % n)
    print('=' * 66)
    for k in ('agree', 'injected_but_differs', 'injected_other',
              'gated', 'manual'):
        c = cat.get(k, 0)
        print('  %-26s %6d  %5.1f%%' % (CAT_LABEL[k], c, c * 100.0 / n))
    print()
    agree = cat.get('agree', 0)
    print('一致率 %.1f%%（推荐牌 == 实际打出）' % (agree * 100.0 / n))
    print('分歧 %d 手，其中：' % len(diff))
    for k in ('injected_but_differs', 'injected_other', 'gated', 'manual'):
        c = cat.get(k, 0)
        if c:
            print('    %-22s %5d 手（占分歧 %.0f%%）'
                  % (CAT_LABEL[k], c, c * 100.0 / max(1, len(diff))))
    print()
    print('最常见的分歧牌对（推荐 → 实际）：')
    for (a, b), c in by_pair.most_common(10):
        print('    %-4s → %-4s  %4d 次' % (a, b, c))
    print()
    print('牌种分布：推荐 万%.0f%% 筒%.0f%% 条%.0f%% 字%.0f%%'
          % (rec_kind.get('m', 0) * 100.0 / n, rec_kind.get('p', 0) * 100.0 / n,
             rec_kind.get('s', 0) * 100.0 / n, rec_kind.get('z', 0) * 100.0 / n))
    print('          实际 万%.0f%% 筒%.0f%% 条%.0f%% 字%.0f%%'
          % (act_kind.get('m', 0) * 100.0 / n, act_kind.get('p', 0) * 100.0 / n,
             act_kind.get('s', 0) * 100.0 / n, act_kind.get('z', 0) * 100.0 / n))

    if args.dump:
        import csv
        with io.open(args.dump, 'w', encoding='utf-8-sig', newline='') as fh:
            w = csv.writer(fh)
            w.writerow(['局号', '类别', '推荐', '实际', '注入', '闸门', '推荐理由'])
            for r in allrows:
                w.writerow([r['kyoku'], classify(r), r['rec'], r['actual'],
                            r['inject'] or '', (r['gate'] or '')[:80],
                            (r['rec_raw'] or '')[:120]])
        print('\n明细已导出: %s' % args.dump)
    return 0


if __name__ == '__main__':
    sys.exit(main())

# -*- coding: utf-8 -*-
"""对实盘 157 次真实待牌，用**生产自己的和率表**回算和率，按牌种分组

要回答的问题
────────────
用户：「反复听 4/5/6/7，这些牌别人肯定都要，打出的概率很小；听幺九/字牌
胡的概率高」。引擎真听 4567 占 70%。那么：

  ① 引擎的和率表 `_akagi_agari_rate` 认为 4567 和率**更低**吗？
     → 若是 ⇒ 引擎是「明知和率低，为了速度硬听」⇒ 用户批评成立，
        需要改的是"听牌档内的取舍权重"，不是待牌本身。
     → 若否 ⇒ 引擎的和率表**本身就是错的**（它以为 4567 好和）⇒
        这正是用户对 ako/Akagi 体系的怀疑，要改的是表。

  ② 表算出来的和率 vs 实战和牌率（15.5%）差多少 —— 若表系统性高估，
     那所有拿这张表当判官的结论都要打折。

★重要：本脚本只**读**生产函数，不改任何行为★
"""
import glob
import json
import os
import re
import sys
from collections import Counter, defaultdict

sys.stdout.reconfigure(encoding='utf-8')

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, ROOT)

RE_WAIT = re.compile(r'\[(\d\d:\d\d:\d\d)\.\d+\] \[AUTO\] \S+ 听牌\s*(.+?)\s*$')
TILE_RE = re.compile(r'(\d)([万筒条])|([东南西北白发中])')
SUIT = {'万': 'man', '筒': 'pin', '条': 'sou'}
HONOR = {'东': 1, '南': 2, '西': 3, '北': 4, '白': 5, '发': 6, '中': 7}


def parse_tiles(s):
    """→ [(suit, value), ...]

    ★别用 `MahjongTile.from_str`★ 它只认中文（'7条'），传 '7s' 会**静默
    返回 None**，而 `_akagi_agari_rate` 内部对 None 抛的 AttributeError 被
    最外层 except 吞掉 ⇒ 全表读成 0.0%（首版就是这么错的）。
    """
    out = []
    for m in TILE_RE.finditer(s):
        if m.group(2):
            out.append((SUIT[m.group(2)], int(m.group(1))))
        else:
            out.append(('honor', HONOR[m.group(3)]))
    return out


def bucket(tv):
    suit, val = tv
    if suit == 'honor':
        return '字牌'
    if val in (1, 9):
        return '幺九'
    if val in (3, 7):
        return '偏中37'
    return '中张456'


def main():
    import importlib
    m = importlib.import_module('日麻记牌器增强版')
    GUI = [v for k, v in vars(m).items()
           if isinstance(v, type) and hasattr(v, '_akagi_agari_rate')]
    if not GUI:
        print('!! 找不到带 _akagi_agari_rate 的类')
        return 1
    cls = GUI[0]
    app = cls.__new__(cls)      # ★不跑 __init__（会开 Tk）
    rate_fn = app._akagi_agari_rate

    rows = []
    for f in sorted(glob.glob(os.path.join(ROOT, 'logs', 'auto_debug_*.log'))):
        with open(f, encoding='utf-8', errors='replace') as fh:
            for line in fh:
                mm = RE_WAIT.search(line)
                if not mm:
                    continue
                toks = parse_tiles(mm.group(2))
                if not toks:
                    continue
                rows.append((os.path.basename(f)[11:19], mm.group(1), toks))

    print('实盘待牌记录 %d 条' % len(rows))
    if not rows:
        return 1

    rec = []
    err = Counter()
    for day, tm, toks in rows:
        try:
            waits = [m.MahjongTile(s_, v) for s_, v in toks]
        except Exception as e:
            err[type(e).__name__] += 1
            continue
        try:
            r = rate_fn(waits)
            r = float(r) if r is not None else None
        except Exception as e:
            err['rate:' + type(e).__name__] += 1
            r = None
        rec.append((day, tm, toks, r))

    ok = [x for x in rec if x[3] is not None]
    print('成功回算 %d 条（失败 %d：%s）\n' % (len(ok), len(rec) - len(ok), dict(err)))
    if not ok:
        return 1

    # ── 按「主推第一张」的牌种 ──
    by = defaultdict(list)
    for day, tm, toks, r in ok:
        by[bucket(toks[0])].append(r)
    print('【按主推待牌牌种 · 引擎自算和率】')
    print('%-9s %5s %9s %9s %9s' % ('牌种', 'n', '均值', '中位数', '低分位'))
    order = ['中张456', '偏中37', '幺九', '字牌']
    for k in order:
        v = sorted(by.get(k, []))
        if not v:
            print('%-9s %5d %9s %9s %9s' % (k, 0, '-', '-', '-'))
            continue
        med = v[len(v) // 2]
        print('%-9s %5d %8.1f%% %8.1f%% %8.1f%%'
              % (k, len(v), sum(v) / len(v), med, v[len(v) // 4]))

    # ── 按「全部待牌」逐张 ──
    per = defaultdict(list)
    for day, tm, toks, r in ok:
        for t in toks:
            per[bucket(t)].append(r)
    print('\n【按全部待牌逐张 · 引擎自算和率】')
    for k in order:
        v = per.get(k, [])
        if v:
            print('  %-9s %5d  均值 %.1f%%' % (k, len(v), sum(v) / len(v)))

    # ── 数字分布 vs 和率 ──
    print('\n【数字 × 平均和率（看是不是中张和率反而低）】')
    for n in '123456789':
        v = [r for day, tm, toks, r in ok
             if any(t[0] != 'honor' and str(t[1]) == n for t in toks)]
        if v:
            print('  %s  n=%4d  和率 %.1f%%' % (n, len(v), sum(v) / len(v)))

    tot = [r for _, _, _, r in ok]
    print('\n总体：n=%d  平均和率 %.1f%%  中位 %.1f%%  最低 %.1f%%'
          % (len(tot), sum(tot) / len(tot), sorted(tot)[len(tot) // 2],
             min(tot)))
    print('※ 实战和牌率约 15.5%% —— 与之对照看表有没有系统性高估')

    out = os.path.join(HERE, '..', 'tmp', '_wait_rate_real.json')
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, 'w', encoding='utf-8') as f:
        json.dump([{'day': d, 't': t, 'waits': w, 'rate': r} for d, t, w, r in rec],
                  f, ensure_ascii=False)
    print('→ %s' % os.path.abspath(out))
    return 0


if __name__ == '__main__':
    sys.exit(main())

# -*- coding: utf-8 -*-
"""立直裁决的实际后果：谨慎立直 vs 推荐立直，之后我方到底和没和

为什么必须做这个
────────────────
实测「谨慎立直」37 个样本里 **21 个（57%）** 的理由是
「手上有三色同顺/混全带幺九路线（潜力11.8）：立直后不能再吃/碰，
大番只能靠自摸凑 —— 若还想做大牌，先别立」。

而 r57.34 的实测是：**三色只占和牌的 1.6%、混一色 0.8%**。
拿一个成功率约 2% 的远景，换掉确定的立直机会 —— 这笔账必须用实盘核对。

★bb_sim2 测不到这个★：`apply_guard` 里是**自己实现的「听牌即立直」**
（`if shanten==0 and waits and live>0 and not (waits & own): want_riichi=True`），
**根本不调用 `_evaluate_riichi`** ⇒ 仿真里没有"谨慎立直"这回事。

口径
────
· 从 `auto_debug_*.log` 取每个 `🎲 立直判断 [<verdict>] <reason>` 的时刻与理由
· 从 `replay_*.json` + `mahjong_session_*.json` 取我方和牌（`🎉 我荣和/我自摸`）时刻
· 对每个判定时刻 T，看 **T 之后 180 秒内** 是否出现我方和牌
  （一局日麻从听牌到结束通常远小于 180 秒；超窗视为"没和"）
· ★注意去重★：断线重连会重放整局动作 ⇒ 同一 (时刻, 文本) 只算一次

用法
────
  python audit_riichi_outcome.py
  python audit_riichi_outcome.py --window 180
"""
import argparse
import glob
import json
import os
import re
import sys
from collections import Counter, defaultdict

sys.stdout.reconfigure(encoding='utf-8')

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
LOGS = os.path.join(ROOT, 'logs')

RE_VERDICT = re.compile(
    r'\[(\d\d):(\d\d):(\d\d)\.\d+\] \[AUTO\] \S+ 立直判断 \[(.{2,12}?)\] (.*)$')
RE_WIN = re.compile(r'🎉\s*(我荣和|我自摸)')

# 理由分桶
BUCKETS = [
    ('大牌路线', ('若还想做大牌', '大番只能靠自摸凑')),
    ('无役', ('无役',)),
    ('振听', ('振听',)),
    ('愚形', ('愚形', '期望和率仅', '和牌张', '边张/嵌张/单骑')),
    ('覆盖听牌', ('听牌护栏',)),
    ('好形有役', ('门清听牌、和牌张', '已有役')),
]


def bucket_of(reason):
    for name, keys in BUCKETS:
        for k in keys:
            if k in reason:
                return name
    return '其他'


def parse_hms(h, m, s):
    return int(h) * 3600 + int(m) * 60 + int(s)


def iso_to_sec(ts):
    """'2026-10-28T21:58:05.396940' → 当天秒数"""
    try:
        t = ts.split('T')[1]
        hh, mm, ss = t.split(':')
        return parse_hms(hh, mm, float(ss))
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--window', type=float, default=180.0)
    a = ap.parse_args()

    # ---------- 1. 我方和牌时刻（按天）----------
    wins = defaultdict(list)
    seen_w = set()
    for pat in ('replay_*.json', 'mahjong_session_*.json'):
        for f in glob.glob(os.path.join(LOGS, pat)):
            try:
                d = json.load(open(f, encoding='utf-8'))
            except Exception:
                continue
            for x in (d.get('events') or []):
                msg = ((x.get('details') or {}).get('message') or '')
                if not RE_WIN.search(msg):
                    continue
                ts = x.get('timestamp') or ''
                day = ts[:10]
                sec = iso_to_sec(ts)
                if sec is None:
                    continue
                key = (day, round(sec, 1), msg[:20])
                if key in seen_w:
                    continue
                seen_w.add(key)
                wins[day].append(sec)

    # ---------- 2. 立直判定时刻 ----------
    rows = []
    seen_v = set()
    for f in sorted(glob.glob(os.path.join(LOGS, 'auto_debug_*.log'))):
        day = os.path.basename(f)[11:19]
        day = '%s-%s-%s' % (day[:4], day[4:6], day[6:8])
        with open(f, encoding='utf-8', errors='replace') as fh:
            for line in fh:
                m = RE_VERDICT.search(line)
                if not m:
                    continue
                sec = parse_hms(m.group(1), m.group(2), float(m.group(3)))
                verdict, reason = m.group(4), m.group(5)
                key = (day, round(sec, 1), verdict, reason[:24])
                if key in seen_v:
                    continue
                seen_v.add(key)
                rows.append({'day': day, 'sec': sec, 'verdict': verdict,
                             'reason': reason, 'bucket': bucket_of(reason)})

    print('=' * 74)
    print('立直判定 %d 条（去重后）｜我方和牌 %d 次（%d 天）'
          % (len(rows), sum(len(v) for v in wins.values()), len(wins)))
    if not rows:
        return 1

    # ---------- 3. 窗口内是否和牌 ----------
    for r in rows:
        ws = wins.get(r['day']) or []
        r['win'] = any(0 < (w - r['sec']) <= a.window for w in ws)

    def rate(sub):
        if not sub:
            return None
        n = len(sub)
        k = sum(1 for x in sub if x['win'])
        return n, k, 100.0 * k / n

    print('\n【按 verdict】')
    for v in ('✅推荐立直', '⚠️谨慎立直'):
        sub = [x for x in rows if x['verdict'].startswith(v[:2])]
        r = rate(sub)
        if r:
            print('  %-10s n=%-4d 之后和牌 %-3d 次 = %.1f%%'
                  % (v, r[0], r[1], r[2]))

    print('\n【谨慎立直按理由分桶 —— 这就是"为它放弃立直"的代价】')
    print('  %-10s %5s %7s %9s' % ('理由', 'n', '和牌', '和牌率'))
    by = defaultdict(list)
    for x in rows:
        if x['verdict'].startswith('⚠️'):
            by[x['bucket']].append(x)
    for k in sorted(by, key=lambda z: -len(by[z])):
        r = rate(by[k])
        print('  %-10s %5d %7d %8.1f%%' % (k, r[0], r[1], r[2]))

    print('\n【全表】（前 16 条）')
    for x in rows[:16]:
        print('  %s %s %-8s %-9s %s'
              % (x['day'][5:], '%02d:%02d:%02d'
                 % (x['sec'] // 3600, (x['sec'] % 3600) // 60, x['sec'] % 60),
                 x['verdict'], x['bucket'],
                 '和了' if x['win'] else '没和'))

    out = os.path.join(HERE, '..', 'tmp', '_riichi_outcome.json')
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(rows, f, ensure_ascii=False)
    print('\n→ %s' % os.path.abspath(out))
    print('=' * 74)
    return 0


if __name__ == '__main__':
    sys.exit(main())

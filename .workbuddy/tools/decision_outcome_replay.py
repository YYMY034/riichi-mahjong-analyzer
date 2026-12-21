# -*- coding: utf-8 -*-
"""r58.67：决策 → 结果 反查（把"不确定"变成"确定"）。

用户 2026-11-06：「怎么让这些不确定变为确定」

## 为什么能确定

r58.66 我说"差值 1~3 的那约 40 手没逐手验证"。但**结果信号是存在的**：

- `logs/replay_*_game_end.json` 的 `🎉 玩家N荣和 X番Y符：…（Z点）`
  ⇒ 和牌者座位 + 番数 + 点数 + 时间戳
- `auto_debug` 的 `[PLAY] 注入出牌 X → …` + `落地确认：X 已生效`
  ⇒ 我方出牌的精确时刻

**打出后 N 秒内出现和牌 ⇒ 极大概率是这次出牌点炮**（日麻荣和是即时的）。

### 已确认的一个实锤

```
[11:55:13.956] 保向听组全是危险牌(白/4条/3条)且明显超线(危险7 >= 门槛7)
               ⇒ 否决向听优先，保持安全牌打头          ← 判对了
[11:55:13.963] Top1 退向听后置闸门：1筒（向听2）→ 白（向听1）  ← 被推翻
[11:55:18.049] 落地确认：白 已生效
[11:55:23]    玩家2荣和 6番30符（12000点）              ← 5 秒后点炮
```

⇒ 「守门判对了、被下游层推翻、然后点炮」这条链**是可证的**。

## 本脚本做什么

把「我方每次出牌」与「N 秒内的和牌事件」配对，输出：

1. **确认点炮**：出牌后 ≤N 秒内有人荣和，且和牌张 == 我打出的牌
2. **疑似点炮**：出牌后 ≤N 秒内有人荣和（和牌张未知时）
3. **被推翻且点炮**：`⚠被改回` 的手 + 之后点炮 ⇒ **最高价值样本**
4. 每类的危险度分布

## 用法

    python -X utf8 .workbuddy/tools/decision_outcome_replay.py 20261106 [--window 8]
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
LOGDIR = os.path.join(ROOT, 'logs')

_HON = {'东': '1z', '南': '2z', '西': '3z', '北': '4z',
        '白': '5z', '发': '6z', '中': '7z'}
_SUIT = {'万': 'm', '筒': 'p', '条': 's'}

# 我方出牌（注入 + 落地确认）
RE_INJECT = re.compile(
    r'^\[(\d\d):(\d\d):([\d.]+)\].*?\[PLAY\] 注入出牌 (\S+) → (\S+)')
RE_LANDED = re.compile(
    r'^\[(\d\d):(\d\d):([\d.]+)\].*?\[PLAY\] 落地确认：(\S+) 已生效')
# FINAL 行（含是否被改回）
RE_FINAL = re.compile(
    r'^\[(\d\d):(\d\d):([\d.]+)\].*?\[FINAL\] 最终出牌 (\S+)'
    r'｜危险 (\d+)（本巡最低 (\d+)）')
RE_REVERT = re.compile(r'⚠被改回：(\S+)')
# 和牌事件（replay）
RE_HORA_MSG = re.compile(
    r'🎉\s*(玩家(\d+)|我)(荣和|自摸)\s*(\d+)?番?')
RE_HORA_TILE = re.compile(r'和牌\s*(\d)([mps])')


def pai_cn_to_mjai(t):
    t = (t or '').strip()
    if not t:
        return None
    if len(t) == 2 and t[1] in 'mpsz' and t[0].isdigit():
        return t
    if t in _HON:
        return _HON[t]
    if len(t) == 2 and t[1] in _SUIT:
        return t[0] + _SUIT[t[1]]
    return None


def sec(hh, mm, ss):
    return int(hh) * 3600 + int(mm) * 60 + float(ss)


def parse_my_plays(day):
    """我方每次出牌：[(时刻, 牌, 危险度, 本巡最低, 被哪层改回)]"""
    p = os.path.join(LOGDIR, 'auto_debug_%s.log' % day)
    if not os.path.exists(p):
        return []
    out = []
    cur = None
    for ln in io.open(p, encoding='utf-8', errors='replace'):
        m = RE_FINAL.match(ln)
        if m:
            hh, mm, ss, tile, d, dmin = m.groups()
            rv = RE_REVERT.search(ln)
            cur = {
                't': sec(hh, mm, ss),
                'tile': pai_cn_to_mjai(tile) or tile,
                'danger': int(d),
                'dmin': int(dmin),
                'revert': rv.group(1) if rv else None,
                'landed': None,
            }
            out.append(cur)
            continue
        m = RE_LANDED.search(ln)
        if m and cur is not None:
            hh, mm, ss, tile = m.groups()
            cur['landed'] = sec(hh, mm, ss)
    return out


def parse_hora(day):
    """和牌事件：[(时刻, 座位, 番数, 和牌张, 原文)]，跨文件去重。"""
    seen = set()
    rows = []
    for f in sorted(glob.glob(os.path.join(
            LOGDIR, 'replay_%s_*_game_end.json' % day))):
        try:
            d = json.load(io.open(f, encoding='utf-8'))
        except Exception:
            continue
        for e in (d.get('events') or []):
            msg = str((e.get('details') or {}).get('message', ''))
            if '🎉' not in msg or ('荣和' not in msg and '自摸' not in msg):
                continue
            ts = str(e.get('timestamp', ''))
            key = (ts, msg)
            if key in seen:
                continue
            seen.add(key)
            m = re.match(r'^(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)',
                         ts)
            if not m:
                continue
            t = sec(m.group(4), m.group(5), m.group(6))
            mm2 = RE_HORA_MSG.search(msg)
            seat = None
            if mm2:
                seat = -1 if mm2.group(2) is None else int(mm2.group(2))
            han = int(mm2.group(4)) if (mm2 and mm2.group(4)) else None
            mt = RE_HORA_TILE.search(msg)
            tile = (mt.group(1) + mt.group(2)) if mt else None
            is_ron = '荣和' in msg
            rows.append({'t': t, 'seat': seat, 'han': han, 'tile': tile,
                         'ron': is_ron, 'msg': msg})
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('days', nargs='*', default=['20261106'])
    ap.add_argument('--window', type=float, default=8.0,
                    help='出牌后多少秒内算"这次点炮"')
    a = ap.parse_args()
    W = a.window

    tot_play = 0
    tot_hora = 0
    conf = []        # 确认点炮（和牌张 == 我打的牌）
    susp = []        # 疑似点炮（时间窗内荣和但牌面未知）
    revert_hit = []  # 被下游层改回 + 之后点炮
    ddist = Counter()        # 所有被点炮的牌的危险度
    ddist_hit = Counter()    # 命中（点炮）的牌的危险度
    revert_all = 0

    for day in a.days:
        plays = parse_my_plays(day)
        horas = parse_hora(day)
        tot_play += len(plays)
        tot_hora += len(horas)
        for pl in plays:
            ddist[pl['danger']] += 1
            if pl['revert']:
                revert_all += 1
            t0 = pl['landed'] if pl['landed'] else pl['t']
            if t0 is None:
                continue
            nxt = None
            for h in horas:
                if not h['ron']:
                    continue
                if 0 <= h['t'] - t0 <= W:
                    if nxt is None or h['t'] < nxt['t']:
                        nxt = h
            if not nxt:
                continue
            ddist_hit[pl['danger']] += 1
            rec = (day, pl, nxt)
            if nxt['tile'] and nxt['tile'] == pl['tile']:
                conf.append(rec)
            else:
                susp.append(rec)
            if pl['revert']:
                revert_hit.append(rec)

    print('=' * 70)
    print('决策 → 结果 反查（窗口 %.1f 秒）' % W)
    print('=' * 70)
    print('我方出牌 %d 次 ｜ 和牌事件 %d 个 ｜ 其中被改回 %d 次'
          % (tot_play, tot_hora, revert_all))
    print()
    print('★确认点炮（和牌张 == 我打的牌）★  %d 次' % len(conf))
    for day, pl, h in conf:
        print('  %s 打 %-4s（危%d 最低%d）%s → %s %.0f番'
              % (day[4:], pl['tile'], pl['danger'], pl['dmin'],
                 ('｜改回:' + pl['revert']) if pl['revert'] else '',
                 '玩家%d' % h['seat'] if h['seat'] is not None else '?',
                 h['han'] or 0))
    print()
    print('○ 疑似点炮（时间窗内荣和，牌面未记录）  %d 次' % len(susp))
    for day, pl, h in susp[:10]:
        print('  %s 打 %-4s（危%d）%s → 玩家%s %s番'
              % (day[4:], pl['tile'], pl['danger'],
                 ('｜改回:' + pl['revert']) if pl['revert'] else '',
                 h['seat'], h['han']))

    print()
    print('=' * 70)
    print('★最高价值：被下游层改回 + 之后点炮★  %d 次' % len(revert_hit))
    print('=' * 70)
    for day, pl, h in revert_hit:
        print('  %s 打 %-4s 危%d（最低%d）｜被「%s」改回 → 点炮 %s番'
              % (day[4:], pl['tile'], pl['danger'], pl['dmin'],
                 pl['revert'], h['han']))
    if not revert_hit:
        print('  （无）')

    print()
    print('=' * 70)
    print('危险度 → 实际点炮率（这是"确定"的标定）')
    print('=' * 70)
    print('%-6s %-8s %-8s %s' % ('危险度', '出牌', '点炮', '点炮率'))
    tot_h = sum(ddist_hit.values())
    tot_n = sum(ddist.values())
    for d in sorted(ddist):
        n = ddist[d]
        h = ddist_hit.get(d, 0)
        print('%-6d %-8d %-8d %s' % (d, n, h,
                                     ('%.1f%%' % (100.0 * h / n)) if n else '-'))
    print('-' * 40)
    print('合计 %d 手 / %d 次点炮 = %.2f%%'
          % (tot_n, tot_h, 100.0 * tot_h / tot_n if tot_n else 0))


if __name__ == '__main__':
    main()

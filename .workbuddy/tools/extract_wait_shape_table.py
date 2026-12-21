# -*- coding: utf-8 -*-
"""r58.64：从 auto_debug 日志抽取「立直待形条件表」。

用户 2026-11-06：
  「你上面三样日志里都有，只是还没接上。接上」

## 三样数据在日志里的确切格式

1. **对手立直 + 待形**（`[WAIT]` 行）
   ```
   [02:19:20] [WAIT] [WAIT] 上家听牌率63%要: 5条7%·6万7%·5万6%
              ｜ 对家要: 4筒6%·5条6%·7条4%
              ｜ 下家[已立直]要(两面): 7万6%·6万4%·4筒3%
   ```
   ⇒ `[已立直]` 标记哪家立直；`要(两面)` 是引擎给该家的待形判断。

2. **我立直 + 听牌**（`[RIICHI]` 行）
   ```
   [02:28:32] [RIICHI] 我立直落点｜手牌14张｜听:3万 6万【别家对家要】｜牌山32张
   ```
   ⇒ 我方立直时的真实待牌（这是**真值**，因为是我自己算出来的）。

3. **对手要牌全表**（`[WAITFULL]` 行）
   ```
   [02:17:34] [WAITFULL] 上家 全表25张 前8: 5条5/7筒3/4筒3/6筒3/...
   ```
   ⇒ 各家要牌的概率分布（引擎的 MC 输出）。

## 本脚本产出

`logs/wait_shape_table.json`：

```json
{
  "meta": {...},
  "opp_riichi": {          // 对手立直时的待形分布
     "two_sided": {"n": 123, "share": 0.56},
     "kanchan":   {...}, ...
  },
  "my_riichi_waits": {     // 我方立直时的真实待牌分布（真值）
     "3m": 12, "6m": 9, ...
  },
  "by_turn": {...},        // 按巡目分组的对手待形分布
  "by_honor_left": {...}   // 按字牌剩余分组的对手待形分布
}
```

## 用法

    python -X utf8 .workbuddy/tools/extract_wait_shape_table.py 20261104 20261105 20261106
"""
import io
import json
import os
import re
import sys
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
LOGDIR = os.path.join(ROOT, 'logs')
OUT = os.path.join(LOGDIR, 'wait_shape_table.json')

_HON = {'东': '1z', '南': '2z', '西': '3z', '北': '4z',
        '白': '5z', '发': '6z', '中': '7z'}
_SUIT = {'万': 'm', '筒': 'p', '条': 's'}

# [WAIT] 行：对手立直 + 待形
RE_WAIT_RIICHI = re.compile(
    r'\[(\d\d):(\d\d):([\d.]+)\].*?\[WAIT\].*?'
    r'(上家|对家|下家)\[已立直\]要\(([^)]*)\)[:：]\s*([^｜\n]+)')
# 一张要牌：5条7%
RE_WAIT_TILE = re.compile(r'(\d[万筒条]|[东南西北白发中])\s*(\d+)%')

# [RIICHI] 我立直落点
RE_MY_RIICHI = re.compile(
    r'\[(\d\d):(\d\d):([\d.]+)\].*?\[RIICHI\].*?我立直落点.*?'
    r'听[:：]\s*([^｜\n]+)')
# 待牌：3万 6万【别家对家要】 / 5筒(别家出过)
RE_MY_WAIT = re.compile(r'(\d[万筒条]|[东南西北白发中])')

# [WAITFULL] 各家要牌全表
RE_WAITFULL = re.compile(
    r'\[(\d\d):(\d\d):([\d.]+)\].*?\[WAITFULL\]\s*'
    r'(上家|对家|下家)\s*全表(\d+)张\s*前\d+[:：]\s*(.+)')

# SNAP：巡目 / 字牌剩余（用剩余牌山近似巡目）
RE_SNAP_LEFT = re.compile(
    r'\[(\d\d):(\d\d):([\d.]+)\].*?\[SNAP\].*?剩(\d+)张')

# 待形中文 → 规范键
SHAPE_KEY = {'两面': 'two_sided', '嵌张': 'kanchan', '边张': 'penchan',
             '双碰': 'shanpon', '单骑': 'tanki'}


def pai(t):
    t = (t or '').strip()
    if not t:
        return None
    if t in _HON:
        return _HON[t]
    if len(t) == 2 and t[1] in _SUIT:
        return t[0] + _SUIT[t[1]]
    return None


def sec(hh, mm, ss):
    return int(hh) * 3600 + int(mm) * 60 + float(ss)


def parse_day(day):
    p = os.path.join(LOGDIR, 'auto_debug_%s.log' % day)
    if not os.path.exists(p):
        return None
    out = {
        'opp': [],      # (sec, who, shape, [(tile, pct)...])
        'mine': [],     # (sec, [tiles])
        'full': [],     # (sec, who, n, [(tile, w)...])
        'left': [],     # (sec, tiles_left)
    }
    for ln in io.open(p, encoding='utf-8', errors='replace'):
        m = RE_WAIT_RIICHI.search(ln)
        if m:
            hh, mm, ss, who, shape, rest = m.groups()
            tiles = [(pai(a), int(b)) for a, b in
                     RE_WAIT_TILE.findall(rest)]
            tiles = [(a, b) for a, b in tiles if a]
            out['opp'].append((sec(hh, mm, ss), who, shape.strip(), tiles))
            continue
        m = RE_MY_RIICHI.search(ln)
        if m:
            hh, mm, ss, rest = m.groups()
            ts = [pai(x) for x in RE_MY_WAIT.findall(rest)]
            ts = [x for x in ts if x]
            if ts:
                out['mine'].append((sec(hh, mm, ss), ts))
            continue
        m = RE_WAITFULL.search(ln)
        if m:
            hh, mm, ss, who, n, rest = m.groups()
            items = []
            for seg in rest.split('/'):
                seg = seg.strip()
                mm2 = re.match(r'(\d[万筒条]|[东南西北白发中])\s*(\d+)', seg)
                if mm2:
                    t = pai(mm2.group(1))
                    if t:
                        items.append((t, int(mm2.group(2))))
            out['full'].append((sec(hh, mm, ss), who, int(n), items))
            continue
        m = RE_SNAP_LEFT.search(ln)
        if m:
            hh, mm, ss, left = m.groups()
            out['left'].append((sec(hh, mm, ss), int(left)))
    return out


def main(days):
    tot = {'opp': 0, 'mine': 0, 'full': 0}
    shape_all = Counter()
    shape_by_who = defaultdict(Counter)
    my_waits = Counter()
    opp_tiles = Counter()
    full_tiles = Counter()
    by_left = defaultdict(Counter)      # 按剩余牌山分档
    per_day = {}

    for day in days:
        d = parse_day(day)
        if not d:
            print('%s: 日志缺失，跳过' % day)
            continue
        tot['opp'] += len(d['opp'])
        tot['mine'] += len(d['mine'])
        tot['full'] += len(d['full'])
        # 剩余牌山用于分档（取最近的 SNAP）
        left_ts = d['left']

        def left_at(t):
            best = None
            for ts, lf in left_ts:
                if ts <= t:
                    best = lf
                else:
                    break
            return best

        for ts, who, shape, tiles in d['opp']:
            k = SHAPE_KEY.get(shape, shape or 'unknown')
            shape_all[k] += 1
            shape_by_who[who][k] += 1
            for t, pct in tiles:
                opp_tiles[t] += 1
            lf = left_at(ts)
            if lf is not None:
                band = ('late' if lf <= 20 else
                        'mid' if lf <= 40 else 'early')
                by_left[band][k] += 1
        for ts, ts_list in d['mine']:
            for t in ts_list:
                my_waits[t] += 1
        for ts, who, n, items in d['full']:
            for t, w in items:
                full_tiles[t] += w
        per_day[day] = {'opp': len(d['opp']), 'mine': len(d['mine']),
                        'full': len(d['full'])}

    def _share(c):
        s = sum(c.values()) or 1
        return {k: {'n': v, 'share': round(v / s, 4)}
                for k, v in c.most_common()}

    # ══════════════════════════════════════════════════════════
    # 【r58.64】从**我方立直真值**反推待形，生成 shape_prior
    # ══════════════════════════════════════════════════════════
    # 为什么用"我方"而不是"对手"：
    #   `opp_riichi_shape` 来自 `[WAIT]` 行，那是**引擎自己的判断** ——
    #   拿它当先验是循环论证（1605 条里 1603 条是"两面"，就是被
    #   硬编码先验 0.55 固化的结果）。
    #   只有 `[RIICHI] 我立直落点` 里的听牌是**真值**（我自己算的）。
    #
    # 待形判据（日麻规则）：
    #   一组待牌两张、同花色、差 3 ⇒ 两面（如 2-5 听 3-4 的两面）
    #   一组待牌两张、同花色、差 2 ⇒ 嵌张/边张（如 2-4 听 3）
    #   单张            ⇒ 单骑
    #   两张异色        ⇒ 双碰
    # ══════════════════════════════════════════════════════════
    _shape_true = Counter()
    for day in days:
        d = parse_day(day)
        if not d:
            continue
        for _ts, ts_list in d['mine']:
            if len(ts_list) == 1:
                _shape_true['tanki'] += 1
                continue
            if len(ts_list) != 2:
                continue
            a, b = ts_list[0], ts_list[1]
            if a[-1] != b[-1] or a[-1] == 'z':
                _shape_true['shanpon'] += 1
                continue
            try:
                _d = abs(int(a[0]) - int(b[0]))
            except Exception:
                continue
            if _d == 3:
                _shape_true['ryanmen'] += 1
            elif _d == 2:
                _shape_true['kanchan'] += 1
            elif _d == 1:
                _shape_true['penchan'] += 1
    _pri = {}
    _tot = sum(_shape_true.values())
    if _tot >= 20:
        for _k in ('ryanmen', 'kanchan', 'penchan', 'shanpon', 'tanki'):
            _pri[_k] = round(_shape_true.get(_k, 0) / float(_tot), 4)
    _shape_prior_block = {
        'source': ('my_riichi_waits（我方立直真值，n=%d）' % _tot),
        'note': ('r58.64：从 [RIICHI] 我立直落点反推。'
                 'n<20 时不给表（样本不足，引擎会回退硬编码）。'),
        'shape_prior': _pri if _pri else None,
    }

    out = {
        'shape_prior_block': _shape_prior_block,
        'meta': {
            'days': days,
            'per_day': per_day,
            'totals': tot,
            'note': ('opp_riichi 来自 [WAIT] 的 [已立直] 行（引擎自己的待形判断，'
                     '是**模型输出**不是真值）；my_riichi_waits 来自 [RIICHI] '
                     '我立直落点（**真值**，我自己算的听牌）。'),
        },
        'opp_riichi_shape': _share(shape_all),
        'opp_riichi_by_who': {k: _share(v) for k, v in shape_by_who.items()},
        'opp_riichi_by_left': {k: _share(v) for k, v in by_left.items()},
        'opp_riichi_tiles': dict(opp_tiles.most_common(34)),
        'my_riichi_waits': dict(my_waits.most_common(34)),
        'full_table_tiles': dict(full_tiles.most_common(34)),
    }
    # 引擎读的是**顶层** `shape_prior`；为 None 时引擎自动回退
    out['shape_prior'] = _shape_prior_block['shape_prior']
    io.open(OUT, 'w', encoding='utf-8').write(
        json.dumps(out, ensure_ascii=False, indent=1))

    print('=' * 68)
    print('抽取完成 → %s' % os.path.relpath(OUT, ROOT))
    print('=' * 68)
    print('对手立直样本 %d ｜ 我方立直样本 %d ｜ WAITFULL %d'
          % (tot['opp'], tot['mine'], tot['full']))
    print()
    print('对手立直待形分布（引擎判断）：')
    for k, v in out['opp_riichi_shape'].items():
        print('  %-10s %4d  %.1f%%' % (k, v['n'], 100 * v['share']))
    print()
    print('按剩余牌山分档：')
    for band in ('early', 'mid', 'late'):
        c = by_left.get(band)
        if not c:
            continue
        s = sum(c.values())
        top = c.most_common(1)[0]
        print('  %-6s n=%-4d 最多 %s %.0f%%'
              % (band, s, top[0], 100 * top[1] / s))
    print()
    print('我方立直真实待牌 Top10（这是真值）：')
    for t, c in my_waits.most_common(10):
        print('  %-4s %d' % (t, c))


if __name__ == '__main__':
    main(sys.argv[1:] or ['20261104', '20261105', '20261106'])
